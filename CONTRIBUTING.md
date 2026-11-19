# Contributing to Cerno

Thanks for helping build Cerno! Providers, factors, charts, and supply-chain graph edges are all welcome.

## Dev setup (3 commands)

Prerequisites: Node ≥ 22 with pnpm, Python 3.12 with [uv](https://docs.astral.sh/uv/). Or open the repo in the devcontainer / Codespaces.

```bash
pnpm install && uv sync
uv run cerno dev         # API on :8000 (auto-reload) + web UI on http://localhost:5173 (HMR)
uv run pytest && pnpm test
```

## Repo map

| Path                    | What lives there                                                                   |
| ----------------------- | ---------------------------------------------------------------------------------- |
| `web/`                  | React SPA (Vite, TanStack Router)                                                  |
| `packages/ui/`          | Design system: tokens, components, Ladle stories                                   |
| `src/cerno/`            | Python app: API, providers, storage, jobs, quant, nlp, graph, alerts, copilot, CLI |
| `src/cerno/plugin_sdk/` | Public plugin SDK (Apache-2.0)                                                     |
| `data/graph/`           | Open relationship dataset (CC BY 4.0)                                              |
| `data/demo/`            | Bundled demo dataset (public-domain / synthetic only)                              |
| `docs/`                 | PRDs, architecture, design system, methodology, roadmap                            |
| `docs-site/`            | User docs (Astro Starlight)                                                        |
| `e2e/`                  | Playwright tests on demo data                                                      |

Read [`CLAUDE.md`](CLAUDE.md) for architecture and UI rules — they apply to human contributors too.

## Checks before you push

Install the git hooks once (ruff, prettier, eslint, SPDX headers): `uvx pre-commit install`.

```bash
pnpm lint && pnpm typecheck && pnpm test
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
pnpm gen:api             # after any API change: regenerates the typed TS client (CI checks it)
```

Useful: `uv run cerno doctor` diagnoses your environment; `uv run cerno up` runs the production-style server on :3000.

Database changes: SQLite (app state) uses Alembic — edit `src/cerno/storage/models.py`, then
`uv run alembic -c src/cerno/storage/alembic.ini revision --autogenerate -m "..."`.
DuckDB (market data) uses ordered SQL files in `src/cerno/storage/duckdb_migrations/` — add a new
`NNNN_name.sql`; never edit an applied one.

## How to add…

- **A provider:** follow [`plugins-template/README.md`](plugins-template/README.md): implement the capability methods, record fixtures, pass the contract kit (`cerno.plugin_sdk.testing.ProviderContract`). Never call vendor APIs outside `src/cerno/providers/`.
- **A factor:** implement it once in `src/cerno/quant`, register it in the metric registry, add hand-computed fixture tests. Formulas follow `docs/05-quant-methodology.md`.
- **A chart or UI component:** use design tokens only; reusable components go in `packages/ui` with a story.
- **Graph edges:** use the _Graph edge_ issue form or edit `data/graph/*.jsonl`. Every edge needs a public evidence URL.

## Commits & DCO

We use [Conventional Commits](https://www.conventionalcommits.org) and the [Developer Certificate of Origin](https://developercertificate.org). Sign off every commit:

```bash
git commit -s -m "feat(providers): add tiingo daily bars (MD-1)"
```

Reference requirement IDs from the PRDs (e.g. `MD-5`, `EQ-30`) where relevant.

<!-- REUSE-IgnoreStart -->

New source files need an SPDX header (`# SPDX-License-Identifier: AGPL-3.0-or-later`, or `Apache-2.0` in the plugin SDK). CI runs `reuse lint`.
<!-- REUSE-IgnoreEnd -->

## Pull requests

- Keep PRs focused (≈ ≤ 800 changed lines).
- Fill in the PR template; include screenshots for UI changes (dark and light).
- Update docs in the same PR as behavior changes.
- A maintainer aims to give a first review within 7 days.

## Licensing of contributions

By contributing you agree your work is licensed under the license of the area you touch: AGPL-3.0-or-later (app), Apache-2.0 (`src/cerno/plugin_sdk/`, `plugins-template/`), CC BY 4.0 (`data/graph/`).
