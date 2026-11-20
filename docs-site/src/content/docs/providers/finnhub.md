---
title: Finnhub
description: Free real-time US trade stream, quotes, news and earnings calendar.
---

**Key:** free · **Limit:** 60 calls/min, 30/s · **Best for:** live watchlist prices, company news, earnings dates

## Get a free key

1. Go to [finnhub.io/register](https://finnhub.io/register) and create an account (email, or sign in with Google).
2. Open the [dashboard](https://finnhub.io/dashboard). Your **API key** is shown at the top.
3. Add it to `.env` in your Cerno folder, then restart Cerno:

   ```bash
   FINNHUB_API_KEY=your-key-here
   ```

4. Run `uv run cerno doctor`. Finnhub should show as configured.

The key stays on your machine. Cerno sends it to Finnhub only, in a request header (in
the URL for the WebSocket stream), and never logs it or sends it to the browser.

## Capabilities

| Capability | What you get |
|---|---|
| `quotes.stream` | Real-time last-trade prices over a WebSocket, up to 50 symbols at once |
| `quotes.snapshot` | Last price, open, high, low and previous close (one call per symbol) |
| `reference.search`, `reference.profile` | US symbol search; company name, exchange, industry, IPO date, website |
| `news.headlines` | Company news from the last 7 days, or general market news |
| `calendar.earnings` | Upcoming and recent earnings dates with timing (before open / after close) and EPS estimates |
| `estimates.surprises` | Reported vs. estimated EPS for recent quarters |
| `ownership.insiders` | Insider transactions summary (SEC EDGAR remains the primary source) |

## Not on the free plan

Price history (daily and intraday candles), consensus estimates, splits and dividends need
a paid Finnhub plan, so Cerno doesn't ask Finnhub for them. Add Alpaca, Tiingo, FMP or
Polygon for price history.

## Notes

- Cerno paces its own requests to stay under 60/min. Asking for quotes or news on many
  symbols at once uses one call per symbol, so very large requests are capped at 10 symbols.
- Free-plan terms are for personal use. Read Finnhub's [terms of service](https://finnhub.io/terms-of-service).
