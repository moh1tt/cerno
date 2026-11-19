# M5 — Relationship Graph & Supply-Chain Intelligence (Feature PRD)

**Phase:** 2–3 · **Depends on:** M1 (issuers), M3 (extraction, events) · **Cerno's core differentiator — and its open-data flywheel.**

> **Open graph dataset (`data/graph/`, CC BY 4.0):** Cerno ships a curated, versioned supply-chain dataset for the S&P 500 (then R1000) where *every edge carries evidence* (a quote + SEC filing URL). It's built from public SEC filings, so it is redistributable. Contributors add/fix edges via PRs validated by CI. This is a unique asset no other open-source project has, and a core reason to star the repo.

## 1. Goal
For every issuer, answer:
1. Who are its suppliers, customers, competitors, partners, and key holders — with **how much** (exposure %) and **how sure** (confidence)?
2. What is it connected to at tier 2 and tier 3, and what are the strongest paths?
3. When something happens to node X, who else is exposed, by how much, and has the market priced it in?

## 2. Graph model

### 2.1 Nodes
| Type | Examples | Key attributes |
|---|---|---|
| `Issuer` (listed) | NVDA, TSMC (TSM), ASML | security_ids, sector, industry, mkt cap, country |
| `PrivateCo` | OpenAI, Foxconn subsidiaries | name, country, est. size |
| `Segment` (optional v1.1) | "NVDA Data Center" | revenue share |
| `Theme` | "AI datacenter power", "GLP-1" | curated + embedding seeds |
| `Commodity/Input` (v1.1) | HBM, copper, neon gas | price series link |
| `Country/Region` | Taiwan | geopolitical risk index |

### 2.2 Edges (directed, typed, time-versioned)
| Edge type | Direction | Weight meaning |
|---|---|---|
| `SUPPLIES` | supplier → customer | `rev_share_supplier`: % of supplier revenue from customer; `cogs_share_customer`: % of customer COGS (est.) |
| `COMPETES_WITH` | undirected | overlap score 0–1 (segment + text similarity) |
| `PARTNERS_WITH` | undirected | JV, licensing, distribution |
| `OWNS` / `SUBSIDIARY_OF` | parent → child | % ownership |
| `INVESTS_IN` | investor → company | stake %, $ |
| `LICENSES_FROM` | licensee → licensor | royalty significance |
| `OPERATES_IN` | issuer → region | % revenue/assets |
| `BELONGS_TO_THEME` | issuer → theme | relevance 0–1 |

Every edge: `valid_from`, `valid_to`, `confidence` (0–1), `sources[]` (doc id, quote span), `method` (`disclosed`, `licensed`, `llm_extracted`, `inferred_statistical`, `user_added`), `last_verified_at`.

## 3. Data acquisition (hybrid — no single cheap source exists)
| Method | Detail | Confidence prior |
|---|---|---|
| **10-K/10-Q customer concentration** | ASC 280 requires disclosure of customers ≥10% of revenue ("Customer A") — resolve names when given; parse XBRL `ConcentrationRiskPercentage` facts | 0.95 when named |
| **LLM extraction from filings, transcripts, press releases** | Prompt extracts `(subject, relation, object, evidence_span, quantity?)` triples; entity-resolve both sides; require evidence quote | 0.6–0.85 |
| **News relation extraction** | Contract wins, supply agreements ("X selected Y to supply…") | 0.5–0.8 |
| **Bundled open dataset** | Maintainer-built from SEC filings with LLM extraction + human review; shipped in repo | per-edge, reviewed ≥ 0.8 |
| **Local extraction (user-run)** | `cerno graph extract --tickers ...` runs the same pipeline on the user's machine with their LLM (Ollama or cloud key); results stay local unless user opens a PR via `cerno graph contribute` | 0.6–0.85 |
| **Paid provider plugins** (optional) | e.g. Finnhub supply-chain endpoint, or enterprise datasets (FactSet Revere) via a user's own license — never redistributed | provider-declared |
| **Statistical inference** | Lead-lag return correlation, Granger causality, co-mention frequency → *candidate* edges only, flagged "inferred" | 0.3–0.5 |
| **Competitors** | Same industry + 10-K "Competition" section names + embedding similarity of business descriptions | 0.7 |
| **User edits** | Local edits in the UI (add/remove/re-weight an edge with a note); exportable as a dataset PR | 0.8 after maintainer review |

Confidence fusion: noisy-OR across independent sources, decayed by age (half-life 18 months unless re-verified).

