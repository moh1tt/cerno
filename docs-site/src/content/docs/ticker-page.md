---
title: Ticker page
description: What the page for a stock or fund shows, and where each number comes from.
---

Open any ticker from search (<kbd>⌘</kbd> <kbd>K</kbd>) or go to `/t/<symbol>`, for example
`/t/AAPL`. A ticker Cerno hasn't stored yet is looked up with your provider and added when
you open it, which costs one call.

## Header

The symbol, company name, exchange and sector, with the latest price and the day's change.
The badge next to the price says whether the quote is real-time, delayed, end-of-day or demo
data, and which provider it came from (see [Live quotes](/cerno/live-quotes/)).

## Overview

- **Price chart**: ranges 1D, 5D, 1M, 6M, YTD, 1Y, 5Y and Max. Hover to read the date,
  close and volume. Markers show splits and dividends; prices are split-adjusted (see
  [Price history](/cerno/prices/)).
- **Cerno Snapshot**: three short insights picked by fixed rules from prices and filings,
  for example "50-day average crossed above the 200-day 4 sessions ago" or "Revenue grew
  11.7% year over year in the quarter ended Sep 26, 2026". Each links to its evidence: the
  Chart tab set up to show it, the Financials tab, or the key stats. The rules cover moving
  averages, the 52-week range, RSI extremes, unusual volume, the 1-year return against SPY,
  and revenue and gross-margin changes against the same quarter a year earlier. The three
  most notable are shown. They describe the data and are not advice.
- **Key stats**: market cap, shares outstanding, 52-week high and low, average volume (3
  months), P/E and P/S (trailing twelve months), dividend yield and beta (2 years of weekly
  returns against SPY). Hover a label for its definition and formula. Statement figures
  come from SEC filings (see [Financial statements](/cerno/fundamentals/)), so these work
  with no API key. A dash means the data isn't available, for example P/E when earnings
  are negative.
- **About**: the company description, sector, industry, employees, listing date, country
  and SEC CIK, from your profile provider.

The right-hand column has news and the supply-chain graph. News needs a news provider key;
the graph arrives in a later release.

Funds (ETFs) skip company facts. A delisted security shows a banner with its delisting
date; its prices and filings stop there.

## Chart

A full chart with one crosshair across its panes.

- **Intervals**: 1m, 5m, 15m, 1h, 1D, 1W and 1M (keys <kbd>1</kbd>-<kbd>7</kbd>). Intraday
  intervals need a provider with minute bars (Alpaca, Tiingo or Polygon free keys); demo
  mode simulates them.
- **Chart types**: candles (up candles hollow, down filled), bars, line, area and
  Heikin-Ashi.
- **Indicators**, up to six: on the price, SMA, EMA, Bollinger bands, VWAP and a volume
  profile; in their own panes, RSI, MACD, ATR and OBV. Click the settings icon on an
  indicator to change its periods; hover its name for the formula. Cerno computes them from
  the stored bars and loads enough earlier history that the first visible value is already
  correct. VWAP restarts each session on intraday bars and starts at the first bar on daily
  ones.
- **Compare**: type up to five symbols to overlay them. The price axis switches to percent
  change from the first visible bar. Indicators drawn on the price are hidden while
  comparing; those in their own panes stay.
- **Live**: during the session the last bar follows the live quote (intraday bars follow the
  minute stream). Indicator values for the forming bar catch up on the next refresh.
- **Keyboard**: <kbd>←</kbd> <kbd>→</kbd> scroll, <kbd>+</kbd> <kbd>−</kbd> zoom. Scroll and
  pinch work too.
- **View as table** lists every bar with its indicator values.

The chart setup is part of the page address, so a link opens the same view. Cerno also
remembers your last setup for the next ticker you open.

## Financials

The income statement, balance sheet and cash flow come from the company's SEC filings
(SEC EDGAR is free; add a contact email in setup). Choose **Annual**, **Quarterly** or
**TTM** (the four quarters ending at each date; balance sheets show the quarter-end values).
Ten periods show, newest on the left.

- Each line has a ten-period **trend** sparkline and its change against a year earlier.
- **Click a line** for a bar chart; for dollar lines it adds the line's share of revenue
  (or of total assets on the balance sheet) as a margin line.
- **Common size** shows every dollar line as a share of revenue or of total assets.
- Values in *italic* are derived, for example Q4 as the fiscal year minus three quarters.
  An <sup>R</sup> marks a value a later filing restated. Hover a value for its filing.
- **As first reported** shows each period as the company first filed it, before
  restatements. By default you see the latest filed figures.
- **CSV** and **XLSX** download the table as shown (values in dollars, not common size).

## Valuation

