# Cerno — UI/UX Design System & Key Screens

> North star: **"Bloomberg's density, Linear's craft, Stripe's clarity."** A tool professionals live in for 8 hours a day: dark-first, keyboard-first, information-dense but calm, every pixel earning its place.

## 1. Design principles
1. **Density with hierarchy.** Show a lot, but one thing is always the loudest (usually price/Δ or the active insight). Use weight, size and luminance — not more color — to create hierarchy.
2. **Color means data.** Chrome is neutral grayscale. Color is reserved for direction (up/down), sentiment, categories, and focus. No decorative gradients on data surfaces.
3. **Every number is a door.** Hover → definition + context; click → the source. Numbers never dead-end.
4. **Keyboard is first-class.** `⌘K` everything; `g` chords for navigation; `/` to focus search; `?` shows shortcuts.
5. **Calm motion.** Animate state changes (120–200 ms), never decoration. Price ticks flash subtly (background pulse at 12% opacity, 600 ms decay), never bounce.
6. **Trust through transparency.** Badges for data freshness ("Real-time", "Delayed 15m", "As of 16:00 ET"), confidence for inferred data, and sources everywhere.
7. **Fast feels premium.** Skeletons that match final layout; optimistic UI; no layout shift (CLS < 0.02).

## 2. Design tokens

### 2.1 Color (dark theme = default)
Defined as CSS variables in OKLCH; Tailwind v4 `@theme` maps them.

