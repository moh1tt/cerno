// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Interactive DCF (EQ-32, EQ-33): a line-for-line mirror of `cerno.quant.valuation` (dcf,
 * reverse_dcf, sensitivity) so sliders recompute without a request. CLAUDE.md rule 7: this
 * is the one formula the frontend may hold; `dcf.test.ts` checks it against the Python
 * fixtures in `dcf-cases.json`. Change both together.
 */

export const EXPLICIT_YEARS = 5;
export const YEARS = 10;
export const MIN_SPREAD = 0.005;
const SOLVE_BOUNDS: [number, number] = [-0.5, 1.0];
const SOLVE_TOLERANCE = 1e-7;

export interface DcfInputs {
  revenue: number;
  /** Revenue growth, years 1-5. */
  growth: number;
  /** FCFF / revenue. */
  margin: number;
  wacc: number;
  terminal_growth: number;
  debt: number;
  cash: number;
  shares: number;
}

export interface DcfResult {
  enterprise_value: number;
  equity_value: number;
  per_share: number;
  terminal_share: number;
  fcff: number[];
}

export function growthPath(growth: number, terminal: number): number[] {
  const fade = YEARS - EXPLICIT_YEARS;
  const out: number[] = Array.from({ length: EXPLICIT_YEARS }, () => growth);
  for (let k = 1; k <= fade; k++) out.push(growth + ((terminal - growth) * k) / fade);
  return out;
}

export function dcf(x: DcfInputs): DcfResult | null {
  if (x.wacc - x.terminal_growth < MIN_SPREAD || x.shares <= 0 || x.wacc <= -1) return null;
  let revenue = x.revenue;
  const flows: number[] = [];
  let pv = 0;
  growthPath(x.growth, x.terminal_growth).forEach((g, i) => {
    revenue *= 1 + g;
    const flow = revenue * x.margin;
    flows.push(flow);
    pv += flow / (1 + x.wacc) ** (i + 1);
  });
  const last = flows[flows.length - 1] ?? 0;
  const terminal = (last * (1 + x.terminal_growth)) / (x.wacc - x.terminal_growth);
  const pvTerminal = terminal / (1 + x.wacc) ** YEARS;
  const ev = pv + pvTerminal;
  const equity = ev - x.debt + x.cash;
  return {
    enterprise_value: ev,
    equity_value: equity,
    per_share: equity / x.shares,
    terminal_share: ev ? pvTerminal / ev : Number.NaN,
    fcff: flows,
  };
}

function constantGrowthValue(fcff0: number, g: number, rate: number, terminal: number): number {
  let pv = 0;
  let flow = fcff0;
  for (let t = 1; t <= YEARS; t++) {
    flow *= 1 + g;
    pv += flow / (1 + rate) ** t;
  }
  return pv + (flow * (1 + terminal)) / (rate - terminal) / (1 + rate) ** YEARS;
}

/** Constant 10-year FCF growth that makes the DCF equal `ev`; null when not solvable. */
export function reverseDcf(
  ev: number,
  fcff0: number,
  rate: number,
  terminal: number,
): number | null {
  if (fcff0 <= 0 || ev <= 0 || rate - terminal < MIN_SPREAD) return null;
  let [lo, hi] = SOLVE_BOUNDS;
  if (constantGrowthValue(fcff0, lo, rate, terminal) - ev > 0) return null;
  if (constantGrowthValue(fcff0, hi, rate, terminal) - ev < 0) return null;
  while (hi - lo > SOLVE_TOLERANCE) {
    const mid = (lo + hi) / 2;
    if (constantGrowthValue(fcff0, mid, rate, terminal) - ev > 0) hi = mid;
    else lo = mid;
  }
  return (lo + hi) / 2;
}

/** Per-share value for each WACC (rows) and terminal growth (columns). */
export function sensitivity(
  x: DcfInputs,
  waccs: readonly number[],
  growths: readonly number[],
): (number | null)[][] {
  return waccs.map((w) =>
    growths.map((g) => dcf({ ...x, wacc: w, terminal_growth: g })?.per_share ?? null),
  );
}

/** Grid steps around the current WACC and terminal growth. */
export const WACC_STEPS = [-0.01, -0.005, 0, 0.005, 0.01] as const;
export const GROWTH_STEPS = [-0.005, -0.0025, 0, 0.0025, 0.005] as const;
