# M8 — Cerno Copilot (Feature PRD)

**Phase:** 3 · **Depends on:** all data modules (as tools) · **Optional:** the app is complete without it. Enabled when any `llm.chat` provider is configured.

## 1. Goal
A research assistant that is *grounded, cited and numerate*: it answers questions by calling Cerno's own APIs, never inventing numbers, and every claim links to its source.

## 2. Capabilities
| ID | Capability | Example |
|---|---|---|
| CP-1 | Explain moves | "Why is SMCI down 12% today?" → events + sentiment + sector move + graph context |
| CP-2 | Compare | "Compare AVGO vs MRVL on quality and valuation" → table from factor API |
| CP-3 | Filing/transcript Q&A | "What did management say about gross margin guidance?" → quotes with page/timestamp |
| CP-4 | Graph questions | "Which of my holdings are exposed to Taiwan supply?" |
| CP-5 | Screen generation | "Find small-cap suppliers to hyperscalers with improving revisions" → emits a screener query the user can open |
| CP-6 | Note drafting | "Draft a bull/bear note on CEG" → structured note into Research Notes, all numbers cited |
| CP-7 | Earnings prep | "Prep me for NVDA earnings" → consensus, history of surprises, key KPIs, questions to watch |

## 3. Architecture
- LLM via provider plugins: **Ollama (local, default suggestion)**, Anthropic, or any OpenAI-compatible endpoint (LM Studio, vLLM, OpenRouter). Requires a model with tool/function calling; the settings page lists tested models and their quality on our eval suite.
- **Tool use**: Tools = thin wrappers over internal APIs: `get_quote`, `get_fundamentals`, `get_factor_scores`, `search_news`, `search_documents` (RAG over filings/transcripts), `get_graph_neighbors`, `simulate_shock`, `run_screen`, `get_portfolio`.
- Model routing (optional): a small model for classification/lookups, a stronger one for multi-step research. User picks models in settings; defaults per provider are pinned in config and updated with releases.
- RAG: chunk filings by section (500–800 tokens, 15% overlap), hybrid retrieval (BM25 + vector), rerank, pass top 8 with doc ids.
- **Citation contract:** response is structured `{blocks:[{text, citations:[{type, id, span}]}]}`; UI renders footnote chips. A post-check rejects any numeric token not present in a tool result (± rounding).
- Streaming responses; tool-call steps shown as collapsible "Looked up NVDA fundamentals…".
- Context: current page (ticker, tab, selection) injected automatically.

## 4. Guardrails
- No buy/sell recommendations or price targets; reframe to analysis.
- Disclaimers on generated notes.
- User-set daily token/cost cap for cloud providers; prompt caching where the provider supports it. Nothing leaves the machine when using a local model — stated clearly in the UI.
- Eval suite: 150 golden Q&A with expected tool calls and facts; regression-run on every prompt/model change; target ≥ 90% factual accuracy, 100% citation presence.

## 5. Acceptance criteria
- [ ] Zero uncited numeric claims in eval suite.
- [ ] Cloud model: P50 first-token < 1.5 s; local 7–8B model on Apple M-series 16 GB: P50 first-token < 4 s.
- [ ] Eval scores published per tested model in docs so users can choose.
- [ ] Copilot panel available from every screen via `⌘J`.
