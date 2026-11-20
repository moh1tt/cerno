---
title: Alpaca
description: Free real-time IEX quotes, full-market price history, Benzinga news and corporate actions.
---

**Key:** free account · **Limit:** 200 calls/min · **Best for:** live quotes, price history since 2016, news

## Get free keys

1. Sign up at [app.alpaca.markets/signup](https://app.alpaca.markets/signup). You don't need to
   fund an account or complete brokerage onboarding for market data.
2. In the dashboard, make sure the **Paper** account is selected (top left), then open
   **API Keys** on the home page and click **Generate New Keys**.
3. Copy both values (the secret is shown only once) into `.env` and restart Cerno:

   ```bash
   ALPACA_API_KEY_ID=PK...
   ALPACA_API_SECRET_KEY=...
   ```

4. Run `uv run cerno doctor`. Alpaca should show as configured.

Paper keys are enough: Cerno only reads market data and the list of tradable symbols. It
never places orders. Keys are sent to Alpaca in request headers (and in the first stream
message), never logged and never sent to the browser.

## Capabilities

| Capability | What you get |
|---|---|
| `quotes.stream` | Real-time trades with bid/ask from the IEX exchange, up to 30 symbols on the free plan |
| `quotes.snapshot` | Last trade, bid/ask, day open/high/low and previous close for many symbols in one call |
| `bars.daily` | Full-market (consolidated) daily bars since 2016, split- or dividend-adjusted |
| `bars.intraday` | 1, 5, 15, 30 and 60-minute bars, consolidated, 15 minutes behind on the free plan |
| `news.headlines` | Benzinga newswire headlines and summaries |
| `reference.universe`, `reference.search` | Every US-listed symbol Alpaca supports |
| `corporate.splits`, `corporate.dividends` | Split ratios and cash dividends with ex, record and pay dates |

## Free plan limits

- **Real-time prices come from IEX only**, one exchange with a few percent of US volume.
  Last-trade prices track the market closely, but IEX volume isn't the day's volume, so
  Cerno doesn't show it as such and labels these quotes "IEX".
- **The last 15 minutes of consolidated data are paid**, so intraday bars stop 15 minutes ago.
- The paid **Algo Trader Plus** plan streams all US venues. If you have it, set
  `ALPACA_FEED=sip`. The **Test** button (and `cerno doctor`) detects which plan your keys have.

Read Alpaca's [disclosures and terms](https://alpaca.markets/disclosures).
