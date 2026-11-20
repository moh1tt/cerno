// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useRef, useState } from "react";

import { cn } from "../lib/cn";
import { formatNumber } from "../lib/format";
import { DeltaBadge } from "./delta-badge";
import { type Freshness, FreshnessBadge } from "./freshness-badge";

export interface PriceTickerProps {
  price: number | null | undefined;
  change?: number | null;
  changePercent?: number | null;
  currency?: string;
  /** Shown as a badge unless real-time. */
  freshness?: Freshness;
  size?: "hero" | "md" | "sm";
  /** Background pulse on each new price (disabled by reduced motion). */
  flash?: boolean;
  digits?: number;
  className?: string;
}

const PRICE_SIZE = {
  hero: "text-hero font-bold",
  md: "text-section font-semibold",
  sm: "text-body font-medium",
} as const;

/** Price + Δ + Δ%; tabular figures so digits don't jitter on tick (§3). */
export function PriceTicker({
  price,
  change,
  changePercent,
  currency,
  freshness,
  size = "md",
  flash = true,
  digits = 2,
  className,
}: PriceTickerProps) {
  const previous = useRef(price);
  const [tick, setTick] = useState<{ dir: "up" | "down"; n: number } | null>(null);

  useEffect(() => {
    const before = previous.current;
    previous.current = price;
    if (!flash || before == null || price == null || price === before) return;
    setTick((t) => ({ dir: price > before ? "up" : "down", n: (t?.n ?? 0) + 1 }));
  }, [price, flash]);

  return (
    <span className={cn("inline-flex items-baseline gap-2", className)}>
      <span
        // Re-keying restarts the CSS animation for every tick.
        key={tick?.n ?? 0}
        data-flash={tick?.dir}
        className={cn(
          "tnum rounded-chip px-0.5",
          PRICE_SIZE[size],
          tick?.dir === "up" && "animate-flash-up",
          tick?.dir === "down" && "animate-flash-down",
        )}
      >
        {formatNumber(price, digits)}
        {currency && <span className="ml-1 text-dense font-normal text-tertiary">{currency}</span>}
      </span>
      {change !== undefined && <DeltaBadge value={change} kind="absolute" digits={digits} />}
      {changePercent !== undefined && <DeltaBadge value={changePercent} glyph />}
      {freshness && freshness.kind !== "realtime" && <FreshnessBadge freshness={freshness} />}
    </span>
  );
}
