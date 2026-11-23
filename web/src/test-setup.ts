// SPDX-License-Identifier: AGPL-3.0-or-later
import "@testing-library/jest-dom/vitest";

// jsdom lacks these browser APIs used by Radix, cmdk and the shell.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;
Element.prototype.scrollIntoView ??= function scrollIntoView() {};
Element.prototype.scrollTo ??= function scrollTo() {};
window.matchMedia ??= ((query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addEventListener: () => {},
  removeEventListener: () => {},
  addListener: () => {},
  removeListener: () => {},
  dispatchEvent: () => false,
})) as unknown as typeof window.matchMedia;

// Tests never open a real socket: a stand-in that stays "connecting" until a test opens it
// (`socketStubs` holds every instance, newest last).
export const socketStubs: WebSocketStub[] = [];
export class WebSocketStub {
  static readonly OPEN = 1;
  readyState = 0;
  sent: unknown[] = [];
  constructor(readonly url: string) {
    socketStubs.push(this);
  }
  /** Test helper: finish connecting. */
  open(): void {
    this.readyState = 1;
    this.onopen?.();
  }
  /** Test helper: deliver a server message. */
  receive(message: unknown): void {
    this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent);
  }
  onopen: (() => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;
  send(data: string): void {
    this.sent.push(JSON.parse(data));
  }
  close(): void {
    this.readyState = 3;
  }
}
globalThis.WebSocket = WebSocketStub as unknown as typeof WebSocket;
