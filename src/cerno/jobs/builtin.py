# SPDX-License-Identifier: AGPL-3.0-or-later
"""Built-in job bodies, bound to the app's providers and storage (03-architecture §8)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from cerno.bars.intraday import prune as prune_minutes
from cerno.bars.store import state as bar_state
from cerno.institutions import store as f13
from cerno.jobs import (
    alerts,
    bars,
    classify,
    enrich,
    factor,
    filings,
    fundamentals,
    graph_compose,
    identify,
    intraday,
    market,
    news,
    screener,
)
from cerno.jobs import (
    graph as graph_job,
)
from cerno.jobs.tracker import JobDefinition, JobHandle, JobInfo, JobState, JobTracker
from cerno.jobs.universe import (
    apply_lists,
    apply_plan,
    load_existing,
    load_index_state,
    plan_index,
    plan_universe,
    with_core_etfs,
)
from cerno.plugin_sdk import NotFoundError, ProviderError
from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import (
    CusipMatch,
    CusipRequest,
    Form13FBatch,
    Form13FDataset,
    Form13FDatasetsRequest,
    Form13FHoldingsRequest,
    IdentifiersRequest,
    LatestFiling,
    LatestFilingsRequest,
    Profile,
    SecurityIdentifiers,
    SecurityRef,
    SymbolRequest,
    UniverseRequest,
)
from cerno.providers import ProviderLayer
from cerno.providers.router import AllProvidersFailedError, MissingCapabilityError
from cerno.reference.lists import SP500, core_etfs, sp500
from cerno.reference.taxonomy import taxonomy
from cerno.storage import Storage
from cerno.storage.watched import watched_symbols

ET = ZoneInfo("America/New_York")


def _failure(layer: ProviderLayer, error: AllProvidersFailedError) -> str:
    """The first provider's plain-language failure (never raw exception text)."""
    for attempt in error.attempts:
        failure = layer.router.last_failure.get(attempt.provider)
        if failure:
            return failure.message
    return "No provider answered"


def _source(layer: ProviderLayer, provider_id: str) -> str:
    provider = layer.registry.get(provider_id)
    return type(provider).display_name if provider else provider_id


