# Universe lists (MD-14)

Lists the universe sync applies on top of the provider's company list.

| File        | What it is                                                             | Source                                                                                                                                     |
| ----------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `sp500.csv` | S&P 500 constituents: ticker, SEC CIK, name, date added (where known)  | Wikipedia's "List of S&P 500 companies"; the revision used is in `sp500.source.json`. Refresh with `uv run python scripts/update_sp500.py` |
| `etfs.csv`  | Core ETFs (broad market, sector, bond, commodity) with what they track | Hand-maintained from the funds' public prospectuses                                                                                        |

Only factual columns are kept (tickers, names, dates, CIKs); no vendor classification
data. Membership is informational: Cerno is not affiliated with any index provider, and
"S&P 500" is a trademark of S&P Dow Jones Indices LLC.

License: CC0 1.0.

## `aliases.csv`

Handwritten names people type that don't appear in the company's SEC name (brands,
nicknames, index names → their ETF), used by search. Former tickers come from the
universe's ticker history and don't need listing here. Add a row when a common name
doesn't find its company. Factual only; CC0 1.0 like the other lists.
