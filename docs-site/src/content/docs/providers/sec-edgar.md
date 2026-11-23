---
title: SEC EDGAR
description: Free, keyless US filings, XBRL fundamentals and insider trades.
---

**Key:** none — just a contact User-Agent · **Limit:** 10 requests/s · **Data:** US public domain

SEC EDGAR gives Cerno fundamentals, filings and insider transactions for every US-listed
company at no cost. The SEC asks automated tools to identify themselves, so set:

```bash
# .env
CERNO_SEC_USER_AGENT="Your Name you@example.com"
```

Without it the provider stays off and `cerno doctor` reminds you.

## Capabilities

| Capability | What you get |
|---|---|
| `reference.search`, `reference.universe` | SEC's list of ~10,000 listed operating companies |
| `reference.profile` | Name, CIK, exchange, SIC industry (classifies companies, see [Sectors & industries](/cerno/taxonomy/)), country, website |
| `fundamentals.facts_asreported` | XBRL facts exactly as filed, every filing's version (point-in-time) |
| `fundamentals.shares` | Cover-page shares outstanding (all classes summed) |
| `filings.list`, `filings.document` | The latest ~1,000 filings per company and their text |
| `filings.latest` | SEC's latest-filings feed across all companies (the last few business days); refreshes [statements](/cerno/fundamentals/#when-data-is-fetched) when a company files |
| `ownership.insiders` | Form 4 non-derivative transactions from the 8 most recent filings |

## Notes

- A fact becomes visible at 23:59:59 New York time on its filing date, so backtests never
  see a number before it was public.
- Institutional holdings (13F) arrive later as a background sync of SEC's quarterly data sets.
- [SEC: Accessing EDGAR data](https://www.sec.gov/os/accessing-edgar-data)
