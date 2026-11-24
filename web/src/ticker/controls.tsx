// SPDX-License-Identifier: AGPL-3.0-or-later
/** Tab toolbar controls shared by the Financials and Valuation tabs. */
import { Tooltip, cn } from "@cerno/ui";

export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="flex rounded-button border border-subtle p-0.5"
    >
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={o.id === value}
          onClick={() => onChange(o.id)}
          className={cn(
            "h-6 rounded-chip px-2.5 text-dense text-secondary hover:text-primary",
            o.id === value && "bg-hover font-medium text-primary",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({
  pressed,
  onChange,
  children,
  hint,
}: {
  pressed: boolean;
  onChange: (pressed: boolean) => void;
  children: string;
  hint: string;
}) {
  return (
    <Tooltip content={hint}>
      <button
        type="button"
        aria-pressed={pressed}
        onClick={() => onChange(!pressed)}
        className={cn(
          "inline-flex h-7 items-center gap-1.5 rounded-button border border-subtle px-2.5 text-dense text-secondary hover:text-primary",
          pressed && "border-strong bg-hover text-primary",
        )}
      >
        <span
          aria-hidden
          className={cn(
            "size-2 rounded-full border border-strong",
            pressed && "border-accent bg-accent",
          )}
        />
        {children}
      </button>
    </Tooltip>
  );
}
