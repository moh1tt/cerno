# SPDX-License-Identifier: AGPL-3.0-or-later
"""FastAPI application factory."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from cerno import __version__
from cerno.app import (
    routes_alerts,
    routes_backtest,
    routes_bars,
    routes_calendar,
    routes_capabilities,
    routes_copilot,
    routes_datasets,
    routes_factors,
    routes_filings,
    routes_fundamentals,
    routes_graph,
    routes_health,
    routes_jobs,
    routes_markets,
    routes_news,
    routes_onboarding,
    routes_ownership,
    routes_peers,
    routes_portfolio,
    routes_providers,
    routes_quotes,
    routes_screener,
    routes_securities,
    routes_options,
    routes_valuation,
    spa,
    ws,
)
from cerno.app.auth import PasswordMiddleware
from cerno.core.paths import DataDir
from cerno.core.settings import Settings, get_settings
from cerno.jobs.builtin import register_builtin_jobs
from cerno.jobs.scheduler import JobScheduler
from cerno.jobs.tracker import JobTracker
from cerno.providers import build_provider_layer
from cerno.quotes.service import QuoteService
from cerno.search.service import SearchService
from cerno.storage import Storage, open_storage
from cerno.storage.watched import watched_symbols


async def _auto_start_market_analytics(tracker: JobTracker, storage: Storage) -> None:
    """On startup: if daily bars or graph entities exist but derived tables are empty, compute them.

    Covers installs that completed the setup wizard (bar_1d/graph_entity populated) but have
    never waited for the 20:30-21:00 nightly window.
    """
    with storage.duck.cursor() as cur:
        row_bars = cur.execute("SELECT COUNT(*) FROM bar_1d").fetchone()
        row_breadth = cur.execute("SELECT COUNT(*) FROM breadth_snapshot").fetchone()
        row_fret = cur.execute("SELECT COUNT(*) FROM factor_return").fetchone()
        row_screen = cur.execute("SELECT COUNT(*) FROM screen_row").fetchone()
        row_entities = cur.execute("SELECT COUNT(*) FROM graph_entity").fetchone()
        row_exposure = cur.execute("SELECT COUNT(*) FROM exposure_precomputed").fetchone()
    has_bars = bool(row_bars and row_bars[0])
    has_breadth = bool(row_breadth and row_breadth[0])
    has_factor_ret = bool(row_fret and row_fret[0])
    has_screen = bool(row_screen and row_screen[0])
    has_entities = bool(row_entities and row_entities[0])
    has_exposure = bool(row_exposure and row_exposure[0])

    if has_bars:
        for kind, is_populated in (
            ("compute_breadth", has_breadth),
            ("compute_factor_returns", has_factor_ret),
            ("refresh_screener", has_screen),
        ):
            if not is_populated:
                defn = tracker.definitions.get(kind)
                if defn:
                    await tracker.launch(defn)

    if has_entities and not has_exposure:
        defn = tracker.definitions.get("compute_graph_exposure")
        if defn:
            await tracker.launch(defn)


def create_app(settings: Settings | None = None, *, serve_spa: bool = True) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        storage = open_storage(DataDir(settings.data_dir))
        app.state.storage = storage
        providers = build_provider_layer(
            storage, use_keyring=settings.cerno_keyring and not settings.cerno_container
        )
        app.state.providers = providers
        register_builtin_jobs(
            app.state.jobs, providers, storage, intraday_days=settings.cerno_intraday_days
        )
        scheduler = JobScheduler(app.state.jobs, storage.sessions)
        app.state.scheduler = scheduler
        scheduler.start()
        _startup = asyncio.create_task(
            _auto_start_market_analytics(app.state.jobs, storage)
        )
        _startup.add_done_callback(lambda _: None)  # keep reference until done
        hub: ws.Hub = app.state.hub
        quotes = QuoteService(
            providers, hub.publish, hub.active_channels, lambda: watched_symbols(storage),
            storage.duck,
        )  # fmt: skip
        app.state.quotes = quotes
        app.state.search = SearchService(storage.duck, providers)
        hub.snapshot = quotes.cached
        quotes.start()
        try:
            yield
        finally:
            await quotes.stop()
            scheduler.shutdown()
            await app.state.jobs.aclose()
            await providers.aclose()
            storage.close()

    app = FastAPI(
        title="Cerno API",
        version=__version__,
        summary="Local API of the Cerno research terminal.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.hub = ws.Hub()
    app.state.jobs = JobTracker(publish=app.state.hub.publish)

    app.include_router(routes_health.router)
    app.include_router(routes_capabilities.router)
    app.include_router(routes_providers.router)
    app.include_router(routes_providers.mutating)
    app.include_router(routes_onboarding.router)
    app.include_router(routes_onboarding.mutating)
    app.include_router(routes_jobs.router)
    app.include_router(routes_jobs.mutating)
    app.include_router(routes_datasets.router)
    app.include_router(routes_datasets.mutating)
    app.include_router(routes_fundamentals.router)
    app.include_router(routes_factors.router)
    app.include_router(routes_markets.router)
    app.include_router(routes_screener.router)
    app.include_router(routes_alerts.router)
    app.include_router(routes_graph.router)
    app.include_router(routes_graph.mutating)
    app.include_router(routes_backtest.router)
    app.include_router(routes_copilot.router)
    app.include_router(routes_valuation.router)
    app.include_router(routes_calendar.router)
    app.include_router(routes_news.router)
    app.include_router(routes_filings.router)
    app.include_router(routes_ownership.router)
    app.include_router(routes_peers.router)
    app.include_router(routes_portfolio.router)
    app.include_router(routes_options.router)
    app.include_router(routes_bars.router)
    app.include_router(routes_quotes.router)
    app.include_router(routes_securities.router)
    app.include_router(ws.router)
    if serve_spa:
        # Registered last: its catch-all route must not shadow the API.
        app.include_router(spa.build_router(spa.find_dist(settings.cerno_web_dist)))

    if settings.password:
        app.add_middleware(PasswordMiddleware, password=settings.password)
    return app


def create_app_from_env() -> FastAPI:
    """Uvicorn factory entry point (`cerno.app.main:create_app_from_env`)."""
    return create_app()