| Token | Dark | Light | Use |
|---|---|---|---|
| `--bg-canvas` | `oklch(0.14 0.005 260)` (#0B0D12) | `#FAFAFB` | App background |
| `--bg-surface` | `oklch(0.18 0.006 260)` (#12151C) | `#FFFFFF` | Cards, panels |
| `--bg-elevated` | `oklch(0.22 0.008 260)` (#1A1E27) | `#FFFFFF` + shadow | Popovers, menus |
| `--bg-hover` | `oklch(0.25 0.01 260)` | `#F2F3F5` | Row hover |
| `--border-subtle` | `oklch(0.28 0.01 260 / 0.6)` | `#E6E7EB` | Hairlines (1px) |
| `--border-strong` | `oklch(0.36 0.012 260)` | `#D0D3D9` | Inputs, focus rings base |
| `--text-primary` | `oklch(0.96 0.003 260)` | `#0B0D12` | Primary text |
| `--text-secondary` | `oklch(0.74 0.01 260)` | `#4A4F5C` | Labels |
| `--text-tertiary` | `oklch(0.56 0.012 260)` | `#7A7F8C` | Hints, axes |
| `--accent` | `oklch(0.72 0.15 250)` (electric indigo-blue) | `oklch(0.55 0.18 255)` | Focus, primary actions, selection |
| `--up` | `oklch(0.74 0.16 160)` (teal-green) | `oklch(0.55 0.15 160)` | Positive change |
| `--down` | `oklch(0.66 0.20 25)` (coral-red) | `oklch(0.55 0.20 25)` | Negative change |
| `--warn` | `oklch(0.80 0.15 80)` | — | Warnings, estimates |
| `--info` | `oklch(0.75 0.11 220)` | — | Neutral info |

**Color-blind safety:** up/down also differ in **luminance** and always carry a sign (`+1.24%` / `−0.87%`) and optional ▲▼ glyph. Settings offer an alternative palette (blue/orange) for deuteranopia.

**Diverging scale (heatmaps):** 9 steps from `--down` → neutral `oklch(0.30 0.01 260)` → `--up`, clamp at ±3% (1D) / ±10% (1M), configurable.

**Categorical palette (8, for edge types/sectors):** indigo, teal, amber, rose, violet, cyan, lime, slate — validated for distinguishability in both themes.

### 2.2 Typography
- **UI:** Inter (variable) with `font-feature-settings: "cv11", "ss01", "tnum"` on numeric contexts. Alternative: Geist.
- **Numbers / code:** JetBrains Mono or Geist Mono for tickers, prices in tables, query editor. **All numeric columns use tabular figures** so digits don't jitter on tick.
- Scale (px / line-height): 11/16 (micro, axis), 12/16 (table dense), 13/20 (body default), 14/20, 16/24 (section title), 20/28 (panel title), 28/34 (price hero), 40/44 (marketing only).
- Weights: 400 body, 500 labels/table headers, 600 titles, 700 price hero only.

### 2.3 Spacing, radius, elevation
- 4 px base grid: 2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48.
- Density modes: **Compact** (row 28 px), **Default** (32 px), **Comfortable** (40 px).
- Radius: 4 (inputs, chips), 6 (buttons), 10 (cards), 14 (modals).
- Elevation dark: no drop shadows; use 1px border + lighter surface. Light: `0 1px 2px rgb(0 0 0 / .06), 0 4px 12px rgb(0 0 0 / .04)`.

### 2.4 Motion
- Durations: 120 ms (hover), 160 ms (popover), 200 ms (panel), 280 ms (route transitions—subtle fade+2px rise).
- Easing: `cubic-bezier(0.2, 0.8, 0.2, 1)`.
- `prefers-reduced-motion`: disable tick flashes and transitions.

### 2.5 Iconography
Lucide icons, 16 px default, 1.5 stroke. Company logos via a logo API (e.g. Logo.dev / Brandfetch; check licensing), fallback monogram tile.

## 3. Core components (packages/ui)
| Component | Notes |
|---|---|
| `PriceTicker` | Price + Δ + Δ%; tabular nums; flash on change; delayed badge |
| `DeltaBadge` | Signed % with up/down color + optional glyph |
| `Sparkline` | 60×20 canvas, baseline at open, area fill 10% |
| `StatGrid` | Label/value pairs, 2–4 cols, hover definitions |
| `PercentileBar` | 0–100 bar with marker, industry median tick, color by bucket |
| `FactorRadar` | 8-axis radar, universe vs industry overlay |
| `ScoreDial` | Composite score 0–100 ring |
| `DataTable` | TanStack + virtual; sticky header/col; heat cells; inline sparklines; column chooser; keyboard nav |
| `TickerChip` | Logo + ticker + Δ; hover card with mini chart |
| `StoryCard` | See M3 |
| `EventMarker` | Chart overlay glyphs (E, D, S, ●) |
| `CommandPalette` | cmdk: tickers, screens, actions, recent, "Ask Copilot…" |
| `Panel` / `Splitter` | Resizable layout panes (react-resizable-panels) |
| `EmptyState`, `Skeleton`, `ErrorState` | Consistent states |
| `SourceFootnote` | Superscript chip → popover with source + link |
| `FreshnessBadge` | "Real-time" · "Delayed 15m" · "EOD" · "As of …" |
| `ConfidencePill` | For graph edges / inferred data: High / Med / Low with % |
| `CapabilityGate` | Empty state naming the missing capability and providers that unlock it, with Add key CTA |
| `ProviderBadge` | Logo + name + freshness, used in FreshnessBadge popovers and settings |
| `StatusBar` | Bottom bar: market, stream, jobs, budgets, version |
| `SetupStepper` | First-run wizard stepper with skippable steps |

## 4. App shell & navigation
```
┌──┬───────────────────────────────────────────────────────────────────────┐
│  │ Top bar: [⌘K Search tickers, screens, commands…]   market status ● Open │
│ S│          index strip (SPY QQQ IWM VIX 10Y)          🔔  Copilot ⌘J  👤  │
│ i├───────────────────────────────────────────────────────────────────────┤
│ d│                                                                       │
│ e│                    Main content (route)                               │
│ b│                                                                       │
│ a│                                                       ┌─────────────┐ │
│ r│                                                       │ Copilot     │ │
│  │                                                       │ drawer      │ │
└──┴───────────────────────────────────────────────────────└─────────────┘─┘
```
- Sidebar (collapsible to 56 px icons): Home, Markets, Sectors, Screener, Watchlists, Portfolio, Graph Explorer, Research (feed + notes), Alerts, Settings (Providers, Data Health, Jobs, Appearance, Notifications, Plugins, About).
- Shortcuts: `g h` Home, `g m` Markets, `g s` Screener, `g w` Watchlists, `g p` Portfolio, `g g` Graph, `⌘K` palette, `⌘J` Copilot, `⌘\` toggle sidebar, `[`/`]` prev/next tab.
- Multi-pane workspaces (Phase 3): user can split view (e.g. chart + feed + graph) and save layouts.

## 5. Key screens (specs)

### 5.1 Home / Morning Brief
- Row 1: Greeting + market status + "Since you were last here" summary (3 bullets).
- Row 2 (3 cols): Portfolio/Watchlist P&L card · Sector heatmap mini (11 tiles) · Macro strip (10Y, DXY, VIX, Oil with sparklines).
- Row 3: **"What matters to you today"** — ranked story cards affecting holdings/watchlist, each showing direct vs graph-indirect exposure ("via TSM → 2 hops").
- Row 4: Earnings this week for your names; Top factor moves yesterday.

### 5.2 Equity Workspace — see M2 for detailed layout. Visual notes:
- Price hero 28 px / 700, Δ beside it; sticky compact header on scroll (48 px).
- Right rail 320 px, sticky.
- Tabs as underlined text (not pills), keyboard-switchable.

### 5.3 Markets — full-width treemap (ECharts canvas), toggle bar above; movers tables below in 3 columns.

### 5.4 Sector Rotation — RRG scatter with quadrant tints at 4% opacity; tails as fading polylines; sector table beside it.

### 5.5 Screener — left 320 px filter builder (collapsible), top query bar with syntax highlighting and autocomplete, results grid fills rest; "Save", "Backtest", "Alert on new entries" actions.

### 5.6 Graph Explorer
- Canvas full-bleed dark; left controls panel (center ticker, direction, tiers 1/2/3, edge types, min confidence slider, min exposure slider, color-by); right inspector for selected node/edge with evidence quotes.
- Bottom tray toggles **Graph / Sankey / Table**.
- Mini-map bottom-right; `F` to fit, `Esc` to clear selection.

### 5.7 Portfolio — KPI row (Value, Day P&L, Total return, vs SPY, Beta, Vol), performance chart, allocation donuts, factor exposure diverging bars (active vs benchmark), hidden dependencies list, scenario runner.

### 5.8 Copilot Drawer — 420 px right drawer, streaming markdown, tool steps collapsed, citations as numbered chips, "Insert into note" action. Header shows model + "Local" (lock icon) or "Cloud: Anthropic" so users always know where data goes.

### 5.9 First-run & Setup Wizard (the most important screen for adoption)
The first 60 seconds decide whether someone stars the repo.
- **Welcome (full-screen, 1 step):** wordmark, one line ("Your research terminal. Your keys. Your machine."), two buttons: **Explore demo** (primary) and **Connect data**. A 6-second ambient animation of the graph behind it (reduced-motion: static).
- **Connect data (stepper, skippable at every step):**
  1. *Choose a preset:* cards for "Zero keys", "Free starter (recommended)", "Free max", "I have paid keys". Each card lists what you get as checkmarks (Live quotes · Fundamentals · News · Sentiment · Graph · Copilot) and the signup count ("3 free signups, ~5 min").
  2. *Add keys:* one row per provider: logo, what it unlocks, free-tier limits, **Get free key ↗** (opens signup), paste field (masked), **Test** button → inline ✓ "Connected · 60 calls/min · 1.2 s" or a specific error ("Key rejected — check you copied the whole key"). Rows for already-set env vars show "Managed by .env".
  3. *Pick what to track:* import tickers (paste/CSV) or choose starter lists (Mega-cap tech, Dividend aristocrats, AI supply chain, Your portfolio CSV).
  4. *Bootstrapping:* live checklist with progress bars (Universe · Prices · Fundamentals · News · Factors · Graph) and ETA; the app is usable behind it — "Start exploring" button enabled immediately.
- Tone: friendly, precise, no jargon walls; every limit explained in plain words.

### 5.10 Settings → Providers & Data Health
- Providers table: logo, status dot (healthy/degraded/rate-limited/off), capabilities as small chips, budget meter (today's calls / limit), last error, actions (Test, Edit key, Disable).
- **Capability routing:** for each capability, a draggable ordered list of providers that support it.
- Data Health: datasets with freshness, rows, provider, failed checks; "Sync now" per dataset.
- Jobs panel (also reachable from a status-bar indicator): running/queued jobs with progress, next run time.

### 5.11 Demo mode & capability gates
- **Demo banner:** slim 32 px bar at top, accent-tinted at 8%: "Demo data — prices are simulated. Connect a free provider to go live →". Dismissible per session; demo tickers carry a small "DEMO" chip everywhere.
- **`CapabilityGate` empty state:** icon, one sentence on what this needs, provider logos that unlock it, **Add key** button that deep-links into the wizard row. Never a blank panel, never a stack trace.
- **Status bar (bottom, 24 px):** market status · stream status ("Live · Finnhub · 18 symbols") · jobs indicator · budget warnings · version. Inspired by IDE status bars; keeps system state visible without noise.

### 5.12 README & marketing visuals
Screens are composed for screenshots: the README hero GIF is recorded from demo data (see `08-open-source-playbook.md`), so the default demo watchlist, graph seed (NVDA) and layouts must look stunning out of the box at 1440×900.

## 6. Data-viz rules
- Gridlines at 6% opacity; axes `--text-tertiary` 11 px; no chart borders.
- Price charts: candles up `--up` hollow / down `--down` filled (configurable); volume at 35% opacity.
- Always label units and timeframe; always show "as of".
- Tooltips: right of cursor, tabular figures, comparative values (vs prior, vs peers).
- No pie charts beyond 5 slices (use bars); donuts allowed for allocation with ≤ 6 slices + "Other".

## 7. Responsiveness
- ≥ 1440: full layout with right rail. 1280: rail collapses into tab. 1024 (tablet): sidebar icons only, single main column. < 768 (mobile web): read-only cards — quote, mini chart, news, watchlist; no screener builder or graph editing.

## 8. Accessibility
- WCAG 2.2 AA contrast on all text (verify tertiary text ≥ 4.5:1 on surface for body, 3:1 for large/axes).
- Full keyboard navigation in tables (arrow keys, Enter to open).
- Live regions: price updates are **not** announced (too noisy); alerts are.
- Charts expose a data-table alternative ("View as table").

## 9. Brand
- Wordmark "cerno" lowercase, geometric sans, with a small sieve/lens glyph (concentric arcs) as the logo mark.
- Marketing site can be more expressive (subtle aurora gradient in accent hues), app stays restrained.
