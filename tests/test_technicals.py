# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chart indicators (EQ-11; methodology §5) against hand-computed values, the spec parser,
and the `ind=` parameter on the bars endpoints."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st

from cerno.bars import indicators as ind
from cerno.quant import technicals as ta
from cerno.quant.registry import METRICS


def approx(line: ta.Line) -> list[object]:
    return [None if v is None else pytest.approx(v, abs=1e-9) for v in line]


def test_sma_and_ema() -> None:
    assert ta.sma([1, 2, 3, 4, 5], 3) == [None, None, 2, 3, 4]
    # alpha = 2/(3+1) = 0.5, seeded with SMA(3) = (2+4+6)/3 = 4.
    assert ta.ema([2, 4, 6, 8, 12], 3) == approx([None, None, 4, 6, 9])
    assert ta.ema([1, 2], 3) == [None, None]  # too short to seed


def test_bollinger_uses_population_std() -> None:
    b = ta.bollinger([1, 2, 3], 3, 2)
    sd = (2 / 3) ** 0.5
    assert b.middle == [None, None, 2]
    assert b.upper == approx([None, None, 2 + 2 * sd])
    assert b.lower == approx([None, None, 2 - 2 * sd])


def test_rsi_wilder() -> None:
    # gains 0,1,0,1,1 / losses 0,0,1,0,0 from the second close; seed = mean of the first two.
    # i2: 0.5/0.5 → 50; i3: 0.75/0.25 → 75; i4: 0.875/0.125 → 87.5.
    assert ta.rsi([1, 2, 1, 2, 3], 2) == approx([None, None, 50, 75, 87.5])
    assert ta.rsi([1, 2, 3, 4], 2)[-1] == 100  # no losses


def test_macd_signal_and_histogram() -> None:
    m = ta.macd([1, 2, 3, 4, 5, 10], 2, 3, 2)
    # EMA2: 1.5, 2.5, 3.5, 4.5, 8.1667; EMA3: 2, 3, 4, 7 → MACD from i2: .5, .5, .5, 1.1667.
    assert m.macd == approx([None, None, 0.5, 0.5, 0.5, 7 / 6])
    # Signal EMA2 seeded at i3 with 0.5; i5 = 2/3·7/6 + 1/3·0.5.
    assert m.signal == approx([None, None, None, 0.5, 0.5, 2 / 3 * 7 / 6 + 0.5 / 3])
    assert m.histogram[-1] == pytest.approx(7 / 6 - (2 / 3 * 7 / 6 + 0.5 / 3))


def test_atr_true_range_with_gaps() -> None:
    highs, lows, closes = [10, 11, 12, 11], [9, 10, 10, 9], [9.5, 10.5, 11.5, 9.5]
    # TR from the second bar: 1.5, 2, 2.5 (the last one is the gap to the previous close).
    assert ta.true_range(highs, lows, closes) == [1, 1.5, 2, 2.5]
    assert ta.atr(highs, lows, closes, 2) == approx([None, None, 1.75, 2.125])


def test_obv_and_vwap() -> None:
    assert ta.obv([10, 11, 11, 9], [100, 200, 300, 400]) == [0, 200, 200, -200]
    px, vol = [10.0, 20.0, 30.0], [1.0, 1.0, 2.0]
    assert ta.vwap(px, px, px, vol) == approx([10, 15, 22.5])
    d1, d2 = date(2026, 11, 23), date(2026, 11, 24)
    assert ta.vwap(px, px, px, vol, [d1, d1, d2]) == approx([10, 15, 30])  # new session
    assert ta.vwap([1.0], [1.0], [1.0], [0.0]) == [None]


def test_volume_profile_spreads_by_overlap() -> None:
    bins = ta.volume_profile([0, 10], [10, 10], [0, 10], [10, 10], [100, 40], 4)
    assert [b.volume for b in bins] == pytest.approx([25, 25, 25, 65])
    assert [b.up_volume for b in bins] == pytest.approx([25, 25, 25, 65])
    assert (bins[0].low, bins[-1].high) == (0, 10)
    flat = ta.volume_profile([5, 5], [5, 5], [5, 5], [4, 6], [10, 30], 4)
    assert len(flat) == 1 and flat[0].volume == 40 and flat[0].up_volume == 30


