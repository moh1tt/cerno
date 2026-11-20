---
title: FRED
description: Free macro data from the St. Louis Fed — rates, inflation, employment and credit spreads.
---

**Key:** free · **Limit:** 120 requests/minute · **Best for:** macro series

## Get a free key

1. Create a free account at [fredaccount.stlouisfed.org](https://fredaccount.stlouisfed.org/login/secure/).
2. Open [API Keys](https://fredaccount.stlouisfed.org/apikeys), choose **Request API Key**, and describe
   your use (for example "personal research with Cerno").
3. Add the key to `.env` and restart Cerno:

   ```bash
   FRED_API_KEY=your-key-here
   ```

4. Run `uv run cerno doctor`. FRED should show as configured.

FRED only accepts the key in the request URL. Cerno sends it to FRED only and strips it from
any log line, so it never ends up in your logs or the browser.

## Capabilities

| Capability | What you get |
|---|---|
| `macro.series` | Any FRED series by id: `DGS10` (10-year Treasury), `CPIAUCSL` (CPI), `UNRATE`, `BAMLH0A0HYM2` (high-yield spread), `T10Y2Y` and 800,000+ more |

## Things to know

- **Current values only.** FRED returns today's version of each series. Revised series such as
  GDP show their latest revisions for past dates; earlier vintages aren't available in Cerno yet.
- **Gaps** (holidays, missing releases) show as empty values rather than zero.

Read FRED's [terms of use](https://fred.stlouisfed.org/legal/). Some series are owned by third
parties and carry their own copyright notice on the series page.
