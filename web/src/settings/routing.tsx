// SPDX-License-Identifier: AGPL-3.0-or-later
/** Capability routing (§5.10, MD-3): drag (or use the arrows) to set which provider goes first. */
import { ArrowDown, ArrowUp, GripVertical, RotateCcw } from "lucide-react";
import { type DragEvent, useState } from "react";

import { Button, ErrorState, Loading, Skeleton, cn } from "@cerno/ui";

import {
  type CapabilityRoute,
  type ProviderInfo,
  useCapabilities,
  useSetPriority,
} from "../lib/api/use-providers";
import { capabilityLabel, moveItem } from "./capabilities";

function RouteCard({
  route,
  names,
  onOrder,
}: {
  route: CapabilityRoute;
  names: Record<string, string>;
  onOrder: (providers: string[]) => void;
}) {
  const [dragging, setDragging] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const ids = route.candidates.map((c) => c.id);
  const label = capabilityLabel(route.capability);
  const move = (from: number, to: number) => {
    if (to < 0 || to >= ids.length || from === to) return;
    onOrder(moveItem(ids, from, to));
  };
  const onDrop = (e: DragEvent, to: number) => {
    e.preventDefault();
    if (dragging !== null) move(dragging, to);
    setDragging(null);
    setOver(null);
  };
  return (
    <section
      aria-label={`${label} routing`}
      className="flex min-w-0 flex-col gap-2 rounded-card border border-subtle bg-surface p-3"
    >
      <header className="flex items-center gap-2">
        <h3 className="min-w-0 flex-1 truncate text-body font-medium">
          {label} <code className="font-mono text-micro text-tertiary">{route.capability}</code>
        </h3>
        {route.custom && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onOrder([])}
            aria-label={`Reset ${label} to the default order`}
          >
            <RotateCcw aria-hidden className="size-3.5" /> Default
          </Button>
        )}
      </header>
      <ol className="flex flex-col gap-1">
        {route.candidates.map((c, i) => {
          const name = names[c.id] ?? c.id;
          return (
            <li
              key={c.id}
              draggable
              onDragStart={(e) => {
                setDragging(i);
                e.dataTransfer.effectAllowed = "move";
                e.dataTransfer.setData("text/plain", c.id);
              }}
              onDragOver={(e) => {
                e.preventDefault();
                setOver(i);
              }}
              onDragLeave={() => setOver((o) => (o === i ? null : o))}
              onDrop={(e) => onDrop(e, i)}
              onDragEnd={() => {
                setDragging(null);
                setOver(null);
              }}
              className={cn(
                "flex h-8 items-center gap-2 rounded-button border px-1.5 text-body",
                over === i && dragging !== i ? "border-accent" : "border-transparent",
                dragging === i && "opacity-50",
                "hover:bg-hover",
              )}
            >
              <GripVertical aria-hidden className="size-3.5 shrink-0 cursor-grab text-tertiary" />
              <span className="w-4 text-right text-dense text-tertiary tabular-nums">{i + 1}</span>
              <span className={cn("min-w-0 flex-1 truncate", !c.configured && "text-tertiary")}>
                {name}
                {!c.configured && <span className="text-micro"> · not set up</span>}
              </span>
              <button
                type="button"
                aria-label={`Move ${name} up for ${label}`}
                disabled={i === 0}
                onClick={() => move(i, i - 1)}
                className="grid size-6 place-items-center rounded-button text-tertiary hover:text-primary disabled:opacity-30"
              >
                <ArrowUp aria-hidden className="size-3.5" />
              </button>
              <button
                type="button"
                aria-label={`Move ${name} down for ${label}`}
                disabled={i === ids.length - 1}
                onClick={() => move(i, i + 1)}
                className="grid size-6 place-items-center rounded-button text-tertiary hover:text-primary disabled:opacity-30"
              >
                <ArrowDown aria-hidden className="size-3.5" />
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function CapabilityRouting({ providers }: { providers: readonly ProviderInfo[] }) {
  const { data, isPending, isError, refetch } = useCapabilities();
  const setPriority = useSetPriority();
  const names = Object.fromEntries(providers.map((p) => [p.id, p.display_name]));
  // Only capabilities with a choice to make (two or more providers installed).
  const routes = (data ?? []).filter((r) => r.candidates.length > 1);
  return (
    <section aria-labelledby="routing-title" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="routing-title" className="text-section font-semibold">
          Routing
        </h2>
        <p className="max-w-2xl text-body text-secondary">
          For each kind of data, providers are tried top to bottom; if one fails or runs out of
          calls, the next one answers. Drag to reorder, or use the arrows.
        </p>
      </div>
      {setPriority.error && (
        <p role="alert" className="text-dense text-down">
          {setPriority.error.message}
        </p>
      )}
      {isPending && (
        <Loading label="Loading routing">
          <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-36 rounded-card" />
            ))}
          </div>
        </Loading>
      )}
      {isError && <ErrorState detail="Couldn't load routing." onRetry={() => void refetch()} />}
      {data && (
        <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
          {routes.map((r) => (
            <RouteCard
              key={r.capability}
              route={r}
              names={names}
              onOrder={(order) =>
                setPriority.mutate({ capability: r.capability, providers: order })
              }
            />
          ))}
        </div>
      )}
    </section>
  );
}
