---
title: Screener
description: Filter stocks with the Cerno screener query language.
---

The screener lets you filter the full universe (~8 000 US equities) using a simple expression language. Access it via **Screener** in the nav (shortcut: `S`).

## Query language

Filters are written as expressions joined by `AND`. Each filter is `field operator value`.

```
pe_ttm < 15 AND quality_pct > 70 AND sector = Technology
```

### Operators

| Operator | Meaning |
|----------|---------|
| `<`, `>`, `<=`, `>=` | Numeric comparison |
| `=`, `!=` | Equality (also works for strings) |
| `IN (a, b, c)` | Membership |
| `BETWEEN a AND b` | Range (inclusive) |

### Available fields

**Price & market data**

| Field | Description |
|-------|-------------|
| `price` | Last closing price |
| `mkt_cap` | Market cap (USD) |
| `volume` | Average 20-day volume |
| `beta` | 1-year beta |
| `pct_chg_1d/1w/1m/3m/1y` | Price change % |

**Valuation**

| Field | Description |
|-------|-------------|
| `pe_ttm` | Trailing P/E |
| `pb` | Price/book |
| `ev_ebitda` | EV/EBITDA |
| `ps_ttm` | Price/sales TTM |
| `fcf_yield` | FCF yield |
| `div_yield` | Dividend yield |

**Fundamentals**

| Field | Description |
|-------|-------------|
| `gross_margin` | Gross margin % |
| `operating_margin` | Operating margin % |
| `net_margin` | Net margin % |
| `roe` | Return on equity |
| `roa` | Return on assets |
| `debt_equity` | Debt/equity ratio |
| `quick_ratio` | Quick ratio |

**Factor scores (percentile, 0–100)**

| Field | Description |
|-------|-------------|
| `quality_pct` | Quality composite percentile |
| `value_pct` | Value composite percentile |
| `momentum_pct` | Momentum composite percentile |
| `low_vol_pct` | Low-volatility percentile |
| `size_pct` | Size factor percentile |
| `cerno_score` | Cerno composite score (0–100) |

**Classification**

| Field | Values |
|-------|--------|
| `sector` | GICS sector name |
| `industry` | GICS industry name |
| `exchange` | `NYSE`, `NASDAQ`, `AMEX`, … |

## Preset screens

The screener includes built-in presets accessible from the **Presets** button:

- Quality & Value — high quality, cheap valuation
- Momentum — strong 6-month momentum, low reversal risk  
- Low Volatility — defensive, low-beta stocks
- Dividend Growers — growing dividends, low payout ratio
- Small-Cap Value — sub-$2B market cap, high quality

## Exporting results

Click **Export** (top-right of the results table) to download a CSV of the current screen.

## Saving a screen

Screens are saved automatically in browser local storage. Use the **Save** button to give a screen a name you can find again from the preset list.

## Running a screen in Python

```python
from cerno.quant.screener import parse_query, run_screen

# (requires the cerno DuckDB to be populated)
chips = parse_query("pe_ttm < 15 AND quality_pct > 70")
rows, total = run_screen(duck, chips, limit=100)
for row in rows:
    print(row.ticker, row.cerno_score)
```