## 4. Tier-2 / Tier-3 computation
- **Tiers:** Tier-1 = direct edges. Tier-2 = 2-hop along `SUPPLIES` (either direction) or `OWNS`. Tier-3 = 3-hop. Competitor edges are **not** chained beyond 1 hop (avoids graph explosion and meaningless paths).
- **Path exposure:** product of normalized edge weights × product of confidences along the path: `E(path) = Π w_i · Π c_i`. Total exposure of A to Z = sum over simple paths ≤ 3 hops (cap 50 paths, keep top-k by E).
- **Pruning:** drop paths with E < 0.005; max fan-out per node 25 by weight.
- **Precompute** nightly: for each issuer, top 200 tier-2/3 nodes with exposure and best path. Store in DuckDB for fast reads; live traversal in-memory (rustworkx) for exploration.
- See `05-quant-methodology.md §6` for shock propagation math.

## 5. Features
| ID | Feature |
|---|---|
| RG-1 | **Ego graph view**: center issuer, rings for tier 1/2/3, edges colored by type, thickness by weight, opacity by confidence. Toggle upstream (suppliers) / downstream (customers) / both. |
| RG-2 | **Sankey view**: upstream → company → downstream revenue flow with exposure % (great for "where does AAPL's money go?"). |
| RG-3 | **Table view**: sortable list of all tier-1/2/3 counterparties: relation, tier, exposure %, confidence, best path, 1D/1M return, sentiment, factor score. |
| RG-4 | **Path inspector**: click any node → shows top 3 paths from center with evidence quotes and source links per edge. |
| RG-5 | **Shock simulator**: "If TSM falls 10% / has a supply disruption" → propagated expected impact on every connected issuer, with "priced-in" comparison (actual return vs implied). |
| RG-6 | **Event propagation in feed**: an M3 event on node X creates derived "exposure alerts" for watchlist/portfolio names within 3 hops where E ≥ threshold. |
| RG-7 | **Lead-lag monitor**: customers whose stock moves historically lead suppliers (or vice-versa); flags current divergences ("customer +8% this month, tier-1 supplier flat"). |
| RG-8 | **Concentration risk flags**: single-customer >25% revenue; single-source supplier; geographic concentration (e.g. >40% of tier-1 supply in Taiwan). |
| RG-9 | **Theme explorer**: seed with a theme → graph of member issuers + their suppliers; filter by mkt cap/factors; save as watchlist. |
| RG-10 | **Graph diff / timeline**: slider to see how relationships changed over time (new customers, lost contracts). |
| RG-11 | **Portfolio graph** (M7): union of holdings' graphs; highlight hidden common dependencies ("6 holdings depend on ASML"). |

## 6. UX notes
- Render with **WebGL** (Sigma.js + Graphology, or Cosmograph) for >1k nodes; React Flow is fine for curated small views (Sankey via d3-sankey / visx).
- Default to ≤ 40 visible nodes; progressive disclosure ("+18 more tier-2 suppliers").
- Layout: radial-tiered for ego view (deterministic, stable across sessions), force-directed for exploration.
- Node encoding: circle size = mkt cap (log), fill = 1D return (diverging), ring = sentiment; private companies as hollow squares.
- Hover card: name, ticker, price/Δ, relation, exposure, confidence, "View evidence".
- Never show an edge without a way to see *why it exists*.

## 7. Storage & dataset format
- Tables in DuckDB (`relationship`, `relationship_evidence`, `exposure_precomputed`); in-memory traversal with `rustworkx` (fast; ~100k edges in < 100 MB). No graph DB needed.
- Repo dataset: `data/graph/edges.jsonl` + `data/graph/entities.jsonl` + JSON Schema; one edge per line for clean diffs:
  ```json
  {"id":"e_8f2…","src":"cik:0001046179","dst":"cik:0000320193","type":"SUPPLIES","weight":0.25,"weight_kind":"rev_share_src","confidence":0.95,"method":"disclosed","valid_from":"2025-01-01","evidence":[{"url":"https://www.sec.gov/Archives/…","quote":"…one customer accounted for 25% of net revenue…","form":"10-K","filed":"2025-02-14"}]}
  ```
- CI validation on dataset PRs: schema check, entity IDs resolve, evidence URL is on sec.gov or an allowlisted domain, quote non-empty, no duplicate edges, confidence/method consistent. A bot comments a rendered diff ("+12 edges, −1, 3 reweighted").
- Versioned releases of the dataset (`graph-v2026.11`), also published to Hugging Face Datasets for discoverability.

## 8. Acceptance criteria
- [ ] Bundled dataset: ≥ 90% of S&P 500 issuers have ≥ 5 tier-1 edges with confidence ≥ 0.6 at Phase 3 exit; works with zero keys.
- [ ] `cerno graph extract` runs end-to-end with Ollama on a 16 GB laptop for one 10-K in < 3 min.
- [ ] Precision ≥ 85% on a hand-labeled sample of 300 `SUPPLIES` edges.
- [ ] Ego graph for any S&P 500 name loads < 700 ms (precomputed).
- [ ] Every edge renders evidence (quote + link) in the path inspector.
- [ ] Shock simulator returns results for a 3-hop query in < 1.5 s.