def sync_universe(
    layer: ProviderLayer, storage: Storage, then: Callable[[], Awaitable[object]] | None = None
) -> JobDefinition:
    """Companies and listings from the provider, plus the repo's core ETFs and S&P 500
    membership; `then` runs after a successful sync (classification)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Fetching the company list")
        try:
            routed = await layer.router.call(
                Capability.REFERENCE_UNIVERSE,
                UniverseRequest(security_types=["common", "adr"]),
                use_cache=False,
            )
        except MissingCapabilityError:
            await handle.skip("No provider offers a company list")
            return ""
        except AllProvidersFailedError as error:
            await handle.fail(_failure(layer, error))
            return ""
        # The demo dataset is a closed world: real ETFs would have no demo prices.
        etfs = core_etfs() if routed.provider != "demo" else ()
        refs: list[SecurityRef] = with_core_etfs(routed.data, etfs)
        await handle.progress(0, len(refs), f"Matching {len(refs):,} listings")
        existing = await asyncio.to_thread(load_existing, storage.duck)
        plan = plan_universe(existing, refs)
        today = datetime.now(ET).date()
        await asyncio.to_thread(apply_plan, storage.duck, plan, today)
        current, active, seen = await asyncio.to_thread(load_index_state, storage.duck, SP500)
        index = plan_index(sp500(), current=current, active=active, seen_before=seen, today=today)
        await asyncio.to_thread(apply_lists, storage.duck, SP500, index, etfs, today)
        handle.info.unit = "listings"
        if then is not None:
            await then()
        members = f"{index.members - len(index.unmatched):,} S&P 500 members"
        if index.unmatched and routed.provider != "demo":  # demo only has 50 companies
            members += f" ({len(index.unmatched):,} not found)"
        return (
            f"{plan.summary(len(plan.issuers))} · {members}"
            f" · from {_source(layer, routed.provider)}"
        )

    return JobDefinition(
        "sync_universe",
        "Universe",
        "universe",
        run,
        bootstrap=True,
        schedule="0 6 * * *",
    )


BATCH = 50
"""Profiles written per database round trip."""
MAX_BUDGET_WAIT = timedelta(seconds=60)
MAX_PRICES_WAIT = timedelta(minutes=61)
"""The evening prices job may wait out hourly limits (Tiingo free: 50 calls/hour)."""
"""Longer than this until a provider has budget again → stop; the next run continues."""
MAX_FAILURES = 10
"""Give up after this many lookups failed for reasons other than budget."""


def classify_issuers(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """Sector and industry per company (MD-13): see `cerno.jobs.classify`."""

    async def run(handle: JobHandle) -> str:
        tax = taxonomy()
        await handle.start(message="Applying the taxonomy")
        issuers = await asyncio.to_thread(classify.load_for_reclassify, storage.duck)
        reclassified = await asyncio.to_thread(
            classify.write_classes, storage.duck, classify.reclassify(tax, issuers)
        )
        if not any(layer.registry.get(p) for p in classify.SIC_PROVIDERS):
            await handle.skip("No provider offers SIC codes; add SEC EDGAR (free)")
            return ""
        now = datetime.now(UTC)
        watched = await asyncio.to_thread(watched_symbols, storage)
        todo, due = await asyncio.to_thread(classify.pending, storage.duck, now, watched=watched)
        handle.info.unit = "companies"
        await handle.progress(0, len(todo), f"Looking up {len(todo):,} companies")

        found: list[classify.Profiled] = []
        missing: list[str] = []
        looked_up = failed = 0
        stopped = ""

        async def flush() -> None:
            if found:
                await asyncio.to_thread(classify.write_profiles, storage.duck, found[:], tax, now)
            await asyncio.to_thread(classify.mark_profiled, storage.duck, missing[:], None, now)
            found.clear()
            missing.clear()

        for item in todo:
            outcome = await _lookup(layer, item)
            if isinstance(outcome, classify.Profiled):
                found.append(outcome)
            elif outcome == "missing":
                missing.append(item.issuer_id)
            elif outcome == "budget":
                stopped = "request budget used up; continues on the next run"
            elif outcome == "unavailable":
                stopped = "no provider offers SIC codes"
            else:
                failed += 1
                if failed >= MAX_FAILURES:
                    stopped = outcome
            if stopped:
                break
            looked_up += 1
            await handle.advance()
            if looked_up % BATCH == 0:
                await flush()
        await flush()

        parts = [f"{looked_up:,} companies looked up"]
        if reclassified:
            parts.append(f"{reclassified:,} reclassified")
        if failed:
            parts.append(f"{failed:,} failed")
        if due - looked_up > 0:
            parts.append(f"{due - looked_up:,} left for later runs")
        if stopped:
            parts.append(f"stopped: {stopped}")
        return " · ".join(parts)

    return JobDefinition(
        "classify_issuers",
        "Sectors & industries",
        "classification",
        run,
        schedule="30 6 * * *",
    )


async def _lookup(layer: ProviderLayer, item: classify.Pending) -> classify.Profiled | str:
    """One profile, waiting out short budget pauses. Returns the profile, or "missing",
    "budget", "unavailable", or a plain-language failure message."""
    while True:
        try:
            routed = await layer.router.call(
                Capability.REFERENCE_PROFILE,
                SymbolRequest(symbol=item.ticker),
                providers=classify.SIC_PROVIDERS,
            )
        except NotFoundError:
            return "missing"
        except MissingCapabilityError:
            return "unavailable"
        except AllProvidersFailedError as error:
            wait = layer.router.budget_wait(error)
            if wait is None:
                return _failure(layer, error)
            if wait > MAX_BUDGET_WAIT:
                return "budget"
            await asyncio.sleep(wait.total_seconds() + 0.05)
            continue
        profile: Profile = routed.data
        return classify.Profiled.of(item.issuer_id, profile, routed.provider)


def _live_universe(layer: ProviderLayer) -> bool:
    """A real (non-demo) provider supplies the company list."""
    return any(
        Capability.REFERENCE_UNIVERSE in type(p).capabilities
        for pid, p in layer.registry.instances.items()
        if pid != "demo"
    )


def identify_securities(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """FIGI and security type (ADR, ETF…) per listing (MD-10, MD-14): `cerno.jobs.identify`."""

    async def run(handle: JobHandle) -> str:
        if not any(layer.registry.get(p) for p in identify.PROVIDERS):
            await handle.skip("No provider offers FIGIs; enable OpenFIGI (free, no key)")
            return ""
        if not _live_universe(layer):
            # Demo listings are a closed, offline world: nothing to send anywhere.
            await handle.skip("Demo data only; runs once a real company list is synced")
            return ""
        now = datetime.now(UTC)
        watched = await asyncio.to_thread(watched_symbols, storage)
        todo, due = await asyncio.to_thread(identify.pending, storage.duck, now, watched=watched)
        handle.info.unit = "listings"
        await handle.progress(0, len(todo), f"Looking up {len(todo):,} listings")

        found: list[identify.Identified] = []
        missing: list[str] = []
        checked = adrs = failed = 0
        provider = identify.PROVIDERS[0]
        stopped = ""
        for start in range(0, len(todo), identify.BATCH):
            batch = todo[start : start + identify.BATCH]
            outcome = await _identify(layer, [b.ticker for b in batch])
            if isinstance(outcome, tuple):
                provider, answers = outcome
                by_symbol = {a.symbol: a for a in answers}
                for item in batch:
                    a = by_symbol.get(item.ticker)
                    if a is None:
                        missing.append(item.security_id)
                        continue
                    adrs += a.security_type == "adr"
                    found.append(
                        identify.Identified(
                            item.security_id, a.figi, a.share_class_figi, a.security_type
                        )
                    )
            elif outcome == "budget":
                stopped = "request budget used up; continues on the next run"
            elif outcome == "unavailable":
                stopped = "no provider offers FIGIs"
            else:
                failed += len(batch)
                if failed >= MAX_FAILURES * identify.BATCH:
                    stopped = outcome
            if stopped:
                break
            checked += len(batch)
            await handle.progress(checked, len(todo))
            if len(found) + len(missing) >= BATCH * 4:
                await asyncio.to_thread(
                    identify.write_identifiers, storage.duck, found[:], missing[:], provider, now
                )
                found.clear()
                missing.clear()
        await asyncio.to_thread(
            identify.write_identifiers, storage.duck, found, missing, provider, now
        )

        parts = [f"{checked:,} listings checked"]
        if adrs:
            parts.append(f"{adrs:,} ADR{'' if adrs == 1 else 's'}")
        if failed:
            parts.append(f"{failed:,} failed")
        if due - checked > 0:
            parts.append(f"{due - checked:,} left for later runs")
        if stopped:
            parts.append(f"stopped: {stopped}")
        return " · ".join(parts)

    return JobDefinition(
        "identify_securities",
        "FIGIs & security types",
        "universe",
        run,
        schedule="45 6 * * *",
    )


async def _identify(
    layer: ProviderLayer, symbols: list[str]
) -> tuple[str, list[SecurityIdentifiers]] | str:
    """One batch, waiting out short budget pauses. Returns (provider, answers), or
    "budget", "unavailable", or a plain-language failure message."""
    while True:
        try:
            routed = await layer.router.call(
                Capability.REFERENCE_IDENTIFIERS,
                IdentifiersRequest(symbols=symbols),
                providers=identify.PROVIDERS,
                use_cache=False,
            )
        except MissingCapabilityError:
            return "unavailable"
        except AllProvidersFailedError as error:
            wait = layer.router.budget_wait(error)
            if wait is None:
                return _failure(layer, error)
            if wait > MAX_BUDGET_WAIT:
                return "budget"
            await asyncio.sleep(wait.total_seconds() + 0.05)
            continue
        return routed.provider, list(routed.data)


def sync_fundamentals(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """Statements and share counts for tracked companies: `cerno.jobs.fundamentals`."""

    async def run(handle: JobHandle) -> str:
        if not any(layer.registry.get(p) for p in fundamentals.PROVIDERS):
            await handle.skip("No provider offers XBRL facts; add SEC EDGAR (free)")
            return ""
        now = datetime.now(UTC)
        watched = await asyncio.to_thread(watched_symbols, storage)
        todo, due = await asyncio.to_thread(
            fundamentals.pending, storage.duck, now, watched=watched
        )
        handle.info.unit = "companies"
        await handle.progress(0, len(todo), f"Fetching statements for {len(todo):,} companies")
        fetched = values = failed = 0
        stopped = ""
        for company in todo:
            while True:
                try:
                    result = await fundamentals.fetch_one(layer, storage.duck, company, now)
                except MissingCapabilityError:
                    stopped = "no provider offers XBRL facts"
                except AllProvidersFailedError as error:
                    wait = layer.router.budget_wait(error)
                    if wait is not None and wait <= MAX_BUDGET_WAIT:
                        await asyncio.sleep(wait.total_seconds() + 0.05)
                        continue
                    if wait is not None:
                        stopped = "request budget used up; continues on the next run"
                    else:
                        failed += 1
                        if failed >= MAX_FAILURES:
                            stopped = _failure(layer, error)
                        result = None
                break
            if stopped:
                break
            fetched += 1
            if result is not None:
                values += result[1]
            await handle.advance()

        parts = [
            f"{fetched:,} compan{'y' if fetched == 1 else 'ies'} updated",
            f"{values:,} value{'' if values == 1 else 's'}",
        ]
        if failed:
            parts.append(f"{failed:,} failed")
        if due - fetched > 0:
            parts.append(f"{due - fetched:,} left for later runs")
        if stopped:
            parts.append(f"stopped: {stopped}")
        elif filled := await _fill_gaps(layer, storage, now, watched):
            parts.append(filled)
        return " · ".join(parts)

    return JobDefinition(
        "sync_fundamentals",
        "Fundamentals",
        "fundamentals",
        run,
        schedule="0 7 * * *",
    )


async def _fill_gaps(
    layer: ProviderLayer, storage: Storage, now: datetime, watched: list[str]
) -> str:
    """Gap-filling statements for watched companies (MD-41), within the overlay provider's
    budget; "" when there's nothing to do or no overlay provider."""
    if not any(layer.registry.get(p) for p in fundamentals.OVERLAY_PROVIDERS):
        return ""
    todo = await asyncio.to_thread(fundamentals.overlay_pending, storage.duck, now, watched)
    sources: dict[str, int] = {}
    for company in todo:
        try:
            stored = await fundamentals.overlay_one(layer, storage.duck, company, now)
        except (AllProvidersFailedError, MissingCapabilityError):
            break  # budget used up or provider down: the rest waits for the next run
        for provider in stored:
            sources[provider] = sources.get(provider, 0) + 1
    return " · ".join(
        f"{n:,} watched compan{'y' if n == 1 else 'ies'} filled in from {_source(layer, p)}"
        for p, n in sources.items()
    )


