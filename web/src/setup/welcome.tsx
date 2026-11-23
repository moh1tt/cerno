// SPDX-License-Identifier: AGPL-3.0-or-later
/** First-run welcome (§5.9): one screen, two choices, an ambient graph behind it. */
import { useNavigate } from "@tanstack/react-router";

import { Button, Wordmark } from "@cerno/ui";

import { useUpdateOnboarding } from "../lib/api/use-providers";

// A small hand-placed supply-chain-like graph (viewBox 0 0 1000 600). Decorative only.
// prettier-ignore
const NODES: [number, number, number][] = [
  [500, 300, 9], [380, 220, 6], [620, 210, 6], [640, 380, 7], [360, 400, 6],
  [250, 150, 4], [180, 300, 4], [240, 470, 4], [760, 120, 4], [820, 280, 5],
  [780, 470, 4], [500, 110, 4], [520, 500, 5], [120, 180, 3], [880, 400, 3],
  [430, 560, 3], [660, 560, 3], [900, 160, 3],
];
// prettier-ignore
const EDGES: [number, number][] = [
  [0, 1], [0, 2], [0, 3], [0, 4], [1, 5], [1, 6], [4, 7], [2, 8], [2, 9], [3, 9],
  [3, 10], [2, 11], [1, 11], [4, 12], [3, 12], [5, 13], [6, 13], [9, 14], [10, 14],
  [12, 15], [12, 16], [10, 16], [8, 17], [9, 17],
];

function AmbientGraph() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 1000 600"
      preserveAspectRatio="xMidYMid slice"
      className="welcome-graph pointer-events-none absolute inset-0 size-full"
    >
      <g className="stroke-strong" strokeWidth={1}>
        {EDGES.map(([a, b], i) => {
          const [x1, y1] = NODES[a] ?? [0, 0];
          const [x2, y2] = NODES[b] ?? [0, 0];
          return (
            <line
              key={i}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              pathLength={1}
              className="welcome-edge"
              style={{ animationDelay: `${0.4 + (i % 8) * 0.35}s` }}
            />
          );
        })}
      </g>
      {NODES.map(([x, y, r], i) => (
        <circle
          key={i}
          cx={x}
          cy={y}
          r={r}
          className={i === 0 ? "welcome-node fill-accent" : "welcome-node fill-tertiary"}
          style={{ animationDelay: `${(i % 6) * 0.3}s` }}
        />
      ))}
    </svg>
  );
}

export function Welcome() {
  const navigate = useNavigate();
  const update = useUpdateOnboarding();
  const exploreDemo = async () => {
    try {
      await update.mutateAsync({ status: "demo" });
    } finally {
      void navigate({ to: "/" });
    }
  };
  return (
    <main
      id="main"
      className="relative isolate grid min-h-dvh place-items-center overflow-hidden bg-canvas px-4 text-primary"
    >
      <AmbientGraph />
      <div
        aria-hidden
        className="absolute inset-0 bg-radial from-canvas from-25% via-canvas/70 via-45% to-transparent to-80%"
      />
      <div className="relative flex max-w-md flex-col items-center gap-6 text-center">
        <Wordmark />
        <h1 className="text-hero font-semibold text-balance">
          Your research terminal. Your keys. Your machine.
        </h1>
        <p className="text-md text-secondary">
          Explore with simulated prices and real SEC data right away, or connect free data providers
          in about five minutes. Research only — not investment advice.
        </p>
        <div className="flex flex-wrap justify-center gap-3">
          <Button
            variant="primary"
            className="h-10 px-5 text-md"
            disabled={update.isPending}
            onClick={() => void exploreDemo()}
          >
            Explore demo
          </Button>
          <Button
            className="h-10 px-5 text-md"
            onClick={() => void navigate({ to: "/setup", search: { step: "preset" } })}
          >
            Connect data
          </Button>
        </div>
      </div>
    </main>
  );
}
