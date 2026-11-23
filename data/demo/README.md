# Demo dataset

Bundled data that keeps every screen populated with zero keys. Built deterministically by
`scripts/build_demo.py`; served by the `demo` provider plugin. Never vendor data.

| File                 | Contents                                                                                                          | Source                                                   |
| -------------------- | ----------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| `securities.parquet` | 50 tickers across 11 sectors: name, CIK, exchange, SIC, country                                                   | SEC EDGAR (public domain); sector/industry hand-assigned |
| `facts.parquet`      | Every concept in the [concept map](../fundamentals/xbrl_map.yaml) since 2015, every filing's copy (point-in-time) | SEC EDGAR company facts                                  |
| `shares.parquet`     | Cover-page shares outstanding                                                                                     | SEC EDGAR                                                |
| `filings.parquet`    | Latest 12 filings per form type (10-K, 10-Q, 8-K, 4, …)                                                           | SEC EDGAR                                                |
| `bars_1d.parquet`    | ~5 years of daily OHLCV per ticker, indexed by session                                                            | **Simulated**                                            |
| `bars_1m.parquet`    | Two sessions of 1-minute bars that loop for the live replay                                                       | **Simulated**                                            |
| `estimates.parquet`  | Consensus EPS/revenue for the next 4 quarters and 2 years                                                         | **Simulated**                                            |
| `surprises.parquet`  | Last 8 quarters: SEC actuals vs simulated estimates                                                               | SEC + **simulated**                                      |
| `manifest.json`      | Version, seed, anchor date                                                                                        | —                                                        |
| `news/*.jsonl`       | ~300 sample headlines with entity-level sentiment and event type                                                  | **Handwritten, fictional** ([rules](news/README.md))     |
| `graph/*.jsonl`      | 37 supplier/customer/competitor/partner edges with quotes                                                         | SEC 10-K/20-F quotes ([details](graph/README.md))        |

## How prices are simulated

A market factor and one factor per sector drive geometric Brownian motion with Poisson
jumps (≈ 4/yr). Sector parameters (beta, vols, drift) live in
`src/cerno/providers/builtin/demo/universe.py`. Each path is rescaled so its last close
sits at a sector-typical P/E on the company's real latest annual EPS, so valuation
screens look plausible. The intraday loop is a Brownian bridge that starts and ends at
the last close, so replay never jumps when it wraps.

Three index ETFs (SPY, QQQ, IWM) have simulated prices only, with no company,
filings or fundamentals. They keep the top bar's index strip moving in demo mode, and their
final closes are round numbers, not real prices.

At runtime the plugin shifts sessions so the last daily bar is the previous weekday, and
the minute loop runs on the wall clock (holidays are not modelled).

## Rebuild

```bash
uv run python scripts/build_demo.py              # synthetic tables, offline, byte-identical
CERNO_SEC_USER_AGENT="Your Name you@example.com" \
  uv run python scripts/build_demo.py --fetch-sec  # also refresh SEC tables (network)
```

Licence: CC0-1.0 (SEC data is US public domain; the synthetic data is generated), except
`graph/`, which is CC BY 4.0 like the full relationship dataset.
