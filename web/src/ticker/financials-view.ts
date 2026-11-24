// SPDX-License-Identifier: AGPL-3.0-or-later
/** Financials tab state (EQ-20..23), kept apart from the tab so route validation stays light. */
import type { Basis, Statement, View } from "../lib/api/use-fundamentals";

export interface FinancialsView {
  statement: Statement;
  period: View;
  basis: Basis;
  common: boolean;
  /** Expanded row (item id). */
  row?: string | undefined;
}

export const FIN_STATEMENTS: readonly Statement[] = ["income", "balance", "cash_flow"];
export const FIN_PERIODS: readonly View[] = ["annual", "quarterly", "ttm"];

/** Snapshot evidence (metric id) to the Financials view that shows it. */
export const EVIDENCE_VIEW: Record<string, Partial<FinancialsView>> = {
  revenue_growth_yoy: { statement: "income", period: "quarterly", row: "revenue", common: false },
  gross_margin_change_yoy: {
    statement: "income",
    period: "quarterly",
    row: "gross_profit",
    common: true,
  },
};
