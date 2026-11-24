// SPDX-License-Identifier: AGPL-3.0-or-later
import { createFileRoute } from "@tanstack/react-router";
import { useCallback, useMemo } from "react";

import type { Tf } from "../lib/live/bars";
import {
  type ChartType,
  type ChartView,
  cleanIndicators,
  cleanSymbols,
  isChartType,
  isTf,
  useChartPrefs,
} from "../ticker/chart-settings";
import { FIN_PERIODS, FIN_STATEMENTS, type FinancialsView } from "../ticker/financials-view";
import { TABS, type TabId } from "../ticker/tabs";
import { TickerPage } from "../ticker/ticker-page";

interface TickerSearch {
  tab?: TabId;
  /** Chart tab (EQ-10..14): interval, type, indicators and compare symbols (comma-separated),
   * months shown on open. Absent: the last setup used (per browser). */
  tf?: Tf;
  type?: ChartType;
  ind?: string;
  cmp?: string | undefined;
  win?: number | undefined;
  /** Financials tab (EQ-20..23): statement, period, as first reported, common size, open row. */
  st?: FinancialsView["statement"];
  per?: FinancialsView["period"];
  orig?: boolean | undefined;
  cs?: boolean | undefined;
  row?: string | undefined;
}

export const Route = createFileRoute("/t/$symbol")({
  validateSearch: (search: Record<string, unknown>): TickerSearch => {
    const tab = TABS.find((t) => t.id === search.tab && t.id !== "overview");
    const out: TickerSearch = tab ? { tab: tab.id } : {};
    if (tab?.id === "financials") {
      const st = FIN_STATEMENTS.find((x) => x === search.st);
      const per = FIN_PERIODS.find((x) => x === search.per);
      if (st) out.st = st;
      if (per) out.per = per;
      if (search.orig === true || search.orig === "true") out.orig = true;
      if (search.cs === true || search.cs === "true") out.cs = true;
      if (typeof search.row === "string" && /^[a-z][a-z0-9_]{0,40}$/.test(search.row))
        out.row = search.row;
      return out;
    }
    if (tab?.id !== "chart") return out;
    if (isTf(search.tf)) out.tf = search.tf;
    if (isChartType(search.type)) out.type = search.type;
    if (typeof search.ind === "string") out.ind = cleanIndicators(search.ind.split(",")).join(",");
    if (typeof search.cmp === "string") out.cmp = cleanSymbols(search.cmp.split(",")).join(",");
    const win = Number(search.win);
    if (Number.isInteger(win) && win > 0 && win <= 600) out.win = win;
    return out;
  },
  component: TickerRoute,
});

function TickerRoute() {
  const { symbol } = Route.useParams();
  const search = Route.useSearch();
  const { tab = "overview" } = search;
  const navigate = Route.useNavigate();
  const prefs = useChartPrefs();

  const chart = useMemo<ChartView>(
    () => ({
      tf: search.tf ?? prefs.tf,
      type: search.type ?? prefs.type,
      ind: search.ind != null ? cleanIndicators(search.ind.split(",")) : prefs.indicators,
      cmp: search.cmp ? cleanSymbols(search.cmp.split(","), symbol) : [],
      ...(search.win ? { win: search.win } : {}),
    }),
    [search, prefs.tf, prefs.type, prefs.indicators, symbol],
  );

  const onTab = useCallback(
    (next: TabId) =>
      void navigate({ search: next === "overview" ? {} : { tab: next }, replace: true }),
    [navigate],
  );
  const setPrefs = prefs.set;
  const onChart = useCallback(
    (patch: Partial<ChartView>, persist = true) => {
      if (persist) {
        const keep: Parameters<typeof setPrefs>[0] = {};
        if (patch.tf) keep.tf = patch.tf;
        if (patch.type) keep.type = patch.type;
        if (patch.ind) keep.indicators = patch.ind;
        setPrefs(keep);
      }
      void navigate({
        search: (prev: TickerSearch): TickerSearch => {
          const next: TickerSearch = { ...prev, tab: "chart" };
          if (patch.tf) next.tf = patch.tf;
          if (patch.type) next.type = patch.type;
          if (patch.ind) next.ind = patch.ind.join(",");
          if (patch.cmp) next.cmp = patch.cmp.length ? patch.cmp.join(",") : undefined;
          if ("win" in patch) next.win = patch.win;
          return Object.fromEntries(
            Object.entries(next).filter(([, v]) => v !== undefined),
          ) as TickerSearch;
        },
        replace: true,
      });
    },
    [navigate, setPrefs],
  );
  const financials = useMemo<FinancialsView>(
    () => ({
      statement: search.st ?? "income",
      period: search.per ?? "annual",
      basis: search.orig ? "original" : "latest",
      common: search.cs ?? false,
      row: search.row,
    }),
    [search.st, search.per, search.orig, search.cs, search.row],
  );
  const onFinancials = useCallback(
    (patch: Partial<FinancialsView>) =>
      void navigate({
        search: (prev: TickerSearch): TickerSearch => {
          const next: FinancialsView = {
            statement: prev.st ?? "income",
            period: prev.per ?? "annual",
            basis: prev.orig ? "original" : "latest",
            common: prev.cs ?? false,
            row: prev.tab === "financials" ? prev.row : undefined,
            ...patch,
          };
          const out: TickerSearch = { tab: "financials" };
          if (next.statement !== "income") out.st = next.statement;
          if (next.period !== "annual") out.per = next.period;
          if (next.basis === "original") out.orig = true;
          if (next.common) out.cs = true;
          if (next.row) out.row = next.row;
          return out;
        },
        replace: true,
      }),
    [navigate],
  );
  return (
    <TickerPage
      key={symbol.toUpperCase()}
      symbol={symbol}
      tab={tab}
      onTab={onTab}
      chart={chart}
      onChart={onChart}
      financials={financials}
      onFinancials={onFinancials}
    />
  );
}
