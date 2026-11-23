# SPDX-License-Identifier: AGPL-3.0-or-later
"""Security search (P1-05)."""

from __future__ import annotations

import random
import string
import time

import pytest
from fastapi.testclient import TestClient

from cerno.search.index import Entry, Match, SearchIndex, core_words
from cerno.search.service import SearchService

UNIVERSE = [
    Entry("AAPL", "Apple Inc.", "Nasdaq", "common"),
    Entry("APP", "AppLovin Corp", "Nasdaq", "common"),
    Entry("APPF", "AppFolio Inc", "Nasdaq", "common"),
    Entry("APLE", "Apple Hospitality REIT, Inc.", "NYSE", "common"),
    Entry("GOOGL", "Alphabet Inc.", "Nasdaq", "common", aliases=("Google", "YouTube")),
    Entry("GOOG", "Alphabet Inc.", "Nasdaq", "common"),
    Entry("META", "Meta Platforms, Inc.", "Nasdaq", "common", former=("FB",)),
    Entry("BRK-B", "BERKSHIRE HATHAWAY INC", "NYSE", "common"),
    Entry("BAC", "BANK OF AMERICA CORP /DE/", "NYSE", "common"),
    Entry("BOH", "Bank of Hawaii Corp", "NYSE", "common"),
    Entry("T", "AT&T INC.", "NYSE", "common", aliases=("AT&T",)),
    Entry("TSLA", "Tesla, Inc.", "Nasdaq", "common"),
    Entry("SPY", "SPDR S&P 500 ETF Trust", "NYSE Arca", "etf", aliases=("S&P 500",)),
    Entry("NVDA", "NVIDIA CORP", "Nasdaq", "common"),
    Entry("NVDW", "Some Leveraged NVDA Fund", "Nasdaq", "etn"),
    Entry("TWTR", "Twitter, Inc.", "NYSE", "common", active=False),
    Entry("WBD", "Warner Bros. Discovery, Inc.", "Nasdaq", "common"),
]


def top(query: str, n: int = 3) -> list[str]:
    return [h.entry.symbol for h in SearchIndex(UNIVERSE).search(query, n)]


def test_core_words_drop_entity_suffixes() -> None:
    assert core_words("BANK OF AMERICA CORP /DE/") == ("BANK", "OF", "AMERICA")
    assert core_words("Apple Inc.") == ("APPLE",)
    assert core_words("The Company") == ("THE", "COMPANY")  # nothing else left


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("aapl", ["AAPL"]),
        ("apple", ["AAPL", "APLE"]),  # exact company name, then other names starting so
        ("app", ["APP", "AAPL", "APPF"]),  # ticker, then the S&P 500 member, then the rest
        ("google", ["GOOGL"]),  # brand name
        ("fb", ["META"]),  # former ticker
        ("brk.b", ["BRK-B"]),
        ("brk b", ["BRK-B"]),
        ("BRK/B", ["BRK-B"]),
        ("berkshire", ["BRK-B"]),
        ("bank of america", ["BAC"]),
        ("bank of", ["BAC", "BOH"]),
        ("at&t", ["T"]),
        ("s&p 500", ["SPY"]),
        ("hathaway berk", ["BRK-B"]),  # every word starts a name word, any order
        ("discovery", ["WBD"]),
        ("arner b", ["WBD"]),  # substring as a last resort
    ],
)
def test_ranking(query: str, expected: list[str]) -> None:
    assert top(query, len(expected)) == expected


def test_match_kinds_and_notes() -> None:
    hits = {h.entry.symbol: h for h in SearchIndex(UNIVERSE).search("fb", 5)}
    assert hits["META"].match is Match.ALIAS and hits["META"].note == "formerly FB"
    google = SearchIndex(UNIVERSE).search("google", 1)[0]
    assert (google.match, google.note) == (Match.ALIAS, "Google")
    assert SearchIndex(UNIVERSE).search("nvda", 1)[0].match is Match.TICKER


def test_delisted_and_other_types_rank_last_within_a_match() -> None:
    assert top("nv", 2) == ["NVDA", "NVDW"]  # an ETN after the common stock
    index = SearchIndex([*UNIVERSE, Entry("TWLO", "Twilio Inc.", "NYSE", "common")])
    assert [h.entry.symbol for h in index.search("tw", 2)] == ["TWLO", "TWTR"]


def test_nothing_or_noise() -> None:
    assert top("zzzzzz") == []
    assert top("  ") == []
    assert top("&&") == []


