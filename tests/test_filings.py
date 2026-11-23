# SPDX-License-Identifier: AGPL-3.0-or-later
"""EDGAR filing watcher (P1-03d): the latest-filings feed, report stamps and refreshes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from cerno.jobs import builtin, filings, fundamentals
from cerno.plugin_sdk import Capability
from cerno.plugin_sdk.schemas import LatestFiling, LatestFilingsRequest, SymbolRequest
from cerno.providers.builtin.sec_edgar import SecEdgarConfig, SecEdgarProvider, parse
from cerno.providers.builtin.sec_edgar.provider import FEED_PAGE
from cerno.providers.router import AllProvidersFailedError, Attempt, Outcome
from cerno.storage import Storage
from cerno.storage.duck import DuckDB
from tests.test_fundamentals import (
    FY23,
    NOW,
    fact,
    seed_universe,
    standardize,
    storage,  # noqa: F401 - fixture
)

AAPL = "iss_0000320193"
MSFT = "iss_0000789019"
ZZZ = "iss_0000000001"
UA = "cerno-tests fixtures@cerno.invalid"


def entry(form: str, name: str, cik: str, accn: str, at: str, role: str = "Filer") -> str:
    folder = accn.replace("-", "")
    return f"""<entry>
<title>{form} - {name} ({cik.zfill(10)}) ({role})</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/{int(cik)}/{folder}/{accn}-index.htm"/>
<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; {at[:10]} &lt;b&gt;AccNo:&lt;/b&gt; {accn}</summary>
<updated>{at}</updated>
<category scheme="https://www.sec.gov/" label="form type" term="{form}"/>
<id>urn:tag:sec.gov,2008:accession-number={accn}</id>
</entry>"""


def feed(*entries: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="ISO-8859-1" ?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom"><title>Latest Filings</title>'
        + "".join(entries)
        + "</feed>"
    ).encode("latin-1")


# --- feed parsing ------------------------------------------------------------------------


def test_current_feed_reads_entries_and_skips_other_parties() -> None:
    body = feed(
        entry("10-Q", "Apple Inc.", "320193", "0000320193-26-000010", "2026-11-23T16:31:09-05:00"),
        entry("10-K/A", "Société X", "42", "0000000042-26-000001", "2026-11-23T09:00:00-05:00"),
        entry("SC 13D", "Some Fund", "77", "0000000077-26-000001", "2026-11-23T08:00:00-05:00",
              role="Filed by"),
        "<entry><title>garbage</title></entry>",
    )  # fmt: skip
    found = parse.current_feed(body)
    assert [(f.form, f.cik, f.company) for f in found] == [
        ("10-Q", "320193", "Apple Inc."),
        ("10-K/A", "42", "Société X"),
    ]
    apple = found[0]
    assert apple.accession == "0000320193-26-000010"
    assert apple.filed_at == datetime(2026, 11, 23, 21, 31, 9, tzinfo=UTC)
    assert apple.url.endswith("/320193/000032019326000010/0000320193-26-000010-index.htm")


# --- provider: prefix queries, paging, exact forms ----------------------------------------


async def test_filings_latest_pages_until_since_and_filters_forms() -> None:
    calls: list[dict[str, list[str]]] = []
    start = datetime(2026, 11, 23, 15, tzinfo=UTC)

    def page(offset: int) -> bytes:
        # A full page of 10-Ks one minute apart, newest first, then a 10-KT.
        items = [
            entry("10-K", f"Co {i}", str(1000 + i), f"0000001000-26-{i:06d}",
                  (start - timedelta(minutes=i)).isoformat())
            for i in range(offset, offset + FEED_PAGE)
        ]  # fmt: skip
        return feed(*items)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["User-Agent"] == UA
        query = parse_qs(urlsplit(str(request.url)).query, keep_blank_values=True)
        calls.append(query)
        if query["type"] == ["10-K"]:
            return httpx.Response(200, content=page(int(query["start"][0])))
        return httpx.Response(200, content=feed())

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = SecEdgarProvider(SecEdgarConfig(user_agent=UA), _ctx(http))
    since = start - timedelta(minutes=150)
    got = await provider.filings_latest(
        LatestFilingsRequest(forms=["10-K/A", "10-K", "10-Q"], since=since)
    )
    # "10-K" covers 10-K/A (SEC matches by prefix): two form queries, not three.
    assert sorted({q["type"][0] for q in calls}) == ["10-K", "10-Q"]
    # The second 10-K page reaches back past `since`, so paging stops there.
    assert [q["start"][0] for q in calls if q["type"] == ["10-K"]] == ["0", "100"]
    assert len(got) == 151 and all(f.filed_at >= since for f in got)
    assert got[0].filed_at == start  # newest first
    limited = await provider.filings_latest(LatestFilingsRequest(forms=["10-K"], limit=5))
    assert len(limited) == 5
    none = await provider.filings_latest(LatestFilingsRequest(forms=["10-K/A"], since=since))
    assert none == []  # 10-Ks only in the feed: exact forms


async def test_filings_latest_rejects_html() -> None:
    from cerno.plugin_sdk import ProviderError

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html><p>blocked"))
    )
    provider = SecEdgarProvider(SecEdgarConfig(user_agent=UA), _ctx(http))
    with pytest.raises(ProviderError):
        await provider.filings_latest(LatestFilingsRequest(forms=["10-Q"]))


def _ctx(http: httpx.AsyncClient) -> Any:
    from cerno.plugin_sdk import ProviderContext

    return ProviderContext(http=http)


# --- report stamps and the cursor ----------------------------------------------------------


def latest(cik: str, accn: str, at: datetime, form: str = "10-Q") -> LatestFiling:
    return LatestFiling(
        accession=accn, form=form, filed_at=at, url="https://www.sec.gov/x", cik=cik, company="X"
    )


def report(duck: DuckDB, issuer_id: str) -> tuple[Any, ...] | None:
    with duck.cursor() as cur:
        return cur.execute(
            "SELECT epoch(report_at), report_form, report_accession FROM issuer WHERE id = ?",
            [issuer_id],
        ).fetchone()


def test_record_stamps_newest_report_of_known_companies(storage: Storage) -> None:  # noqa: F811
    seed_universe(storage)
    duck = storage.duck
    t = NOW - timedelta(hours=3)
    assert filings.cursor(duck) is None and filings.since(duck) is None
    changed = filings.record(duck, [
        latest("320193", "A-2", t + timedelta(hours=1), form="10-Q/A"),
        latest("320193", "A-1", t),
        latest("789019", "M-1", t),
        latest("999999", "U-1", t + timedelta(hours=2)),  # not in the universe
    ])  # fmt: skip
    assert changed == [AAPL, MSFT]
    row = report(duck, AAPL)
    assert row is not None and row[1:] == ("10-Q/A", "A-2")
    assert filings.cursor(duck) == t + timedelta(hours=2)
    assert filings.since(duck) == t + timedelta(hours=2) - filings.OVERLAP
    # Re-reading the overlap changes nothing; an older entry never replaces a newer one.
    assert filings.record(duck, [latest("320193", "A-1", t)]) == []
    assert report(duck, AAPL)[1:] == ("10-Q/A", "A-2")  # type: ignore[index]
    assert filings.cursor(duck) == t + timedelta(hours=2)  # never moves back
    assert filings.record(duck, []) == []


# --- what's due ------------------------------------------------------------------------------


def test_new_report_makes_a_fetched_company_due(storage: Storage) -> None:  # noqa: F811
    from cerno.fundamentals.store import write_fundamentals

    seed_universe(storage)
    duck = storage.duck
    fetched = NOW - timedelta(days=3)  # fresh: not due on the 30-day cycle
    write_fundamentals(duck, AAPL, "sec_edgar", [], [], fetched)
    write_fundamentals(duck, ZZZ, "sec_edgar", [], [], fetched)
    assert fundamentals.pending(duck, NOW, watched=["ZZZ"]) == ([], 0)
    filed_at = NOW - timedelta(hours=1)
    filings.record(duck, [latest("320193", "0000320193-26-000010", filed_at)])
    assert fundamentals.report_due(duck, AAPL, NOW)
    todo, due = fundamentals.pending(duck, NOW, watched=["ZZZ"], reports_only=True)
    assert [c.ticker for c in todo] == ["AAPL"] and due == 1
    assert [c.ticker for c in fundamentals.pending(duck, NOW, watched=["ZZZ"])[0]] == ["AAPL"]

    # Fetched right after the filing, but SEC's data didn't include it yet:
    write_fundamentals(duck, AAPL, "sec_edgar", [], [], NOW)
    assert not fundamentals.report_due(duck, AAPL, NOW)
    later = filed_at + fundamentals.REPORT_RECHECK
    assert fundamentals.report_due(duck, AAPL, later)  # one more try, two hours on
    write_fundamentals(duck, AAPL, "sec_edgar", [], [], later)
    assert not fundamentals.report_due(duck, AAPL, later + timedelta(days=1))  # then no more


def test_report_already_in_the_data_needs_no_recheck(storage: Storage) -> None:  # noqa: F811
    from cerno.fundamentals.concept_map import concept_map
    from cerno.fundamentals.store import write_fundamentals

    seed_universe(storage)
    duck = storage.duck
    accn = "0000320193-26-000010"
    filed_at = NOW - timedelta(hours=1)
    filings.record(duck, [latest("320193", accn, filed_at)])
    facts = standardize([fact("us-gaap:Revenues", 1, *FY23, accn=accn)], concept_map())
    write_fundamentals(duck, AAPL, "sec_edgar", facts, [], NOW)
    assert not fundamentals.report_due(duck, AAPL, filed_at + timedelta(days=1))


def test_never_fetched_companies_are_not_report_due(storage: Storage) -> None:  # noqa: F811
    seed_universe(storage)
    filings.record(storage.duck, [latest("320193", "A-1", NOW)])
    assert not fundamentals.report_due(storage.duck, AAPL, NOW)  # due anyway, by other rules
    assert fundamentals.pending(storage.duck, NOW, reports_only=True) == ([], 0)


# --- the job ---------------------------------------------------------------------------------


class FakeRouter:
    def __init__(self, feed: list[LatestFiling] | Exception) -> None:
        self.feed = feed
        self.requests: list[Any] = []
        self.last_failure: dict[str, Any] = {}

    async def call(self, capability: Any, request: Any, **kw: Any) -> Any:
        self.requests.append(request)
        if isinstance(request, LatestFilingsRequest):
            if isinstance(self.feed, Exception):
                raise self.feed
            return SimpleNamespace(data=self.feed, provider="sec_edgar")
        if isinstance(request, SymbolRequest):  # share counts
            return SimpleNamespace(data=[], provider="sec_edgar")
        return SimpleNamespace(data=[fact("us-gaap:Revenues", 1, *FY23)], provider="sec_edgar")


class Handle:
    def __init__(self) -> None:
        self.info = SimpleNamespace(unit=None)
        self.skipped = self.failed = ""

    async def skip(self, message: str) -> None:
        self.skipped = message

    async def fail(self, message: str) -> None:
        self.failed = message

    async def progress(self, *a: Any) -> None: ...

    async def advance(self, *a: Any) -> None: ...


def run_watcher(store: Storage, router: FakeRouter, configured: bool = True) -> tuple[str, Handle]:
    registry = SimpleNamespace(get=lambda p: object() if configured else None)
    layer = SimpleNamespace(router=router, registry=registry)
    job = builtin.watch_filings(layer, store)  # type: ignore[arg-type]
    handle = Handle()
    return asyncio.run(job.run(handle)), handle  # type: ignore[arg-type]


def test_watcher_refreshes_tracked_companies_with_new_reports(storage: Storage) -> None:  # noqa: F811
    from cerno.fundamentals.store import write_fundamentals

    seed_universe(storage)
    write_fundamentals(storage.duck, AAPL, "sec_edgar", [], [], NOW - timedelta(days=3))
    t = datetime.now(UTC) - timedelta(minutes=5)
    router = FakeRouter([latest("320193", "A-1", t), latest("789019", "M-1", t),
                         latest("5", "X-1", t)])  # fmt: skip
    message, _ = run_watcher(storage, router)
    assert message == "3 reports filed · 2 known companies · 1 company refreshed"
    first = router.requests[0]
    assert first.since is None and set(first.forms) == set(filings.FORMS)
    assert not fundamentals.report_due(storage.duck, AAPL, datetime.now(UTC))

    quiet = FakeRouter([])
    assert run_watcher(storage, quiet)[0] == "0 reports filed"
    assert quiet.requests[0].since == t - filings.OVERLAP  # continues from the cursor


def test_watcher_skips_without_sec_and_reports_feed_failures(storage: Storage) -> None:  # noqa: F811
    message, handle = run_watcher(storage, FakeRouter([]), configured=False)
    assert message == "" and "SEC EDGAR" in handle.skipped
    error = AllProvidersFailedError(
        Capability.FILINGS_LATEST, [Attempt("sec_edgar", Outcome.ERROR)]
    )
    message, handle = run_watcher(storage, FakeRouter(error))
    assert message == "" and handle.failed == "No provider answered"
