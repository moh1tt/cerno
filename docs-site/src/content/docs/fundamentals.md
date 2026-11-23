---
title: Financial statements
description: How Cerno turns SEC filings into standardized, point-in-time income statements, balance sheets and cash flows.
---

Cerno builds income statements, balance sheets and cash-flow statements for any US-listed
company from the XBRL data companies file with the SEC. This is free and needs no key, only
[SEC EDGAR](/cerno/providers/sec-edgar/) set up.

## Where the numbers come from

Companies tag every number in their filings with an XBRL concept, but they don't all use the
same tags: Apple's revenue is `RevenueFromContractWithCustomerExcludingAssessedTax`, a utility's
might be `RegulatedAndUnregulatedOperatingRevenue`. Cerno's open
[concept map](https://github.com/moh1tt/cerno/blob/master/data/fundamentals/xbrl_map.yaml)
lists, for each line item, the tags that mean it, in priority order. For every filing, the
first tag the company reported wins.

A few items can be **derived** when a company doesn't report them directly. For example,
gross profit is revenue minus cost of revenue, using numbers from the same filing. Derived
values are always marked as derived.

Line items a company doesn't report stay empty. Banks have no "current assets", and some
industrial companies don't show an operating-income line. Cerno doesn't fill these in with
guesses.

## Point in time

Every value keeps the date its filing became public. Ask for the statements **as of** a past
date and you get only what had been filed by the end of that day (New York time), the way the
numbers looked then. A backtest of 2018 never sees a 2019 filing.

- **Restated** values: a company's next 10-K repeats last year's numbers, sometimes changed.
  Cerno keeps both. You see the latest version known on your date, flagged as restated when it
  differs from what was first reported.
- **Annual** columns come only from annual reports (10-K, 20-F, 40-F).
- **Quarterly** columns come from 10-Qs. Companies don't file a fourth-quarter report, so Q4
  is the fiscal year minus the first three quarters. That's done only for amounts, never for
  per-share values or share counts, and Q4 is marked as derived.

## When data is fetched

- Companies on your watchlists or in your portfolios, and S&P 500 members, are fetched by the
  **Fundamentals** job: daily at 7:00 AM Eastern, up to 150 companies a run, each refreshed
  every 30 days.
- Any other company is fetched the first time you open it, which takes a couple of seconds.

The job's progress is under **Settings › Jobs**, and its data is under **Settings › Data health**.

## Known gaps

- **Quarterly cash flows:** most companies report cash flows year-to-date in their 10-Qs
  (six and nine months), so quarterly cash-flow columns are often empty for now. Working out
  single quarters from those is planned.
- **Company-specific tags** (for example a utility's own capital-expenditure tag) can't be
  mapped.

## Improve the map

Found a missing or wrong value? The map is plain YAML and public domain. See its
[README](https://github.com/moh1tt/cerno/blob/master/data/fundamentals/README.md) for how to
add a tag, then open a pull request.
