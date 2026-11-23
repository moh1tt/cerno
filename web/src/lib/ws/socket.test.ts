// SPDX-License-Identifier: AGPL-3.0-or-later
import { WebSocketStub, socketStubs } from "../../test-setup";
import { LiveSocket } from "./socket";

function make() {
  const sock = new LiveSocket(
    () => "ws://test/ws",
    (url) => new WebSocketStub(url) as unknown as WebSocket,
  );
  const statuses: string[] = [];
  sock.onStatus((s) => statuses.push(s));
  return { sock, statuses, last: () => socketStubs.at(-1) as WebSocketStub };
}

afterEach(() => vi.useRealTimers());

describe("LiveSocket", () => {
  it("connects on first subscribe, subscribes on open and dispatches by channel", () => {
    const { sock, statuses, last } = make();
    const jobs = vi.fn();
    const other = vi.fn();
    sock.subscribe("jobs", jobs);
    sock.subscribe("q:AAPL", other);
    const ws = last();
    expect(ws.url).toBe("ws://test/ws");
    ws.open();
    expect(ws.sent).toEqual([{ op: "sub", ch: ["jobs", "q:AAPL"] }]);
    ws.receive({ op: "msg", ch: "jobs", data: { id: "a" } });
    ws.receive({ op: "ack", sub: ["jobs"] });
    expect(jobs).toHaveBeenCalledExactlyOnceWith({ id: "a" });
    expect(other).not.toHaveBeenCalled();
    expect(statuses).toEqual(["connecting", "open"]);
  });

  it("subscribes new channels on an open socket and closes when nothing is left", () => {
    const { sock, statuses, last } = make();
    const offA = sock.subscribe("jobs", () => {});
    const ws = last();
    ws.open();
    const offB = sock.subscribe("events", () => {});
    expect(ws.sent.at(-1)).toEqual({ op: "sub", ch: ["events"] });
    offB();
    expect(ws.sent.at(-1)).toEqual({ op: "unsub", ch: ["events"] });
    offA();
    expect(ws.readyState).toBe(3);
    expect(statuses.at(-1)).toBe("idle");
  });

  it("reconnects with backoff and resubscribes", () => {
    vi.useFakeTimers();
    const { sock, statuses, last } = make();
    sock.subscribe("jobs", () => {});
    const first = last();
    first.open();
    first.onclose?.();
    expect(statuses.at(-1)).toBe("closed");
    vi.advanceTimersByTime(2000); // first retry ≤ 1.25 s
    const second = last();
    expect(second).not.toBe(first);
    second.open();
    expect(second.sent).toEqual([{ op: "sub", ch: ["jobs"] }]);
    expect(statuses.at(-1)).toBe("open");
  });
});
