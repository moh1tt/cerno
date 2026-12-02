// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Screener filter builder (SC-2): chip strip + text query textarea.
 * Chips and text round-trip losslessly; either side drives the other.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { cn } from "@cerno/ui";

import { type FieldMeta, type FilterChip } from "../lib/api/use-screener";

const OPS = [">=", "<=", "!=", ">", "<", "="] as const;
type Op = (typeof OPS)[number];

interface FilterBuilderProps {
  chips: FilterChip[];
  fields: FieldMeta[];
  onChipsChange: (chips: FilterChip[]) => void;
  className?: string;
}

function chipToText(chips: FilterChip[]): string {
  return chips.map((c) => `${c.field} ${c.op} ${c.value}`).join(" AND ");
}

function textToChips(text: string, fieldIds: Set<string>): FilterChip[] | null {
  const chips: FilterChip[] = [];
  const parts = text.split(/\bAND\b/i).map((s) => s.trim());
  for (const part of parts) {
    if (!part) continue;
    const m = /^([a-z_][a-z0-9_]*)\s*(>=|<=|!=|[=<>])\s*(-?[0-9]+(?:\.[0-9]*)?)$/i.exec(part);
    if (!m) return null;
    const field = m[1];
    const op = m[2];
    const valStr = m[3];
    if (!field || !op || !valStr) return null;
    if (!fieldIds.has(field.toLowerCase())) return null;
    chips.push({ field: field.toLowerCase(), op, value: parseFloat(valStr) });
  }
  return chips;
}

// --- Single chip pill -------------------------------------------------

interface ChipProps {
  chip: FilterChip;
  fieldLabel: string;
  onRemove: () => void;
}

function Chip({ chip, fieldLabel, onRemove }: ChipProps) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-brand/40 bg-brand/10 px-2 py-0.5 text-micro font-medium text-primary">
      <span className="text-secondary">{fieldLabel}</span>
      <span className="text-tertiary">{chip.op}</span>
      <span>{chip.value}</span>
      <button
        onClick={onRemove}
        aria-label={`Remove ${fieldLabel} filter`}
        className="ml-0.5 rounded-full p-0.5 text-tertiary hover:text-primary"
      >
        ×
      </button>
    </span>
  );
}

// --- Add-chip popover -------------------------------------------------

interface AddChipProps {
  fields: FieldMeta[];
  onAdd: (chip: FilterChip) => void;
  onClose: () => void;
}

function AddChipPopover({ fields, onAdd, onClose }: AddChipProps) {
  const [field, setField] = useState(fields[0]?.id ?? "");
  const [op, setOp] = useState<Op>(">");
  const [value, setValue] = useState("");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [onClose]);

  const handleAdd = () => {
    const v = parseFloat(value);
    if (!field || !op || isNaN(v)) return;
    onAdd({ field, op, value: v });
    onClose();
  };

  return (
    <div
      ref={ref}
      className="absolute left-0 top-full z-50 mt-1 w-72 rounded-card border border-subtle bg-surface-2 p-3 shadow-lg"
    >
      <div className="flex flex-col gap-2">
        <div>
          <label className="block text-micro text-secondary">Field</label>
          <select
            value={field}
            onChange={(e) => setField(e.target.value)}
            className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1 text-dense text-primary"
          >
            {fields.map((f) => (
              <option key={f.id} value={f.id}>
                {f.label}
              </option>
            ))}
          </select>
        </div>
        <div className="flex gap-2">
          <div className="flex-1">
            <label className="block text-micro text-secondary">Op</label>
            <select
              value={op}
              onChange={(e) => setOp(e.target.value as Op)}
              className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1 text-dense text-primary"
            >
              {OPS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </div>
          <div className="flex-1">
            <label className="block text-micro text-secondary">Value</label>
            <input
              type="number"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleAdd()}
              placeholder="e.g. 70"
              className="mt-0.5 w-full rounded border border-subtle bg-surface px-2 py-1 text-dense text-primary"
            />
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded px-2 py-1 text-dense text-secondary hover:text-primary"
          >
            Cancel
          </button>
          <button
            onClick={handleAdd}
            disabled={!value || isNaN(parseFloat(value))}
            className="rounded bg-brand px-3 py-1 text-dense font-medium text-on-brand disabled:opacity-40"
          >
            Add
          </button>
        </div>
      </div>
    </div>
  );
}

