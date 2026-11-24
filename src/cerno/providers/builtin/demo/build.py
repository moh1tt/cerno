# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the bundled demo dataset (`scripts/build_demo.py`).

Two stages:
1. `--fetch-sec` (network, occasional): SEC public-domain profiles, XBRL facts, shares
   and filings for the 50 demo tickers via the `sec_edgar` plugin → `securities`,
   `facts`, `shares`, `filings` parquet. Committed to git.
2. synthetic (default, offline, deterministic): prices, replay minutes and estimates
   generated from a fixed seed and the committed SEC tables.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import httpx

from cerno.fundamentals.concept_map import concept_map
from cerno.plugin_sdk import NotFoundError, ProviderContext
from cerno.plugin_sdk.schemas import (
    FilingsRequest,
    FundamentalFact,
    FundamentalsRequest,
    SymbolRequest,
)
from cerno.providers.builtin.demo import synth
from cerno.providers.builtin.demo.store import (
    SEC_TABLES,
    Row,
    default_data_dir,
    group_by_symbol,
    read_table,
    write_table,
)
from cerno.providers.builtin.demo.universe import ETFS, FACT_CONCEPTS, TICKERS
from cerno.providers.builtin.sec_edgar import SecEdgarConfig, SecEdgarProvider

DATASET_VERSION = "0.1.0"
SEED = 20261113
ANCHOR = date(2026, 11, 13)
"""Last stored session; the plugin shifts sessions so the last one is "yesterday"."""
N_SESSIONS = 5 * 261  # ~5 years of weekdays
FACTS_SINCE = date(2015, 1, 1)


def demo_concepts() -> list[str]:
    """Everything the concept map reads (so demo statements are as complete as live ones),
    plus the concepts the synthetic prices and estimates use."""
    return sorted(set(FACT_CONCEPTS) | concept_map().concepts)


FILINGS_PER_FORM = 12
"""Latest filings kept per form type (Form 4s would otherwise crowd out 10-Ks)."""
FILING_FORMS = frozenset(
    {"10-K", "10-Q", "8-K", "20-F", "6-K", "40-F", "DEF 14A", "4", "10-K/A", "10-Q/A", "8-K/A"}
)
NOTE = (
    "Demo data: fundamentals and filings are SEC public domain; "
    "prices, volumes and estimates are simulated."
)


def fact_row(symbol: str, f: FundamentalFact) -> Row:
    return {"symbol": symbol, **f.model_dump(), "period_type": f.period_type.value}


