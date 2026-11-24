// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { describeFiling } from "./filings-view";

describe("describeFiling", () => {
  it("keeps SEC's description unless it only repeats the form", () => {
    expect(describeFiling("8-K", "Results of operations")).toBe("Results of operations");
    expect(describeFiling("4", "FORM 4")).toBe("Insider transaction");
    expect(describeFiling("10-K", "10-K")).toBe("Annual report");
    expect(describeFiling("10-K/A", null)).toBe("Annual report (amended)");
    expect(describeFiling("CORRESP", null)).toBe("");
  });
});
