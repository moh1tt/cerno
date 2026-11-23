// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Story } from "@ladle/react";

import { ConfidencePill } from "../components/confidence-pill";
import { DeltaBadge } from "../components/delta-badge";
import { PercentileBar } from "../components/percentile-bar";
import { ProgressBar } from "../components/progress-bar";
import { StatGrid } from "../components/stat-grid";

export const StatGrids: Story = () => (
  <div className="flex max-w-xl flex-col gap-8 rounded-card border border-subtle bg-surface p-4">
    <StatGrid
      columns={4}
      items={[
        { label: "Market cap", value: "3.21T", definition: "Price × diluted shares outstanding." },
        {
          label: "P/E (TTM)",
          value: "46.2",
          definition: "Price ÷ trailing 12-month diluted EPS.",
          hint: "Industry 31.4",
        },
        { label: "Revenue (TTM)", value: "130.5B" },
        { label: "1D", value: <DeltaBadge value={2.41} glyph /> },
      ]}
    />
    <StatGrid
      columns={2}
      items={[
        { label: "Gross margin", value: "74.9%" },
        { label: "ROIC", value: "68.3%", definition: "NOPAT ÷ average invested capital." },
      ]}
    />
  </div>
);

export const PercentileBars: Story = () => (
  <div className="flex max-w-sm flex-col gap-3">
    {[
      ["Value", 12, 50],
      ["Quality", 38, 45],
      ["Momentum", 55, 52],
      ["Growth", 71, 48],
      ["Low vol", 94, 50],
      ["Missing", null, undefined],
    ].map(([label, v, median]) => (
      <div key={label as string} className="flex items-center gap-3">
        <span className="w-20 text-dense text-secondary">{label as string}</span>
        <PercentileBar
          label={label as string}
          value={v as number | null}
          {...(median === undefined ? {} : { median: median as number })}
          className="flex-1"
        />
      </div>
    ))}
  </div>
);

export const ConfidencePills: Story = () => (
  <div className="flex gap-3">
    {[0.95, 0.82, 0.64, 0.5, 0.31].map((c) => (
      <ConfidencePill key={c} confidence={c} />
    ))}
  </div>
);

export const ProgressBars: Story = () => (
  <div className="flex max-w-sm flex-col gap-3">
    {(
      [
        ["Universe", null, "default"],
        ["Prices", 0.42, "default"],
        ["Fundamentals", 1, "success"],
        ["News", 0.3, "error"],
        ["Graph", 0, "muted"],
      ] as const
    ).map(([label, value, tone]) => (
      <div key={label} className="flex items-center gap-3">
        <span className="w-24 text-dense text-secondary">{label}</span>
        <ProgressBar label={label} value={value} tone={tone} className="flex-1" />
      </div>
    ))}
  </div>
);
