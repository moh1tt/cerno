---
title: Polygon.io (Massive)
description: Free key for daily bars, splits, dividends, ticker reference data and news.
---

**Key:** free · **Limit:** 5 requests/minute · **Best for:** clean daily bars and corporate actions

Polygon.io now operates under the name Massive; existing keys and the `api.polygon.io` API keep working.

## Get a free key

1. Sign up at [polygon.io](https://polygon.io/dashboard/signup).
2. Open the dashboard's **Keys** page and copy the default key.
3. Add it to `.env` and restart Cerno:

   ```bash
   POLYGON_API_KEY=your-key-here
   ```

4. Run `uv run cerno doctor`. Polygon should show as configured.

Cerno sends the key in a request header, never in the URL, and never to the browser.

## Capabilities (free plan)

| Capability | What you get |
|---|---|
| `bars.daily` | 2 years of daily bars, raw or split-adjusted |
| `corporate.splits`, `corporate.dividends` | Split history; cash dividends with declaration, record and pay dates |
| `reference.profile`, `reference.search` | Name, exchange, CIK, FIGI, industry, employees, listing date; US symbol search |
| `news.headlines` | Company news with publisher and related tickers |

## Free plan limits

- **5 requests a minute.** Cerno counts calls and moves to the next provider when the minute is
  used up, then comes back. Responses are cached, so revisiting a ticker costs nothing.
- **No total-return series.** For dividend-adjusted history Cerno uses Tiingo or FMP.
- **Real-time quotes, snapshots and intraday bars need a paid plan** and aren't used yet.

Read Polygon's [terms of service](https://polygon.io/legal/terms).
