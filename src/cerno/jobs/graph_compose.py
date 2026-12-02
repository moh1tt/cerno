# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compose the supply-chain graph from user seed tickers (P2-07, RG-1..RG-5).

Seed universe = portfolio symbols + watchlist symbols + screener top-20.
For each seed ticker not already in the curated dataset, we query the SEC EDGAR
EFTS full-text search to find supply-chain excerpts from their 10-K filings and
add extracted relationships to the existing curated graph.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from cerno.graph.dataset import Edge, Entity, Evidence, load_dataset
from cerno.graph.dataset import edge_id as make_edge_id
from cerno.storage import Storage

log = logging.getLogger(__name__)

_DEFAULT_UA = "cerno-graph-compose/1.0 (open-source; github.com/moh1tt/cerno)"


def _user_agent() -> str:
    from cerno.core.settings import get_settings

    ua = (get_settings().sec_user_agent or "").strip()
    return ua if ua else _DEFAULT_UA


COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"


# ---------------------------------------------------------------------------
# Seed collection
# ---------------------------------------------------------------------------


async def _get_seed_tickers(storage: Storage) -> set[str]:
    from sqlalchemy import distinct, select

    from cerno.storage.models import Txn, WatchlistItem

    tickers: set[str] = set()
    with storage.sessions() as sess:
        for (sym,) in sess.execute(select(distinct(Txn.symbol))):
            tickers.add(sym.upper())
        for (sym,) in sess.execute(select(distinct(WatchlistItem.symbol))):
            tickers.add(sym.upper())

    try:
        with storage.duck.cursor() as cur:
            cur.execute(
                "SELECT ticker FROM bar_1d"
                " WHERE date >= current_date - INTERVAL '30' DAY"
                " GROUP BY ticker ORDER BY COUNT(*) DESC LIMIT 20"
            )
            for (t,) in cur.fetchall():
                tickers.add(t.upper())
    except Exception as exc:
        log.debug("compose_graph: bar_1d query unavailable: %s", exc)

    return tickers


# ---------------------------------------------------------------------------
# EDGAR helpers
# ---------------------------------------------------------------------------


async def _load_cik_map(client: httpx.AsyncClient) -> dict[str, tuple[int, str]]:
    """Return {ticker_upper: (cik, title)} from SEC company tickers JSON."""
    r = await client.get(COMPANY_TICKERS_URL, timeout=20)
    r.raise_for_status()
    out: dict[str, tuple[int, str]] = {}
    for entry in r.json().values():
        t = entry.get("ticker", "").upper()
        if t:
            out[t] = (int(entry["cik_str"]), str(entry.get("title", t)))
    return out


# ---------------------------------------------------------------------------
# EFTS extraction
# ---------------------------------------------------------------------------

_CUSTOMER_RE = re.compile(
    r"([A-Z][A-Za-z&,\.\'\- ]{2,50}?"
    r"(?:Inc|Corp|Co|Ltd|LLC|N\.V|B\.V|S\.A|AG|SE|PLC)\.?)"
    r"\s+(?:accounted for|represented)\s+approximately\s+(\d+)\s*%",
)
_SUPPLIER_RE = re.compile(
    r"(?:we rely on|manufactured (?:by|through)|our (?:primary|sole|principal|main)"
    r"\s+(?:wafer |chip |contract )?(?:manufacturer|foundry|supplier|fabricator)(?:\s+is)?)\s+"
    r"([A-Z][A-Za-z&,\.\'\- ]{2,50}?"
    r"(?:Inc|Corp|Co|Ltd|LLC|N\.V|B\.V|S\.A|AG|SE|PLC)\.?)",
    re.I,
)


def _clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().rstrip(",.")


async def _search_efts(
    entity_name: str,
    query: str,
    client: httpx.AsyncClient,
) -> list[dict[str, Any]]:
    try:
        r = await client.get(
            EFTS_URL,
            params={
                "q": query,
                "entity": entity_name,
                "forms": "10-K",
                "dateRange": "custom",
                "startdt": "2024-01-01",
            },
            timeout=20,
        )
        if r.status_code == 200:
            hits: list[dict[str, Any]] = r.json().get("hits", {}).get("hits", [])
            return hits
    except Exception as exc:
        log.debug("compose_graph: EFTS search failed: %s", exc)
    return []


def _fuzzy_match_name(
    name: str,
    name_to_cik: dict[str, tuple[int, str]],
) -> tuple[int, str] | None:
    name_lower = name.lower()
    for _t, (cik, title) in name_to_cik.items():
        if title.lower() == name_lower:
            return cik, title
    for _t, (cik, title) in name_to_cik.items():
        tl = title.lower()
        nl = name_lower
        if len(nl) >= 5 and (tl.startswith(nl[:15]) or nl.startswith(tl[:15])):
            return cik, title
    return None


