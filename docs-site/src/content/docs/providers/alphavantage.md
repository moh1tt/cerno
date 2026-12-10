---
title: Alpha Vantage
description: Free key for financial statements, company overviews and news with sentiment scores.
---

**Key:** free · **Limit:** 25 requests/day · **Best for:** news sentiment, backup fundamentals

## Get a free key

1. Fill in the short form at [alphavantage.co/support/#api-key](https://www.alphavantage.co/support/#api-key).
   The key appears on the page straight away.
2. Add it to `.env` and restart Cerno:

   ```bash
   ALPHAVANTAGE_API_KEY=your-key-here
   ```

3. Run `uv run cerno doctor`. Alpha Vantage should show as configured.

Alpha Vantage only accepts the key in the request URL. Cerno sends it to Alpha Vantage only and
strips it from any log line, so it never ends up in your logs or the browser.

## Capabilities (free plan)

| Capability | What you get |
|---|---|
| `news.headlines` | News with a sentiment score per article and per ticker |
| `fundamentals.statements` | Annual and quarterly income statement, balance sheet and cash flow, mapped to US-GAAP concepts |
| `reference.profile`, `reference.search` | Sector, industry, description, CIK; US symbol search |
| `bars.daily` | Unadjusted daily bars for the last 100 sessions |
| `quotes.snapshot` | Latest price, open/high/low, previous close and volume for the latest trading day |

## Free plan limits

- **25 requests a day.** That's very few, so Cerno uses Alpha Vantage as a fallback: other
  providers come first, every response is cached, and one statements request uses 3 calls.
- **Filing dates are estimated.** Alpha Vantage doesn't say when statements were filed, so Cerno
  treats each one as public at the SEC's latest regular deadline (90 days after year end, 45 days
  after a quarter). Historical analysis therefore never uses a number before it was available.
- **Adjusted prices and full price history are premium.** Cerno uses Tiingo, Polygon or FMP for those.

Read Alpha Vantage's [terms of service](https://www.alphavantage.co/terms_of_service/).
