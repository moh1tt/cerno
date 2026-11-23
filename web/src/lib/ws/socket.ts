// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * The app's single multiplexed WebSocket (`/ws`, MD-22; CLAUDE.md rule 9). Components never
 * open sockets: hooks call `live.subscribe(channel, handler)`. Connects on the first
 * subscription, resubscribes after reconnecting, closes when nothing is subscribed.
 */

export type SocketStatus = "idle" | "connecting" | "open" | "closed";
type Handler = (data: unknown) => void;
type StatusListener = (status: SocketStatus) => void;

interface ServerMessage {
  op: string;
  ch?: string;
  data?: unknown;
}

const OPEN = 1; // WebSocket.OPEN, without relying on the global in tests
const PING_MS = 25_000;
const MAX_BACKOFF_MS = 30_000;

export function defaultWsUrl(): string {
  const { protocol, host } = globalThis.location;
  return `${protocol === "https:" ? "wss:" : "ws:"}//${host}/ws`;
}

export class LiveSocket {
  private ws: WebSocket | null = null;
  private handlers = new Map<string, Set<Handler>>();
  private statusListeners = new Set<StatusListener>();
  private retry = 0;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private pingTimer: ReturnType<typeof setInterval> | undefined;
  status: SocketStatus = "idle";

  constructor(
    private readonly url: () => string = defaultWsUrl,
    private readonly create: (url: string) => WebSocket = (u) => new WebSocket(u),
  ) {}

  /** Receive `data` of every message on `channel`; returns the unsubscribe function. */
  subscribe(channel: string, handler: Handler): () => void {
    let set = this.handlers.get(channel);
    const isNew = !set;
    if (!set) {
      set = new Set();
      this.handlers.set(channel, set);
    }
    set.add(handler);
    if (!this.ws) this.connect();
    else if (isNew) this.send({ op: "sub", ch: [channel] });
    return () => {
      const current = this.handlers.get(channel);
      if (!current?.delete(handler) || current.size) return;
      this.handlers.delete(channel);
      this.send({ op: "unsub", ch: [channel] });
      if (!this.handlers.size) this.disconnect();
    };
  }

  /** Status changes (e.g. refetch snapshots after a reconnect); returns the unsubscribe. */
  onStatus(listener: StatusListener): () => void {
    this.statusListeners.add(listener);
    return () => {
      this.statusListeners.delete(listener);
    };
  }

  private setStatus(status: SocketStatus) {
    this.status = status;
    for (const l of this.statusListeners) l(status);
  }

  private send(message: object) {
    if (this.ws?.readyState === OPEN) this.ws.send(JSON.stringify(message));
  }

  private connect() {
    clearTimeout(this.retryTimer);
    let ws: WebSocket;
    try {
      ws = this.create(this.url());
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;
    this.setStatus("connecting");
    ws.onopen = () => {
      this.retry = 0;
      this.setStatus("open");
      if (this.handlers.size) this.send({ op: "sub", ch: [...this.handlers.keys()] });
      clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => this.send({ op: "ping" }), PING_MS);
    };
    ws.onmessage = (event: MessageEvent) => {
      let msg: ServerMessage;
      try {
        msg = JSON.parse(String(event.data)) as ServerMessage;
      } catch {
        return;
      }
      if (msg.op !== "msg" || !msg.ch) return;
      for (const h of this.handlers.get(msg.ch) ?? []) h(msg.data);
    };
    ws.onclose = () => {
      if (this.ws !== ws) return; // closed on purpose
      clearInterval(this.pingTimer);
      this.ws = null;
      this.setStatus("closed");
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect() {
    if (!this.handlers.size) return;
    const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** this.retry) * (0.75 + Math.random() / 2);
    this.retry += 1;
    this.retryTimer = setTimeout(() => this.connect(), delay);
  }

  private disconnect() {
    clearTimeout(this.retryTimer);
    clearInterval(this.pingTimer);
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    this.setStatus("idle");
  }
}

/** The app-wide socket. */
export const live = new LiveSocket();