def _random_universe(n: int) -> list[Entry]:
    rng = random.Random(7)
    letters = string.ascii_uppercase
    words = ["".join(rng.choices(letters, k=rng.randint(3, 9))) for _ in range(3000)]
    return [
        Entry(
            "".join(rng.choices(letters, k=rng.randint(1, 5))),
            " ".join(rng.choices(words, k=rng.randint(1, 4))) + " Inc",
            "NYSE",
            rng.choice(["common", "etf", "warrant"]),
        )
        for _ in range(n)
    ] + UNIVERSE


def test_search_is_fast_on_a_full_universe() -> None:
    index = SearchIndex(_random_universe(12_000))
    queries = ["a", "ap", "apple", "bank of america", "zzz", "brk.b", "qx", "goo", "xyzzy"]
    times = []
    for q in queries * 5:
        start = time.perf_counter()
        index.search(q, 10)
        times.append(time.perf_counter() - start)
    times.sort()
    assert times[int(len(times) * 0.95)] < 0.05, times[-5:]


def _store(client: TestClient) -> None:
    duck = client.app.state.storage.duck  # type: ignore[attr-defined]
    with duck.cursor() as cur:
        cur.execute(
            "INSERT INTO issuer (id, name) VALUES ('i1', 'Meta Platforms, Inc.'), "
            "('i2', 'Apple Inc.')"
        )
        cur.execute(
            "INSERT INTO security (id, issuer_id, ticker, exchange, type, active) VALUES "
            "('s1', 'i1', 'META', 'Nasdaq', 'common', TRUE), "
            "('s2', 'i2', 'AAPL', 'Nasdaq', 'common', TRUE)"
        )
        cur.execute(
            "INSERT INTO ticker_history VALUES ('s1', 'FB', '2012-05-18', '2022-06-09'), "
            "('s1', 'META', '2022-06-09', NULL)"
        )


def test_search_endpoint_uses_the_stored_universe(client: TestClient) -> None:
    _store(client)
    body = client.get("/api/v1/securities/search", params={"q": "fb"}).json()
    assert body["meta"]["provider"] == "local"
    assert body["data"][0] == {
        "symbol": "META",
        "name": "Meta Platforms, Inc.",
        "exchange": "Nasdaq",
        "type": "common",
        "active": True,
        "match": "alias",
        "note": "formerly FB",
    }
    apple = client.get("/api/v1/securities/search", params={"q": "apple"}).json()["data"]
    assert [h["symbol"] for h in apple] == ["AAPL"]
    assert apple[0]["match"] == "name"


def test_search_endpoint_falls_back_to_a_provider_before_the_first_sync(
    client: TestClient,
) -> None:
    body = client.get("/api/v1/securities/search", params={"q": "nvidia"}).json()
    assert body["meta"]["provider"] == "demo"
    assert body["data"][0]["symbol"] == "NVDA"
    # The provider's whole list is indexed, so aliases and bundled ETFs work too.
    google = client.get("/api/v1/securities/search", params={"q": "google"}).json()["data"]
    assert (google[0]["symbol"], google[0]["match"]) == ("GOOGL", "alias")
    spy = client.get("/api/v1/securities/search", params={"q": "s&p 500"}).json()["data"]
    assert [h["symbol"] for h in spy] == ["SPY"]  # demo's priced ETF; no others in demo
    x = client.get("/api/v1/securities/search", params={"q": "x"}).json()["data"]
    assert x[0]["match"] == "ticker"  # a ticker starting with X
    assert client.get("/api/v1/securities/search", params={"q": ""}).status_code == 422


def test_index_follows_universe_changes(client: TestClient) -> None:
    clock = [0.0]
    app = client.app
    service = SearchService(app.state.storage.duck, app.state.providers, lambda: clock[0])  # type: ignore[attr-defined]
    service.refresh()
    assert service.stored == 0
    _store(client)
    service.refresh()
    assert service.stored == 0  # rechecked at most every 10 s
    clock[0] = 11
    service.refresh()
    assert service.stored == 2
    index = service.index
    clock[0] = 22
    assert service.refresh() is index  # unchanged universe: not rebuilt
    assert {r.entry.symbol for r in index.rows} == {"META", "AAPL"}  # what's stored, only


def test_bundled_etfs_join_a_real_providers_list() -> None:
    from cerno.plugin_sdk.schemas import SecurityRef
    from cerno.search.service import ref_entries

    entries = ref_entries([SecurityRef(symbol="BRK.B", name="Berkshire Hathaway Inc")])
    symbols = {e.symbol for e in entries}
    assert "BRK-B" in symbols and {"SPY", "QQQ", "XLK"} <= symbols
    spy = next(e for e in entries if e.symbol == "SPY")
    assert spy.type == "etf" and "S&P 500" in spy.aliases