// --- Main component ---------------------------------------------------

export function FilterBuilder({ chips, fields, onChipsChange, className }: FilterBuilderProps) {
  const [showAdd, setShowAdd] = useState(false);
  const [textMode, setTextMode] = useState(false);
  const [rawText, setRawText] = useState(() => chipToText(chips));
  const [textError, setTextError] = useState(false);

  const fieldIds = useMemo(() => new Set(fields.map((f) => f.id)), [fields]);
  const fieldLabelMap = useMemo(
    () => Object.fromEntries(fields.map((f) => [f.id, f.label])),
    [fields],
  );

  // Keep rawText in sync when chips change externally (e.g. preset selection)
  const prevChipsRef = useRef(chips);
  useEffect(() => {
    if (prevChipsRef.current !== chips) {
      setRawText(chipToText(chips));
      prevChipsRef.current = chips;
    }
  }, [chips]);

  const handleTextChange = useCallback(
    (text: string) => {
      setRawText(text);
      if (!text.trim()) {
        setTextError(false);
        onChipsChange([]);
        return;
      }
      const parsed = textToChips(text, fieldIds);
      if (parsed !== null) {
        setTextError(false);
        onChipsChange(parsed);
      } else {
        setTextError(true);
      }
    },
    [fieldIds, onChipsChange],
  );

  const removeChip = useCallback(
    (i: number) => {
      const next = chips.filter((_, idx) => idx !== i);
      onChipsChange(next);
    },
    [chips, onChipsChange],
  );

  const addChip = useCallback(
    (chip: FilterChip) => {
      onChipsChange([...chips, chip]);
    },
    [chips, onChipsChange],
  );

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {/* Mode toggle */}
      <div className="flex items-center gap-2">
        <span className="text-micro font-medium text-secondary">Filters</span>
        <div className="flex gap-1 rounded border border-subtle bg-surface-2 p-0.5">
          <button
            onClick={() => setTextMode(false)}
            className={cn(
              "rounded px-2 py-0.5 text-micro transition-colors",
              !textMode ? "bg-brand text-on-brand" : "text-secondary hover:text-primary",
            )}
          >
            Chips
          </button>
          <button
            onClick={() => setTextMode(true)}
            className={cn(
              "rounded px-2 py-0.5 text-micro transition-colors",
              textMode ? "bg-brand text-on-brand" : "text-secondary hover:text-primary",
            )}
          >
            Text
          </button>
        </div>
        {chips.length > 0 && (
          <button
            onClick={() => onChipsChange([])}
            className="ml-auto text-micro text-tertiary hover:text-primary"
          >
            Clear all
          </button>
        )}
      </div>

      {textMode ? (
        <div className="relative">
          <textarea
            value={rawText}
            onChange={(e) => handleTextChange(e.target.value)}
            rows={2}
            placeholder="e.g. quality_pct > 70 AND ev_ebitda < 15"
            className={cn(
              "w-full resize-none rounded-card border bg-surface px-3 py-2 font-mono text-dense text-primary",
              "focus:outline-none focus:ring-1 focus:ring-brand",
              textError ? "border-down" : "border-subtle",
            )}
          />
          {textError && rawText.trim() && (
            <p className="mt-1 text-micro text-down">
              Invalid query — check field names and syntax.
            </p>
          )}
        </div>
      ) : (
        <div className="relative flex min-h-9 flex-wrap items-center gap-1.5 rounded-card border border-subtle bg-surface px-2 py-1.5">
          {chips.map((chip, i) => (
            <Chip
              key={i}
              chip={chip}
              fieldLabel={fieldLabelMap[chip.field] ?? chip.field}
              onRemove={() => removeChip(i)}
            />
          ))}
          <button
            onClick={() => setShowAdd((v) => !v)}
            className="rounded-full border border-dashed border-subtle px-2 py-0.5 text-micro text-tertiary hover:border-brand hover:text-brand"
          >
            + Add filter
          </button>
          {showAdd && (
            <AddChipPopover fields={fields} onAdd={addChip} onClose={() => setShowAdd(false)} />
          )}
        </div>
      )}
    </div>
  );
}
