// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Story } from "@ladle/react";
import { useEffect, useState } from "react";

import { DeltaBadge } from "../components/delta-badge";
import { PriceTicker } from "../components/price-ticker";
import { Sparkline } from "../components/sparkline";

function walk(n: number, start: number, seed: number): number[] {
  let x = start;
  let s = seed;
  return Array.from({ length: n }, () => {
    s = (s * 9301 + 49297) % 233280;
    x *= 1 + (s / 233280 - 0.5) * 0.02;
    return Math.round(x * 100) / 100;
  });
}

export const LivePriceTicker: Story = () => {
  const open = 181.4;
  const [price, setPrice] = useState(183.12);
  useEffect(() => {
    const id = setInterval(() => {
      setPrice((p) => Math.round(p * (1 + (Math.random() - 0.5) * 0.004) * 100) / 100);
    }, 1200);
    return () => clearInterval(id);
  }, []);
  const change = price - open;
  return (
    <div className="flex flex-col gap-6">
      <PriceTicker
        size="hero"
        price={price}
        change={change}
        changePercent={(change / open) * 100}
        currency="USD"
        freshness={{ kind: "demo" }}
      />
      <PriceTicker price={price} changePercent={(change / open) * 100} />
      <PriceTicker
        size="sm"
        price={price}
        changePercent={(change / open) * 100}
        freshness={{ kind: "delayed", minutes: 15 }}
      />
      <p className="text-dense text-tertiary">
        Ticks every 1.2 s; the flash is disabled by reduced motion.
      </p>
    </div>
  );
};

export const DeltaBadges: Story = () => (
  <div className="flex flex-col gap-3">
    {[1.237, -0.874, 0, null].map((v, i) => (
      <div key={i} className="flex items-center gap-4">
        <DeltaBadge value={v} />
        <DeltaBadge value={v} glyph />
        <DeltaBadge value={v} variant="pill" glyph />
        <DeltaBadge value={v === null ? null : v * 3.1} kind="absolute" />
      </div>
    ))}
  </div>
);

export const Sparklines: Story = () => (
  <div className="flex flex-col gap-3">
    {[
      ["NVDA", walk(60, 100, 7)],
      ["AAPL", walk(60, 100, 11)],
      ["XOM", walk(60, 100, 3)],
    ].map(([t, values]) => (
      <div key={t as string} className="flex items-center gap-4">
        <span className="w-12 font-mono">{t as string}</span>
        <Sparkline values={values as number[]} baseline={100} />
        <Sparkline values={values as number[]} width={160} height={40} />
      </div>
    ))}
  </div>
);
