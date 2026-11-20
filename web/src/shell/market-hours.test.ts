// SPDX-License-Identifier: AGPL-3.0-or-later
import { marketState } from "./market-hours";

// 2026-11-18 is a Wednesday; New York is UTC−5 in November.
const at = (iso: string) => new Date(iso);

describe("marketState", () => {
  it.each([
    ["2026-11-18T08:59:00Z", "closed"], // 03:59 ET
    ["2026-11-18T09:00:00Z", "pre"], // 04:00 ET
    ["2026-11-18T14:29:00Z", "pre"], // 09:29 ET
    ["2026-11-18T14:30:00Z", "open"], // 09:30 ET
    ["2026-11-18T20:59:00Z", "open"], // 15:59 ET
    ["2026-11-18T21:00:00Z", "post"], // 16:00 ET
    ["2026-11-19T00:59:00Z", "post"], // 19:59 ET
    ["2026-11-19T01:00:00Z", "closed"], // 20:00 ET
    ["2026-11-21T15:00:00Z", "closed"], // Saturday
    ["2026-07-15T13:30:00Z", "open"], // 09:30 EDT (UTC−4)
  ])("%s → %s", (iso, expected) => {
    expect(marketState(at(iso))).toBe(expected);
  });
});
