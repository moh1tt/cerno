---
title: Financial Modeling Prep
description: Free standardized financial statements, company profiles, estimates and corporate actions.
---

**Key:** free · **Limit:** about 250 calls/day · **Best for:** standardized fundamentals, profiles, analyst estimates

## Get a free key

1. Register at [site.financialmodelingprep.com/register](https://site.financialmodelingprep.com/register)
   and confirm your email.
2. Open the [dashboard](https://site.financialmodelingprep.com/developer/docs/dashboard). Your **API Key**
   is shown there.
3. Add it to `.env` and restart Cerno:

   ```bash
   FMP_API_KEY=your-key-here
   ```

4. Run `uv run cerno doctor`. FMP should show as configured.

FMP only accepts the key in the request URL. Cerno sends it to FMP only and strips it from
any log line, so it never ends up in your logs or the browser.

## Capabilities

| Capability | What you get |
|---|---|
| `fundamentals.statements` | Income statement, balance sheet and cash flow, annual, mapped to US-GAAP concepts so they line up with SEC data. Fills [gaps in SEC filings](/cerno/fundamentals/#filling-gaps-with-other-providers) for watched companies |
| `reference.profile` | Sector, industry, description, employees, IPO date, website |
| `reference.search` | US symbol search |
| `estimates.consensus` | Annual EPS, revenue and EBITDA consensus with high/low and analyst counts |
| `bars.daily` | Daily history (raw, split-adjusted or dividend-adjusted) |
| `quotes.snapshot` | Delayed quote, one call per symbol (Cerno prefers Alpaca or Finnhub for quotes) |
| `news.headlines`, `calendar.earnings` | Company and market news; upcoming earnings dates with EPS estimates |
| `corporate.splits`, `corporate.dividends` | Split history and cash dividends with record and pay dates |

## Free plan limits

- **250 calls a day.** Cerno caches every response and counts calls against the daily budget,
  so opening a ticker you've seen before costs nothing. One statements request uses 3 calls.
- **About 5 years** of daily history and annual statements. Quarterly statements and some
  endpoints need a paid plan. When FMP answers "not in your plan", Cerno stops asking FMP for
  that kind of data for a day and uses another provider (SEC EDGAR always has as-reported
  fundamentals), without switching FMP off for anything else.

Read FMP's [terms of service](https://site.financialmodelingprep.com/terms-of-service).
