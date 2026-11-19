# M3 — Research, News & Sentiment (Feature PRD)

**Phase:** 2 · **Depends on:** M1 (entities), feeds M2, M4, M5, M6, M7, M8

## 1. Goal
Turn the firehose (news wires, SEC filings, earnings transcripts, social) into **entity-tagged, deduplicated, clustered, sentiment-scored, event-typed** items that power feeds, alerts, scores and graph propagation.

## 2. Sources (v1)
All via provider plugins (`news.*`, `filings.*`, `transcripts.get`, `social.mentions`, `macro.series`).

| Source | Content | Access |
|---|---|---|
| **SEC EDGAR** | 8-K, 10-K/Q, S-1, Form 4, 13F | **No key** (10 req/s, User-Agent with contact email) |
| **Company IR / press-release RSS** | Press releases | No key; feed URLs community-maintained in `data/rss_feeds.yaml` |
| Finnhub, Alpaca (Benzinga feed), FMP, Tiingo, Marketaux, Alpha Vantage | Headlines, summaries, tickers | Free keys (limits vary) |
| Earnings transcripts | Prepared remarks + Q&A | FMP / Finnhub (usually paid) — demo has samples |
| Reddit | r/stocks, r/investing, r/wallstreetbets, r/SecurityAnalysis | Free OAuth app, personal/non-commercial use |
| StockTwits | Labeled bull/bear posts | If API access available |
| Macro | FRED, BLS, Treasury | Free |

Only metadata, user-visible snippets and links are stored for vendor news by default; full text is fetched only where the user's provider returns it, and stays in the local cache.

## 3. Pipeline
```
ingest → normalize → dedupe (MinHash/SimHash on title+body) → entity link (ticker/issuer NER)
  → classify event type → sentiment (doc + entity-level) → cluster into "stories"
  → importance score → persist (DuckDB + sqlite-vec) → publish to in-process event bus `events`
```

## 4. Functional requirements
| ID | Requirement |
|---|---|
| NS-1 | Entity linking: map company mentions to `issuer_id` using ticker cashtags, alias dictionary (names, brands, subsidiaries), and an NER model; confidence score per mention; drop < 0.6. |
| NS-2 | **Entity-level sentiment**: a single article about "AMD gaining share from INTC" is +AMD, −INTC. Use aspect/target-based sentiment (FinBERT fine-tuned on target-marked spans, or LLM with JSON schema for high-importance items). |
| NS-3 | Event taxonomy (~30 types): Earnings beat/miss, Guidance raise/cut, M&A (acquirer/target), Analyst up/downgrade, PT change, Product launch, Regulatory/legal, Executive change, Buyback, Dividend change, Offering/dilution, Supply disruption, Contract win/loss, Recall, Cyber incident, Bankruptcy, Activist stake, Index add/remove, Insider cluster buy, etc. |
| NS-4 | Story clustering: group items about the same event within 48 h (embedding cosine > 0.82 + shared entities); show 1 story card with "N sources". |
| NS-5 | Importance score 0–100: source credibility × event-type weight × entity market cap × novelty × abnormal return/volume at publish time. |
| NS-6 | Sentiment time series per issuer: daily mean, volume-weighted, and **sentiment surprise** = today vs 30-day baseline z-score. |
| NS-7 | Social metrics: mention volume, mention z-score (buzz), bull/bear ratio (StockTwits labels), unique authors; bot/spam filter. |
| NS-8 | Transcript analytics: management tone (prepared vs Q&A), hedging-language ratio, guidance phrases extracted, topic shifts vs prior call, Q&A "evasiveness" heuristic. |
| NS-9 | Filing analytics: 10-K risk-factor diff, 8-K item classification (Item 1.01 material agreement, 2.02 results, 5.02 officer departure…), Form 4 parsed. |
| NS-10 | Feed UI: global feed, ticker feed, watchlist feed, portfolio feed (incl. indirect exposure via graph), filters (event type, sentiment, source, importance ≥ X). |
| NS-11 | Research notes: users write markdown notes attached to tickers/stories; tags; full-text search. |
| NS-12 | Semantic search across news + filings + transcripts + user notes ("companies discussing HBM capacity constraints"). |
| NS-13 | Each item stores `published_at` and `ingested_at`; signals use `ingested_at` to avoid look-ahead. |

## 5. UX
- **Story card:** headline, source favicons stack, time ago, ticker chips (colored by entity-level sentiment), event-type tag, importance bar, 2-line AI summary, "Why it matters" (graph-exposed holdings count).
- **Sentiment panel (ticker):** dual-axis chart (price vs sentiment 7-day EMA), buzz bars underneath, sentiment surprise gauge.
- **Reader:** clean reader view for licensed full text; else snippet + "Open source ↗".
- Real-time: new high-importance items slide in with subtle highlight; never auto-scroll the user.

## 6. Models
Three tiers, chosen automatically by what's installed (`cerno[nlp]` extra) and configured:
1. **Lexicon tier (always on, zero deps):** Loughran-McDonald financial sentiment dictionary (check its license — free for academic/non-commercial use; otherwise ship a permissively licensed alternative) + rule-based event patterns. Works in lite mode.
2. **Local model tier (`cerno[nlp]`):** FinBERT exported to **quantized ONNX** (~110 MB, CPU, ~20 ms/sentence) for doc- and entity-level sentiment (target-marked fine-tune on FiQA / Financial PhraseBank / SEntFiN — check each dataset's license before publishing weights; publish our fine-tuned weights to Hugging Face). Embeddings: `bge-small-en-v1.5` ONNX in `sqlite-vec`. Models downloaded on first use to `models/` with checksum.
3. **LLM tier (optional):** if an LLM provider is configured (Ollama local or cloud key), high-importance or ambiguous items get structured JSON extraction: `{entities:[{ticker, sentiment:-1..1, confidence, rationale}], event_type, summary}`. Budget cap per day configurable; never required.
- Evaluation: labeled set of 2,000 items; target macro-F1 ≥ 0.80 for 3-class sentiment, event-type F1 ≥ 0.75.

## 7. Acceptance criteria
- [ ] With a free news key, ≥ 95% of items for tracked issuers appear < 5 min after provider publish (poll interval within budget).
- [ ] Lite mode (no `nlp` extra) shows lexicon sentiment with a "Basic sentiment" badge; installing the extra upgrades scores on next run without migration.
- [ ] Duplicate rate in global feed < 3%.
- [ ] Entity-level sentiment correctly polarizes ≥ 85% of a 200-item "two-company" test set.
- [ ] Sentiment surprise and buzz z-score available as screener fields and alert triggers.
