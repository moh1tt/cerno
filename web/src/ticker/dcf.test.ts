// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from "vitest";

import { type DcfInputs, dcf, growthPath, reverseDcf, sensitivity } from "./dcf";
import cases from "./dcf-cases.json";

interface Case {
  inputs: DcfInputs;
  per_share: number | null;
  enterprise_value: number | null;
  terminal_share: number | null;
  fcff: number[] | null;
  sensitivity: { waccs: number[]; growths: number[]; values: (number | null)[][] };
  reverse: { ev: number | null; fcff0: number; growth: number | null };
}

const close = (a: number | null | undefined, b: number | null) => {
  if (b === null) expect(a ?? null).toBeNull();
  else expect(a).toBeCloseTo(b, Math.abs(b) > 1e6 ? -2 : 8);
};

describe("DCF mirror matches cerno.quant.valuation", () => {
  it.each((cases as Case[]).map((c, i) => [i, c] as const))("case %i", (_, c) => {
    const r = dcf(c.inputs);
    close(r?.per_share, c.per_share);
    close(r?.enterprise_value, c.enterprise_value);
    close(r?.terminal_share, c.terminal_share);
    if (c.fcff) c.fcff.forEach((f, i) => close(r?.fcff[i], f));
    const grid = sensitivity(c.inputs, c.sensitivity.waccs, c.sensitivity.growths);
    c.sensitivity.values.forEach((row, i) => row.forEach((v, j) => close(grid[i]?.[j], v)));
    if (c.reverse.ev !== null) {
      const g = reverseDcf(c.reverse.ev, c.reverse.fcff0, c.inputs.wacc, c.inputs.terminal_growth);
      if (c.reverse.growth === null) expect(g).toBeNull();
      else expect(g).toBeCloseTo(c.reverse.growth, 6);
    }
  });

  it("fades growth to terminal over years 6-10", () => {
    const path = growthPath(0.2, 0.02);
    expect(path.slice(0, 5)).toEqual([0.2, 0.2, 0.2, 0.2, 0.2]);
    expect(path[9]).toBeCloseTo(0.02, 12);
  });

  it("recomputes fast enough for slider drags (EQ-33: >= 30 fps)", () => {
    const x = (cases as Case[])[0]?.inputs;
    if (!x) throw new Error("no fixture cases");
    const t = performance.now();
    for (let i = 0; i < 200; i++) {
      dcf({ ...x, growth: x.growth + i * 1e-4 });
      sensitivity(x, [0.08, 0.085, 0.09, 0.095, 0.1], [0.02, 0.0225, 0.025, 0.0275, 0.03]);
      reverseDcf(1000, 10, 0.09, 0.025);
    }
    // 200 full recomputes well inside one 33 ms frame each.
    expect((performance.now() - t) / 200).toBeLessThan(5);
  });
});
