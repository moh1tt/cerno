# SPDX-License-Identifier: AGPL-3.0-or-later
"""Relationship dataset format (M5 §7): `entities.jsonl` + `edges.jsonl`, one record per line.

Every edge carries at least one evidence quote from a public source, so the dataset can
be redistributed (CC BY 4.0) and every relation shown in the UI can be traced.
`load_dataset` enforces the CI rules from M5 §7: ids resolve, evidence is from an
allowlisted domain with a non-empty quote, no duplicate edges, stable edge ids, and
confidence consistent with the method.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Iterator, Sequence
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

EVIDENCE_HOSTS = frozenset({"www.sec.gov", "sec.gov"})
EdgeType = Literal[
    "SUPPLIES", "COMPETES_WITH", "PARTNERS_WITH", "OWNS", "INVESTS_IN",
    "LICENSES_FROM", "OPERATES_IN", "BELONGS_TO_THEME",
]  # fmt: skip
UNDIRECTED: frozenset[str] = frozenset({"COMPETES_WITH", "PARTNERS_WITH"})
Method = Literal["disclosed", "licensed", "llm_extracted", "inferred_statistical", "user_added"]
METHOD_CONFIDENCE: dict[str, tuple[float, float]] = {
    "disclosed": (0.5, 1.0),
    "licensed": (0.0, 1.0),
    "llm_extracted": (0.5, 0.85),
    "inferred_statistical": (0.2, 0.5),
    "user_added": (0.0, 1.0),
}


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Entity(_Record):
    id: str = Field(pattern=r"^(cik:\d{10}|org:[a-z0-9-]+)$")
    name: str = Field(min_length=1)
    kind: Literal["issuer", "private"]
    ticker: str | None = None
    country: str | None = None


class Evidence(_Record):
    url: str
    quote: str = Field(min_length=20)
    form: str
    filed: date

    @field_validator("url")
    @classmethod
    def _allowlisted(cls, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in EVIDENCE_HOSTS:
            raise ValueError(f"evidence must link to {sorted(EVIDENCE_HOSTS)} over https")
        return url


class Edge(_Record):
    id: str
    src: str
    dst: str
    type: EdgeType
    weight: float | None = Field(default=None, ge=0, le=1)
    weight_kind: str | None = None
    confidence: float = Field(ge=0, le=1)
    method: Method
    valid_from: date
    valid_to: date | None = None
    last_verified_at: date
    note: str | None = None
    evidence: list[Evidence] = Field(min_length=1)


def edge_id(src: str, dst: str, type_: str) -> str:
    """Stable id; undirected edges hash their endpoints in sorted order."""
    a, b = sorted((src, dst)) if type_ in UNDIRECTED else (src, dst)
    return "e_" + hashlib.sha256(f"{a}|{b}|{type_}".encode()).hexdigest()[:12]


class DatasetError(ValueError):
    pass


def _jsonl(path: Path) -> Iterator[tuple[int, dict[str, object]]]:
    for n, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        if line.strip():
            yield n, json.loads(line)


def _norm(text: str) -> str:
    return " ".join(text.split())


async def verify_evidence(
    edges: Sequence[Edge], fetch_text: Callable[[str], Awaitable[str]]
) -> list[str]:
    """Problems found re-reading each evidence document (each URL fetched once)."""
    texts: dict[str, str] = {}
    problems: list[str] = []
    for edge in edges:
        for ev in edge.evidence:
            if ev.url not in texts:
                try:
                    texts[ev.url] = _norm(await fetch_text(ev.url))
                except Exception as exc:
                    problems.append(f"{edge.id}: cannot fetch {ev.url}: {type(exc).__name__}")
                    texts[ev.url] = ""
                    continue
            if texts[ev.url] and _norm(ev.quote) not in texts[ev.url]:
                problems.append(f"{edge.id}: quote not found in {ev.url}: {ev.quote[:60]}…")
    return problems


def load_dataset(root: Path) -> tuple[dict[str, Entity], list[Edge]]:
    entities: dict[str, Entity] = {}
    for n, raw in _jsonl(root / "entities.jsonl"):
        entity = Entity.model_validate(raw)
        if entity.id in entities:
            raise DatasetError(f"entities.jsonl:{n}: duplicate entity {entity.id}")
        entities[entity.id] = entity
    edges: list[Edge] = []
    seen: set[str] = set()
    for n, raw in _jsonl(root / "edges.jsonl"):
        edge = Edge.model_validate(raw)
        where = f"edges.jsonl:{n}"
        for end in (edge.src, edge.dst):
            if end not in entities:
                raise DatasetError(f"{where}: unknown entity {end}")
        if edge.src == edge.dst:
            raise DatasetError(f"{where}: self-loop")
        if edge.id != edge_id(edge.src, edge.dst, edge.type):
            raise DatasetError(f"{where}: id should be {edge_id(edge.src, edge.dst, edge.type)}")
        if edge.id in seen:
            raise DatasetError(f"{where}: duplicate edge {edge.src} {edge.type} {edge.dst}")
        lo, hi = METHOD_CONFIDENCE[edge.method]
        if not lo <= edge.confidence <= hi:
            raise DatasetError(
                f"{where}: confidence {edge.confidence} outside {lo}-{hi} for {edge.method}"
            )
        if (edge.weight is None) != (edge.weight_kind is None):
            raise DatasetError(f"{where}: weight and weight_kind go together")
        seen.add(edge.id)
        edges.append(edge)
    return entities, edges
