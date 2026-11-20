# Demo graph subset

Supplier, customer, competitor, partner and investor relations among the demo
companies (plus a few non-listed counterparties such as Samsung, SK hynix, Foxconn and
OpenAI), in the open dataset format of `docs/feature-prds/M5-relationship-graph.md §7`:
`entities.jsonl` and `edges.jsonl`, one record per line.

Every edge is `method: "disclosed"` and cites a **verbatim quote** from the latest
annual report (10-K / 20-F) on sec.gov. Weights are only set when the filing states a
number (e.g. Amazon = 10.6% of UPS revenue; ~95% of Broadcom's wafers from TSMC).

Validate offline (runs in CI) and re-check quotes against SEC (network):

```bash
uv run pytest tests/test_graph_dataset.py
CERNO_SEC_USER_AGENT="Your Name you@example.com" \
  uv run python scripts/verify_graph_evidence.py data/demo/graph
```

Licence: CC BY 4.0, like the full dataset in `data/graph/` (quotes are from US
public-domain SEC filings).
