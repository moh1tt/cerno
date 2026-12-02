// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * Watchlists page (P1-08; WL-1, WL-2, WL-4): virtualized live table with
 * configurable columns, multi-list sidebar, add/remove symbols, CSV paste import.
 */
import { Link } from "@tanstack/react-router";
import { ChevronRight, Columns3, FileUp, List, Pencil, Plus, Trash2, X } from "lucide-react";
import { type KeyboardEvent, useCallback, useMemo, useRef, useState } from "react";

import {
  Button,
  type ColumnDef,
  DataTable,
  DeltaBadge,
  EmptyState,
  cn,
  createColumnHelper,
  formatCompact,
  formatNumber,
} from "@cerno/ui";

import { type Quote, useQuoteBatch, useQuoteStore } from "../lib/live/quotes";
import { allWatchlistSymbols, useWatchlistStore, type WatchList } from "./store";

interface WatchRow {
  symbol: string;
  quote: Quote | undefined;
}

const col = createColumnHelper<WatchRow>();

const COLUMNS = {
  price: col.accessor((r) => r.quote?.last, {
    id: "price",
    header: "Price",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <span className="tabular-nums">{formatNumber(v)}</span>
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
  change_pct: col.accessor((r) => r.quote?.change_pct, {
    id: "change_pct",
    header: "Chg%",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <DeltaBadge value={v * 100} kind="percent" glyph />
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
  change: col.accessor((r) => r.quote?.change, {
    id: "change",
    header: "Chg",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <DeltaBadge value={v} kind="absolute" />
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
  volume: col.accessor((r) => r.quote?.volume, {
    id: "volume",
    header: "Volume",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <span className="tabular-nums text-secondary">{formatCompact(v, 0)}</span>
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
  high: col.accessor((r) => r.quote?.high, {
    id: "high",
    header: "High",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <span className="tabular-nums text-secondary">{formatNumber(v)}</span>
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
  low: col.accessor((r) => r.quote?.low, {
    id: "low",
    header: "Low",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <span className="tabular-nums text-secondary">{formatNumber(v)}</span>
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
  prev_close: col.accessor((r) => r.quote?.prev_close, {
    id: "prev_close",
    header: "Prev",
    cell: (c) => {
      const v = c.getValue();
      return v != null ? (
        <span className="tabular-nums text-secondary">{formatNumber(v)}</span>
      ) : (
        <span className="text-tertiary">—</span>
      );
    },
    meta: { numeric: true },
  }),
} as const;

type ColumnId = keyof typeof COLUMNS;

const ALL_COLUMN_IDS: ColumnId[] = [
  "price",
  "change_pct",
  "change",
  "volume",
  "high",
  "low",
  "prev_close",
];
const DEFAULT_COLUMNS: ColumnId[] = ["price", "change_pct", "change", "volume"];
const COLUMN_LABELS: Record<ColumnId, string> = {
  price: "Price",
  change_pct: "Chg%",
  change: "Chg",
  volume: "Volume",
  high: "High",
  low: "Low",
  prev_close: "Prev close",
};

// ── Column chooser ─────────────────────────────────────────────────────────────

function ColChooser({
  active,
  onChange,
}: {
  active: ColumnId[];
  onChange: (ids: ColumnId[]) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)}>
        <Columns3 className="size-3.5" />
        Columns
      </Button>
      {open && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setOpen(false)} />
          <div className="absolute right-0 top-full z-20 mt-1 w-44 rounded-lg border border-strong bg-surface py-1 shadow-lg">
            {ALL_COLUMN_IDS.map((id) => (
              <label
                key={id}
                className="flex cursor-pointer items-center gap-2.5 px-3 py-1.5 text-body hover:bg-hover"
              >
                <input
                  type="checkbox"
                  className="accent-accent"
                  checked={active.includes(id)}
                  onChange={(e) =>
                    onChange(e.target.checked ? [...active, id] : active.filter((c) => c !== id))
                  }
                />
                {COLUMN_LABELS[id]}
              </label>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

// ── CSV import ────────────────────────────────────────────────────────────────

function parseTickers(raw: string): string[] {
  return raw
    .split(/[\s,;\n]+/)
    .map((s) => s.trim().toUpperCase())
    .filter((s) => /^[A-Z]{1,5}(\.[A-Z])?$/.test(s));
}

function ImportDialog({
  onImport,
  onClose,
}: {
  onImport: (symbols: string[]) => void;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const preview = useMemo(() => parseTickers(text), [text]);
  const submit = () => {
    if (preview.length > 0) {
      onImport(preview);
      onClose();
    }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
      <div className="w-full max-w-md rounded-xl border border-strong bg-surface p-5 shadow-xl">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-section font-semibold">Import tickers</h2>
          <Button size="sm" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>
        <p className="mb-2 text-body text-secondary">
          Paste tickers — separated by spaces, commas, or newlines.
        </p>
        <textarea
          className="h-28 w-full rounded-md border border-strong bg-inset px-3 py-2 font-mono text-body outline-none focus:border-accent"
          placeholder="AAPL MSFT NVDA&#10;GOOGL, AMZN"
          value={text}
          onChange={(e) => setText(e.target.value)}
          autoFocus
        />
        {preview.length > 0 && (
          <p className="mt-1 text-micro text-secondary">
            {preview.length} ticker{preview.length === 1 ? "" : "s"} recognized:{" "}
            {preview.slice(0, 10).join(", ")}
            {preview.length > 10 ? ` +${preview.length - 10} more` : ""}
          </p>
        )}
        <div className="mt-3 flex justify-end gap-2">
          <Button size="sm" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button size="sm" disabled={preview.length === 0} onClick={submit}>
            Add {preview.length > 0 ? preview.length : ""} tickers
          </Button>
        </div>
      </div>
    </div>
  );
}

// ── Add symbol input ──────────────────────────────────────────────────────────

function AddSymbolInput({ onAdd }: { onAdd: (sym: string) => void }) {
  const [val, setVal] = useState("");
  const submit = () => {
    const sym = val.trim().toUpperCase();
    if (sym) {
      onAdd(sym);
      setVal("");
    }
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") submit();
  };
  return (
    <div className="flex items-center gap-2 border-t border-subtle px-4 pt-2 pb-4">
      <input
        className="flex-1 bg-transparent text-body outline-none placeholder:text-tertiary"
        placeholder="Add ticker…"
        value={val}
        onChange={(e) => setVal(e.target.value.toUpperCase())}
        onKeyDown={onKey}
        spellCheck={false}
        maxLength={10}
      />
      <Button size="sm" variant="ghost" disabled={!val.trim()} onClick={submit}>
        <Plus className="size-3.5" />
        Add
      </Button>
    </div>
  );
}

// ── List sidebar ──────────────────────────────────────────────────────────────

function ListSidebar({
  lists,
  activeId,
  onSelect,
  onAdd,
  onRemove,
  onRename,
}: {
  lists: WatchList[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onAdd: () => void;
  onRemove: (id: string) => void;
  onRename: (id: string) => void;
}) {
  return (
    <nav className="flex h-full w-44 shrink-0 flex-col border-r border-subtle">
      <div className="flex items-center justify-between px-3 py-2">
        <span className="text-micro font-semibold uppercase tracking-widest text-tertiary">
          Lists
        </span>
        <button
          aria-label="New watchlist"
          className="rounded p-0.5 text-tertiary hover:text-primary"
          onClick={onAdd}
        >
          <Plus className="size-3.5" />
        </button>
      </div>
      <ul className="flex-1 overflow-y-auto">
        {lists.map((list) => (
          <li key={list.id}>
            <button
              className={cn(
                "group flex w-full items-center gap-2 px-3 py-1.5 text-left text-body",
                activeId === list.id
                  ? "bg-hover font-medium text-primary"
                  : "text-secondary hover:bg-hover hover:text-primary",
              )}
              onClick={() => onSelect(list.id)}
            >
              <List className="size-3.5 shrink-0 text-tertiary" />
              <span className="min-w-0 flex-1 truncate">{list.name}</span>
              <span className="text-micro text-tertiary">{list.symbols.length}</span>
              <span className="hidden shrink-0 items-center gap-1 group-hover:flex">
                <span
                  aria-label={`Rename ${list.name}`}
                  role="button"
                  tabIndex={0}
                  className="rounded p-0.5 hover:text-primary"
                  onClick={(e) => {
                    e.stopPropagation();
                    onRename(list.id);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.stopPropagation();
                      onRename(list.id);
                    }
                  }}
                >
                  <Pencil className="size-3" />
                </span>
                <span
                  aria-label={`Delete ${list.name}`}
                  role="button"
                  tabIndex={0}
                  className="rounded p-0.5 hover:text-danger"
                  onClick={(e) => {
                    e.stopPropagation();
                    onRemove(list.id);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.stopPropagation();
                      onRemove(list.id);
                    }
                  }}
                >
                  <Trash2 className="size-3" />
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

function SymbolCell({ symbol }: { symbol: string }) {
  return (
    <Link
      to="/t/$symbol"
      params={{ symbol }}
      className="flex items-center gap-1.5 font-semibold text-primary hover:text-accent"
    >
      {symbol}
      <ChevronRight className="size-3 text-tertiary" />
    </Link>
  );
}

export function WatchlistsPage() {
  const { lists, addList, removeList, renameList, addSymbol, removeSymbol } = useWatchlistStore();
  const [activeId, setActiveId] = useState<string | null>(() => lists[0]?.id ?? null);
  const [activeCols, setActiveCols] = useState<ColumnId[]>(DEFAULT_COLUMNS);
  const [showImport, setShowImport] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const renameRef = useRef<HTMLInputElement>(null);

  const activeList = lists.find((l) => l.id === activeId) ?? lists[0] ?? null;

  // Ensure activeId stays valid when lists change
  if (activeList && activeList.id !== activeId) setActiveId(activeList.id);

  // Seed the quote store for all watchlist symbols at once
  useQuoteBatch(useMemo(() => allWatchlistSymbols(lists), [lists]));
  const quotes = useQuoteStore((s) => s.quotes);

  const rows = useMemo<WatchRow[]>(
    () => (activeList?.symbols ?? []).map((symbol) => ({ symbol, quote: quotes[symbol] })),
    [activeList, quotes],
  );

  const handleAdd = useCallback(() => {
    const id = addList("New list");
    setActiveId(id);
    setTimeout(() => setRenamingId(id), 50);
  }, [addList]);

  const handleImport = useCallback(
    (symbols: string[]) => {
      if (!activeList) {
        const id = addList("Imported", symbols);
        setActiveId(id);
      } else {
        for (const sym of symbols) addSymbol(activeList.id, sym);
      }
    },
    [activeList, addList, addSymbol],
  );

  const handleRename = useCallback((id: string) => {
    setRenamingId(id);
    setTimeout(() => renameRef.current?.focus(), 20);
  }, []);

  const symbolCol = col.display({
    id: "symbol",
    header: "Symbol",
    cell: (c) => (
      <div className="flex items-center justify-between gap-2">
        <SymbolCell symbol={c.row.original.symbol} />
        <button
          aria-label={`Remove ${c.row.original.symbol}`}
          className="rounded p-0.5 text-tertiary opacity-40 hover:opacity-100 hover:text-danger"
          onClick={(e) => {
            e.stopPropagation();
            if (activeList) removeSymbol(activeList.id, c.row.original.symbol);
          }}
        >
          <X className="size-3" />
        </button>
      </div>
    ),
  });

  const columns = useMemo<ColumnDef<WatchRow, unknown>[]>(
    () => [symbolCol, ...activeCols.map((id) => COLUMNS[id] as ColumnDef<WatchRow, unknown>)],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [activeCols, activeList?.id, removeSymbol],
  );

  return (
    <div className="mx-auto flex h-full max-w-5xl flex-col overflow-hidden">
      <div className="shrink-0 px-4 pt-6 pb-3 sm:px-6">
        <h1 className="text-section font-semibold text-primary">Watchlists</h1>
      </div>
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <ListSidebar
          lists={lists}
          activeId={activeId}
          onSelect={setActiveId}
          onAdd={handleAdd}
          onRemove={(id) => {
            removeList(id);
            if (activeId === id) setActiveId(lists.find((l) => l.id !== id)?.id ?? null);
          }}
          onRename={handleRename}
        />

        {/* Main table area */}
        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {activeList ? (
            <>
              {/* Toolbar */}
              <div className="flex items-center gap-2 border-b border-subtle px-4 py-2">
                {renamingId === activeList.id ? (
                  <input
                    ref={renameRef}
                    defaultValue={activeList.name}
                    className="rounded border border-accent bg-transparent px-2 py-0.5 text-body font-semibold outline-none"
                    onBlur={(e) => {
                      renameList(activeList.id, e.target.value);
                      setRenamingId(null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === "Escape") {
                        renameList(activeList.id, (e.target as HTMLInputElement).value);
                        setRenamingId(null);
                      }
                    }}
                  />
                ) : (
                  <h1 className="text-body font-semibold">{activeList.name}</h1>
                )}
                <span className="text-micro text-tertiary">
                  {activeList.symbols.length} symbol{activeList.symbols.length === 1 ? "" : "s"}
                </span>
                <div className="ml-auto flex items-center gap-1">
                  <Button size="sm" variant="ghost" onClick={() => setShowImport(true)}>
                    <FileUp className="size-3.5" />
                    Import
                  </Button>
                  <ColChooser active={activeCols} onChange={setActiveCols} />
                </div>
              </div>

              {/* Table */}
              {rows.length === 0 ? (
                <EmptyState
                  title="No symbols yet"
                  description="Add tickers below or use Import to paste a list."
                />
              ) : (
                <DataTable
                  label={activeList.name}
                  columns={columns}
                  data={rows}
                  getRowId={(r) => r.symbol}
                  onRowOpen={(r) => {
                    window.location.href = `/t/${r.symbol}`;
                  }}
                  stickyFirstColumn
                  className="flex-1"
                />
              )}

              <AddSymbolInput
                onAdd={(sym) => {
                  if (activeList) addSymbol(activeList.id, sym);
                }}
              />
            </>
          ) : (
            <EmptyState
              title="No watchlists"
              description="Create a list to start tracking symbols with live quotes."
              action={
                <Button size="sm" onClick={handleAdd}>
                  <Plus className="size-3.5" />
                  New watchlist
                </Button>
              }
            />
          )}
        </div>
      </div>

      {showImport && <ImportDialog onImport={handleImport} onClose={() => setShowImport(false)} />}
    </div>
  );
}