async def _extract_for_ticker(
    cik: int,
    company_name: str,
    client: httpx.AsyncClient,
    name_to_cik: dict[str, tuple[int, str]],
) -> list[tuple[str, str, str, float | None, str, float, str]]:
    """Return (src_id, dst_id, edge_type, weight, quote, confidence, filing_url)."""
    src_id = f"cik:{cik:010d}"
    results: list[tuple[str, str, str, float | None, str, float, str]] = []

    # Customer concentration: who buys from this company
    hits = await _search_efts(
        company_name,
        '"accounted for approximately" "% of" revenue',
        client,
    )
    await asyncio.sleep(0.12)

    for hit in hits[:5]:
        hit_id = hit.get("_id", "")
        entity_id_str = hit.get("_source", {}).get("entity_id", "")
        if not (hit_id and entity_id_str):
            continue
        acc_no_dashes = hit_id.replace("-", "")
        filing_url = (
            f"https://www.sec.gov/Archives/edgar/data/{entity_id_str}/{acc_no_dashes}/{hit_id}.htm"
        )
        for excerpt in hit.get("highlight", {}).get("body", []):
            clean = re.sub(r"<[^>]+>", "", excerpt)
            m = _CUSTOMER_RE.search(clean)
            if m:
                cust_name = _clean_name(m.group(1))
                weight_pct = int(m.group(2))
                info = _fuzzy_match_name(cust_name, name_to_cik)
                if info:
                    dst_id = f"cik:{info[0]:010d}"
                    weight = round(weight_pct / 100, 2)
                    results.append(
                        (
                            src_id,
                            dst_id,
                            "SUPPLIES",
                            weight,
                            clean[:400],
                            min(0.75, 0.5 + weight),
                            filing_url,
                        )
                    )

    # Supplier mentions: who manufactures for this company
    hits2 = await _search_efts(
        company_name,
        '"our primary" "manufacturer" OR "foundry" OR "manufactures all"',
        client,
    )
    await asyncio.sleep(0.12)

    for hit in hits2[:5]:
        hit_id = hit.get("_id", "")
        entity_id_str = hit.get("_source", {}).get("entity_id", "")
        if not (hit_id and entity_id_str):
            continue
        acc_no_dashes = hit_id.replace("-", "")
        filing_url = (
            f"https://www.sec.gov/Archives/edgar/data/{entity_id_str}/{acc_no_dashes}/{hit_id}.htm"
        )
        for excerpt in hit.get("highlight", {}).get("body", []):
            clean = re.sub(r"<[^>]+>", "", excerpt)
            m = _SUPPLIER_RE.search(clean)
            if m:
                supp_name = _clean_name(m.group(1))
                info = _fuzzy_match_name(supp_name, name_to_cik)
                if info:
                    supp_id = f"cik:{info[0]:010d}"
                    results.append(
                        (
                            supp_id,
                            src_id,
                            "SUPPLIES",
                            None,
                            clean[:400],
                            0.70,
                            filing_url,
                        )
                    )

    return results


# ---------------------------------------------------------------------------
# Dataset composition
# ---------------------------------------------------------------------------


