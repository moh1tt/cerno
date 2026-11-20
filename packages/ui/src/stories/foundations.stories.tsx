// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Story } from "@ladle/react";

import { cn } from "../lib/cn";
import { heatClass } from "../lib/format";

const GROUPS: [string, string[]][] = [
  ["Surfaces", ["--bg-canvas", "--bg-surface", "--bg-elevated", "--bg-hover"]],
  ["Borders", ["--border-subtle", "--border-strong"]],
  ["Text", ["--text-primary", "--text-secondary", "--text-tertiary"]],
  ["Signal", ["--accent", "--up", "--down", "--warn", "--info"]],
  [
    "Categorical",
    ["--cat-1", "--cat-2", "--cat-3", "--cat-4", "--cat-5", "--cat-6", "--cat-7", "--cat-8"],
  ],
];

function Swatch({ name }: { name: string }) {
  return (
    <figure className="flex w-28 flex-col gap-1.5">
      <div
        className="h-12 rounded-button border border-subtle"
        style={{ background: `var(${name})` }}
      />
      <figcaption className="font-mono text-micro text-secondary">{name}</figcaption>
    </figure>
  );
}

export const Tokens: Story = () => (
  <div className="flex flex-col gap-8">
    {GROUPS.map(([title, names]) => (
      <section key={title} className="flex flex-col gap-3">
        <h2 className="text-section font-semibold">{title}</h2>
        <div className="flex flex-wrap gap-4">
          {names.map((n) => (
            <Swatch key={n} name={n} />
          ))}
        </div>
      </section>
    ))}
    <section className="flex flex-col gap-3">
      <h2 className="text-section font-semibold">Diverging heat scale (±3%)</h2>
      <div className="flex gap-1">
        {[-3, -2.25, -1.5, -0.75, 0, 0.75, 1.5, 2.25, 3].map((v) => (
          <div
            key={v}
            className={cn(
              "tnum grid h-10 w-16 place-items-center rounded-chip text-dense",
              heatClass(v, 3),
            )}
          >
            {v > 0 ? "+" : ""}
            {v}%
          </div>
        ))}
      </div>
    </section>
  </div>
);

const SCALE = [
  ["text-micro", "11/16 micro, axis"],
  ["text-dense", "12/16 dense table"],
  ["text-body", "13/20 body (default)"],
  ["text-md", "14/20"],
  ["text-section", "16/24 section title"],
  ["text-panel", "20/28 panel title"],
  ["text-hero", "28/34 price hero"],
  ["text-display", "40/44 marketing"],
] as const;

export const Typography: Story = () => (
  <div className="flex flex-col gap-4">
    {SCALE.map(([cls, note]) => (
      <div key={cls} className="flex items-baseline gap-6">
        <span className="w-44 font-mono text-micro text-tertiary">{note}</span>
        <span className={cls}>NVIDIA Corp · 1,234.56</span>
      </div>
    ))}
    <div className="flex items-baseline gap-6">
      <span className="w-44 font-mono text-micro text-tertiary">mono · tickers, code</span>
      <span className="font-mono text-body">NVDA AAPL MSFT 0123456789</span>
    </div>
    <div className="flex items-baseline gap-6">
      <span className="w-44 font-mono text-micro text-tertiary">tabular figures</span>
      <span className="tnum flex flex-col text-body">
        <span>111.11</span>
        <span>888.88</span>
      </span>
    </div>
  </div>
);

export const Density: Story = () => (
  <div className="flex gap-6">
    {(["compact", "default", "comfortable"] as const).map((d) => (
      <div key={d} data-density={d} className="w-56 rounded-card border border-subtle bg-surface">
        <div className="border-b border-subtle px-3 py-2 text-dense font-medium text-secondary">
          {d}
        </div>
        {["NVDA", "AAPL", "MSFT"].map((t) => (
          <div
            key={t}
            className="flex h-row items-center border-b border-subtle px-3 font-mono last:border-0"
          >
            {t}
          </div>
        ))}
      </div>
    ))}
  </div>
);
