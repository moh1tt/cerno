# SPDX-License-Identifier: AGPL-3.0-or-later
# Cerno image: the Python app with the built SPA baked in. Budget: <= 600 MB (no models).
#   docker compose up                      # recommended, see compose.yaml
#   docker run -p 127.0.0.1:3000:3000 -v cerno:/data ghcr.io/moh1tt/cerno

ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

# ── 1. Web: pnpm build of the SPA ────────────────────────────────────────────────────────
FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS web
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 CI=true
RUN corepack enable
WORKDIR /src
# Manifests first so the dependency layer is cached across source edits.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.base.json ./
COPY web/package.json web/
COPY packages/ui/package.json packages/ui/
COPY e2e/package.json e2e/
COPY docs-site/package.json docs-site/
RUN pnpm install --frozen-lockfile --filter "@cerno/web..."
COPY web web
COPY packages packages
RUN pnpm -C web build

# ── 2. Python: install the app (non-editable) into /app/.venv with uv ────────────────────
FROM ${PYTHON_IMAGE} AS app
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY LICENSES LICENSES
COPY data/demo data/demo
COPY data/taxonomy data/taxonomy
COPY data/universe data/universe
COPY data/fundamentals data/fundamentals
COPY src src
COPY --from=web /src/web/dist src/cerno/web_dist
RUN uv sync --locked --no-dev --no-editable \
 && rm -rf src data

# ── 3. Demo data: pre-bake SQLite + DuckDB from bundled parquets ──────────────────────────
FROM ${PYTHON_IMAGE} AS demo-init
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /usr/local/bin/uv
COPY --from=app /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    CERNO_DATA_DIR=/app/demo-data \
    CERNO_DEMO=true \
    CERNO_CONTAINER=true \
    CERNO_HOST=127.0.0.1
RUN mkdir -p /app/demo-data
# Run all ingestion jobs against the bundled demo dataset (no network).
RUN cerno demo-init --data-dir /app/demo-data

# ── 4. Runtime ───────────────────────────────────────────────────────────────────────────
FROM ${PYTHON_IMAGE}
LABEL org.opencontainers.image.title="Cerno" \
      org.opencontainers.image.description="Open-source, self-hosted investment research terminal" \
      org.opencontainers.image.source="https://github.com/moh1tt/cerno" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
RUN groupadd --system --gid 10001 cerno \
 && useradd --system --uid 10001 --gid cerno --home-dir /data --no-create-home cerno \
 && mkdir /data && chown cerno:cerno /data
COPY --from=app /app/.venv /app/.venv
# Baked demo databases (copied to /data on first boot by the entrypoint if CERNO_DEMO=true).
COPY --from=demo-init /app/demo-data /app/demo-data
COPY --chmod=0755 docker/entrypoint.sh /usr/local/bin/cerno-entrypoint
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    CERNO_CONTAINER=true \
    CERNO_HOST=0.0.0.0 \
    CERNO_PORT=3000 \
    CERNO_DATA_DIR=/data
VOLUME /data
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('CERNO_PORT', '3000')}/api/v1/health\", timeout=4)"]
# Starts as root only to fix ownership of a bind-mounted /data, then drops to `cerno`.
ENTRYPOINT ["cerno-entrypoint"]
CMD ["cerno", "up", "--no-open"]
