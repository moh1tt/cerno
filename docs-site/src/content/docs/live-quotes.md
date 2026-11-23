---
title: Live quotes
description: How Cerno streams and polls quotes, what the freshness badges mean, and market hours.
---

Cerno follows quotes for the symbols you're looking at and the ones on your watchlists and
in your portfolios. Prices update on screen as they arrive, through one connection between
your browser and Cerno.

## Streaming or polling

- **Streaming** (Finnhub or Alpaca, both free): trades arrive as they happen. A free
  connection covers a limited number of symbols (Finnhub 50, Alpaca 30). Symbols you have
  open come first.
- **Polling**: symbols beyond the stream's limit, or all symbols when no streaming provider
  is set up, are fetched in batches. Cerno picks the interval so polling uses at most a
  quarter of the provider's limits, leaving the rest for prices and fundamentals. With
  Tiingo's free plan that's about every 6 minutes. Outside trading hours it polls every 15
  minutes.
- **Demo**: without any provider, a simulated session replays so the screens stay alive.
  Simulated and real prices are never mixed.

If a stream keeps failing, Cerno polls instead for five minutes and then tries the stream
again.

## Freshness badges

| Badge | Meaning |
| --- | --- |
| **Live** | Streaming, real-time. |
| **Live (IEX)** | Real-time from the IEX exchange only. IEX is a small share of trading, so its prices can differ slightly and its volume is much lower. |
| **Delayed ~15m** | The provider's free plan is 15 minutes behind. |
| **Polling 60s** / **Polling 6m** | Fetched at that interval; the price can be up to that old. |
| **Demo** | Simulated. |

The status bar at the bottom shows what the feed is doing, for example
`Polling · Tiingo · every 6m · 3 symbols`.

## Index strip

The top bar shows SPY, QQQ and IWM, the ETFs that track the S&P 500, the Nasdaq-100 and the
Russell 2000, with the day's change. Hover for the price, its badge and the time. VIX and
the 10-year yield arrive with the Markets page.

## Market hours

The status bar shows the market state from the NYSE calendar built into Cerno: pre-market
(4:00–9:30 AM ET), open (9:30 AM–4:00 PM), after hours (until 8:00 PM) and closed. It knows
exchange holidays and early closes (1:00 PM on the day after Thanksgiving, and on July 3
and Christmas Eve when they fall on a weekday). The same calendar decides when a day's
price bar is final.
