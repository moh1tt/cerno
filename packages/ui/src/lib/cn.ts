// SPDX-License-Identifier: AGPL-3.0-or-later
import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const merge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["micro", "dense", "body", "md", "section", "panel", "hero", "display"],
      radius: ["chip", "button", "card", "modal"],
    },
  },
});

/** Join class names; later Tailwind classes win over conflicting earlier ones. */
export function cn(...inputs: ClassValue[]): string {
  return merge(clsx(inputs));
}
