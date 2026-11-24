# SPDX-License-Identifier: AGPL-3.0-or-later
"""Metric registry (methodology §10): id, version, label, formula text and code reference;
the UI's ⓘ tooltips read it from `GET /api/v1/metrics`."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Unit(StrEnum):
    USD = "usd"  # an amount, shown compact: $2.4T
    PRICE = "price"  # a per-share price, shown in full: $185.20
    RATIO = "ratio"  # a multiple, shown as 28.4×
    FRACTION = "fraction"  # shown as a percentage: 0.012 → 1.2%
    SHARES = "shares"
    NUMBER = "number"


@dataclass(frozen=True, slots=True)
class Metric:
    id: str
    version: int
    label: str
    unit: Unit
    formula: str
    description: str
    code: str
    """Python reference, e.g. `cerno.quant.stats.pe_ttm`."""


METRICS: dict[str, Metric] = {}


def register(metric: Metric) -> Metric:
    if metric.id in METRICS and METRICS[metric.id] != metric:
        raise ValueError(f"metric {metric.id} registered twice")
    METRICS[metric.id] = metric
    return metric
