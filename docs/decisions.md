# Decisions log

Short record of decisions and ambiguity resolutions (see `CLAUDE.md` → "Ambiguity"). Larger stack changes go in `docs/adr/`.

| Date | ID | Decision | Notes |
|---|---|---|---|
| 2026-11-19 | D1 | License: AGPL-3.0 for the app, Apache-2.0 for `src/cerno/plugin_sdk` and `plugins-template/`, CC BY 4.0 for `data/graph/` | Recommended option in `06-roadmap.md`; standard license texts as published by GitHub/SPDX |
| 2026-11-19 | D2 | Name: GitHub repo `moh1tt/cerno`, image `ghcr.io/moh1tt/cerno`, CLI command and Python import `cerno`; PyPI/npm distribution name **`cerno-terminal`** | `cerno` is taken on PyPI (unrelated SDK) and npm (placeholder) |
