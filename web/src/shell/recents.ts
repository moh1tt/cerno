// SPDX-License-Identifier: AGPL-3.0-or-later
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export interface Recent {
  symbol: string;
  name?: string | undefined;
}

export const MAX_RECENTS = 8;

/** Most recent first, one entry per symbol. */
export function pushRecent(list: Recent[], item: Recent): Recent[] {
  const symbol = item.symbol.toUpperCase();
  const previous = list.find((r) => r.symbol === symbol);
  const entry = { symbol, name: item.name ?? previous?.name };
  return [entry, ...list.filter((r) => r.symbol !== symbol)].slice(0, MAX_RECENTS);
}

interface RecentsState {
  recents: Recent[];
  add: (item: Recent) => void;
  clear: () => void;
}

/** Tickers opened from ⌘K, per browser (a viewing convenience; lost if storage is off). */
export const useRecents = create<RecentsState>()(
  persist(
    (set) => ({
      recents: [],
      add: (item) => set((s) => ({ recents: pushRecent(s.recents, item) })),
      clear: () => set({ recents: [] }),
    }),
    { name: "cerno.recents", storage: createJSONStorage(() => localStorage) },
  ),
);
