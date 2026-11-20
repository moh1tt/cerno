// SPDX-License-Identifier: AGPL-3.0-or-later
import type { ButtonHTMLAttributes } from "react";

import { cn } from "../lib/cn";

export type ButtonVariant = "primary" | "secondary" | "ghost";
export type ButtonSize = "sm" | "md";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

const VARIANTS: Record<ButtonVariant, string> = {
  primary: "bg-accent text-accent-contrast hover:opacity-90",
  secondary: "border border-strong bg-surface text-primary hover:bg-hover",
  ghost: "text-secondary hover:bg-hover hover:text-primary",
};

const SIZES: Record<ButtonSize, string> = {
  sm: "h-7 px-2.5 text-dense",
  md: "h-8 px-3 text-body",
};

export function Button({
  variant = "secondary",
  size = "md",
  className,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-button font-medium whitespace-nowrap",
        "transition-[background-color,opacity,color] duration-(--duration-hover) ease-standard",
        "disabled:pointer-events-none disabled:opacity-50",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...props}
    />
  );
}
