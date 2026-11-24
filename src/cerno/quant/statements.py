# SPDX-License-Identifier: AGPL-3.0-or-later
"""Statement analytics for the Financials tab (EQ-21, EQ-22): year-over-year change and
common-size ratios, one value per period column (newest first, like the table)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from cerno.quant.registry import Metric, Unit, register

YEAR_DAYS = (350, 380)
"""A period counts as "a year earlier" when it ends 350-380 days before (52/53-week years)."""

YOY = register(Metric(
    "yoy_change", 1, "YoY change", Unit.FRACTION,
    "(x_t - x_{t-1y}) / |x_{t-1y}|, x_{t-1y} = the same item for the period ending 350-380 "
    "days earlier; none when that is zero or missing",
    "Change against the same period a year before; the absolute base keeps the sign right "
    "when the earlier value was negative.",
    "cerno.quant.statements.yoy",
))  # fmt: skip
COMMON_SIZE = register(Metric(
    "common_size", 1, "Common size", Unit.FRACTION,
    "Item / revenue of the same period (income statement and cash flow) or item / total "
    "assets at the same date (balance sheet)",
    "Each line as a share of sales or of total assets, so companies of any size compare.",
    "cerno.quant.statements.common_size",
))  # fmt: skip

Values = Sequence[float | None]


def year_ago(ends: Sequence[date]) -> list[int | None]:
    """For each period, the index of the period ending a year earlier (None if absent)."""
    out: list[int | None] = []
    for end in ends:
        match = [
            j for j, other in enumerate(ends) if YEAR_DAYS[0] <= (end - other).days <= YEAR_DAYS[1]
        ]
        out.append(match[0] if len(match) == 1 else None)
    return out


def yoy(ends: Sequence[date], values: Values) -> list[float | None]:
    prior = year_ago(ends)
    out: list[float | None] = []
    for v, j in zip(values, prior, strict=True):
        p = values[j] if j is not None else None
        out.append(None if v is None or p is None or p == 0 else (v - p) / abs(p))
    return out


def common_size(values: Values, base: Values) -> list[float | None]:
    return [
        None if v is None or b is None or b == 0 else v / b
        for v, b in zip(values, base, strict=True)
    ]
