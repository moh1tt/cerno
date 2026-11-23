# Cerno XBRL concept map (MD-40)

`xbrl_map.yaml` turns the XBRL tags companies file with the SEC into one standard set of
line items (revenue, net income, total assets, cash from operations…). It is what makes
Apple's `RevenueFromContractWithCustomerExcludingAssessedTax`, JPMorgan's `Revenues` and a
utility's `RegulatedAndUnregulatedOperatingRevenue` all show up as **Revenue**.

## How a value is chosen

1. Facts are grouped by filing and period. A 10-K also repeats last year's numbers; those
   stay separate rows with the later filing date, which is how restatements are kept.
2. Each item takes the **first** concept in its list that the filing reports, in a unit that
   fits (a currency, `USD/shares`, or `shares`).
3. If none is reported and the item has `derive` (for example
   `gross_profit: revenue - cost_of_revenue`), it is computed from that same filing and
   period and marked _derived_.
4. Fiscal-year values come only from annual reports (10-K, 20-F, 40-F and amendments).
   Quarterly views add Q4 as the fiscal year minus its three reported quarters, for amounts
   only (never per-share values or share counts), also marked _derived_.

Items a company doesn't report stay empty. Banks, for example, have no current assets, and
some industrials don't report an operating income line. Cerno doesn't guess these.

## Contributing

- **A company's value is missing or wrong:** find the tag it uses in its filing (EDGAR's
  "Financial Report" viewer or `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`)
  and add it to the item's `concepts`. Order matters: broad, correct tags first; narrower
  or industry-specific fallbacks after.
- **A new line item:** add an entry with a new `id`. Never rename or reuse an id: ids are
  stored in users' databases and used by formulas.
- Company-specific extension tags (`aapl:…`) can't be listed; only `us-gaap`, `ifrs-full`,
  `dei` and `srt`.
- Run `uv run pytest tests/test_fundamentals.py`.

## License

The map is dedicated to the public domain under
[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). XBRL tag names belong to
their taxonomies (US GAAP: FASB; IFRS: IFRS Foundation) and are used here only as
identifiers.