@given(
    st.lists(
        st.tuples(st.floats(1, 1000), st.floats(0, 50), st.floats(0, 1), st.floats(0, 1e6)),
        min_size=1,
        max_size=60,
    ),
    st.integers(4, 40),
)
def test_volume_profile_keeps_every_share(
    bars: list[tuple[float, float, float, float]], n: int
) -> None:
    lows = [b[0] for b in bars]
    highs = [b[0] + b[1] for b in bars]
    closes = [lo + (h - lo) * b[2] for lo, h, b in zip(lows, highs, bars, strict=True)]
    volumes = [b[3] for b in bars]
    profile = ta.volume_profile(lows, highs, lows, closes, volumes, n)
    assert sum(b.volume for b in profile) == pytest.approx(sum(volumes), rel=1e-9, abs=1e-6)
    assert all(b.up_volume <= b.volume + 1e-6 for b in profile)


def test_heikin_ashi() -> None:
    c = ta.heikin_ashi([10, 11], [12, 13], [9, 10], [11, 12])
    assert c.close == [10.5, 11.5]
    assert c.open == [10.5, 10.5]
    assert (c.high, c.low) == ([12, 13], [9, 10])


def test_every_indicator_is_in_the_registry() -> None:
    for metric_id in ("sma", "ema", "bollinger", "vwap", "rsi", "macd", "atr", "obv",
                      "volume_profile", "heikin_ashi"):  # fmt: skip
        assert METRICS[metric_id].code.startswith("cerno.quant.technicals.")


# --- specs ---------------------------------------------------------------------------------


def test_specs_fill_defaults_and_validate() -> None:
    assert ind.parse("BB").id == "bb:20:2"
    assert ind.parse("bb::2.5").id == "bb:20:2.5"
    assert ind.parse("macd").id == "macd:12:26:9"
    assert [s.id for s in ind.parse_all(["sma:50,rsi", "sma:50", "ha"])] == [
        "sma:50", "rsi:14", "ha",
    ]  # fmt: skip
    for bad in ("foo", "sma:1", "sma:2.5", "rsi:x", "macd:26:12", "vwap:3"):
        with pytest.raises(ind.SpecError):
            ind.parse(bad)
    with pytest.raises(ind.SpecError):
        ind.parse_all([",".join(f"sma:{n}" for n in range(10, 19))])


def test_warmup_bars_shift_the_window_only() -> None:
    closes = [float(i) for i in range(1, 11)]
    s = ind.Series(closes, closes, closes, closes, [1.0] * 10, start=4)
    sma = ind.evaluate(ind.parse("sma:3"), s)
    assert sma.lines["value"] == approx([4, 5, 6, 7, 8, 9])  # defined from the first shown bar
    obv = ind.evaluate(ind.parse("obv"), s)
    assert obv.lines["value"][0] == 0  # anchored at the first shown bar
    assert ind.evaluate(ind.parse("vp:4"), s).profile is not None


# --- API -----------------------------------------------------------------------------------


def test_indicators_through_the_api(client: TestClient) -> None:
    r = client.get("/api/v1/bars/AAPL", params={"ind": ["sma:50,rsi", "bb", "vp:12", "ha"]})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    n = len(data["bars"])
    by_id = {i["id"]: i for i in data["indicators"]}
    assert set(by_id) == {"sma:50", "rsi:14", "bb:20:2", "vp:12", "ha"}
    sma = by_id["sma:50"]["lines"]["value"]
    assert len(sma) == n and sma[0] is not None  # warmed up on bars before the window
    first50 = [b["c"] for b in data["bars"]][-50:]
    assert sma[-1] == pytest.approx(sum(first50) / 50)
    assert all(0 <= v <= 100 for v in by_id["rsi:14"]["lines"]["value"] if v is not None)
    assert set(by_id["bb:20:2"]["lines"]) == {"upper", "middle", "lower"}
    assert len(by_id["vp:12"]["profile"]) == 12
    assert sum(b["volume"] for b in by_id["vp:12"]["profile"]) == pytest.approx(
        sum(b["v"] for b in data["bars"])
    )

    intraday = client.get("/api/v1/bars/AAPL/intraday", params={"tf": "5m", "ind": "vwap,ema:9"})
    assert intraday.status_code == 200, intraday.text
    body = intraday.json()["data"]
    for item in body["indicators"]:
        assert all(len(line) == len(body["bars"]) for line in item["lines"].values())

    bad = client.get("/api/v1/bars/AAPL", params={"ind": "sma:1"})
    assert bad.status_code == 422 and "sma:1" in bad.text
