# Decisions log

Short record of decisions and ambiguity resolutions (see `CLAUDE.md` → "Ambiguity"). Larger stack changes go in `docs/adr/`.

| Date | ID | Decision | Notes |
|---|---|---|---|
| 2026-11-19 | D1 | License: AGPL-3.0 for the app, Apache-2.0 for `src/cerno/plugin_sdk` and `plugins-template/`, CC BY 4.0 for `data/graph/` | Recommended option in `06-roadmap.md`; standard license texts as published by GitHub/SPDX |
| 2026-11-19 | D2 | Name: GitHub repo `moh1tt/cerno`, image `ghcr.io/moh1tt/cerno`, CLI command and Python import `cerno`; PyPI/npm distribution name **`cerno-terminal`** | `cerno` is taken on PyPI (unrelated SDK) and npm (placeholder) |
| 2026-11-19 | P0-01 | TypeScript pinned to `^6` (not 7) | `typescript-eslint` does not support TS 7 yet; revisit when it does |
| 2026-11-19 | P0-01 | Python dev tools in a uv `[dependency-groups] dev` (auto-synced by `uv run`) and mirrored as a `dev` extra | Prompt asked for a `dev` extra; the group keeps `uv run pytest` working with no flags |
| 2026-11-19 | P0-01 | Code of Conduct contact points to maintainers in GOVERNANCE.md, not an email | No public project email yet; update when one exists |
| 2026-11-19 | P0-01 | `.github/FUNDING.yml` not added yet | Needs a Sponsors/Open Collective account |
| 2026-11-19 | P0-02 | Web bundle budgets: initial JS ≤ 250 kB, all JS ≤ 1.5 MB (brotli, size-limit) | No budget in the docs; revisit once the app shell and charts land |
| 2026-11-19 | P0-02 | CodeQL and Scorecard workflows skip while the repo is private | Code scanning needs a public repo or GHAS; they activate automatically at Gate G1 |
| 2026-11-19 | P0-02 | CI branch is `master` (docs say `main`) | Matches the repo's default branch |
| 2026-11-19 | P0-02 | `release-please.yml` only opens release PRs; publishing is `release.yml` in P3-08 | Keeps P0-02 within scope |
| 2026-11-19 | P0-03 | LAN password uses HTTP Basic (any username) and then a signed `HttpOnly; SameSite=Strict` session cookie; `/api/v1/health` stays open | Browsers can't send Basic auth on WebSockets reliably; health must stay probe-able for Docker healthchecks. A styled login page can replace the Basic prompt later |
| 2026-11-19 | P0-03 | `cerno up` defaults to port 3000 (same as Docker); `cerno dev` uses API :8000 + Vite :5173 | Matches CLAUDE.md commands |
| 2026-11-19 | P0-03 | SQLite app-state tables start with minimal columns; features extend them via new Alembic revisions | `03-architecture §6` lists table names only |
| 2026-11-19 | P0-03 | DuckDB uses a small built-in SQL migration runner (`schema_migrations` table) instead of Alembic | Alembic/SQLAlchemy support for DuckDB is third-party and immature |
| 2026-11-19 | P0-03 | Health `mode` is `demo` unless a market-data or LLM key is configured (an SEC User-Agent alone stays `demo`) | SEC-only setups still rely on demo prices |
| 2026-11-19 | P0-04 | `Provider` is a base class (not a `Protocol`) | Gives plugin authors defaults (`implements`, `describe`, safe `__repr__`) and makes contract checks simpler |
| 2026-11-19 | P0-04 | Provider config is read from env vars named `<PROVIDER_ID>_<FIELD>` (or a field's `validation_alias`); `.env` is merged under real env vars | One rule for built-in and third-party plugins; matches `.env.example` names. Encrypted wizard storage arrives in P1-02 |
| 2026-11-19 | P0-04 | Rate-limit windows are fixed and UTC-aligned (minute/hour/day/month); minute+ windows persist in `provider_budget` | Simple, restart-safe; providers' own windows may differ slightly, so declared limits should be conservative |
| 2026-11-19 | P0-04 | `NotFoundError` falls back without counting toward the circuit breaker; `AuthError` opens it immediately; a 429 marks the shortest window full | MD-4; an unknown symbol isn't a provider outage |
| 2026-11-19 | P0-04 | Response cache = in-memory LRU + `response_cache` SQLite table; daily-bar TTL ends at the next weekday 17:00 New York (holidays later, MD-24) | Re-opening a ticker after restart costs zero calls |
| 2026-11-19 | P0-04 | `meta.delayed` is set only for quote-like capabilities (snapshot, stream, intraday) from non-real-time providers | "Delayed" is meaningless for fundamentals or filings |
| 2026-11-19 | P0-04 | `cerno plugin new provider` scaffold deferred to P1-01 (alongside the first real HTTP plugins); `plugins-template/README.md` documents the manual steps | Keeps P0-04 focused on the SDK and router |
| 2026-11-20 | P0-05 | P0-05 split into two PRs: (a) `sec_edgar` plugin, (b) demo dataset builder + `demo` plugin | Over the ~800-line PR size in `07-build-prompts.md`; the demo builder reuses `sec_edgar` |
| 2026-11-20 | P0-05 | `sec_edgar` is enabled only when `CERNO_SEC_USER_AGENT` contains a contact (`@`); there is no built-in fallback User-Agent | SEC fair-access policy requires a declared contact; we must not invent one for the user. Zero-config runs remain demo-only |
| 2026-11-20 | P0-05 | XBRL facts are point-in-time from **23:59:59 New York on the filing date** | Company-facts carry only a filing date; end of day never leaks a value early. Filings list uses the exact acceptance time |
| 2026-11-20 | P0-05 | As-reported facts keep every filing's copy (comparatives included); only ≈quarter and ≈year durations and instants are returned, YTD durations are dropped | PIT needs each filing's version; `PeriodType` has no YTD |
| 2026-11-20 | P0-05 | Form 4 `shares` are signed (negative for dispositions); only the latest 8 Form 4 filings are parsed per call (cost 9) | Code alone doesn't say direction for M/F/G; keeps one call within SEC's 10 req/s |
| 2026-11-20 | P0-05 | `ownership.institutions` (13F) deferred from `sec_edgar` | 13F is filed per manager; holders-of-an-issuer needs SEC's quarterly bulk data set → a background job, not a per-request call |
| 2026-11-20 | P0-05 | P0-05b covers the dataset builder + `demo` plugin; ~300 sample news items and the demo graph subset move to P0-05c | Content-heavy and graph evidence must cite public sources; keeps the PR reviewable |
| 2026-11-20 | P0-05 | Demo dataset uses DuckDB for Parquet IO and stdlib `random` for simulation (no Polars/NumPy) | DuckDB is already a core dep; keeps the runtime light. Polars can come with the first heavy data job |
| 2026-11-20 | P0-05 | Synthetic paths are rescaled so the last close = sector P/E × real latest annual EPS (jittered); non-USD or loss-making filers get a random level | Keeps valuation screens plausible without using any vendor price data |
| 2026-11-20 | P0-05 | Daily bars are stored by session index and shifted at runtime so the last bar is the previous weekday; no holiday calendar | Demo always looks current; holiday calendar arrives with MD-24 |
| 2026-11-20 | P0-05 | Replay = 780 one-minute bars (two sessions, Brownian bridge back to the last close) looping on the wall clock 24/7; intraday bars are the last loop ending "now" | MD-25 "time-shifted to now"; no visible jump at the wrap |
| 2026-11-20 | P0-05 | Demo earnings calendar = last real 10-Q/10-K filing date, then projected every 91 days (next weekday), flagged `estimated` | Stays current as the dataset ages |
| 2026-11-20 | P0-05 | Demo plugin omits `fundamentals.statements` (needs `xbrl_map.yaml`, P1-03), dividends/splits, insiders, news, transcripts, social, macro | Routes fall back to capability gates; news/social samples come in P0-05c |
| 2026-11-20 | P0-05 | `data/demo/` data files are CC0-1.0 | SEC data is US public domain and the rest is generated; AGPL is a poor fit for data |
| 2026-11-20 | P0-05 | Demo news (300 items) is fictional but restricted to routine business events — no wrongdoing, litigation, incidents or named people — attributed to "Demo Wire" with `.invalid` URLs | Realistic screens without misleading claims about real companies; rules in `data/demo/news/README.md` |
| 2026-11-20 | P0-05 | Demo graph subset lives in `data/demo/graph/` in the M5 §7 JSONL format, CC BY 4.0; only `disclosed` edges with verbatim 10-K/20-F quotes (checked by `scripts/verify_graph_evidence.py`); weights only where a filing states a number | Seeds P2-08's open dataset; no invented quotes or exposure numbers |
| 2026-11-20 | P0-05 | `cerno.graph.dataset` implements the dataset schema + M5 §7 CI rules now (ids resolve, sec.gov evidence, stable hashed edge ids, method/confidence bounds) | Needed to validate the demo subset; P2-08 builds on it |
| 2026-11-20 | P0-05 | SEC document size cap raised 20 → 64 MB | Large inline-XBRL 10-Ks (banks) exceed 30 MB |
| 2026-11-20 | P0-05 | Alembic URL escapes `%` | Windows data-dir paths are URL-encoded (`%5C`) and broke Alembic's ConfigParser |
| 2026-11-20 | P0-06 | Compose mounts `./data/local` (not `./data`) at `/data` | `./data` holds the repo's demo and graph datasets; `data/local/` is already gitignored |
| 2026-11-20 | P0-06 | Image sets `CERNO_CONTAINER=true`, which lets the app listen on `0.0.0.0` without a password; compose publishes on `127.0.0.1` (`CERNO_PUBLISH` to change) and docs use `-p 127.0.0.1:3000:3000` | A container must listen on all interfaces for port publishing; exposure is decided by the published address, so the loopback default is kept there |
| 2026-11-20 | P0-06 | Container starts as root only to `chown` the bind-mounted data dir, then drops to uid 10001 via `setpriv` | Docker creates a missing bind-mount source as root; same pattern as official database images |
| 2026-11-20 | P0-06 | Compose sets `OLLAMA_BASE_URL=http://ollama:11434` by default (overridable) | Compose can't vary one service's env by profile; health `mode` ignores Ollama, and an unreachable Ollama only disables the Copilot |
| 2026-11-20 | P0-06 | The wheel bundles the SPA only when `src/cerno/web_dist/` exists (hatch `artifacts`); Docker and the install matrix copy `web/dist` there | A plain `uv sync` in a checkout must still work without a web build |
| 2026-11-20 | P0-06 | Install matrix: Docker (compose up, non-root, size ≤ 600 MB, Playwright smoke) on ubuntu only; `uvx` wheel install on ubuntu, macOS arm64 and Windows | GitHub's macOS and Windows runners can't run Linux containers |
| 2026-11-20 | P0-07 | P0-07 split into two PRs: (a) `packages/ui` tokens + components + Ladle, (b) app shell | Keeps PRs reviewable (~800-line guideline) |
| 2026-11-20 | P0-07 | Token tweaks so §8 holds (WCAG AA 4.5:1 on canvas/surface/elevated): dark `--text-tertiary` L 0.56→0.61; light `--text-tertiary` `#7A7F8C`→`#6E7380`; light `--up` L 0.55→0.53. Light `--warn`/`--info` (blank in §2.1) set to AA values. Enforced by `tokens.test.ts` | §2.1 values failed §8 by small margins (4.0 vs 4.5); smallest lightness change that passes |
| 2026-11-20 | P0-07 | Heat scale and tints mix in OKLab, not OKLCH | OKLCH mixing rotates hue toward the neutral's blue, so mid steps looked purple/slate — misleading on a diverging scale |
| 2026-11-20 | P0-07 | `ConfidencePill` buckets: High ≥ 0.8, Med ≥ 0.5, Low < 0.5 | Not specified; aligns with M5 method priors (statistical ≤ 0.5, LLM ≤ 0.85, disclosed up to 1.0) |
| 2026-11-20 | P0-07 | Colour-blind palette (`data-palette="cb"`): up = blue, down = orange, AA-checked in both themes | §2.1 names blue/orange without values |
| 2026-11-20 | P0-07 | Fonts self-hosted via Fontsource (Inter, JetBrains Mono, OFL); `ProviderBadge` uses monogram tiles, no logo API yet | Privacy: the UI makes no third-party requests; logo licensing (§2.5) still open |
| 2026-11-20 | P0-07 | Tailwind default palette removed (`--color-*: initial`) | Enforces "tokens only, never raw colours" at build time |
| 2026-11-20 | P0-07 | Signed pills use primary text on a 16% tint with a coloured ▲/▼ glyph | Coloured text on a coloured tint fell below AA in light mode |
| 2026-11-20 | P0-07 | pnpm `allowBuilds`: `@swc/core`, `esbuild` allowed, `msw` denied | Ladle needs the first two; pnpm 12 blocks unapproved install scripts |
| 2026-11-20 | P0-07 | One command registry (`web/src/shell/commands.ts`) feeds the sidebar, ⌘K palette, `g` chords and the `?` sheet | CLAUDE.md "register routes/actions in the command palette and shortcut map" without keeping lists in sync by hand |
| 2026-11-20 | P0-07 | `g` chords: h Home, m Markets, s Screener, w Watchlists, p Portfolio, g Graph; Sectors/Research/Alerts reachable via ⌘K | §4 lists `g` chords without a full mapping; avoid conflicting letters until those screens exist |
| 2026-11-20 | P0-07 | `/` opens the palette (same as ⌘K) until a dedicated search field lands | §4 names `/` for search; the palette is the only search surface in Phase 0 |
| 2026-11-20 | P0-07 | Shell preferences (theme, density, colour-blind, sidebar) persist in browser `localStorage`; theme also read by the pre-paint script | Viewing conveniences only; server-side settings arrive with P1-02 |
| 2026-11-20 | P0-07 | Market state in the status bar uses NYSE hours in America/New_York; holidays not modelled until the calendar API (MD-24) | Needs no provider; good enough for an indicator |
| 2026-11-20 | P0-07 | API client resolves `fetch` per call and uses the page origin as base URL | openapi-fetch captured `fetch` at import, which made the client untestable and brittle under polyfills |
| 2026-11-19 | P0-04 | CI enforces ≥ 80% overall Python coverage (`--cov-fail-under=80`) | CLAUDE.md quality bar; currently 92% |
