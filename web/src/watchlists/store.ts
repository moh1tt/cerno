// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Local watchlist storage (WL-1/2/4). Persisted in localStorage. No server round-trip;
 * quotes and stats are fetched live by the UI layer.
 */
import { create } from "zustand";
import { persist } from "zustand/middleware";

import type { Schemas } from "../lib/api/client";

export interface WatchList {
  id: string;
  name: string;
  symbols: string[];
}

type StarterListInfo = Schemas["StarterListInfo"];

interface WatchlistStore {
  lists: WatchList[];
  /** Create a new list; returns its id. */
  addList: (name: string, symbols?: string[]) => string;
  removeList: (id: string) => void;
  renameList: (id: string, name: string) => void;
  addSymbol: (listId: string, symbol: string) => void;
  removeSymbol: (listId: string, symbol: string) => void;
  /** Move a symbol within a list by index. */
  moveRow: (listId: string, from: number, to: number) => void;
  /** Reorder top-level lists by index. */
  reorderLists: (from: number, to: number) => void;
  /**
   * Seed from wizard onboarding. Called once after the wizard finishes; silently
   * skips if lists already exist (idempotent).
   */
  seedFromOnboarding: (starterLists: StarterListInfo[], extraSymbols: string[]) => void;
}

function uid(): string {
  return Math.random().toString(36).slice(2, 10);
}

export const useWatchlistStore = create<WatchlistStore>()(
  persist(
    (set, get) => ({
      lists: [],

      addList(name, symbols = []) {
        const id = uid();
        set((s) => ({
          lists: [
            ...s.lists,
            { id, name: name.trim() || "New list", symbols: symbols.map((s) => s.toUpperCase()) },
          ],
        }));
        return id;
      },

      removeList(id) {
        set((s) => ({ lists: s.lists.filter((l) => l.id !== id) }));
      },

      renameList(id, name) {
        set((s) => ({
          lists: s.lists.map((l) => (l.id === id ? { ...l, name: name.trim() || l.name } : l)),
        }));
      },

      addSymbol(listId, symbol) {
        const sym = symbol.trim().toUpperCase();
        if (!sym) return;
        set((s) => ({
          lists: s.lists.map((l) =>
            l.id === listId && !l.symbols.includes(sym)
              ? { ...l, symbols: [...l.symbols, sym] }
              : l,
          ),
        }));
      },

      removeSymbol(listId, symbol) {
        set((s) => ({
          lists: s.lists.map((l) =>
            l.id === listId ? { ...l, symbols: l.symbols.filter((s) => s !== symbol) } : l,
          ),
        }));
      },

      moveRow(listId, from, to) {
        set((s) => ({
          lists: s.lists.map((l) => {
            if (l.id !== listId) return l;
            const syms = [...l.symbols];
            const [item] = syms.splice(from, 1);
            if (item !== undefined) syms.splice(to, 0, item);
            return { ...l, symbols: syms };
          }),
        }));
      },

      reorderLists(from, to) {
        set((s) => {
          const lists = [...s.lists];
          const [item] = lists.splice(from, 1);
          if (item !== undefined) lists.splice(to, 0, item);
          return { lists };
        });
      },

      seedFromOnboarding(starterLists, extraSymbols) {
        const { lists } = get();
        // Idempotent: only seed when completely empty
        if (lists.length > 0) return;
        const next: WatchList[] = starterLists.map((sl) => ({
          id: uid(),
          name: sl.name,
          symbols: sl.tickers.map((t) => t.toUpperCase()),
        }));
        const extra = extraSymbols.map((s) => s.toUpperCase()).filter(Boolean);
        if (extra.length > 0) {
          next.push({ id: uid(), name: "My tickers", symbols: extra });
        }
        if (next.length > 0) {
          set({ lists: next });
        }
      },
    }),
    { name: "cerno.watchlists" },
  ),
);

/** All unique symbols across every list (for seeding the quote store). */
export function allWatchlistSymbols(lists: WatchList[]): string[] {
  return [...new Set(lists.flatMap((l) => l.symbols))];
}