def _plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def watch_filings(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """New 10-Ks/10-Qs from SEC's latest-filings feed refresh statements: `cerno.jobs.filings`."""

    async def run(handle: JobHandle) -> str:
        if not any(layer.registry.get(p) for p in filings.PROVIDERS):
            await handle.skip("No provider offers a filings feed; add SEC EDGAR (free)")
            return ""
        now = datetime.now(UTC)
        since = await asyncio.to_thread(filings.since, storage.duck)
        try:
            routed = await layer.router.call(
                Capability.FILINGS_LATEST,
                LatestFilingsRequest(
                    forms=list(filings.FORMS), since=since, limit=filings.FEED_LIMIT
                ),
                providers=filings.PROVIDERS,
                use_cache=False,
            )
            seen: list[LatestFiling] = routed.data
        except NotFoundError:
            seen = []
        except AllProvidersFailedError as error:
            await handle.fail(_failure(layer, error))
            return ""
        changed = await asyncio.to_thread(filings.record, storage.duck, seen)

        watched = await asyncio.to_thread(watched_symbols, storage)
        todo, due = await asyncio.to_thread(
            fundamentals.pending,
            storage.duck,
            now,
            watched=watched,
            limit=filings.REFRESH_PER_RUN,
            reports_only=True,
        )
        handle.info.unit = "companies"
        await handle.progress(0, len(todo), f"Refreshing {len(todo):,} companies with new reports")
        refreshed = 0
        stopped = ""
        for company in todo:
            try:
                await fundamentals.fetch_one(layer, storage.duck, company, now)
            except MissingCapabilityError:
                stopped = "no provider offers XBRL facts"
            except AllProvidersFailedError as error:
                stopped = _failure(layer, error)
            if stopped:
                break
            refreshed += 1
            await handle.advance()

        parts = [
            _plural(len(seen), "report filed", "reports filed")
            + (f" · {_plural(len(changed), 'known company', 'known companies')}" if seen else "")
        ]
        if todo:
            parts.append(f"{_plural(refreshed, 'company', 'companies')} refreshed")
        if due - refreshed > 0 and not stopped:
            parts.append(f"{due - refreshed:,} left for the next run")
        if stopped:
            parts.append(f"stopped: {stopped}")
        return " · ".join(parts)

    return JobDefinition(
        "watch_filings",
        "Filing watcher",
        None,
        run,
        schedule="*/10 * * * *",
        retries=0,  # the next run is 10 minutes away anyway
    )


async def _within_budget[T](
    layer: ProviderLayer,
    call: Callable[[], Awaitable[T]],
    max_wait: timedelta = MAX_BUDGET_WAIT,
    on_wait: Callable[[timedelta], Awaitable[None]] | None = None,
) -> T:
    """Run `call`, waiting out budget windows up to `max_wait`; longer waits and other
    failures propagate."""
    while True:
        try:
            return await call()
        except AllProvidersFailedError as error:
            wait = layer.router.budget_wait(error)
            if wait is None or wait > max_wait:
                raise
            if on_wait is not None:
                await on_wait(wait)
            await asyncio.sleep(wait.total_seconds() + 0.05)


def sync_bars_daily(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """Daily prices for tracked securities, then their history: `cerno.jobs.bars`."""

    async def run(handle: JobHandle) -> str:
        if not layer.router.chain(Capability.BARS_DAILY):
            await handle.skip("No provider offers daily prices; add Tiingo or Polygon (free)")
            return ""
        now = datetime.now(UTC)
        watched = await asyncio.to_thread(watched_symbols, storage)
        todo = (await asyncio.to_thread(bars.tracked, storage.duck, watched))[: bars.MAX_PER_RUN]
        handle.info.unit = "securities"
        await handle.progress(0, len(todo), f"Updating prices for {len(todo):,} securities")
        updated = rows = failed = backfilled = 0
        stopped = ""

        async def waiting(wait: timedelta) -> None:
            minutes = max(1, round(wait.total_seconds() / 60))
            await handle.advance(0, f"Provider's hourly limit reached; continuing in {minutes} min")

        for listing in todo:
            try:
                got = await _within_budget(
                    layer,
                    lambda item=listing: bars.fetch_recent(  # type: ignore[misc]
                        layer, storage.duck, item, now, background=True
                    ),
                    MAX_PRICES_WAIT,
                    waiting,
                )
                if got is not None:
                    updated += 1
                    rows += got[1]
            except bars.NoHeadroomError:
                stopped = "the rest of today's budget is kept for opening tickers"
                break
            except MissingCapabilityError:
                stopped = "no provider offers daily prices"
                break
            except AllProvidersFailedError as error:
                failed += 1
                if failed >= MAX_FAILURES:
                    stopped = _failure(layer, error)
                    break
            await handle.advance()

        if not stopped:
            await handle.progress(0, len(todo), "Backfilling history")
            for listing in todo:
                try:
                    more = 0
                    while not (
                        await asyncio.to_thread(bar_state, storage.duck, listing.security_id)
                    ).complete:
                        n = await _within_budget(
                            layer,
                            lambda item=listing: bars.backfill_one(  # type: ignore[misc]
                                layer, storage.duck, item, now
                            ),
                            MAX_PRICES_WAIT,
                            waiting,
                        )
                        more += n
                        if not n:
                            break  # no stored bars to extend, or the provider had no more
                    if more:
                        backfilled += 1
                        rows += more
                except bars.NoHeadroomError:
                    stopped = "history continues tomorrow (budget kept for opening tickers)"
                    break
                except (AllProvidersFailedError, MissingCapabilityError):
                    failed += 1
                    if failed >= MAX_FAILURES:
                        stopped = "too many failures; continues tomorrow"
                        break
                await handle.advance()

        parts = [
            f"{_plural(updated, 'security', 'securities')} updated",
            _plural(rows, "bar", "bars"),
        ]
        if backfilled:
            parts.append(f"history extended for {_plural(backfilled, 'security', 'securities')}")
        if failed:
            parts.append(f"{failed:,} failed")
        if stopped:
            parts.append(f"stopped: {stopped}")
        return " · ".join(parts)

    return JobDefinition(
        "sync_bars_daily",
        "Daily prices",
        "prices",
        run,
        schedule="30 17 * * 1-5",
    )


def sync_bars_intraday(
    layer: ProviderLayer, storage: Storage, days: int = intraday.DEFAULT_DAYS
) -> JobDefinition:
    """1-minute bars for watched symbols, the rolling window, pruning: `cerno.jobs.intraday`."""

    async def run(handle: JobHandle) -> str:
        if not layer.router.chain(Capability.BARS_INTRADAY):
            await handle.skip("No provider offers intraday prices; add Alpaca or Tiingo (free)")
            return ""
        if not intraday.stored_source(layer):
            await handle.skip(
                "Demo replays a simulated session; minutes are kept once Alpaca or Tiingo is added"
            )
            return ""
        now = datetime.now(UTC)
        watched = await asyncio.to_thread(watched_symbols, storage)
        todo = await asyncio.to_thread(intraday.listings, storage.duck, watched)
        handle.info.unit = "symbols"
        await handle.progress(0, len(todo), f"Updating minutes for {len(todo):,} watched symbols")

        async def waiting(wait: timedelta) -> None:
            minutes = max(1, round(wait.total_seconds() / 60))
            await handle.advance(0, f"Provider's hourly limit reached; continuing in {minutes} min")

        rows = failed = 0
        stopped = ""
        for listing in todo:
            try:
                got = await _within_budget(
                    layer,
                    lambda item=listing: intraday.fetch_recent(  # type: ignore[misc]
                        layer, storage.duck, item, now, days, background=True
                    ),
                    MAX_PRICES_WAIT,
                    waiting,
                )
                rows += got[1] if got else 0
                while (
                    n := await _within_budget(
                        layer,
                        lambda item=listing: intraday.backfill_one(  # type: ignore[misc]
                            layer, storage.duck, item, now, days
                        ),
                        MAX_PRICES_WAIT,
                        waiting,
                    )
                ) is not None:
                    rows += n
            except bars.NoHeadroomError:
                stopped = "the rest of today's budget is kept for opening tickers"
                break
            except MissingCapabilityError:
                stopped = "no provider offers intraday prices"
                break
            except AllProvidersFailedError as error:
                failed += 1
                if failed >= MAX_FAILURES:
                    stopped = _failure(layer, error)
                    break
            await handle.advance()
        pruned = await asyncio.to_thread(prune_minutes, storage.duck, now - timedelta(days=days))
        if not todo and not pruned:
            return "No watched symbols yet; tickers you open keep their minutes too"
        parts = [f"{_plural(len(todo), 'watched symbol', 'watched symbols')}",
                 f"{_plural(rows, 'minute', 'minutes')} added"]  # fmt: skip
        if pruned:
            parts.append(f"{pruned:,} older than {days} days removed")
        if failed:
            parts.append(f"{failed:,} failed")
        if stopped:
            parts.append(f"stopped: {stopped}")
        return " · ".join(parts)

    return JobDefinition(
        "sync_bars_intraday",
        "Intraday prices",
        "intraday",
        run,
        schedule="20 16 * * 1-5",
    )


F13_QUARTERS = 2
"""Quarterly 13F data sets kept (~100 MB download each): this quarter and the one before,
enough for quarter-over-quarter changes (EQ-70)."""
F13_MAP_PER_RUN = 3_000
"""CUSIPs looked up per run: ~12 minutes at OpenFIGI's keyless 25 calls/min × 10."""
F13_MAP_BATCH = 10
F13_MAX_WAIT = timedelta(seconds=61)


def sync_13f(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """Opt-in (EQ-70): load SEC's newest quarterly 13F data sets and map their CUSIPs to
    securities through OpenFIGI. Off by default; Settings → Jobs turns it on."""

    async def run(handle: JobHandle) -> str:
        if not layer.registry.supporting(Capability.OWNERSHIP_13F_DATASETS):
            await handle.skip("No provider offers 13F data sets; add SEC EDGAR (free)")
            return ""
        try:
            listed: list[Form13FDataset] = (
                await layer.router.call(
                    Capability.OWNERSHIP_13F_DATASETS,
                    Form13FDatasetsRequest(limit=F13_QUARTERS),
                    use_cache=False,
                )
            ).data
        except NotFoundError:
            listed = []
        except AllProvidersFailedError as error:
            await handle.fail(_failure(layer, error))
            return ""
        keep = [d.id for d in listed]
        await asyncio.to_thread(f13.link, storage.duck)  # securities added since the last run
        have = {d.id for d in await asyncio.to_thread(f13.loaded, storage.duck)}
        parts: list[str] = []
        handle.info.unit = "positions"
        for dataset in (d for d in listed if d.id not in have):
            await handle.progress(0, None, f"Downloading {dataset.label} from SEC")
            await asyncio.to_thread(f13.begin, storage.duck, dataset.id)
            written = 0
            try:
                provider, stream = await layer.router.stream(
                    Capability.OWNERSHIP_13F_HOLDINGS,
                    Form13FHoldingsRequest(dataset_id=dataset.id),
                )
                try:
                    async for batch in stream:
                        assert isinstance(batch, Form13FBatch)
                        written += await asyncio.to_thread(
                            f13.write_batch, storage.duck, dataset.id, batch
                        )
                        await handle.progress(
                            written, None, f"Loading {dataset.label}: {written:,} positions"
                        )
                finally:
                    await stream.aclose()  # type: ignore[attr-defined]
            except (MissingCapabilityError, ProviderError) as error:
                await asyncio.to_thread(f13.begin, storage.duck, dataset.id)  # no half sets
                await handle.fail(f"Couldn't load {dataset.label}: {error}")
                return ""
            await asyncio.to_thread(
                f13.finish, storage.duck, dataset, provider.id, datetime.now(UTC), keep=keep
            )
            parts.append(f"{dataset.label}: {written:,} positions")
        if not parts:
            parts.append("13F data sets up to date")

        parts.append(await _map_cusips(layer, storage, handle))
        return " · ".join(p for p in parts if p)

    return JobDefinition(
        "sync_13f",
        "13F institutional holders",
        "institutions",
        run,
        schedule="0 8 * * 1",  # Mondays; SEC posts a new quarter in Mar, Jun, Sep and Dec
        enabled_by_default=False,
        note=(
            "Optional: downloads SEC's quarterly 13F data (about 100 MB per quarter, two kept) "
            "for institutional holders on the Ownership tab."
        ),
    )


async def _map_cusips(layer: ProviderLayer, storage: Storage, handle: JobHandle) -> str:
    """Look up unmapped CUSIPs, most valuable first, within OpenFIGI's budget."""
    if not layer.registry.supporting(Capability.REFERENCE_CUSIP):
        return "CUSIPs not mapped: no provider offers CUSIP lookups (OpenFIGI is free)"
    now = datetime.now(UTC)
    todo, due = await asyncio.to_thread(f13.pending, storage.duck, now, F13_MAP_PER_RUN)
    if not todo:
        return ""
    handle.info.unit = "CUSIPs"
    await handle.progress(0, len(todo), f"Matching {len(todo):,} CUSIPs to tickers")
    linked = found = done = 0
    stopped = ""
    for start in range(0, len(todo), F13_MAP_BATCH):
        chunk = todo[start : start + F13_MAP_BATCH]
        try:
            routed = await _within_budget(
                layer,
                lambda chunk=chunk: layer.router.call(  # type: ignore[misc]
                    Capability.REFERENCE_CUSIP, CusipRequest(cusips=chunk)
                ),
                F13_MAX_WAIT,
            )
            matches: list[CusipMatch] = routed.data
            provider = routed.provider
        except NotFoundError:
            matches, provider = [], "openfigi"
        except AllProvidersFailedError as error:
            stopped = (
                "lookup budget used up; continues on the next run"
                if layer.router.budget_wait(error) is not None
                else _failure(layer, error)
            )
            break
        found += len({m.cusip for m in matches if m.security_type in f13.MAP_TYPES})
        linked += await asyncio.to_thread(
            f13.record_matches, storage.duck, chunk, matches, provider, datetime.now(UTC)
        )
        done += len(chunk)
        await handle.progress(done, len(todo))
    parts = (
        [f"{found:,} of {done:,} CUSIPs matched to US tickers ({linked:,} in your universe)"]
        if done
        else []
    )
    if due - done > 0:
        parts.append(f"{due - done:,} left for later runs")
    if stopped:
        parts.append(f"CUSIP matching stopped: {stopped}")
    return " · ".join(parts)


def sync_news(layer: ProviderLayer, storage: Storage) -> JobDefinition:
    """News headlines for tracked symbols from all configured providers (P2-01)."""

    _last_run: list[datetime] = []

    async def run(handle: JobHandle) -> str:
        if not layer.router.chain(Capability.NEWS_HEADLINES):
            await handle.skip("No news provider configured; add Finnhub or FMP (free keys)")
            return ""
        await handle.start(message="Fetching news")
        since = _last_run[0] if _last_run else None
        fetched, stored = await news.fetch_news(layer, storage, since)
        social = await news.fetch_social(layer, storage, since)
        now = datetime.now(UTC)
        if _last_run:
            _last_run[0] = now
        else:
            _last_run.append(now)
        parts = [f"{fetched:,} headlines fetched", f"{stored:,} new"]
        if social:
            parts.append(f"{social:,} social posts")
        return " · ".join(parts)

    return JobDefinition(
        "sync_news",
        "News & social",
        None,
        run,
        schedule="*/5 * * * *",
        retries=0,
    )


def compute_factors(storage: Storage) -> JobDefinition:
    """Nightly factor computation: momentum, low-vol, size, value, quality, growth (P2-03)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Computing factor scores")
        n = await factor.compute_factor_scores(storage)
        if n == 0:
            await handle.skip("No price data yet; runs once daily prices are synced")
            return ""
        return f"{n:,} factor score{'s' if n != 1 else ''} written"

    return JobDefinition(
        "compute_factors",
        "Factor scores",
        None,
        run,
        schedule="0 20 * * 1-5",  # 8 PM ET Mon-Fri, after market close + data delivery
        retries=0,
    )


def backfill_factors(storage: Storage) -> JobDefinition:
    """One-time backfill: compute factor scores for all historical bar dates."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Scanning bar history…")
        total_rows = 0
        async for done, total, as_of in factor.backfill_factor_scores(storage):
            total_rows += 0  # rows counted inside generator; we just track progress
            await handle.progress(
                done,
                total,
                message=f"Computing {as_of} ({done}/{total} dates)",
            )
        # Re-tally by running today's scores one more time and returning summary
        with storage.duck.cursor() as cur:
            total_rows = cur.execute("SELECT COUNT(*) FROM factor_score").fetchone()[0]
        return f"{total_rows:,} factor score rows now in database"

    return JobDefinition(
        "backfill_factors",
        "Backfill factor scores",
        None,
        run,
        schedule=None,  # manual only
        retries=0,
    )


def compute_breadth(storage: Storage) -> JobDefinition:
    """Nightly market breadth: % above 50/200 DMA, A/D line, McClellan oscillator (P2-04)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Computing market breadth")
        await market.run_compute_breadth(storage)
        return "breadth snapshot stored"

    return JobDefinition(
        "compute_breadth",
        "Market breadth",
        None,
        run,
        schedule="30 20 * * 1-5",  # after compute_factors
        retries=0,
    )


def compute_factor_returns(storage: Storage) -> JobDefinition:
    """Nightly long-short factor return computation from factor scores (P2-04, SM-30)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Computing factor L/S returns")
        await market.run_compute_factor_returns(storage)
        return "factor returns stored"

    return JobDefinition(
        "compute_factor_returns",
        "Factor L/S returns",
        None,
        run,
        schedule="45 20 * * 1-5",  # after compute_breadth
        retries=0,
    )


def refresh_screener(storage: Storage) -> JobDefinition:
    """Nightly rebuild of the wide screen_row table (P2-05, SC-6)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Refreshing screener table")
        result = await screener.run_refresh_screener(storage)
        return result

    return JobDefinition(
        "refresh_screener",
        "Screener refresh",
        None,
        run,
        schedule="0 21 * * 1-5",  # after factor scores (20:30) and factor returns (20:45)
        retries=0,
    )


def ingest_graph(storage: Storage) -> JobDefinition:
    """Load data/graph dataset into DuckDB (P2-07, RG-1)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Ingesting graph dataset")
        return await graph_job.run_ingest_graph(storage)

    return JobDefinition(
        "ingest_graph",
        "Graph dataset ingest",
        None,
        run,
        schedule=None,  # manual / on startup via first-run check
        retries=0,
    )


def compose_graph(storage: Storage) -> JobDefinition:
    """Build the supply-chain graph from portfolio/watchlist/screener tickers (RG-1..RG-5)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Composing graph from seed tickers")
        return await graph_compose.run_compose_graph(storage)

    return JobDefinition(
        "compose_graph",
        "Compose graph",
        None,
        run,
        schedule=None,  # manual / triggered after portfolio/watchlist changes
        retries=0,
    )


def compute_graph_exposure(storage: Storage) -> JobDefinition:
    """Precompute tier-2/3 exposure for all graph entities (P3-03, RG-5..RG-9)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Computing graph exposure")
        return await graph_job.run_compute_graph_exposure(storage)

    return JobDefinition(
        "compute_graph_exposure",
        "Graph exposure precompute",
        None,
        run,
        schedule="0 21 * * 1-5",  # after graph ingest; runs nightly
        retries=0,
    )


def evaluate_alerts(storage: Storage) -> JobDefinition:
    """Evaluate all enabled alert rules after the screener refresh (P2-06, AL-5)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Evaluating alert rules")
        result = await alerts.run_evaluate_alerts(storage)
        return result

    return JobDefinition(
        "evaluate_alerts",
        "Alert evaluation",
        None,
        run,
        schedule="15 21 * * 1-5",  # 15 min after screener refresh (21:00)
        retries=0,
    )


def enrich_docs(storage: Storage) -> JobDefinition:
    """Lexicon-tier enrichment of unenriched news documents (P2-02, NS-2/3)."""

    async def run(handle: JobHandle) -> str:
        await handle.start(message="Enriching documents")
        n = await enrich.enrich_new_docs(storage)
        if n == 0:
            await handle.skip("No new documents to enrich")
            return ""
        return f"{n:,} document{'s' if n != 1 else ''} enriched"

    return JobDefinition(
        "enrich_docs",
        "Lexicon enrichment",
        None,
        run,
        schedule="*/10 * * * *",
        retries=0,
    )


def register_builtin_jobs(
    tracker: JobTracker,
    layer: ProviderLayer,
    storage: Storage,
    *,
    intraday_days: int = intraday.DEFAULT_DAYS,
) -> None:
    classification = classify_issuers(layer, storage)

    identification = identify_securities(layer, storage)
    statements = sync_fundamentals(layer, storage)
    prices = sync_bars_daily(layer, storage)

    async def then_enrich() -> None:
        # First sync (setup wizard): run follow-ups now instead of waiting for 06:30.
        for job in (classification, identification, statements, prices):
            if tracker.latest(job.kind) is None:
                await tracker.launch(job)

    breadth_job = compute_breadth(storage)
    factor_ret_job = compute_factor_returns(storage)
    screener_job = refresh_screener(storage)
    _chain_tasks: set[asyncio.Task[object]] = set()

    def _on_factors_succeeded(info: JobInfo) -> None:
        """After compute_factors succeeds, chain breadth, factor L/S returns, and screener."""
        if info.kind != "compute_factors" or info.state is not JobState.SUCCEEDED:
            return
        loop = asyncio.get_event_loop()
        for defn in (breadth_job, factor_ret_job, screener_job):
            if tracker.latest(defn.kind) is None:
                t: asyncio.Task[object] = loop.create_task(tracker.launch(defn))
                _chain_tasks.add(t)
                t.add_done_callback(_chain_tasks.discard)

    tracker.register(sync_universe(layer, storage, then=then_enrich))
    tracker.register(classification)
    tracker.register(identification)
    tracker.register(statements)
    tracker.register(prices)
    tracker.register(sync_bars_intraday(layer, storage, intraday_days))
    tracker.register(watch_filings(layer, storage))
    tracker.register(sync_13f(layer, storage))
    tracker.register(sync_news(layer, storage))
    tracker.register(enrich_docs(storage))
    tracker.register(compute_factors(storage))
    tracker.register(backfill_factors(storage))
    tracker.register(breadth_job)
    tracker.register(factor_ret_job)
    tracker.register(screener_job)
    tracker.register(evaluate_alerts(storage))
    tracker.register(ingest_graph(storage))
    tracker.register(compose_graph(storage))
    tracker.register(compute_graph_exposure(storage))
    tracker.listen(_on_factors_succeeded)
