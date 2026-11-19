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
| 2026-11-19 | P0-04 | CI enforces ≥ 80% overall Python coverage (`--cov-fail-under=80`) | CLAUDE.md quality bar; currently 92% |
