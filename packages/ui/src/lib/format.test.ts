// SPDX-License-Identifier: AGPL-3.0-or-later
import {
  MINUS,
  direction,
  formatCompact,
  formatNumber,
  formatPercent,
  formatSigned,
  heatClass,
  heatStep,
} from "./format";

describe("format", () => {
  it("uses a true minus and grouping", () => {
    expect(formatNumber(1234.5)).toBe("1,234.50");
    expect(formatNumber(-3)).toBe(`${MINUS}3.00`);
    expect(formatNumber(-0.001)).toBe("0.00"); // no "−0.00"
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(Number.NaN)).toBe("—");
  });

  it("always signs deltas, except zero", () => {
    expect(formatSigned(1.237)).toBe("+1.24");
    expect(formatSigned(-0.874)).toBe(`${MINUS}0.87`);
    expect(formatSigned(0)).toBe("0.00");
    expect(formatSigned(0.004)).toBe("0.00");
    expect(formatPercent(1.237)).toBe("+1.24%");
    expect(formatPercent(-12, 1)).toBe(`${MINUS}12.0%`);
    expect(formatPercent(42, 0, false)).toBe("42%");
  });

  it("compacts large numbers", () => {
    expect(formatCompact(1_234_000_000)).toBe("1.23B");
    expect(formatCompact(-5_600_000, 1)).toBe(`${MINUS}5.6M`);
    expect(formatCompact(undefined)).toBe("—");
  });

  it("classifies direction", () => {
    expect(direction(2)).toBe("up");
    expect(direction(-2)).toBe("down");
    expect(direction(0)).toBe("flat");
    expect(direction(null)).toBe("flat");
    expect(direction(-0.001, 2)).toBe("flat"); // shows as 0.00
    expect(direction(-0.005, 2)).toBe("down"); // shows as -0.01
    expect(direction(0.004)).toBe("up");
  });

  it("maps values onto the 9-step heat scale with clamping", () => {
    expect(heatStep(0, 3)).toBe(0);
    expect(heatStep(3, 3)).toBe(4);
    expect(heatStep(30, 3)).toBe(4);
    expect(heatStep(-1.5, 3)).toBe(-2);
    expect(heatStep(0.2, 3)).toBe(0);
    expect(heatStep(1, 0)).toBe(0);
    expect(heatClass(-9, 3)).toBe("bg-heat-n4");
    expect(heatClass(null, 3)).toBe("bg-heat-0");
  });
});
