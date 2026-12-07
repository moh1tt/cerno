# Changelog

## [0.1.12](https://github.com/moh1tt/cerno/compare/v0.1.11...v0.1.12) (2026-12-07)


### Features

* **alerts:** batch eval engine, notifier plugins, rules/inbox API, alerts page (P2-06, AL-1..AL-6) ([b8c348d](https://github.com/moh1tt/cerno/commit/b8c348da42d5493fedbb10968106f20e59ebf341))
* **alerts:** batch eval engine, notifier plugins, rules/inbox API, alerts page (P2-06, AL-1..AL-6) ([710effd](https://github.com/moh1tt/cerno/commit/710effdbe123b9ab3df5f936454a5def94cf7599))
* **backtest:** IC analysis + quantile portfolio backtester (P3-04) ([#77](https://github.com/moh1tt/cerno/issues/77)) ([b7a4722](https://github.com/moh1tt/cerno/commit/b7a4722001ea9f58c5de71a06f8833c7da2be090))
* **copilot:** LLM provider plugins, tool-calling loop, chat UI (P3-05, M8) ([#78](https://github.com/moh1tt/cerno/issues/78)) ([7e3ae52](https://github.com/moh1tt/cerno/commit/7e3ae52e949ce552d69b7c3c42aad47a3d6c1841))
* **demo:** hosted demo deployment — CERNO_DEMO mode, demo-init CLI, Fly.io ([#128](https://github.com/moh1tt/cerno/issues/128)) ([182bde5](https://github.com/moh1tt/cerno/commit/182bde5b1729ff2387e21162536726d277159992))
* **equity:** Filings tab (P1-07c, EQ-80, EQ-81, EQ-82) ([2a497ba](https://github.com/moh1tt/cerno/commit/2a497ba9483f8259c4daa9b1053302fd12a6bf2b))
* **equity:** Filings tab with type filters, sectioned reader and risk-factor diff (P1-07c, EQ-80, EQ-81, EQ-82) ([537f884](https://github.com/moh1tt/cerno/commit/537f884e04d9cff128373c1d28d9d391b9493d40))
* **equity:** Financials tab (P1-07a, EQ-20..24) ([ec6f73c](https://github.com/moh1tt/cerno/commit/ec6f73c94bcc10b8def07607451934162003428b))
* **equity:** Financials tab with TTM, common size, as-first-reported and export (P1-07a, EQ-20, EQ-21, EQ-22, EQ-23, EQ-24) ([e895802](https://github.com/moh1tt/cerno/commit/e8958025b60e6813cd02387ce28b18d5e47a734f))
* **equity:** institutional holders from opt-in SEC 13F data sets (P1-07c, EQ-70) ([170440d](https://github.com/moh1tt/cerno/commit/170440db9d4e37ad81e43c715543914c685b7b04))
* **equity:** institutional holders from opt-in SEC 13F data sets (P1-07c, EQ-70) ([1347ca3](https://github.com/moh1tt/cerno/commit/1347ca39a5a94d3e7a6345ba046e3fe6491de79b))
* **equity:** Ownership tab — insider trades (P1-07c, EQ-71) ([92f0025](https://github.com/moh1tt/cerno/commit/92f002514ed3e47bf51f0519799da974fff939b9))
* **equity:** Ownership tab with insider trades, net buying and cluster buys (P1-07c, EQ-71) ([42848d3](https://github.com/moh1tt/cerno/commit/42848d37c1792a0528e63167b8b4f8bc22858f3f))
* **equity:** Peers tab with comparable table (P1-07c, EQ-90/91) ([1efcde9](https://github.com/moh1tt/cerno/commit/1efcde9950efe758dea64c654838f52c38f3ac4b))
* **equity:** Peers tab with comparable table and heat-colored percentiles (P1-07c, EQ-90, EQ-91) ([5f6d8b4](https://github.com/moh1tt/cerno/commit/5f6d8b4f90ee0248744c84fab403bc9e4b1b195f))
* **equity:** Valuation tab (P1-07b, EQ-30, EQ-32, EQ-33) ([248130b](https://github.com/moh1tt/cerno/commit/248130b26af7eb400eaa7318c7bbfeac0d8d596c))
* **equity:** Valuation tab with multiples bands, reverse DCF and interactive DCF (P1-07b, EQ-30, EQ-32, EQ-33) ([f6f672b](https://github.com/moh1tt/cerno/commit/f6f672b2a2a214ac77b68a4fa47b299a038e7ca2))
* **factors:** cross-sectional factor engine + Factors tab (P2-03, EQ-100) ([131758b](https://github.com/moh1tt/cerno/commit/131758b54a4e0927128a429b49d0288b22cfec0a))
* **factors:** cross-sectional factor engine + Factors tab (P2-03, EQ-100) ([cfd4af9](https://github.com/moh1tt/cerno/commit/cfd4af909412b6d605412f2afb6fdceded8ef461))
* **graph:** DuckDB schema, open seed dataset, ego-graph API, Sigma.js explorer (P2-07, RG-1..RG-4) ([f37971d](https://github.com/moh1tt/cerno/commit/f37971d3224365d2eae93ad39f641facbc40bdc7))
* **graph:** Graph v2 — tier-2/3 exposure, Sankey, shock simulator, concentration & lead-lag (P3-03) ([#75](https://github.com/moh1tt/cerno/issues/75)) ([549ac41](https://github.com/moh1tt/cerno/commit/549ac4150d6372738525f86778d8f388f2897efb))
* **graph:** supply-chain canvas, compose job & watchlist sync (RG-1..5) ([#125](https://github.com/moh1tt/cerno/issues/125)) ([4bd6128](https://github.com/moh1tt/cerno/commit/4bd6128b1685558093c055e0294d396fbf9442df))
* **graph:** supply-chain relationship graph v1 (P2-07, RG-1..RG-4) ([2de5687](https://github.com/moh1tt/cerno/commit/2de568799494c29ac3c04155b0efcf0ad962b015))
* Groq/Gemini providers, factor backfill, DuckDB 2.0 fixes, UI polish ([#126](https://github.com/moh1tt/cerno/issues/126)) ([4cbe2d7](https://github.com/moh1tt/cerno/commit/4cbe2d76d987536973a015b7fa0bf603ebb5fb96))
* **launch:** P3-06 launch kit — README, CI workflows, docs site, demo GIF pipeline ([#116](https://github.com/moh1tt/cerno/issues/116)) ([bbd7f6d](https://github.com/moh1tt/cerno/commit/bbd7f6d4dd636c7b638dd67216a503c86517bbae))
* **markets:** Markets & Sectors — heatmap, movers, sector matrix, RRG, breadth, factor monitor, macro (P2-04) ([e4f855b](https://github.com/moh1tt/cerno/commit/e4f855b92e87d68bbd45bc758a8ccd9d082532b7))
* **markets:** Markets & Sectors — heatmap, movers, sector matrix, RRG, breadth, factor monitor, macro dashboard (P2-04, SM-1..SM-42) ([e881fbc](https://github.com/moh1tt/cerno/commit/e881fbc623d91ce04b6cebf7969e4f92164b332b))
* **news:** lexicon sentiment enrichment + News & Sentiment UI (P2-02, NS-2/3/6/10) ([cc6ce28](https://github.com/moh1tt/cerno/commit/cc6ce28d384477b08c550293a5db836b7240463d))
* **news:** lexicon sentiment enrichment + News & Sentiment UI (P2-02, NS-2/3/6/10) ([312240e](https://github.com/moh1tt/cerno/commit/312240ef0c198a552b5d44096690478e1f823741))
* **news:** news, social & IR RSS ingestion with SimHash dedup (P2-01, NS-1/9/10/13) ([a32df51](https://github.com/moh1tt/cerno/commit/a32df51915f3a45f750ff89ab3ab68679b28f2ca))
* **news:** news, social & IR RSS ingestion with SimHash dedup (P2-01) ([2b7ff2d](https://github.com/moh1tt/cerno/commit/2b7ff2d26316f18906a971fa73bb3f346d8aa650))
* **options:** options chains, IV surface & implied move (P4-02, OP-1..50) ([#118](https://github.com/moh1tt/cerno/issues/118)) ([2155317](https://github.com/moh1tt/cerno/commit/21553171dc4a71691a21effba4675b6a7dcfbee3))
* **portfolio:** position ledger, analytics, CSV import, REST API and UI (P3-02, PF-1..PF-6) ([6d0880b](https://github.com/moh1tt/cerno/commit/6d0880b941db3b6d78487a4ff00deee4be5f8711))
* **portfolio:** position ledger, analytics, CSV import, REST API, and UI (P3-02, PF-1..PF-6) ([525aa6d](https://github.com/moh1tt/cerno/commit/525aa6dbdbd81cd69c7104912b17f700d7f97ee6))
* **providers:** add Twelve Data provider plugin (P4-1) ([#120](https://github.com/moh1tt/cerno/issues/120)) ([df23ed5](https://github.com/moh1tt/cerno/commit/df23ed56c2f74f8cc713f09e451d1a7d05835272))
* **screener:** DuckDB wide table, filter DSL, TanStack grid, presets (P2-05, SC-1..SC-6) ([dc52b98](https://github.com/moh1tt/cerno/commit/dc52b98faae5a23d874587f9c817b3721a38ffd6))
* **screener:** DuckDB wide table, filter DSL, TanStack grid, presets (P2-05, SC-1..SC-6) ([5d085d4](https://github.com/moh1tt/cerno/commit/5d085d4585cd1d72444db7f188d42090f5ead413))
* **watchlists:** Watchlists & Home v0 (P1-08, WL-1/2/4) ([27ae254](https://github.com/moh1tt/cerno/commit/27ae25442afbf3241d5b15bcfdfc5448e7acd6cb))
* **watchlists:** Watchlists & Home v0 (P1-08, WL-1/2/4) ([a2ad9e3](https://github.com/moh1tt/cerno/commit/a2ad9e3a8784f6b0da93c414fca20ac569782ff0))


### Bug Fixes

* **ci:** fix all failing CI checks ([b2d2326](https://github.com/moh1tt/cerno/commit/b2d2326da7a3cf44369f67f91b6bd73a74cdf54c))
* **ci:** gate macOS/Windows runners to schedule only; remove broken scorecard badge ([#117](https://github.com/moh1tt/cerno/issues/117)) ([069f2d7](https://github.com/moh1tt/cerno/commit/069f2d776ed858e21a84293b65441f11544275ae))
* **ci:** green CI for open-source launch ([a421113](https://github.com/moh1tt/cerno/commit/a421113642f13a70efa42f96e16c7198a997c04a))
* **ci:** remove unused vars and ensure graph page h1 is always rendered ([1beedd8](https://github.com/moh1tt/cerno/commit/1beedd88ef080270e0bac6017df3334cdcea21f7))
* **equity:** 13F fixes found on real SEC data (P1-07c, EQ-70) ([3e3eba7](https://github.com/moh1tt/cerno/commit/3e3eba70d3075204df4c9a2aebc2998899e04d5e))
* **markets/screener/portfolio:** empty sections on first run + P&L correctness ([#74](https://github.com/moh1tt/cerno/issues/74)) ([97fcd72](https://github.com/moh1tt/cerno/commit/97fcd729d53918a584d40a20f5f867816df91f41))
* **markets:** heatmap squarify, layout & hover tooltip (SM-2) ([#122](https://github.com/moh1tt/cerno/issues/122)) ([2692bd7](https://github.com/moh1tt/cerno/commit/2692bd7e5523e653f7be48b56670aef7a8072353))
* **security:** pin all GitHub Actions and Docker images to SHA hashes, fix CodeQL findings ([41e2112](https://github.com/moh1tt/cerno/commit/41e2112ac74a6e35b03a8ad49b5d6668f1e355f1))
* **ui:** layout polish — heatmap, RRG, screener, watchlist ([#124](https://github.com/moh1tt/cerno/issues/124)) ([1cb3567](https://github.com/moh1tt/cerno/commit/1cb356716a1d11833e8a40973bf12035c1a78f18))
* **ui:** screener presets, backtester, notifications, themes & token fixes ([#127](https://github.com/moh1tt/cerno/issues/127)) ([166c46e](https://github.com/moh1tt/cerno/commit/166c46e6ec62417a451e2b1e1778ac578d745b7b))
* **web:** fix three TS errors blocking the production build ([455fc84](https://github.com/moh1tt/cerno/commit/455fc842876f8660e194b431e42440f87f8ccb62))
* **web:** keep the ticker heading when the security fails to load (P1-06a) ([5d45c7e](https://github.com/moh1tt/cerno/commit/5d45c7e2da1f55052c24c0c495c8d66c27ca6cda))
* **web:** label the DCF comparison price as the last close ([768d3aa](https://github.com/moh1tt/cerno/commit/768d3aa99bb7269e2b55502c7dfed98c31db2d24))
* **web:** send API requests while the browser reports offline ([275607e](https://github.com/moh1tt/cerno/commit/275607e9e26f26755784e5799def50d7804c0a4b))
* **web:** send API requests while the browser reports offline ([14899be](https://github.com/moh1tt/cerno/commit/14899be96496260e659ee2365dc0b0670048eaf9))
* **web:** statement and sensitivity tables follow the density setting ([ccafabc](https://github.com/moh1tt/cerno/commit/ccafabcde16d2688f408e8a851c5d30d2af2a2a0))
* **web:** statement and sensitivity tables follow the density setting ([05d3d15](https://github.com/moh1tt/cerno/commit/05d3d153c85f50f64633bed6f3740eb41d9fa8a3))


### Documentation

* add hero image to README ([fdb4025](https://github.com/moh1tt/cerno/commit/fdb4025c533a577cb1c449a50aae951d5e29ec1a))
* prefer native install in quick start, clarify uv + Node 22 prereqs ([bcacec2](https://github.com/moh1tt/cerno/commit/bcacec2a9bfbbd0859cc757fa6d11c6d2138f38e))
* rewrite README with comprehensive OSS structure ([c607b16](https://github.com/moh1tt/cerno/commit/c607b16c1e1f68cb3207f498dd466337640688dc))
* update Discord invite link to real server ([e7e5494](https://github.com/moh1tt/cerno/commit/e7e54945125f3298b6591ae6d9316b0f8bd5b81c))

## [0.1.11](https://github.com/moh1tt/cerno/compare/v0.1.10...v0.1.11) (2026-11-24)


### Features

* **equity:** Chart tab and Cerno Snapshot (P1-06b) ([8c89c67](https://github.com/moh1tt/cerno/commit/8c89c67613e2b2c6edfa4df5276a8e3420496e74))
* **equity:** Chart tab with indicators, compare, panes and Snapshot card (P1-06b, EQ-2, EQ-10, EQ-11, EQ-12, EQ-14) ([fdf6d70](https://github.com/moh1tt/cerno/commit/fdf6d70d4f808947a0a2bdc7b98d7eec36f1ea83))
* **quant:** chart indicators and Cerno Snapshot insights (P1-06b, EQ-2, EQ-11) ([091e7cf](https://github.com/moh1tt/cerno/commit/091e7cffe4eb029244af3d512277a9fc286d6e84))

## [0.1.10](https://github.com/moh1tt/cerno/compare/v0.1.9...v0.1.10) (2026-11-24)


### Features

* **equity:** ticker page header, Overview tab and key stats (P1-06a) ([a21594c](https://github.com/moh1tt/cerno/commit/a21594c13529b02163797af99a17665478e1211f))
* **equity:** ticker page header, Overview tab, key stats and brand icons (P1-06a, EQ-1, EQ-3) ([56dfba8](https://github.com/moh1tt/cerno/commit/56dfba8da1139667c69fc562bfa6b69aa3a04308))


### Bug Fixes

* **equity:** ticker page review fixes from screenshots (P1-06a, EQ-1, EQ-3) ([7582c96](https://github.com/moh1tt/cerno/commit/7582c96c8cf5b43ccb047a5bbd40c349e8da1196))

## [0.1.9](https://github.com/moh1tt/cerno/compare/v0.1.8...v0.1.9) (2026-11-23)


### Features

* **search:** security search and ⌘K (P1-05) ([81ad7ad](https://github.com/moh1tt/cerno/commit/81ad7ada037236f10974152b837e9ecc1c40ada4))

## [0.1.8](https://github.com/moh1tt/cerno/compare/v0.1.7...v0.1.8) (2026-11-23)


### Features

* **quotes:** live quotes, NYSE calendar, index strip, status bar (P1-04c) ([466c0fb](https://github.com/moh1tt/cerno/commit/466c0fba2db1738d220b419a19eb7011574191f2))

## [0.1.7](https://github.com/moh1tt/cerno/compare/v0.1.6...v0.1.7) (2026-11-23)


### Features

* **prices:** intraday 1-minute rolling window with 5m/15m/1h aggregation (MD-31, MD-32, MD-33) ([820a56a](https://github.com/moh1tt/cerno/commit/820a56ae16f9006a694550f8ac52f6e76c774b09))
* **prices:** intraday rolling window, 5m/15m/1h bars; demo/real bar fix (P1-04b) ([1f66021](https://github.com/moh1tt/cerno/commit/1f6602131f9d2fbb1fda25ff10abce698f68f8c3))

## [0.1.6](https://github.com/moh1tt/cerno/compare/v0.1.5...v0.1.6) (2026-11-23)


### Features

* **prices:** daily bars with on-open fetch, budgeted backfill, adjustments and market cap (MD-5, MD-30, MD-31, MD-32, MD-33, MD-44) ([2d32415](https://github.com/moh1tt/cerno/commit/2d32415510a51010de59d84d7336c937d7341ed3))
* **prices:** daily bars, budgeted backfill, adjustments, market cap (P1-04a) ([11c8b4f](https://github.com/moh1tt/cerno/commit/11c8b4ff4b9df17c6d5952968203a6a6ff37bcbf))

## [0.1.5](https://github.com/moh1tt/cerno/compare/v0.1.4...v0.1.5) (2026-11-23)


### Features

* **fundamentals:** EDGAR filing watcher (MD-42) ([6a5b699](https://github.com/moh1tt/cerno/commit/6a5b69950ab1f553362ea91d06cb08aec2bd07fc))
* **fundamentals:** EDGAR filing watcher refreshes statements on new 10-K/10-Q (MD-42) ([da2cac1](https://github.com/moh1tt/cerno/commit/da2cac15b49c0753b5753c4f4cb9082b87cd70c2))

## [0.1.4](https://github.com/moh1tt/cerno/compare/v0.1.3...v0.1.4) (2026-11-23)


### Features

* **fundamentals:** quarterly cash flows from year-to-date filings and gap-filling overlay (MD-41, MD-42) ([7b7c045](https://github.com/moh1tt/cerno/commit/7b7c045c5065b107a486783b0cf7081c1a53cd10))
* **fundamentals:** quarterly cash flows from YTD filings, gap-filling overlay (MD-41, MD-42) ([b8502f2](https://github.com/moh1tt/cerno/commit/b8502f217ce3a8d5ef7d9ed123c2c34c5ec19009))

## [0.1.3](https://github.com/moh1tt/cerno/compare/v0.1.2...v0.1.3) (2026-11-23)


### Features

* **fundamentals:** open XBRL concept map, point-in-time statements (MD-40, MD-42, MD-44) ([8a658a3](https://github.com/moh1tt/cerno/commit/8a658a3a12e3baec8d2957de769a1f090ced42da))
* **fundamentals:** open XBRL concept map, point-in-time statements and shares (MD-40, MD-42, MD-44) ([ecef018](https://github.com/moh1tt/cerno/commit/ecef01852dc0c643ec16532cdf89f99fd4b141c4))

## [0.1.2](https://github.com/moh1tt/cerno/compare/v0.1.1...v0.1.2) (2026-11-23)


### Features

* **providers:** add OpenFIGI plugin and FIGI/ADR identification job (MD-10, MD-14) ([aba9005](https://github.com/moh1tt/cerno/commit/aba90057d71a410e74d9f72b56e94de6ca0b8ddd))
* **providers:** OpenFIGI plugin and FIGI/ADR identification (MD-10, MD-14) ([59a90ab](https://github.com/moh1tt/cerno/commit/59a90ab7c381e3566f73346c3e1d248b9927b780))


### Bug Fixes

* **docs:** prefix internal links with the /cerno base path ([d956369](https://github.com/moh1tt/cerno/commit/d95636977e410a650ee7c5b3cfbff7f56ddc900b))
* **release:** keep uv.lock's project version in step with releases ([3c9f77f](https://github.com/moh1tt/cerno/commit/3c9f77faa3bc3bd0709f2ead62774d65ec6ed8b6))

## [0.1.1](https://github.com/moh1tt/cerno/compare/v0.1.0...v0.1.1) (2026-11-23)


### Features

* **universe:** sector taxonomy, classification job, S&P 500 and core ETFs (P1-03b) ([f3cc514](https://github.com/moh1tt/cerno/commit/f3cc5143b3fe20c67af5f02657970dc5b831d1a4))

## 0.1.0 (2026-11-23)


### Features

* **app:** FastAPI skeleton, storage, WebSocket hub and CLI (P0-03) ([0a86139](https://github.com/moh1tt/cerno/commit/0a861391e034f37be857e892f6910247b679e056))
* **app:** FastAPI skeleton, storage, WebSocket hub and CLI (P0-03) ([b147317](https://github.com/moh1tt/cerno/commit/b1473173a04b10d50a3a8ea297eaa62cbe7d822e))
* **install:** Docker image, compose, launchers and install matrix ([4206acf](https://github.com/moh1tt/cerno/commit/4206acf0db64873e2abc6f1f7df267f0544c4680))
* **install:** Docker image, compose, launchers, install matrix (P0-06) ([b9234bb](https://github.com/moh1tt/cerno/commit/b9234bb7ec017ea649f220bc9b307ada85fa1a89))
* **jobs:** live job tracker, Jobs panel and wizard first sync (MD-22) ([022d790](https://github.com/moh1tt/cerno/commit/022d790510e65efc761a1e0c83fd247b074a4646))
* **jobs:** live job tracker, Jobs panel and wizard first sync (P1-02c) ([b208d95](https://github.com/moh1tt/cerno/commit/b208d95c7bdaa7cc0118414b1d85a02188d8dd24))
* **jobs:** scheduler with run history, and sync_universe from SEC (MD-10, MD-11, MD-12, MD-22) ([0805245](https://github.com/moh1tt/cerno/commit/0805245d80a4d9a551806ae058fae0e686f91a61))
* **jobs:** scheduler with run history, and sync_universe from SEC (P1-03a) ([8206e2f](https://github.com/moh1tt/cerno/commit/8206e2f9636c2a5648fb6676e22ae83e4ef1be51))
* **providers:** add Alpaca market data plugin (MD-1) ([15b67eb](https://github.com/moh1tt/cerno/commit/15b67eb83c7763d19d972740bd43baa3ffa329e5))
* **providers:** add Finnhub plugin with WebSocket support in the SDK (MD-1) ([7e12d7b](https://github.com/moh1tt/cerno/commit/7e12d7b628d9ccbacdd780802f2905956590470b))
* **providers:** add FMP plugin and per-capability plan restrictions (MD-1, MD-4) ([740d589](https://github.com/moh1tt/cerno/commit/740d5899ca843f8630338bc205706bd61585f8c0))
* **providers:** add Polygon, FRED and Alpha Vantage plugins (MD-1) ([9c47814](https://github.com/moh1tt/cerno/commit/9c4781440e26efa3292b82a593e083983b09825c))
* **providers:** add SEC EDGAR provider plugin (MD-1, MD-52) ([a957d98](https://github.com/moh1tt/cerno/commit/a957d980a83261eb8805af59cb8b5f476a732245))
* **providers:** add Tiingo plugin (MD-1) ([213b5d2](https://github.com/moh1tt/cerno/commit/213b5d2db8a68c6499a05e3252aa6957f0dba99f))
* **providers:** Alpaca market data plugin (P1-01b) ([f53e3f5](https://github.com/moh1tt/cerno/commit/f53e3f5e25587c400677036ef78a0f13d55df39a))
* **providers:** demo dataset + demo provider plugin (P0-05b, MD-1, MD-25) ([583d5ac](https://github.com/moh1tt/cerno/commit/583d5ac7b53f2df2dd31d24e908ca0a57fd0a0a5))
* **providers:** demo dataset builder and demo provider plugin (MD-1, MD-25) ([8d40ec4](https://github.com/moh1tt/cerno/commit/8d40ec498026b23d83e5e2930b3480d2b03cf253))
* **providers:** demo news + supply-chain graph subset (P0-05c) ([a158043](https://github.com/moh1tt/cerno/commit/a15804381c340e24e0d245e480929ab5c9c5eeb7))
* **providers:** demo news and supply-chain graph subset (MD-1, NS-10, RG-4) ([c19f84d](https://github.com/moh1tt/cerno/commit/c19f84dc66bd09524923aacb3852e52f86047b42))
* **providers:** encrypted key store + provider settings API (P1-02a) ([c5f1520](https://github.com/moh1tt/cerno/commit/c5f1520c087c543ef5d6e6fa3f85229046427908))
* **providers:** encrypted key store and provider settings API (MD-3, MD-5, MD-6, MD-7) ([26aff24](https://github.com/moh1tt/cerno/commit/26aff246612903a1b67615066a4399c21795acec))
* **providers:** Finnhub plugin + SDK WebSocket support (P1-01a) ([fe65ebf](https://github.com/moh1tt/cerno/commit/fe65ebf6c499643b142ac8468ce5e7a8a5c84b5a))
* **providers:** FMP plugin + per-capability plan restrictions (P1-01c) ([c8f22e4](https://github.com/moh1tt/cerno/commit/c8f22e43857309d017121bf8e951fb64116d45e7))
* **providers:** plugin SDK, capability router, budgets, cache and contract kit (P0-04) ([f32c933](https://github.com/moh1tt/cerno/commit/f32c93366606f14ce691ad9030e6eaeba469835f))
* **providers:** plugin SDK, capability router, budgets, cache and contract kit (P0-04) ([098cf93](https://github.com/moh1tt/cerno/commit/098cf93903645a52a0af046551810038af5a7994))
* **providers:** Polygon, FRED and Alpha Vantage plugins (P1-01e) ([77be737](https://github.com/moh1tt/cerno/commit/77be737c6d6fc889825d87848b1fdd722ee15513))
* **providers:** SEC EDGAR provider plugin (P0-05a, MD-1, MD-52) ([bb69649](https://github.com/moh1tt/cerno/commit/bb6964926c23d5d6b97d7db9670fc33cf4f2b2e1))
* **providers:** Tiingo plugin (P1-01d) ([de1931c](https://github.com/moh1tt/cerno/commit/de1931cc18045c59995edf689b5c2b828f16bb90))
* scaffold monorepo and repo standards (P0-01) ([b4b89ea](https://github.com/moh1tt/cerno/commit/b4b89eafee26e66b4378d4c1b9b34abeb4c7c107))
* scaffold monorepo and repo standards (P0-01) ([ba2c406](https://github.com/moh1tt/cerno/commit/ba2c406dd2ef57a123edb023af396659af02dcac))
* **settings:** data health page with freshness, rows, providers and checks (MD-61) ([f511b19](https://github.com/moh1tt/cerno/commit/f511b1955343dcb5c782fc1ae7eea3ef90af4863))
* **settings:** data health page with freshness, rows, providers and checks (P1-02e) ([6ef0156](https://github.com/moh1tt/cerno/commit/6ef015678af82c84a237673aef3c4be90ed41806))
* **settings:** providers page with health, budgets and routing order (MD-3, MD-5, MD-6, MD-7) ([518b470](https://github.com/moh1tt/cerno/commit/518b47002726554be5e2ed6fb3ffea9f5492674d))
* **settings:** providers page with health, budgets and routing order (P1-02d) ([ba611d5](https://github.com/moh1tt/cerno/commit/ba611d51d40934b7dcb28d82f6c7d75d2e5aca1c))
* **ui:** design tokens + core component kit (P0-07a) ([72a0885](https://github.com/moh1tt/cerno/commit/72a08853b7d12b8ed24318cae4e8216c373f02e1))
* **ui:** design tokens and core component kit with Ladle stories ([5cfe508](https://github.com/moh1tt/cerno/commit/5cfe508efc513d253e64ac6ec8c366d20f7d3aec))
* **web:** app shell with sidebar, command palette, shortcuts and route skeletons ([c04088c](https://github.com/moh1tt/cerno/commit/c04088c7cdbf108890822c130f372fd658b8461a))
* **web:** app shell, command palette, shortcuts and route skeletons (P0-07b) ([02cc525](https://github.com/moh1tt/cerno/commit/02cc525e7faf1c43a8b6a59e86cf952afc70fbda))
* **web:** first-run welcome and setup wizard (MD-6, MD-7) ([00c0a82](https://github.com/moh1tt/cerno/commit/00c0a8211b0c64f9d1f0c6c4bee0c42c5d769ac9))
* **web:** first-run welcome and setup wizard (P1-02b) ([e162045](https://github.com/moh1tt/cerno/commit/e162045f27312a2379426e8b4c66cae6794af88c))


### Bug Fixes

* **cli:** don't crash on unencodable output; fix data-dir check in CI ([5142bc4](https://github.com/moh1tt/cerno/commit/5142bc42e3eaca26fe4c0d015b044276a2c73c45))
* **storage:** escape % in the Alembic URL so migrations run on Windows ([a90da31](https://github.com/moh1tt/cerno/commit/a90da31434b90b7d6471deee2b33d9f7f4c50da0))


### Documentation

* add planning docs, CLAUDE.md and decisions log ([682519e](https://github.com/moh1tt/cerno/commit/682519e79253a8a53348f407cc6c71ca162533c4))
* add planning docs, CLAUDE.md and decisions log ([38512ba](https://github.com/moh1tt/cerno/commit/38512ba881e9087f65e2fb08c0c5209cc0f4df7e))

## Changelog

Generated by release-please from Conventional Commits.
