---
title: Search
description: Finding a ticker or company with the command palette.
---

Press <kbd>⌘</kbd> <kbd>K</kbd> (<kbd>Ctrl</kbd> <kbd>K</kbd> on Windows and Linux) or
<kbd>/</kbd> and start typing. Search runs on your machine, over the companies and funds
Cerno keeps, and usually answers in a few milliseconds.

## What it finds

You can type any of these:

- **A ticker**: `NVDA`, or a share class written any way: `BRK.B`, `BRK-B` or `brk b`.
- **A company name**: `apple`, `bank of america`. Words can come in any order and can be
  cut short (`hath berk` finds Berkshire Hathaway).
- **A brand or nickname**: `google` finds Alphabet, `tsmc` finds Taiwan Semiconductor,
  `s&p 500` finds SPY. The list is in `data/universe/aliases.csv`; add a row if a common
  name doesn't find its company.
- **A former ticker**: `fb` finds Meta, labelled "formerly FB".

Results are ranked: an exact ticker first, then aliases, then exact names, then tickers and
names that start with what you typed. Within each group, S&P 500 members and major ETFs
come first and delisted listings last.

If nothing matches but what you typed looks like a ticker, the palette offers to open it
anyway.

## In the palette

- Each result shows the last price and the day's change once they're known. The
  highlighted result updates live.
- Highlighting a result for a moment loads its chart data in the background, so the page
  opens quickly.
- With an empty search box, the palette lists the tickers you opened recently. They are
  kept in this browser only.
- Pressing <kbd>Enter</kbd> before the results appear opens the best match as soon as it
  arrives.

Prices in the palette come from the same quote providers as the rest of Cerno (see
[Live quotes](/cerno/live-quotes/)). Looking up a symbol for the first time costs one batched
call to the provider, within its limits.

## Before the first sync

Until Cerno has stored its list of companies (the universe sync runs when you add a provider),
search uses your provider's company list directly, kept for an hour. In demo mode that's the
50 demo companies plus SPY, QQQ and IWM.

Company logos aren't shown: Cerno makes no requests to third-party sites from your browser,
so each result gets a coloured letter tile instead.
