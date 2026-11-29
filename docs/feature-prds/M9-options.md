# M9 — Options Chains & Implied Move (P4-02)

**Status:** In development  
**Requirement IDs:** `OP-1` … `OP-50`

---

## 1. Goal

Add an **Options** tab to the Equity Workspace that shows the full options chain, key
greeks, an implied-volatility surface, and a pre-earnings implied-move badge — all from
free-tier providers, capability-gated when no provider is configured.

Cerno is research-only. No trade entry, no position tracking, no P&L. The tab is a
read-only analytical surface.

---

## 2. Personas

| Persona | Use case |
|---------|----------|
| Retail investor | "What is the market pricing in for NVDA earnings next week?" |
| Options researcher | "Show me the IV skew and term structure for AAPL" |
| Risk analyst | "How much is tail risk priced in relative to ATM?" |

---

## 3. Providers

| Provider | Capability | Free tier | Notes |
|----------|-----------|-----------|-------|
| **Polygon.io** | `options.chain`, `options.greeks` | 5 req/min (Stocks Basic) | Full greeks on paid; snapshot on free |
| **Tradier** | `options.chain`, `options.greeks`, `options.expirations` | Sandbox: unlimited | Requires free sandbox account |

Both are optional. The tab shows a `CapabilityGate` when neither is configured.

---

## 4. Data model

### 4.1 `OptionContract` (core schema)

```
symbol          string          e.g. "O:AAPL251219C00200000" (OCC format)
underlying      string          "AAPL"
expiration      date
strike          float
option_type     "call" | "put"
last            float | None
bid             float | None
ask             float | None
mid             float | None    (bid+ask)/2
volume          int | None
open_interest   int | None
iv              float | None    implied volatility (annualised, 0–∞)
delta           float | None
gamma           float | None
theta           float | None    per calendar day
vega            float | None    per 1 vol point
rho             float | None
itm             bool | None
in_the_money    alias of itm
fetched_at      datetime
provider        string
```

### 4.2 `OptionsChainRequest` / `IVSurfaceRequest`

```
underlying: str         # e.g. "AAPL"
as_of: date | None      # PIT; None → latest
expiration: date | None # filter to one expiration
option_type: Literal["call","put","both"] = "both"
min_oi: int = 0         # filter low-OI contracts
```

### 4.3 `ImpliedMove`

```
underlying:         str
expiry:             date       nearest weekly expiry after the event
event_date:         date | None  earnings date if known
straddle_mid:       float      mid-price of ATM straddle
spot:               float
implied_move_pct:   float      straddle_mid / spot
one_sigma_range:    tuple[float, float]   spot ± implied_move
fetched_at:         datetime
provider:           str
```

---

## 5. Backend

### Routes  (`/api/v1/options/…`)

| Method | Path | Op ID | Description |
|--------|------|-------|-------------|
| GET | `/options/{symbol}/expirations` | `getOptionsExpirations` | List available expiry dates |
| GET | `/options/{symbol}/chain` | `getOptionsChain` | Full chain, optionally filtered to one expiry |
| GET | `/options/{symbol}/iv-surface` | `getIVSurface` | IV for each (expiry, strike) cell |
| GET | `/options/{symbol}/implied-move` | `getImpliedMove` | Nearest-expiry ATM straddle implied move |

All routes:
- Return `Envelope[T]` with `meta.missing_capabilities` when no provider.
- Accept `as_of` query param (PIT gate).
- Annotated `OP-*` requirement IDs in docstrings.

### Capability additions to `plugin_sdk`

```python
class Capability(StrEnum):
    ...
    OPTIONS_EXPIRATIONS = "options.expirations"
    OPTIONS_CHAIN       = "options.chain"
    OPTIONS_GREEKS      = "options.greeks"
```

---

## 6. Frontend (Equity Workspace — Options tab)

### 6.1 Expirations bar  (`OP-20`)
Horizontal scrollable row of expiry dates as chip buttons. Selected expiry is highlighted.
Shows DTE (days to expiry) next to each date. Defaults to nearest monthly expiry.

### 6.2 Chain table  (`OP-21`)
Two-sided layout: calls on the left, puts on the right, strikes in the centre column.

Columns (each side): `IV · Delta · Bid · Ask · Last · Volume · OI`

Rows:
- Highlight ATM strike with a subtle `bg-surface-alt` row.
- In-the-money rows get `bg-surface-up/5` (calls) or `bg-surface-down/5` (puts).
- Signed delta via `DeltaBadge`; IV as percentage; volume/OI formatted compact.

Interactions:
- Click a contract row → opens a contract detail panel (mini chart + greeks card).
- Filter: show only ITM | ATM ±5 | all.

### 6.3 IV surface heatmap  (`OP-25`)
ECharts heatmap: X = expiration (DTE), Y = moneyness (strike/spot), cell = IV%.
Colour scale: `text-down` (low IV) → `text-secondary` → `text-up` (high IV).
Tooltip: `{expiry} {strike}C/P — IV {pct}`.

### 6.4 Implied-move badge on Overview tab  (`OP-30`)
Small card beneath the quote block: "Implied move ±3.4% by {date}".
Only shown when earnings are within 30 days and implied-move data is available.

### 6.5 Capability gate  (`OP-40`)
When `missing_capabilities` includes `options.chain`:
- Render `<CapabilityGate providers={[polygon, tradier]} />`.
- Show a greyed-out skeleton of the chain table so users understand the shape.

---

## 7. Quant methodology  (`OP-50`)

### Implied move
```
implied_move_pct = (ATM_call_mid + ATM_put_mid) / spot
```
ATM strike = closest strike to current spot price.
Straddle mid = `(call_bid + call_ask) / 2 + (put_bid + put_ask) / 2`.

### IV surface interpolation
No interpolation on the backend — raw provider IVs. The heatmap shows cells as sparse;
missing cells are grey. SVI / SABR interpolation is a Phase 5 research feature.

---

## 8. Demo data  (`OP-45`)

The demo provider adds a synthetic options chain for AAPL, NVDA, MSFT with:
- 4 expirations (weekly + monthly × 2).
- 15 strikes per expiry centred on synthetic spot.
- Synthetic IVs following a simple smile: `σ(K) = σ_atm + 0.1 * |ln(K/S)|`.
- Delta/gamma computed from Black-Scholes with synthetic risk-free rate.

---

## 9. Definition of done

- [ ] `OP-1..10`: Capability + schemas in `plugin_sdk`
- [ ] `OP-11..19`: Polygon provider implements `options_chain` + `options_greeks`
- [ ] `OP-20..29`: Tradier provider implements expirations + chain + greeks
- [ ] `OP-30..39`: Backend routes + demo provider synthetic data
- [ ] `OP-40..44`: Frontend Options tab (expirations bar, chain table, IV surface)
- [ ] `OP-45..49`: Implied-move badge on Overview tab
- [ ] `OP-50`: Unit tests for implied-move formula + demo data generator
- [ ] Capability-gate renders correctly with no provider
- [ ] Demo mode: all screens populated
- [ ] Dark + light @ 1440/1280/1024/390 Playwright screenshots
- [ ] `pnpm lint && pnpm typecheck && uv run ruff check && uv run mypy src` clean
- [ ] `pnpm gen:api` committed
