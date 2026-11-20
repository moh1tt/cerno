# Demo news (sample, fictional)

~300 handwritten items about the 50 demo companies, used by the `demo` provider's
`news.headlines`. **They are not real news.** Each item is attributed to "Demo Wire",
links to the reserved `demo.cerno.invalid` domain, and its timestamp is shifted
relative to now (`hours_ago`).

One JSON object per line:

| Field       | Meaning                                                             |
| ----------- | ------------------------------------------------------------------- |
| `id`        | Stable id (`n001`…)                                                 |
| `hours_ago` | Age at any moment the app runs                                      |
| `event`     | Event type (subset of the M3 taxonomy, see `demo/news.py`)          |
| `title`     | Headline                                                            |
| `summary`   | One sentence                                                        |
| `entities`  | `{symbol: sentiment}`; sentiment in [-1, 1] **toward that company** |

## Content rules

Sample items must be plausible, routine business news so screens look realistic
without misleading anyone about real companies or people:

- Only business-performance events: results, guidance, analyst views, products,
  contracts, capacity, pricing, capital returns, market moves, macro data.
- **No** allegations of wrongdoing, litigation, investigations, safety incidents,
  recalls, data breaches, or health/personal matters.
- **No** named individuals.
- Include some items that are good for one company and bad for another (e.g. share
  gains), to exercise entity-level sentiment.

Tests enforce the schema, unique ids, known tickers and event types, and coverage of
every demo ticker. Licence: CC0-1.0.
