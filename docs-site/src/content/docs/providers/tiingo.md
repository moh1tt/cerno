---
title: Tiingo
description: Free key with 30+ years of daily US price history, splits and dividends.
---

**Key:** free · **Limit:** 50 requests/hour, 1,000/day · **Best for:** long daily price history

## Get a free key

1. Sign up at [tiingo.com](https://www.tiingo.com) and confirm your email.
2. Open [Account › API › Token](https://www.tiingo.com/account/api/token) and copy your token.
3. Add it to `.env` and restart Cerno:

   ```bash
   TIINGO_API_KEY=your-token-here
   ```

4. Run `uv run cerno doctor`. Tiingo should show as configured.

Cerno sends the token in a request header, never in the URL, and never to the browser.

## Capabilities

| Capability | What you get |
|---|---|
| `bars.daily` | 30+ years of daily bars: raw, split-adjusted or total return (splits and dividends) |
| `corporate.splits`, `corporate.dividends` | Split history and cash dividends by ex-date |
| `quotes.snapshot` | Delayed IEX quote with bid and ask, up to 100 symbols per request |
| `bars.intraday` | 1 to 60 minute bars from IEX (IEX volume only, not the whole market) |
| `reference.profile`, `reference.search` | Name, exchange and description; US symbol search |
| `news.headlines` | Company news, if your account includes Tiingo's news add-on |

## Free plan limits

- **50 requests an hour and 1,000 a day.** Cerno caches responses and counts calls, so it
  falls back to another provider instead of hitting the limit.
- **A monthly cap on distinct symbols.** Each new ticker you look at counts once a month.
  Browsing hundreds of tickers will use it up; Cerno then falls back for the rest of the month.
- **News is a paid add-on** for most accounts. If Tiingo says your plan doesn't include it,
  Cerno stops asking Tiingo for news for a day and keeps using it for prices.

Read Tiingo's [terms of use](https://www.tiingo.com/about/terms).
