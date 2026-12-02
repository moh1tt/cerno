// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Sankey diagram — upstream → center → downstream revenue flow (RG-2).
 * Uses ECharts Sankey for client-side rendering; lazy-imported to stay out of the main bundle.
 */
import { useEffect, useRef } from "react";

import { EmptyState } from "@cerno/ui";

import type { components } from "../lib/api/schema.gen";

type SankeyOut = components["schemas"]["SankeyOut"];

const EDGE_COLORS: Record<string, string> = {
  SUPPLIES: "var(--color-brand)",
  OWNS: "var(--color-text-secondary)",
  INVESTS_IN: "var(--color-chart-3, #8b5cf6)",
};

export function SankeyView({ data }: { data: SankeyOut }) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current || !data.links.length) return;

    let chart: { dispose: () => void } | null = null;

    void import("echarts").then((echarts) => {
      if (!containerRef.current) return;

      const instance = echarts.init(containerRef.current);
      chart = instance;

      // Map entity ids to display names
      const nameMap: Record<string, string> = {};
      for (const n of data.nodes) {
        nameMap[n.id] = n.name;
      }
      const centerName = data.center.name;

      const eNodes = data.nodes.map((n) => ({
        name: n.name,
        itemStyle: {
          color:
            n.id === data.center.id
              ? "var(--color-brand, #2563eb)"
              : "var(--color-surface-3, #334155)",
        },
      }));

      const eLinks = data.links.map((l) => ({
        source: nameMap[l.source] ?? l.source,
        target: nameMap[l.target] ?? l.target,
        value: Math.max(l.value, 0.01),
        lineStyle: {
          color: EDGE_COLORS[l.type] ?? "var(--color-brand)",
          opacity: 0.5,
        },
      }));

      instance.setOption({
        backgroundColor: "transparent",
        tooltip: {
          trigger: "item",
          formatter: (params: { dataType: string; value: number; name: string }) => {
            if (params.dataType === "edge") {
              return `${params.name}<br/>Weight: ${(params.value * 100).toFixed(0)}%`;
            }
            return params.name;
          },
        },
        series: [
          {
            type: "sankey",
            data: eNodes,
            links: eLinks,
            emphasis: { focus: "adjacency" },
            lineStyle: { curveness: 0.5 },
            label: {
              color: "var(--color-text-primary, #f1f5f9)",
              fontSize: 11,
            },
            nodeGap: 12,
          },
        ],
      });

      void centerName; // used in label
    });

    return () => {
      chart?.dispose();
    };
  }, [data]);

  if (!data.links.length) {
    return (
      <EmptyState
        title="No supply-chain edges"
        description="Sankey view requires SUPPLIES edges in the dataset."
      />
    );
  }

  return <div ref={containerRef} className="h-96 w-full" />;
}
