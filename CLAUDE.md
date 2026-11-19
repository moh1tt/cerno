# CLAUDE.md — Cerno

Cerno is an **open-source, self-hosted** investment research terminal: live quotes, charts, fundamentals, news & sentiment, sector analytics, factor scores, and a supply-chain relationship graph (tier 1/2/3). Users `git clone`, bring their own API keys (free tiers first), and run one command. Research only — no trading, no advice, no hosted SaaS.

## Source of truth
- `docs/01-master-prd.md` — scope, personas, NFRs (install, footprint, privacy)
- `docs/feature-prds/M*.md` — module requirements (IDs like `MD-5`, `EQ-30`, `RG-5`; reference them in commits/PRs)
- `docs/03-architecture.md` — single-process architecture, storage, provider plugin layer, install modes
- `docs/04-design-system.md` — tokens, components, screens incl. setup wizard (**follow strictly**)
- `docs/05-quant-methodology.md` — every formula; do not invent alternatives
- `docs/06-roadmap.md` — current phase & gates
- `docs/08-open-source-playbook.md` — repo standards, CI, README, docs site

Ambiguity → choose the reading most consistent with these docs, note it in the PR, add a line to `docs/decisions.md`.

## Stack (change only with an ADR in `docs/adr/`)
- Web: React 19, TypeScript strict, Vite, TanStack Router/Query/Table/Virtual, Zustand, Tailwind v4, shadcn/ui (Radix), cmdk, motion, Lightweight Charts v5, visx, ECharts, Sigma.js + Graphology.
- Backend: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (SQLite) + Alembic, DuckDB, Polars, APScheduler, httpx, Typer CLI.
- Optional extras: `cerno[nlp]` (onnxruntime, tokenizers, sqlite-vec), LLM plugins (Ollama/Anthropic/OpenAI-compatible).
- **No** Postgres, Redis, Celery, Kafka, Next.js server, or cloud services in the default path.
- Package managers: `pnpm` (JS), `uv` (Python).

## Commands
```bash
./cerno dev                        # Vite HMR (5173) + uvicorn --reload (8000), proxy /api,/ws
docker compose up                  # production-like run on :3000 (demo data if no keys)
docker compose --profile llm up    # + Ollama
uv run cerno doctor                # environment & provider diagnostics
uv run pytest                      # python unit + contract tests (fixtures only)
pnpm -C web test                   # vitest
pnpm e2e -- --trace off            # playwright on demo data
pnpm lint && pnpm typecheck && uv run ruff check && uv run mypy src
pnpm gen:api                       # regenerate TS client from OpenAPI after API changes
uv run python scripts/build_demo.py   # rebuild demo dataset deterministically
uv run cerno plugin new provider --name <id>
```

## Architecture rules
1. **Plugins only:** only `src/cerno/providers/builtin/*` (and external plugins) talk to vendor APIs. Everything else calls the capability router and uses `core/schemas` models.
2. **Every plugin** declares capabilities + rate limits, implements `healthcheck`, and passes the contract kit with recorded fixtures. No live network calls in CI.
3. **Budget-aware:** never call a provider outside the router/budget manager. Jobs must plan within budgets and report progress over `/ws` `jobs` channel.
4. **Graceful degradation:** every endpoint returns `meta.missing_capabilities`; every UI data component handles it with `CapabilityGate`. Nothing may crash or render blank when a provider is absent. Demo mode must keep every screen populated.
5. **Point-in-time:** analytics functions take `as_of` and filter on `filed_at`/`ingested_at`; add a hypothesis property test for each new PIT query.
6. **Issuer vs security:** graph edges, fundamentals, news → `issuer_id`; prices → `security_id`.
7. **Formulas live once** in `src/cerno/quant`, registered in the metric registry (id, version, formula text). Frontend mirrors only the interactive DCF (tested against Python fixtures).
8. **API contract:** FastAPI is the source; TS client is generated. Never hand-write fetch types.
9. **Real-time:** components use `useQuote`/`useBars` from the shared WS store; no component opens its own socket.
10. **Privacy & security:** keys never sent to the browser or logged; bind 127.0.0.1 by default; no telemetry unless the user opted in.
11. **Lightweight:** heavy deps go behind extras and are lazily imported. Lite mode (no extras) must stay ≤ 1.5 GB RAM. Check Docker image size in PRs (budget: ≤ 600 MB without models).
12. **LLM** calls only via `src/cerno/nlp/llm.py` and LLM plugins; Copilot numbers must come from tool results; LLM is always optional.
13. **No redistribution of vendor data:** demo dataset contains only SEC public-domain data, synthetic prices, and handwritten samples. Graph dataset evidence must cite public sources.

## UI rules
- Tokens only (`bg-surface`, `text-secondary`, `text-up`…), never raw hex.
- Tabular numbers; signed deltas via `DeltaBadge`; up/down never by color alone.
- Every metric has a registry tooltip; inferred data shows `ConfidencePill`; data surfaces show `FreshnessBadge` with provider.
- Layout-matching skeletons; empty, error and capability-gate states for every data component.
- Register routes/actions in the command palette and shortcut map.
- Check dark + light at 1440 / 1280 / 1024 / 390 with Playwright screenshots on demo data before calling UI done.
- Reusable components go to `packages/ui` with a Ladle story.

## Code style
- TS strict, no `any`, named exports. Python: ruff + mypy strict; Pydantic at boundaries; Polars for new data code.
- Unit tests for every formula against hand-computed fixtures. Coverage ≥ 80% on quant, router, storage.
- Conventional commits with DCO sign-off: `feat(providers): add tiingo daily bars (MD-1)` + `Signed-off-by:`.

## Secrets
`.env` (gitignored) from `.env.example`. Keys: `CERNO_SEC_USER_AGENT`, `FINNHUB_API_KEY`, `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY`, `FMP_API_KEY`, `TIINGO_API_KEY`, `POLYGON_API_KEY`, `ALPHAVANTAGE_API_KEY`, `TWELVEDATA_API_KEY`, `FRED_API_KEY`, `MARKETAUX_API_KEY`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OLLAMA_BASE_URL`, `CERNO_HOST`, `CERNO_PASSWORD`, `CERNO_DATA_DIR`. Every key is optional. Never commit or log keys.

## Definition of done
Requirement IDs addressed · tests added and passing · lint/typecheck clean · works in demo mode and with the relevant free provider · capability-gate state verified · both themes checked · docs (docs-site) updated · CHANGELOG via conventional commit.
