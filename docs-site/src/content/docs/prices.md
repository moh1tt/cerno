---
title: Price history
description: How Cerno fetches, stores and adjusts daily prices within free provider budgets.
---

Cerno keeps daily open, high, low, close and volume for every security you look at, from a
provider that offers daily prices (in order of preference: Polygon, Tiingo, Financial
Modeling Prep, Alpha Vantage, Twelve Data). Without one, demo mode shows simulated prices.
Once you add a provider, simulated prices are replaced with real ones the next time each
ticker is fetched, and they never fill gaps in real history.

## When prices are fetched

- **When you open a ticker**, Cerno fetches whatever is missing up to the last close, at most
  the last two years, in one request.
- **Every weekday at 5:30 PM Eastern**, the **Daily prices** job brings the companies on your
  watchlists and in your portfolios, S&P 500 members and the core ETFs up to date. It then
  fills in older history, five years per request, until it reaches the start of the
  provider's data.

A day's bar counts as final from 5:00 PM Eastern. The job's progress is under
**Settings › Jobs**, and its data is under **Settings › Data health**.

## Staying within free limits

Every provider call counts against that provider's limits, which Cerno tracks per minute, day
and month. Background jobs only use a provider while more than **20%** of its daily and
monthly budget is left, so the rest of the day's calls stay free for opening tickers. A
history backfill that runs out simply continues the next day. When a provider's hourly limit is reached
(Tiingo's free plan allows 50 calls an hour), the job waits for it to reset and carries on;
**Settings › Jobs** shows when it continues.

How far back you get depends on the provider: Polygon's free plan has two years, Tiingo has
30+ years, and Alpha Vantage's free plan has the last 100 sessions.

## Adjustments

Prices are stored exactly as traded. Splits and dividends are fetched separately, and prices
can be shown three ways:

- **Split-adjusted** (default): prices before a split are divided by its ratio, so a 4-for-1
  split doesn't look like a 75% crash.
- **Total return**: also reinvests dividends, so returns include them.
- **Raw**: prices as they traded that day.

The formulas are in the
[quant methodology](https://github.com/moh1tt/cerno/blob/master/docs/05-quant-methodology.md).
Split and dividend data come from Polygon, Tiingo, FMP or Alpaca. Without one of them,
split-adjusted and total-return prices equal raw prices, and Cerno says so.

## Weekly and monthly bars

Weekly and monthly bars are built from the daily ones: the first open, the highest high, the
lowest low, the last close and the total volume of each week or month.

## Market cap

Each day's market cap is that day's close times the shares outstanding the company had
reported by then (from its SEC filings), so a backtest never sees a share count before it was
public.

## Intraday bars

With a provider that has intraday prices (Alpaca or Tiingo, both free), Cerno keeps
**1-minute bars for the last 30 days** for the symbols on your watchlists and in your
portfolios. Set `CERNO_INTRADAY_DAYS` in `.env` to keep more or fewer days.

- **When you open a ticker**, the minutes since the last stored one are fetched (up to five
  days, in one request).
- **Every weekday at 4:20 PM Eastern**, the **Intraday prices** job updates watched symbols,
  fills in the rest of the window, and removes minutes older than it.

5-minute, 15-minute and hourly bars are built from the minutes, starting at the 9:30 AM open
(so the last hourly bar is 3:30–4:00 PM). By default only regular trading hours are shown;
pre- and after-market minutes are kept too and can be included.

Tiingo's intraday data covers the IEX exchange only, a small share of all trading, so its
volumes are much lower than the consolidated figures. Alpaca's free plan includes all
exchanges, 15 minutes delayed.

In demo mode, a simulated trading session replays around the current time. It isn't stored.

## Known gaps

- **Exchange holidays** aren't in the calendar yet: on a holiday Cerno asks for a bar that
  doesn't exist and tries again after the next close.
- **Live quotes** arrive next.
