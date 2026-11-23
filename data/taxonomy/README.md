# Cerno taxonomy (MD-13)

An open, community-maintained sector and industry classification: 11 sectors and
about 85 industries, mapped from the SEC's Standard Industrial Classification (SIC)
codes. The names are plain descriptive English and deliberately not any vendor's
classification.

| File                | What it is                                                                                                    |
| ------------------- | ------------------------------------------------------------------------------------------------------------- |
| `taxonomy.yaml`     | Sectors, industries and the SIC codes/ranges that map to each industry                                        |
| `overrides.csv`     | Company fixes by SEC CIK, where a SIC code misdescribes the business                                          |
| `sec_sic_codes.csv` | The SEC's SIC code list (US government work, public domain), used by tests to prove every code maps somewhere |

## How a company is classified

1. If its CIK is in `overrides.csv`, that industry wins.
2. Otherwise its SIC code (from SEC EDGAR, free) is looked up in `taxonomy.yaml`; when
   several entries contain the code, the narrowest range wins.
3. Codes listed under `unclassified_sic` (shell trusts, ADR facilities, governments) and
   companies without a SIC code stay unclassified.

## Contributing a fix

- **One company is wrong:** add a row to `overrides.csv` with its 10-digit CIK (find it on
  EDGAR), the industry id, and a short reason naming the SIC code it had.
- **A whole SIC code is wrong:** move the code to the right industry in `taxonomy.yaml`.
- Never rename or reuse an id; add a new one instead. Run `uv run pytest tests/test_taxonomy.py`.

## License

These files are dedicated to the public domain under
[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). `sec_sic_codes.csv` is
copied from <https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list>.
