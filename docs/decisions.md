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
