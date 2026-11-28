// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Evidence panel: SEC filing quotes for a selected graph edge (RG-4).
 */
import type { EgoGraph, GraphEdge } from "../lib/api/use-graph";

type Props = {
  edge: GraphEdge;
  graph: EgoGraph;
  onClose: () => void;
};

function nodeLabel(id: string, graph: EgoGraph): string {
  if (graph.center.id === id) return graph.center.ticker ?? graph.center.name;
  const n = graph.nodes.find((x) => x.id === id);
  return n ? (n.ticker ?? n.name) : id;
}

export function EvidencePanel({ edge, graph, onClose }: Props) {
  const src = nodeLabel(edge.src, graph);
  const dst = nodeLabel(edge.dst, graph);
  const rel = edge.type.replace(/_/g, " ");

  return (
    <aside className="flex h-full flex-col overflow-hidden border-l border-border bg-surface">
      {/* Header */}
      <div className="flex items-start justify-between gap-2 border-b border-border px-4 py-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-primary">
            {src} → {dst}
          </p>
          <p className="text-xs text-secondary">{rel}</p>
        </div>
        <button
          onClick={onClose}
          aria-label="Close evidence panel"
          className="mt-0.5 shrink-0 rounded p-1 text-secondary hover:bg-surface-raised hover:text-primary"
        >
          ✕
        </button>
      </div>

      {/* Meta */}
      <div className="grid grid-cols-2 gap-x-4 gap-y-1 border-b border-border px-4 py-3 text-xs">
        <span className="text-secondary">Confidence</span>
        <span className="tabular-nums text-primary">
          {(edge.confidence * 100).toFixed(0)} %
        </span>
        <span className="text-secondary">Method</span>
        <span className="text-primary">{edge.method.replace(/_/g, " ")}</span>
        {edge.weight != null && (
          <>
            <span className="text-secondary">Weight</span>
            <span className="tabular-nums text-primary">
              {(edge.weight * 100).toFixed(1)} %
              {edge.weight_kind && (
                <span className="ml-1 text-secondary">({edge.weight_kind})</span>
              )}
            </span>
          </>
        )}
        <span className="text-secondary">Valid from</span>
        <span className="tabular-nums text-primary">{edge.valid_from}</span>
        {edge.note && (
          <>
            <span className="col-span-2 text-secondary">{edge.note}</span>
          </>
        )}
      </div>

      {/* Evidence list */}
      <div className="flex-1 overflow-y-auto px-4 py-3">
        <p className="mb-2 text-xs font-medium text-secondary uppercase tracking-wide">
          Evidence ({edge.evidence.length})
        </p>
        <ul className="space-y-3">
          {edge.evidence.map((ev, i) => (
            <li key={i} className="rounded-md bg-surface-raised p-3 text-xs">
              <div className="mb-2 flex items-center gap-2 text-secondary">
                <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-[11px]">
                  {ev.form}
                </span>
                <span className="tabular-nums">{ev.filed}</span>
              </div>
              <blockquote className="mb-2 border-l-2 border-brand pl-2 italic text-primary leading-snug">
                "{ev.quote}"
              </blockquote>
              <a
                href={ev.url}
                target="_blank"
                rel="noopener noreferrer"
                className="break-all text-brand hover:underline"
              >
                SEC filing ↗
              </a>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
