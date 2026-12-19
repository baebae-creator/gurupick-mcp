# GuruPick MCP — Listing Copy (Registry / Directories)

Prepared for T-54 and corrected 2026-12-19 against the shipped Python implementation
(10 MIT tools, PyPI package `gurupick-mcp`, no API key). Official MCP Registry first; reuse the
same copy for Glama, mcp.so, PulseMCP, and client directories.

## Registry fields (`server.json`)

- **Name (namespace):** `io.github.baebae-creator/gurupick-mcp` — GitHub-auth namespace, matches `mcp-publisher login github`. If a custom domain is adopted later, republish under the reverse-DNS namespace (e.g. `com.<domain>/gurupick-mcp`) via DNS/HTTP auth; do not run both names long-term.
- **Title (≤100 chars):** `GuruPick — SEC 13F, Form 4, 13D & Macro Research` (48 chars)
- **Description (≤100 chars, hard schema limit):** `SEC 13F guru portfolios, Form 4 insider trades, 13D activists and macro research for AI agents.` (95 chars)
- **Package:** PyPI `gurupick-mcp` 1.0.0 · `runtimeHint: uvx` · transport `stdio` · Python ≥ 3.10
- **Environment variables:** all optional — `GURUPICK_DATA_SOURCE`, `GURUPICK_OFFLINE`, `GURUPICK_DATA_DIR`, `GURUPICK_CACHE_DIR`, `GURUPICK_CACHE_TTL`, `GURUPICK_RAW_BASE_URL`. No API key or secret is required.

### Description variants (all ≤100 chars, pick per directory)

1. `SEC 13F guru portfolios, Form 4 insider trades, 13D activists and macro research for AI agents.` (95) — default, keyword-dense
2. `Track hedge funds, insiders and activists from SEC EDGAR filings — MCP tools for AI agents.` (91) — benefit-led
3. `Smart-money research MCP: 13F guru portfolios, insider trades, 13D activists and macro pulse.` (93) — category-led

## Short description (directories, ~160 chars)

Track what hedge funds, insiders and activists buy. GuruPick MCP turns SEC EDGAR 13F, Form 4 and 13D filings into 10 free MCP tools for AI agents.

## Long description

GuruPick MCP is an open-source (MIT) Model Context Protocol server for smart-money research. It gives AI agents structured, cited access to U.S. securities disclosures:

- **13F guru portfolios** — latest holdings, weights, quarter-over-quarter moves, estimated average cost and premium for 83 tracked investors and funds (top 30 holdings each, 6-quarter weight history, overlap ranking)
- **Form 4 insider trades** — 378 transactions by 40 tracked founders, CEOs and directors, split into open-market buys (P), sells (S), awards, tax withholding, gifts, option exercises and disposals
- **Schedule 13D/13G activist filings** — 80 recent filings (25 activist), with stake %, stated intent and source link
- **Macro pulse** — Fed funds target rate, U.S. CPI, 2-year Treasury yield, FOMC schedule and real policy rate
- **Conviction screen** — stocks held by multiple gurus combined with insider buying, scored with reasons

Ask your agent which gurus added to a position last quarter, where insiders are buying with their own money, which activists just crossed 5%, or what the macro backdrop is — and get date-stamped filing data back, not scraped headlines.

10 tools, no API key. The server reads public JSON built from SEC EDGAR and public macro series, and falls back to a bundled snapshot so it works offline. Tickers can be searched by symbol, CUSIP, or Korean/English company name. Transport is stdio by default; SSE and Streamable HTTP with a Bearer token are available for remote use.

Data comes primarily from SEC EDGAR. 13F data lags up to 45 days after quarter-end and covers long U.S. equity positions only. Estimated average cost is an estimate derived from reported values and share counts. GuruPick is a research tool, not investment advice.

## Tools (as shipped)

| Tool | What it does |
| --- | --- |
| `list_gurus` | Tracked gurus (83 13F funds + 40 Form 4 insiders) with rank, CAGR, AUM and name search. |
| `get_guru_portfolio` | Latest 13F holdings for a guru: weights, estimated average cost, premium, sold-out positions (or holdings/transactions for Form 4 insiders). |
| `get_guru_moves` | New buys, increases, decreases and sold-out positions — per guru or as a market leaderboard. |
| `search_ticker_gurus` | Which gurus hold a ticker: overlap rank, value-weighted estimated cost, insider summary and 13D filings. Accepts ticker, CUSIP, Korean or English name. |
| `get_insider_trades` | Form 4 insider transactions filtered by ticker, insider, side, days; buys/sells separated from awards, tax, gifts, options and disposals. |
| `get_activist_filings` | FRESH 13D/13G activist filings — stake %, intent, source link. |
| `get_macro_pulse` | Fed funds target, U.S. CPI, 2-year yield, FOMC schedule and real policy rate. |
| `screen_conviction_picks` | Overlap + insider-buying screen with score and reasons. |
| `get_data_status` | Data source (local/live/cache/cache-stale/bundled), as-of dates, counts and warnings. |
| `refresh_data` | Force a data reload. |

## Tags

`sec`, `edgar`, `13f`, `form-4`, `insider-trading`, `activist-investors`, `13d`, `13g`, `hedge-fund`, `smart-money`, `guru-portfolio`, `stock-research`, `macro`, `finance`, `mcp-server`

## Categories

Finance · Research · Data (primary: Finance)

## Search queries this listing should win

- "SEC EDGAR MCP server"
- "13F tracker MCP" / "hedge fund portfolio AI agent"
- "insider trading Form 4 MCP"
- "13D activist filings MCP"
- "smart money research MCP"
- "Korean stock name ticker search MCP"

## One-liners (social / launch posts)

- "Your AI agent can now read 13F filings. GuruPick MCP: guru portfolios, insider trades, 13D activists, macro pulse — 10 free tools, MIT, no API key."
- "Smart money, structured. GuruPick turns SEC EDGAR into MCP tools your agent can actually reason over."

## Claims guardrails (do not publish)

- No return/performance claims ("beat the market", "copy trades profitably") — filing data is lagged and descriptive.
- No "real-time 13F" — 13F is quarterly with up to 45-day lag; the server has no real-time alerting.
- Always keep "not investment advice" in long copy and README.
- Do not name specific gurus/funds in marketing unless coverage is verified in the shipped dataset.
- Do not claim features that the shipped code does not have: Congress/STOCK Act trades, a hosted Pro tier, a `GURUPICK_PRO_API_KEY`, `SEC_EDGAR_USER_AGENT`, or an npm/npx package.
