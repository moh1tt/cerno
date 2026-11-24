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

## Tabs and shortcuts

Press <kbd>[</kbd> and <kbd>]</kbd> to move between tabs. Overview is ready today; the
other tabs say which release brings them.
