// SPDX-License-Identifier: AGPL-3.0-or-later
/** Number formatting shared by every component. Negative numbers use a true minus (U+2212). */

export const MINUS = "−";

export type Direction = "up" | "down" | "flat";

/** Sign of `value`; with `digits`, of the value as displayed (−0.001 at 2 digits is flat). */
export function direction(value: number | null | undefined, digits?: number): Direction {
  if (value == null || Number.isNaN(value)) return "flat";
  const shown = digits == null ? value : Number(value.toFixed(digits));
  if (shown === 0) return "flat";
  return shown > 0 ? "up" : "down";
}

const formatters = new Map<string, Intl.NumberFormat>();

function fmt(digits: number, compact = false): Intl.NumberFormat {
  const key = `${digits}:${compact}`;
  let f = formatters.get(key);
  if (!f) {
    f = new Intl.NumberFormat("en-US", {
      minimumFractionDigits: compact ? 0 : digits,
      maximumFractionDigits: digits,
      ...(compact ? { notation: "compact" as const } : {}),
    });
    formatters.set(key, f);
  }
  return f;
}

/** `1234.5` → `1,234.50`; `-3` → `−3.00`; null → `—`. */
export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return "—";
  const text = fmt(digits).format(Math.abs(value));
  return value < 0 && text !== fmt(digits).format(0) ? `${MINUS}${text}` : text;
}

/** Always signed: `+1.24`, `−0.87`, `0.00`. */
export function formatSigned(value: number | null | undefined, digits = 2, suffix = ""): string {
  if (value == null || Number.isNaN(value)) return "—";
  const body = fmt(digits).format(Math.abs(value));
  if (body === fmt(digits).format(0)) return `${body}${suffix}`;
  return `${value > 0 ? "+" : MINUS}${body}${suffix}`;
}

/** Percent given in percent units: `1.237` → `+1.24%`. */
export function formatPercent(value: number | null | undefined, digits = 2, signed = true): string {
  return signed ? formatSigned(value, digits, "%") : `${formatNumber(value, digits)}%`;
}

/** `1_234_000_000` → `1.23B`. */
export function formatCompact(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return "—";
  const text = fmt(digits, true).format(Math.abs(value));
  return value < 0 ? `${MINUS}${text}` : text;
}

/** Heat-scale step (−4…4) for a value clamped at ±`clamp` (e.g. 3 for ±3%). */
export function heatStep(value: number | null | undefined, clamp: number): number {
  if (value == null || Number.isNaN(value) || clamp <= 0) return 0;
  const t = Math.max(-1, Math.min(1, value / clamp));
  return Math.round(t * 4);
}

const HEAT_CLASSES = [
  "bg-heat-n4",
  "bg-heat-n3",
  "bg-heat-n2",
  "bg-heat-n1",
  "bg-heat-0",
  "bg-heat-p1",
  "bg-heat-p2",
  "bg-heat-p3",
  "bg-heat-p4",
] as const;

/** Background class of the 9-step diverging scale (§2.1). */
export function heatClass(value: number | null | undefined, clamp: number): string {
  return HEAT_CLASSES[heatStep(value, clamp) + 4] ?? "bg-heat-0";
}