async def fetch_sec(
    out: Path,
    user_agent: str,
    symbols: Sequence[str] = tuple(TICKERS),
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    async with httpx.AsyncClient(timeout=120, follow_redirects=True, transport=transport) as http:
        sec = SecEdgarProvider(SecEdgarConfig(user_agent=user_agent), ProviderContext(http=http))
        tables: dict[str, list[Row]] = {name: [] for name in SEC_TABLES}
        for symbol in symbols:
            sector, industry = TICKERS[symbol]
            print(f"SEC {symbol}", file=sys.stderr)
            p = await sec.reference_profile(SymbolRequest(symbol=symbol))
            tables["securities"].append(p.model_dump() | {"sector": sector, "industry": industry})
            facts = await sec.fundamentals_facts_asreported(
                FundamentalsRequest(symbol=symbol, concepts=demo_concepts())
            )
            tables["facts"] += [fact_row(symbol, f) for f in facts if f.period_end >= FACTS_SINCE]
            try:
                shares = await sec.fundamentals_shares(SymbolRequest(symbol=symbol))
            except NotFoundError:
                shares = []
            tables["shares"] += [{"symbol": symbol, **s.model_dump()} for s in shares]
            filings = await sec.filings_list(
                FilingsRequest(symbol=symbol, forms=sorted(FILING_FORMS), limit=1000)
            )
            per_form: dict[str, int] = {}
            for f in filings:  # newest first
                per_form[f.form] = per_form.get(f.form, 0) + 1
                if per_form[f.form] <= FILINGS_PER_FORM:
                    tables["filings"].append({"symbol": symbol, **f.model_dump()})
    keys = {
        "securities": ("symbol",),
        "facts": (
            "symbol",
            "concept",
            "unit",
            "period_end",
            "period_start",
            "filed_at",
            "accession",
        ),
        "shares": ("symbol", "as_of", "filed_at"),
        "filings": ("symbol", "filed_at", "accession"),
    }
    for name, rows in tables.items():
        rows.sort(key=lambda r, k=keys[name]: tuple(str(r[c]) for c in k))  # type: ignore[misc]
        write_table(out / f"{name}.parquet", name, rows)


def _facts(rows: Sequence[Row]) -> list[FundamentalFact]:
    fields = FundamentalFact.model_fields
    return [
        FundamentalFact.model_validate({k: v for k, v in r.items() if k in fields}) for r in rows
    ]


def build_synthetic(out: Path, seed: int = SEED, n_sessions: int = N_SESSIONS) -> dict[str, int]:
    securities = read_table(out / "securities.parquet")
    facts_by = group_by_symbol(read_table(out / "facts.parquet"))
    shares_by = group_by_symbol(read_table(out / "shares.parquet"))

    specs: list[synth.PriceSpec] = []
    facts: dict[str, list[FundamentalFact]] = {}
    for sec in sorted(securities, key=lambda r: r["symbol"]):
        symbol, sector = sec["symbol"], sec["sector"]
        facts[symbol] = _facts(facts_by.get(symbol, []))
        latest_shares = max(shares_by.get(symbol, []), key=lambda r: r["as_of"], default=None)
        turnover = synth.rng_for(seed, "turnover", symbol).uniform(0.004, 0.012)
        volume = latest_shares["shares"] * turnover if latest_shares else 8e6
        specs.append(
            synth.PriceSpec(
                symbol, sector, synth.target_close(symbol, sector, facts[symbol], seed), volume
            )
        )

    company_specs = list(specs)
    specs += [synth.PriceSpec(e.symbol, e.model.name, e.close, e.volume, jumps=False) for e in ETFS]
    daily = synth.simulate_daily(specs, n_sessions, seed)
    bars_1d = [
        {"symbol": s, "session": i, **vars_(bar)}
        for s, bars in daily.items()
        for i, bar in enumerate(bars)
    ]
    bars_1m = []
    estimates: list[Row] = []
    surprises: list[Row] = []
    for spec in specs:
        loop = synth.intraday_loop(
            spec.symbol, spec.sector, daily[spec.symbol][-1].close, spec.avg_volume, seed
        )
        bars_1m += [{"symbol": spec.symbol, "minute": k, **vars_(b)} for k, b in enumerate(loop)]
    for spec in company_specs:
        for e in synth.consensus(spec.symbol, spec.sector, facts[spec.symbol], seed):
            estimates.append(
                {
                    "symbol": spec.symbol,
                    **vars_(e),
                    "period_type": e.period_type.value,
                    "as_of": ANCHOR,
                }
            )
        for s in synth.surprises(spec.symbol, facts[spec.symbol], seed):
            surprises.append({"symbol": spec.symbol, **vars_(s)})

    counts = {
        "bars_1d": write_table(out / "bars_1d.parquet", "bars_1d", bars_1d),
        "bars_1m": write_table(out / "bars_1m.parquet", "bars_1m", bars_1m),
        "estimates": write_table(out / "estimates.parquet", "estimates", estimates),
        "surprises": write_table(out / "surprises.parquet", "surprises", surprises),
    }
    manifest = {
        "version": DATASET_VERSION,
        "seed": seed,
        "anchor": ANCHOR.isoformat(),
        "sessions": n_sessions,
        "tickers": len(company_specs),
        "etfs": [e.symbol for e in ETFS],
        "note": NOTE,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return counts


def vars_(obj: object) -> Row:
    return {name: getattr(obj, name) for name in obj.__slots__}  # type: ignore[attr-defined]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=default_data_dir())
    parser.add_argument("--fetch-sec", action="store_true", help="re-download SEC tables (network)")
    args = parser.parse_args(argv)
    out: Path = args.out
    if args.fetch_sec:
        user_agent = os.environ.get("CERNO_SEC_USER_AGENT")
        if not user_agent:
            parser.error('--fetch-sec needs CERNO_SEC_USER_AGENT="Your Name you@example.com"')
        asyncio.run(fetch_sec(out, user_agent))
    missing = [t for t in SEC_TABLES if not (out / f"{t}.parquet").is_file()]
    if missing:
        parser.error(f"missing SEC tables {missing} in {out}; run with --fetch-sec")
    counts = build_synthetic(out)
    print(json.dumps(counts), file=sys.stderr)
    return 0
