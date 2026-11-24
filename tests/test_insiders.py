# SPDX-License-Identifier: AGPL-3.0-or-later
"""Insider activity (P1-07c; EQ-71): net open-market buying, monthly flows, cluster buys,
point-in-time filtering and the Ownership API."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from cerno.plugin_sdk.capabilities import Capability
from cerno.plugin_sdk.schemas import InsiderTransaction
from cerno.providers.router import Routed
from cerno.quant import insiders as q


def tx(
    name: str,
    day: date,
    code: str,
    shares: float,
    price: float | None = 10.0,
    filed: datetime | None = None,
) -> InsiderTransaction:
    return InsiderTransaction(
        insider_name=name,
        transaction_date=day,
        code=code,
        shares=shares,
        price=price,
        filed_at=filed or datetime.combine(day + timedelta(days=1), datetime.min.time(), UTC),
    )


D = date(2026, 3, 10)


def test_only_open_market_trades_count() -> None:
    rows = [
        tx("A", D, "P", 1_000, 20.0),  # +20,000
        tx("B", D, "S", -500, 30.0),  # -15,000
        tx("C", D, "A", 10_000, 25.0),  # grant: ignored
        tx("D", D, "F", -300, 25.0),  # tax withholding: ignored
        tx("E", D, "P", 100, None),  # no price: no value
    ]
    assert q.net_value(rows, D, D) == 5_000.0
    assert q.net_value(rows, D + timedelta(days=1), D + timedelta(days=9)) == 0.0
    assert [q.side(c) for c in "PSAM"] == ["buy", "sell", "other", "other"]
    assert q.value(rows[1]) == 15_000.0 and q.value(rows[4]) is None


def test_monthly_flows_cover_twelve_calendar_months() -> None:
    rows = [
        tx("A", date(2026, 3, 31), "P", 100, 10.0),
        tx("A", date(2026, 4, 1), "S", -50, 10.0),
        tx("B", date(2025, 4, 30), "P", 100, 10.0),  # outside the 12 months
    ]
    months = q.monthly(rows, date(2026, 4, 15))
    assert len(months) == 12
    assert months[0].month == date(2025, 5, 1) and months[-1].month == date(2026, 4, 1)
    assert (months[-2].bought, months[-2].sold) == (1_000.0, 0.0)
    assert (months[-1].bought, months[-1].sold, months[-1].net) == (0.0, 500.0, -500.0)
    assert sum(m.bought for m in months[:-2]) == 0.0


def test_cluster_needs_three_insiders_within_thirty_days() -> None:
    three = [tx(n, D + timedelta(days=i * 14), "P", 10) for i, n in enumerate("ABC")]
    assert q.clusters(three) == [q.Cluster(D, D + timedelta(days=28), ("A", "B", "C"))]
    spread = [tx(n, D + timedelta(days=i * 15), "P", 10) for i, n in enumerate("ABC")]
    assert q.clusters(spread) == []  # 30 days apart end to end: day 0 and day 30
    same = [tx("A", D + timedelta(days=i), "P", 10) for i in range(5)]
    assert q.clusters(same) == []
    sells = [tx(n, D, "S", -10) for n in "ABC"]
    assert q.clusters(sells) == []


def test_overlapping_clusters_merge() -> None:
    rows = [tx(n, D + timedelta(days=i * 10), "P", 10) for i, n in enumerate("ABCD")]
    assert q.clusters(rows) == [q.Cluster(D, D + timedelta(days=30), ("A", "B", "C", "D"))]


def test_known_at_falls_back_to_the_filing_deadline() -> None:
    friday = date(2026, 3, 13)
    t = tx("A", friday, "P", 10).model_copy(update={"filed_at": None})
    assert q.known_at(t).date() == date(2026, 3, 17)  # Mon, Tue: two business days


def test_known_drops_amendment_duplicates() -> None:
    a = tx("Jane Doe", D, "P", 10, filed=datetime(2026, 3, 11, tzinfo=UTC))
    amended = a.model_copy(update={"insider_name": "JANE DOE", "filed_at": a.filed_at})
    assert len(q.known([a, amended], datetime(2026, 4, 1, tzinfo=UTC))) == 1


BASE = date(2024, 1, 1)
rows_st = st.lists(
    st.tuples(
        st.sampled_from(["A", "B", "C", "D"]),
        st.integers(0, 700),
        st.sampled_from(["P", "S", "A", "M"]),
        st.integers(1, 9),
        st.one_of(st.none(), st.integers(0, 10)),
    ).map(
        lambda r: tx(
            r[0],
            BASE + timedelta(days=r[1]),
            r[2],
            r[3] * (1 if r[2] != "S" else -1),
            filed=None
            if r[4] is None
            else datetime.combine(BASE + timedelta(days=r[1] + r[4]), datetime.min.time(), UTC),
        )
    ),
    max_size=40,
)


@given(rows_st, st.integers(0, 720))
def test_insiders_are_point_in_time(rows: list[InsiderTransaction], day: int) -> None:
    cutoff = datetime.combine(BASE + timedelta(days=day), datetime.min.time(), UTC)
    shown = q.known(rows, cutoff)
    assert all(q.known_at(t) <= cutoff for t in shown)
    public = {
        (t.insider_name, t.transaction_date, t.code, t.shares)
        for t in rows
        if q.known_at(t) <= cutoff
    }
    assert {(t.insider_name, t.transaction_date, t.code, t.shares) for t in shown} == public
    for c in q.clusters(shown):
        assert len(c.insiders) >= q.CLUSTER_INSIDERS


# --- API ----------------------------------------------------------------------------------


def test_insiders_api_on_demo_is_gated(client: TestClient) -> None:
    r = client.get("/api/v1/ownership/AAPL/insiders")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["data"]["transactions"] == [] and len(body["data"]["monthly"]) == 12
    assert {"ownership.insiders", "ownership.institutions"} <= set(
        body["meta"]["missing_capabilities"]
    )
    assert client.get("/api/v1/ownership/NOPE/insiders").status_code == 404


def test_insiders_api_with_a_provider(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    today = datetime.now(UTC).date()
    rows = [
        tx("A", today - timedelta(days=20), "P", 100, 50.0),
        tx("B", today - timedelta(days=10), "P", 100, 50.0),
        tx("C", today - timedelta(days=5), "P", 100, 50.0),
        tx("D", today - timedelta(days=3), "S", -40, 50.0),
        tx("E", today - timedelta(days=2), "M", 1_000, 1.0),
        tx("F", today, "P", 1, 50.0, filed=datetime.now(UTC) + timedelta(days=1)),  # not yet
    ]
    router = client.app.state.providers.router  # type: ignore[attr-defined]

    original = router.call

    async def call(capability: Capability, request: Any, **kw: Any) -> Routed[Any]:
        if capability is not Capability.OWNERSHIP_INSIDERS:
            routed: Routed[Any] = await original(capability, request, **kw)
            return routed
        assert request.symbol == "AAPL"
        return Routed(rows, "sec_edgar", datetime.now(UTC), delayed=False, cached=False)

    monkeypatch.setattr(router, "call", call)
    data = client.get("/api/v1/ownership/aapl/insiders").json()["data"]
    assert [t["insider_name"] for t in data["transactions"]] == ["E", "D", "C", "B", "A"]
    assert data["net_value_12m"] == 3 * 5_000.0 - 2_000.0
    assert data["clusters"] == [
        {
            "start": str(today - timedelta(days=20)),
            "end": str(today - timedelta(days=5)),
            "insiders": ["A", "B", "C"],
        }
    ]
    sale = next(t for t in data["transactions"] if t["code"] == "S")
    assert (sale["side"], sale["code_label"], sale["value"]) == (
        "sell",
        "Open-market sale",
        2_000.0,
    )
    exercise = next(t for t in data["transactions"] if t["code"] == "M")
    assert exercise["side"] == "other" and exercise["code_label"] == "Option exercise"
    assert data["covered_from"] == str(today - timedelta(days=20))
    assert sum(m["net"] for m in data["monthly"]) == data["net_value_12m"]

    past = (today - timedelta(days=8)).isoformat()
    early = client.get(f"/api/v1/ownership/AAPL/insiders?as_of={past}").json()["data"]
    assert [t["insider_name"] for t in early["transactions"]] == ["B", "A"]
    assert early["clusters"] == []
