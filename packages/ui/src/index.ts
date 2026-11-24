// SPDX-License-Identifier: AGPL-3.0-or-later
// Cerno design system (docs/04-design-system.md §2–3). Styles: `import "@cerno/ui/styles.css"`.
export { cn } from "./lib/cn";
export {
  MINUS,
  type Direction,
  direction,
  formatCompact,
  formatNumber,
  formatPercent,
  formatSigned,
  heatClass,
  heatStep,
} from "./lib/format";
export { toRgba } from "./lib/color";
export { cssVar, useThemeVersion } from "./lib/use-theme-version";

export { Button, type ButtonProps } from "./components/button";
export {
  CapabilityGate,
  type CapabilityGateProps,
  type GateProvider,
} from "./components/capability-gate";
export {
  ConfidencePill,
  type ConfidenceLevel,
  confidenceLevel,
} from "./components/confidence-pill";
export {
  type ColumnDef,
  DataTable,
  type DataTableProps,
  type SortingState,
  createColumnHelper,
} from "./components/data-table";
export { DeltaBadge, type DeltaBadgeProps } from "./components/delta-badge";
export {
  type Freshness,
  FreshnessBadge,
  type FreshnessBadgeProps,
  freshnessLabel,
} from "./components/freshness-badge";
export {
  PercentileBar,
  type PercentileBarProps,
  percentileBucket,
} from "./components/percentile-bar";
export { ProgressBar, type ProgressBarProps, type ProgressTone } from "./components/progress-bar";
export { PriceTicker, type PriceTickerProps } from "./components/price-ticker";
export { Monogram, type MonogramProps, tileColor } from "./components/monogram";
export { ProviderBadge, type ProviderBadgeProps } from "./components/provider-badge";
export { Sparkline, type SparklineProps, sparklineGeometry } from "./components/sparkline";
export { Slider, type SliderProps } from "./components/slider";
export { type StatItem, StatGrid, type StatGridProps } from "./components/stat-grid";
export { EmptyState, ErrorState, Loading, Skeleton, SkeletonText } from "./components/states";
export {
  type MarketState,
  StatusBar,
  type StatusBarProps,
  type StreamState,
} from "./components/status-bar";
export { Tooltip, TooltipProvider } from "./components/tooltip";
export { LogoMark, Wordmark } from "./components/wordmark";
