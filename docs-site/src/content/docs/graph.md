---
title: Supply-chain graph
description: Explore tier 1/2/3 supply-chain relationships and run shock simulations.
---

Cerno's supply-chain graph maps customer, supplier, competitor, and partner relationships between companies. Relationships are sourced from SEC 10-K filings and are cited with evidence (URL, filing form, page quote).

## Graph explorer

Access via the **Graph** tab on any ticker page, or the global Graph view.

- **Search**: type a company name or ticker in the search bar
- **Expand**: click any node to fetch its neighbors
- **Filter by edge type**: use the edge-type chips to show only customers, suppliers, etc.
- **Pan/zoom**: scroll wheel to zoom; drag to pan

### Ego graph (single company)

Shows direct (tier 1) relationships. Click a tier-1 node to load its tier-2 relationships. Edges show confidence (from SEC evidence density) and relationship type.

### Evidence panel

Click an edge → **Evidence** panel shows the SEC filing excerpt that supports it. Includes the form type, filed date, and a direct link to the SEC document.

## Exposure analysis

The **Exposure** view calculates what fraction of a company's revenue is at risk from supply-chain disruptions.

**Formula:** Exposure = Π(edge weights along the shortest path) × customer share at the target.

Minimum exposure threshold: 0.5% (edges below this are pruned from the display but remain in the database).

## Shock simulator

Simulate a revenue shock to one company and see how it propagates through the graph.

1. Select a **target company** and a **shock magnitude** (% revenue decline)
2. Click **Simulate**
3. The result shows each affected company's estimated revenue impact

The simulator also shows a **"priced in" comparison**: how much the current stock prices have moved vs. the implied fundamental impact.

## Sankey view

The Sankey diagram shows the flow of economic exposure from a focal company through its supply chain. Node width is proportional to estimated revenue exposure.

## Contributing graph edges

The graph dataset is CC BY 4.0 and open to contributions. Use the [graph_edge issue form](https://github.com/moh1tt/cerno/issues/new?template=graph_edge.yml) to submit a new relationship with SEC evidence. No code required.

Alternatively, run the extraction CLI on your own filings:

```bash
uv run cerno graph extract --ticker NVDA
uv run cerno graph contribute   # opens a PR draft
```

## Dataset

The bundled dataset covers S&P 500 companies with relationships extracted from recent 10-K filings. Each edge includes:

- Source and target entity
- Relationship type (customer, supplier, competitor, partner)
- Confidence score (0–1)
- Filing evidence (URL, form, quoted text)
- Valid-from date

Dataset license: **CC BY 4.0**. See `data/graph/LICENSE`.