async def run_compose_graph(storage: Storage) -> str:
    """Compose graph dataset from seed tickers + SEC EDGAR extraction."""
    seed_tickers = await _get_seed_tickers(storage)
    log.info("compose_graph: seed tickers = %s", seed_tickers)

    dataset_dir = storage.data_dir.root / "graph"
    dataset_dir.mkdir(exist_ok=True)

    # Load existing curated dataset
    existing_entities: dict[str, Entity] = {}
    existing_edges: dict[str, Edge] = {}
    if (dataset_dir / "entities.jsonl").exists():
        try:
            ents, edg_list = load_dataset(dataset_dir)
            existing_entities = ents
            existing_edges = {e.id: e for e in edg_list}
        except Exception as exc:
            log.warning("compose_graph: existing dataset invalid, starting fresh: %s", exc)

    known_tickers = {e.ticker for e in existing_entities.values() if e.ticker}
    missing_all = seed_tickers - known_tickers
    missing = set(sorted(missing_all)[:20])  # hard cap: 20 seed tickers max
    log.info(
        "compose_graph: %d known, %d missing (capped at 20): %s",
        len(known_tickers),
        len(missing),
        missing,
    )

    if not missing:
        from cerno.graph.store import ingest_dataset

        await asyncio.to_thread(ingest_dataset, storage.duck, dataset_dir)
        return f"{len(existing_entities)} entities already cover all seed tickers"

    from datetime import date

    new_entities: dict[str, Entity] = {}
    new_edges: dict[str, Edge] = {}

    # BFS constants: expand up to 3 tiers deep, discover at most 2 new
    # tickers per parent per tier so the job stays bounded.
    _TICKERS_PER_PARENT = 2  # noqa: N806
    _MAX_DEPTH = 3  # noqa: N806

    async with httpx.AsyncClient(headers={"User-Agent": _user_agent()}) as client:
        try:
            cik_map = await _load_cik_map(client)
        except Exception as exc:
            log.warning("compose_graph: failed to load CIK map: %s", exc)
            cik_map = {}

        cik_to_ticker = {cik: t for t, (cik, _) in cik_map.items()}
        name_to_cik = {t: (cik, name) for t, (cik, name) in cik_map.items()}

        frontier: set[str] = missing.copy()
        processed: set[str] = known_tickers.copy()

        for depth in range(_MAX_DEPTH):
            if not frontier:
                break
            log.info(
                "compose_graph: tier %d expansion — %d tickers: %s",
                depth + 1,
                len(frontier),
                sorted(frontier),
            )

            # Maps each parent ticker → children discovered this round
            children_map: dict[str, list[str]] = {}

            for ticker in sorted(frontier):
                if ticker not in cik_map:
                    log.info("compose_graph: no CIK for %s, skipping", ticker)
                    continue

                cik, company_name = cik_map[ticker]
                entity_id = f"cik:{cik:010d}"

                if entity_id not in existing_entities and entity_id not in new_entities:
                    new_entities[entity_id] = Entity(
                        id=entity_id,
                        name=company_name,
                        kind="issuer",
                        ticker=ticker,
                        country="US",
                    )

                try:
                    raw_edges = await _extract_for_ticker(cik, company_name, client, name_to_cik)
                except Exception as exc:
                    log.warning("compose_graph: extraction failed for %s: %s", ticker, exc)
                    raw_edges = []

                await asyncio.sleep(0.1)

                discovered: list[str] = []

                for src_id, dst_id, edge_type, weight, quote, confidence, filing_url in raw_edges:
                    # Ensure both endpoints exist as entities
                    for endpoint_id in (src_id, dst_id):
                        if endpoint_id not in existing_entities and endpoint_id not in new_entities:
                            try:
                                cik_int = int(endpoint_id.split(":")[1])
                                t_for_eid = cik_to_ticker.get(cik_int, "")
                                name_for_eid = (
                                    cik_map[t_for_eid][1] if t_for_eid in cik_map else endpoint_id
                                )
                                new_entities[endpoint_id] = Entity(
                                    id=endpoint_id,
                                    name=name_for_eid,
                                    kind="issuer",
                                    ticker=t_for_eid if 1 <= len(t_for_eid) <= 6 else None,
                                    country=None,
                                )
                            except Exception as exc:
                                log.debug(
                                    "compose_graph: entity lookup failed for %s: %s",
                                    endpoint_id,
                                    exc,
                                )

                    eid = make_edge_id(src_id, dst_id, edge_type)
                    if eid in existing_edges or eid in new_edges:
                        pass  # still harvest ticker for next tier
                    elif (
                        not filing_url.startswith("https://www.sec.gov/Archives/")
                        or len(quote.strip()) < 20
                    ):
                        pass
                    else:
                        try:
                            new_edges[eid] = Edge(
                                id=eid,
                                src=src_id,
                                dst=dst_id,
                                type=edge_type,  # type: ignore[arg-type]
                                weight=weight,
                                weight_kind="rev_share_src" if weight is not None else None,
                                confidence=confidence,
                                method="llm_extracted",
                                valid_from=date(2024, 1, 1),
                                last_verified_at=date(2024, 1, 1),
                                note="Auto-extracted via EDGAR EFTS",
                                evidence=[
                                    Evidence(
                                        url=filing_url,
                                        quote=quote[:500],
                                        form="10-K",
                                        filed=date(2024, 1, 1),
                                    )
                                ],
                            )
                        except Exception as exc:
                            log.warning("compose_graph: edge validation failed: %s", exc)

                    # Harvest counterparty ticker for the next tier frontier
                    if depth + 1 < _MAX_DEPTH:
                        for endpoint_id in (src_id, dst_id):
                            try:
                                cik_int = int(endpoint_id.split(":")[1])
                                t = cik_to_ticker.get(cik_int, "")
                                if t and t != ticker and t not in processed and t not in discovered:
                                    discovered.append(t)
                            except Exception:  # noqa: S110
                                pass

                children_map[ticker] = discovered[:_TICKERS_PER_PARENT]

            processed.update(frontier)
            next_frontier: set[str] = set()
            for children in children_map.values():
                next_frontier.update(children)
            frontier = next_frontier - processed

    all_entities = {**existing_entities, **new_entities}
    all_edges_dict = {**existing_edges, **new_edges}
    valid_ids = set(all_entities.keys())
    all_edges = [e for e in all_edges_dict.values() if e.src in valid_ids and e.dst in valid_ids]

    entities_path = dataset_dir / "entities.jsonl"
    edges_path = dataset_dir / "edges.jsonl"
    with entities_path.open("w") as f:
        for entity in all_entities.values():
            f.write(entity.model_dump_json() + "\n")
    with edges_path.open("w") as f:
        for edge in all_edges:
            f.write(edge.model_dump_json() + "\n")

    from cerno.graph.store import ingest_dataset

    n_e, n_ed = await asyncio.to_thread(ingest_dataset, storage.duck, dataset_dir)
    return f"Composed graph: {n_e} entities, {n_ed} edges ({len(new_entities)} new entities added)"
