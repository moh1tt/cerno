// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { type ChartBar, mergeLiveMinute } from "./bars";
import { type Quote, newerQuote, useQuoteStore } from "./quotes";

function quote(last: number, ts: string): Quote {
  return {
    symbol: "AAPL",
    last,
    ts,
    provider: "demo",
    mode: "demo",
    badge: "Demo",
  } as Quote;
}

describe("newerQuote", () => {
  it("keeps the later quote whatever order they arrive in", () => {
    const early = quote(1, "2026-11-23T15:00:00Z");
    const late = quote(2, "2026-11-23T15:00:01Z");
    expect(newerQuote(undefined, early)).toBe(early);
    expect(newerQuote(early, late)).toBe(late);
    expect(newerQuote(late, early)).toBe(late);
  });

  it("the store ignores a stale seed after a tick", () => {
    const { put } = useQuoteStore.getState();
    put(quote(2, "2026-11-23T15:00:01Z"));
    put(quote(1, "2026-11-23T15:00:00Z"));
    expect(useQuoteStore.getState().quotes.AAPL?.last).toBe(2);
  });
});

const T0 = Date.parse("2026-11-23T14:30:00Z");
const minute = (offset: number, c: number, v = 10) => ({
  t: new Date(T0 + offset * 60_000).toISOString(),
  o: c,
  h: c + 1,
  l: c - 1,
  c,
  v,
});
const bar = (offset: number, c: number): ChartBar => ({
  t: T0 + offset * 60_000,
  o: c,
  h: c,
  l: c,
  c,
  v: 100,
});

describe("mergeLiveMinute", () => {
  it("updates the current 1m bar, then appends the next", () => {
    const bars = [bar(0, 100)];
    const same = mergeLiveMinute(bars, minute(0, 103, 40), "1m");
    expect(same).toHaveLength(1);
    expect(same[0]).toMatchObject({ o: 100, h: 104, l: 100, c: 103, v: 40 });
    const next = mergeLiveMinute(same, minute(1, 105), "1m");
    expect(next.map((b) => b.t)).toEqual([T0, T0 + 60_000]);
  });

  it("folds minutes into longer bars on the existing grid", () => {
    const bars = [bar(0, 100)];
    const inside = mergeLiveMinute(bars, minute(4, 98), "5m");
    expect(inside).toHaveLength(1);
    expect(inside[0]).toMatchObject({ l: 97, c: 98, v: 100 }); // volume waits for a refetch
    const after = mergeLiveMinute(inside, minute(12, 99), "5m");
    expect(after.at(-1)?.t).toBe(T0 + 10 * 60_000);
  });

  it("ignores minutes older than the series and starts an empty one", () => {
    const bars = [bar(5, 100)];
    expect(mergeLiveMinute(bars, minute(1, 1), "1m")).toBe(bars);
    expect(mergeLiveMinute([], minute(0, 7), "1m")).toEqual([
      { t: T0, o: 7, h: 8, l: 6, c: 7, v: 10 },
    ]);
  });
});
