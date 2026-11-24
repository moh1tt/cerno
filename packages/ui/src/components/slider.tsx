// SPDX-License-Identifier: AGPL-3.0-or-later
import { Slider as S } from "radix-ui";

import { cn } from "../lib/cn";

export interface SliderProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  /** Value as shown next to the label and read by screen readers (e.g. "8.5%"). */
  format?: (value: number) => string;
  /** A reference mark on the track, e.g. the default or historical value. */
  mark?: { value: number; label: string } | undefined;
  hint?: string;
  disabled?: boolean;
  className?: string;
}

/** Labelled single-value slider with its value readout; keyboard: arrows, PgUp/PgDn, Home/End. */
export function Slider({
  label,
  value,
  min,
  max,
  step,
  onChange,
  format = String,
  mark,
  hint,
  disabled,
  className,
}: SliderProps) {
  const pct = (v: number) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100;
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex items-baseline justify-between gap-2 text-dense">
        <span className="text-secondary">{label}</span>
        <span className="font-medium text-primary tnum">{format(value)}</span>
      </div>
      <S.Root
        value={[value]}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onValueChange={(v) => {
          const next = v[0];
          if (next !== undefined) onChange(next);
        }}
        className="relative flex h-5 touch-none select-none items-center data-[disabled]:opacity-50"
      >
        <S.Track className="relative h-1 grow rounded-full bg-hover">
          <S.Range className="absolute h-full rounded-full bg-accent" />
        </S.Track>
        {mark && (
          <span
            aria-hidden
            title={mark.label}
            className="pointer-events-none absolute top-1/2 h-3 w-0.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-tertiary"
            style={{ left: `${pct(mark.value)}%` }}
          />
        )}
        <S.Thumb
          aria-label={label}
          aria-valuetext={format(value)}
          className="block size-4 rounded-full border-2 border-accent bg-surface shadow-elevated outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
        />
      </S.Root>
      {(hint || mark) && (
        <span className="text-micro text-tertiary">
          {hint}
          {hint && mark ? " · " : ""}
          {mark ? `${mark.label}: ${format(mark.value)}` : ""}
        </span>
      )}
    </div>
  );
}
