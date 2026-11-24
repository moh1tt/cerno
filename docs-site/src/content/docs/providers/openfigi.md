---
title: OpenFIGI
description: Free, keyless FIGI identifiers and security types, which is how Cerno tells ADRs and ETFs apart from common stock.
---

**Key:** none · **Limit:** 25 requests/minute, 10 tickers each · **Best for:** FIGIs and ADR flags

OpenFIGI is run by Bloomberg and maps tickers to the open [FIGI](https://www.openfigi.com/about/figi)
standard. Cerno uses it to give every listing a stable, vendor-neutral identifier and to learn
what kind of security it is.

## Setup

Nothing to do: OpenFIGI needs no key and is on by default. It does nothing in demo mode. Once a
real company list is synced (for example from [SEC EDGAR](/cerno/providers/sec-edgar/)), the
**FIGIs & security types** job sends tickers to OpenFIGI. It runs right after the first sync and
then daily at 6:45 AM Eastern.

You can turn it off under **Settings › Providers**. Listings then keep whatever type the company
list gave them.

## Capabilities

| Capability | What you get |
|---|---|
| `reference.identifiers` | Composite FIGI, share-class FIGI and security type for US tickers |
| `reference.cusip` | The US listing a CUSIP belongs to; the opt-in 13F job uses it to match institutional holdings to tickers |

## What the types mean

| OpenFIGI says | Cerno stores |
|---|---|
| Depositary Receipt (ADRs, NY registry shares) | `adr` |
| ETP | `etf` |
| Common Stock, REIT | `common` |
| Partnership Shares (MLPs) | `partnership` |
| Preference, Unit, Right, Warrant | `preferred`, `unit`, `right`, `warrant` |

## Things to know

- **Pace.** Without a key, OpenFIGI allows 25 requests a minute, 10 tickers each. A run checks up
  to 2,500 listings (about 10 minutes): watchlist and portfolio symbols first, then S&P 500
  members and core ETFs, then the rest over later days. Each listing is checked again after 180 days.
- **Types stick.** Once OpenFIGI has typed a listing, a company-list provider can't overwrite it.
- **What is sent:** tickers only, with the exchange code `US`. Share classes go out as `BRK/B`
  (OpenFIGI's spelling) and come back as `BRK-B`.

Read OpenFIGI's [terms of service](https://www.openfigi.com/docs/terms-of-service).
