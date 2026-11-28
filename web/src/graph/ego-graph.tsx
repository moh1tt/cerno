// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Sigma.js canvas for the tier-1 ego graph (RG-3).
 * Rebuilds the renderer whenever `data` or `onEdgeClick` changes.
 */
import { useEffect, useRef } from "react";

import Graph from "graphology";
import Sigma from "sigma";

import type { EgoGraph, GraphEdge } from "../lib/api/use-graph";

type Props = {
  data: EgoGraph;
  onEdgeClick: (edge: GraphEdge) => void;
};

const EDGE_COLOR: Record<string, string> = {
  SUPPLIES: "#22c55e",
  COMPETES_WITH: "#ef4444",
  PARTNERS_WITH: "#3b82f6",
  OWNS: "#f59e0b",
  INVESTS_IN: "#8b5cf6",
  LICENSES_FROM: "#ec4899",
  OPERATES_IN: "#06b6d4",
  BELONGS_TO_THEME: "#a855f7",
};

export function EgoGraphCanvas({ data, onEdgeClick }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current) return;

    const graph = new Graph();

    graph.addNode(data.center.id, {
      x: 0,
      y: 0,
      size: 22,
      label: data.center.ticker ?? data.center.name,
      color: "#6366f1",
    });

    const n = Math.max(data.nodes.length, 1);
    data.nodes.forEach((node, i) => {
      const angle = (2 * Math.PI * i) / n;
      if (!graph.hasNode(node.id)) {
        graph.addNode(node.id, {
          x: Math.cos(angle) * 2.5,
          y: Math.sin(angle) * 2.5,
          size: 15,
          label: node.ticker ?? node.name,
          color: node.kind === "issuer" ? "#3b82f6" : "#94a3b8",
        });
      }
    });

    const edgeById: Record<string, GraphEdge> = {};
    for (const edge of data.edges) {
      edgeById[edge.id] = edge;
      if (graph.hasNode(edge.src) && graph.hasNode(edge.dst) && !graph.hasEdge(edge.id)) {
        graph.addEdgeWithKey(edge.id, edge.src, edge.dst, {
          label: edge.type.replace(/_/g, " "),
          color: EDGE_COLOR[edge.type] ?? "#94a3b8",
          size: Math.max(1, edge.confidence * 3),
        });
      }
    }

    const renderer = new Sigma(graph, containerRef.current, {
      settings: {
        renderEdgeLabels: true,
        enableEdgeEvents: true,
      },
    });

    renderer.on("clickEdge", ({ edge }) => {
      const e = edgeById[edge];
      if (e) onEdgeClick(e);
    });

    return () => renderer.kill();
  }, [data, onEdgeClick]);

  return <div ref={containerRef} className="w-full h-full" />;
}