**Multiples vs their own history.** P/E, EV/EBITDA, EV/Sales and P/FCF, weekly over 5 or
10 years. The shaded band is the rolling five-year mean ± one standard deviation, and the
badge gives today's percentile within the window. Each week uses the trailing-twelve-month
figures *as first reported* and public by that week's close, so history never uses later
information. Hover a chart to read any week. Multiples are blank where the denominator is
zero or negative (for example losses).

**Discounted cash flow.** A three-stage model: revenue grows at your rate for five years,
the growth fades in a straight line to terminal growth over years six to ten, and a growing
perpetuity follows. Free cash flow is revenue times your margin.

- Four sliders: growth, free-cash-flow margin, discount rate (WACC) and terminal growth.
  Marks show the history, TTM and computed defaults. Arrow keys move a slider one step.
- **WACC** = E/V·(r_f + β·5%) + D/V·r_d·(1−t). r_f is the 10-year Treasury from FRED; without
  a free FRED key Cerno uses 4.25% and says so. β is the 2-year weekly beta, r_d is interest
  expense over debt, and t is the effective tax rate.
- The **sensitivity table** shows the value per share across ±1 point of WACC and ±0.5 point
  of terminal growth; the outlined cell is your current pair.
- **What the price implies** (reverse DCF): the constant yearly free-cash-flow growth over ten
  years that makes the model equal today's enterprise value, next to the last five years'
  revenue growth and your assumption.
- Your assumptions are saved per ticker in this browser. **Reset** returns to the defaults.

The model reruns in your browser as you drag; Cerno's tests check it against the server's
Python implementation. Research only, not advice.

## Ownership

**Insider transactions** lists every trade insiders reported on SEC Form 4, newest first:
who, their role, the type of transaction, shares (negative when they gave shares up), price,
value and what they owned afterwards.

Only **open-market buys and sales** count as signals. Grants, option exercises, tax
withholding and gifts are listed in grey but never counted as buying or selling; **Buys and
sales only** hides them.

- **Net open-market buying, 12 months**: dollars bought minus dollars sold.
- The monthly chart puts buying above the line and selling below it.
- **Cluster buy** appears when three or more insiders bought within 30 days.

Trades count from the day their Form 4 was public. The footer says which period the data
covers: SEC EDGAR returns the latest Form 4 filings, which may cover less than 12 months for
busy filers.

Insider trades need [SEC EDGAR](/cerno/providers/sec-edgar/) (free; contact email only) or
[Finnhub](/cerno/providers/finnhub/) (free key).

**Institutional holders** come from the 13F reports that managers with over $100M in US
equities file each quarter. The section shows:

- **Institutional ownership**: shares reported by 13F filers ÷ shares outstanding, with the
  change in points since the previous quarter and a quarter-by-quarter table. It can exceed
  100% because lent shares are reported twice.
- **13F holders**, with how many opened a new position and how many sold out.
- The **top 20 holders** by shares, with value, change in shares and change in percent
  (**New** for a first position).

A quarter appears once its 45-day filing deadline has passed. Options and bonds are left out.

This data is **opt-in**: turn on **13F institutional holders** in **Settings › Jobs**. The job
downloads SEC's quarterly 13F data (about 100 MB per quarter; it keeps two quarters), then
matches the securities, which 13F lists by CUSIP, to tickers through
[OpenFIGI](/cerno/providers/openfigi/). Matching takes a few runs for the long tail of
small holdings. It needs [SEC EDGAR](/cerno/providers/sec-edgar/).

## Filings

Every SEC filing for the company, newest first. Filter by type: annual and quarterly reports,
8-Ks, proxies, insider forms, 13D/G stakes and registrations. Dates are when the SEC accepted
the filing, in New York time.

Pick a filing to read it beside the list (on a phone it opens full screen; **All filings**
goes back). 10-Ks and 10-Qs are split into their Items: open at **Risk factors**, jump to
**MD&A**, or choose any Item from the **Section** menu. **Open on sec.gov** shows the original.

For a 10-K, **Changes vs prior 10-K** compares its risk factors with the previous year's,
sentence by sentence:

- **+ added**: new this year.
- **~ edited**: reworded (hover or focus to see last year's wording); a changed year or figure
  counts as an edit, not a new risk.
- **− removed**: listed below the text.

**Changes only** folds paragraphs where nothing changed. Some companies put their risk factors
in an exhibit rather than Item 1A; the comparison then says it couldn't find them.

Reading filings needs [SEC EDGAR](/cerno/providers/sec-edgar/) (free; it only asks for a contact
email). Demo data includes the list of filings but not their text.

## Tabs and shortcuts

Press <kbd>[</kbd> and <kbd>]</kbd> to move between tabs. Overview, Chart, Financials,
Valuation, Ownership and Filings are ready today; the other tabs say which release brings them. Press <kbd>?</kbd> for every shortcut.
