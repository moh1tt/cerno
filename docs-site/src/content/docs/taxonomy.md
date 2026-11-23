---
title: Sectors & industries
description: Cerno's open sector and industry taxonomy, and how to fix a company's classification.
---

Cerno groups companies into **11 sectors and 91 industries** using an open taxonomy that
lives in the repo (`data/taxonomy/`, public domain). The names are plain English and are
not any vendor's classification.

| Sector | Examples |
|---|---|
| Technology | Semiconductors · Software · IT Services & Consulting |
| Communications | Telecom Services · Interactive Media & Internet Platforms |
| Consumer Cyclical | Automobiles · Restaurants · Broadline & Internet Retail |
| Consumer Defensive | Beverages · Household & Personal Products · Discount & Warehouse Stores |
| Healthcare | Pharmaceuticals · Biotechnology · Medical Devices & Supplies |
| Financials | Banks · Payments & Transaction Processing · Insurance Brokers |
| Industrials | Aerospace & Defense · Freight, Trucking & Logistics |
| Energy | Integrated Oil & Gas · Pipelines & Midstream |
| Basic Materials | Chemicals · Metals & Mining · Packaging & Containers |
| Utilities | Electric Utilities · Water Utilities |
| Real Estate | REITs · Real Estate Services |

## How a company is classified

1. Every company filing with the SEC has a SIC industry code. The **Sectors & industries**
   job looks it up on [SEC EDGAR](/cerno/providers/sec-edgar/) (free) and maps it to an
   industry; when several taxonomy entries contain a code, the narrowest wins.
2. Where a SIC code misdescribes the business (Alphabet is filed under "computer
   programming services", Visa under "business services, not elsewhere classified"), a
   row in `overrides.csv` assigns the right industry.
3. Companies whose code says nothing about the business (shell trusts, ADR facilities)
   stay unclassified.

The job runs daily at 6:30 AM ET, right after the company list, and the first time
straight after setup. It looks up S&P 500 members and the companies on your watchlists
and in your portfolios first, then works through the rest of the market (up to 1,000
companies a day). Codes are refreshed every 90 days, and a taxonomy fix in an update
applies on the next run without new lookups.

## Universe flags

- **ETFs:** a core list of broad-market, sector, industry, bond, commodity, international
  and factor ETFs is added to the universe; each sector and industry fund records which
  sector or industry it follows.
- **S&P 500 membership** is kept over time from a list maintained in the repo from public
  sources (with the date each company was added, where known).

## Fix a classification

Open a pull request against `data/taxonomy/`:

- **One company is wrong:** add a row to `overrides.csv` with its 10-digit CIK (on its
  EDGAR page), the industry id from `taxonomy.yaml`, and a short reason naming the SIC
  code it had.
- **A whole SIC code is wrong:** move the code to the right industry in `taxonomy.yaml`.

Run `uv run pytest tests/test_taxonomy.py`: it checks that every SEC code maps to exactly
one industry and that every override names a real one.
