// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { MAX_RECENTS, pushRecent } from "./recents";

describe("pushRecent", () => {
  it("puts the latest first, once, and keeps a known name", () => {
    let list = pushRecent([], { symbol: "aapl", name: "Apple Inc." });
    list = pushRecent(list, { symbol: "MSFT", name: "Microsoft" });
    list = pushRecent(list, { symbol: "AAPL" });
    expect(list).toEqual([
      { symbol: "AAPL", name: "Apple Inc." },
      { symbol: "MSFT", name: "Microsoft" },
    ]);
  });

  it("keeps at most MAX_RECENTS", () => {
    let list: ReturnType<typeof pushRecent> = [];
    for (let i = 0; i < MAX_RECENTS + 3; i++) list = pushRecent(list, { symbol: `T${i}` });
    expect(list).toHaveLength(MAX_RECENTS);
    expect(list[0]?.symbol).toBe(`T${MAX_RECENTS + 2}`);
  });
});
