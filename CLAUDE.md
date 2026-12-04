# Equity Research Tool: project brief for Claude Code

Read this file fully before writing code. It is the source of truth for scope, structure and rules.
Design document (read-only reference): https://claude.ai/artifact/GN2wYE289u35o1z6pJErkj

## What we are building
A Streamlit app that turns a company name into a full equity research view, top-down and bottom-up,
using only free public data. It will be sent to recruiters as a link, so it must work with no uploads,
no API keys and no cost, and must never show a bare error.

Owner: William, PGDM (BFS) student at IMI Delhi, targeting equity research roles.
The existing code in this repo (`app.py`, `er/`, `tests/`) is a working single-company screener. Extend it; do not rewrite it from scratch.

## Hard rules
1. **Zero cost.** Hosting on Streamlit Community Cloud from a public GitHub repo. No paid APIs. No LLM calls at runtime. No API keys in the repo.
2. **No uploads required.** Uploads stay as an optional correction only.
3. **Never show a bare error.** If a live fetch fails, fall back to the saved snapshot and say so on screen with the snapshot date.
4. **Every number shows its date and source.** Every chart caption says where the data came from.
5. **Never invent data.** Snapshot files must come from real filings or public sources, with a `source` and `as_of` field. If you cannot fetch something, leave it blank and tell the user; do not estimate.
6. **Interpretations are hypotheses, not verdicts.** Wording: "possible meaning", "check", never "this proves".
7. **Tests.** Every ratio, score and valuation function has a unit test against a hand-calculated value. Run `python -m pytest` before every commit.
8. **Small commits**, one logical change each, clear messages.
9. Educational analysis only; show a short disclaimer in the app footer. The Valuation tab may say a stock looks over- or undervalued against the app's own fair-value range, and may show an optional research-note style rating (Buy / Hold / Sell), always next to the disclaimer "Educational exercise built from the assumptions above. It changes when they change. Not investment advice." The rating is off by default (a checkbox) and is never shown unless ticked. The Macro link tab still makes no call.

## App structure (six tabs)
Top-down sets a range, bottom-up builds a number, tab 6 compares them.

1. **Global**: world GDP growth, US GDP growth, US 10-year yield, Fed rate, dollar index, Brent, copper, steel (limited), VIX, plus a dated list of geopolitical flags tagged by sector. Show latest value, date, 5-year range and direction.
2. **India**: 23 indicators in 7 themes.
   - Growth: GDP, IIP, eight core industries, manufacturing and services PMI, GST collections
   - Prices: CPI, WPI
   - Money: repo rate, 10-year G-sec yield, bank credit growth, credit-to-deposit ratio, system liquidity
   - External: USD/INR, forex reserves, current account deficit, FII flows
   - Fiscal: fiscal deficit
   - Markets: Nifty 50 level and PE
   - Sector demand: PV and 2W sales, petrol consumption, power demand, rural demand (patchy)
   Live where a stable endpoint exists (World Bank, RBI, Yahoo Finance); otherwise a monthly snapshot CSV in `data/snapshots/macro/` with the release date.
3. **Business and financials**: business description; ten years of ratios (growth, margins, ROE, ROCE, ROIC, incremental ROCE, three-step DuPont, CFO/EBITDA, CFO/PAT, FCF, FCF yield, reinvestment rate, capex/depreciation, D/E, net debt/EBITDA, interest cover, DSCR, debtor/inventory/payable days, cash conversion cycle, asset turnover); four scores: Piotroski F-score, Altman Z (manufacturers only; warn for banks/NBFCs), Beneish M-score, Sloan accruals. Include a rule-based **interpretation engine**: for each ratio trend, what it may mean, what to check, and good/bad/depends. Example: falling D/E may be repayment from cash flow (healthy) or equity raised after stress (not); check the cash flow statement.
4. **Quality and management**: earnings vs cash flow, debt trend, promoter holding and pledging, related-party transactions, auditor remarks, contingent liabilities, capital allocation, stated capex and debt-repayment plans. **Guidance tracker**: records of forward statements from calls and annual reports, scored against later results. Details below.
5. **Valuation**: DCF in bear/base/bull plus a separate management-guided case, each with its own growth, margin, capex, working capital, discount rate, terminal growth, and a sensitivity grid (discount rate x terminal growth). Equity multiples (P/E, P/B, P/S) and enterprise multiples (EV/EBITDA, EV/Sales, EV/EBIT) against the company's own history and peers. Reverse view of what the price assumes. One **football field** chart (value range per method, current price line). Discount rate = India 10-year yield + beta x equity risk premium, all editable and displayed.
6. **Macro link and reconciliation**: curated sector map of which global/India factors move revenue and costs; historical correlation labelled as a hint, not proof; top-down sector growth range (sector gap to GDP applied to a GDP range) beside the bottom-up base-case growth; written note on whether the estimate is inside, above or below the range and what would justify it. No buy/sell call.

Tabs 1 and 2 are the same for every company; tabs 3 to 6 fill in when a company is chosen.

## Guidance tracker (zero-cost method)
- Pattern matching, no LLM. Find sentences with phrases such as "we expect", "guidance", "target", "capex of", "aim to", "confident of" that contain a number and a time frame.
- Record fields: company, date, source_url, quote, metric (growth/margin/volume/capex/debt), promised_value, horizon, later_actual, status (delivered/partly/missed), stated_reason.
- For misses, tag the stated reason (raw material cost, weak demand, supply chain, forex, one-off) and flag a reason that recurs across quarters.
- Output is pre-processed offline for the ten showcase companies and shipped as JSON in `data/guidance/<ticker>.json`. Review every extracted record by hand before committing. Live fetching for other companies is best effort.

## Showcase companies (all ten, one per sector)
| Sector | Company | Yahoo ticker |
| --- | --- | --- |
| Finance | HDFC Bank | HDFCBANK.NS |
| Producer Manufacturing | Larsen & Toubro | LT.NS |
| Non-Energy Minerals | Tata Steel | TATASTEEL.NS |
| Technology Services | TCS | TCS.NS |
| Consumer Durables | Titan | TITAN.NS |
| Health Technology | Sun Pharma | SUNPHARMA.NS |
| Energy Minerals | Reliance Industries | RELIANCE.NS |
| Consumer Non-Durables | Britannia | BRITANNIA.NS |
| Process Industries | Asian Paints | ASIANPAINT.NS |
| Utilities | NTPC | NTPC.NS |

HDFC Bank is a bank: it needs a bank-specific view (NIM, GNPA/NNPA, CASA, capital adequacy, credit cost, ROA/ROE) instead of the industrial ratios. Build that as a separate module, `er/banks.py`.
Process the companies in batches of two or three, and check quality with the owner after the first batch before continuing.

## Data layers
| Data | Primary | Fallback |
| --- | --- | --- |
| Financials, prices | yfinance | `data/snapshots/companies/<ticker>.csv` (10-year history, with source and as_of) |
| Global macro | World Bank API, IMF DataMapper, FRED CSV endpoint, Yahoo Finance | last saved values with date |
| India macro | World Bank, RBI, Yahoo where stable | monthly snapshot CSV with release date |
| Promoter holding and pledging | BSE shareholding pattern | snapshot |
| Transcripts, annual reports | company and BSE pages | pre-processed guidance JSON |
Cache fetches with `st.cache_data` and a TTL. Network calls go through one module (`er/fetch.py`) that returns `(data, as_of, source, is_fallback)` so the UI can always label them.

Known weak points: no reliable free steel price; Indian official sites often block automated requests; Yahoo gives about 4 years and can mislabel lines for Indian companies. Test live fetches on a normal connection and on Streamlit Cloud, and report what failed instead of hiding it.

## Build phases (do in order; stop after each and summarise)
1. Extend the screener: full ratio set, four scores, interpretation engine, 10-year snapshot support. Done when every ratio and score is tested against hand calculations.
2. Valuation tab, as above. Done when the football field changes correctly when an assumption changes.
3. Global and India tabs with live fetch, snapshots and fallbacks. Done when every indicator shows value, date and source and falls back cleanly.
4. Quality and management tab, with the guidance tracker for the first batch of showcase companies. Done when every record links to its source passage and was checked by hand.
5. Macro link, reconciliation tab, hosting config, disclaimer, polish. Done when a stranger can open the link and analyse a company with no help.

## Repo layout (target)
```
app.py                 Streamlit entry, tabs
er/                    logic: data.py, fetch.py, metrics.py, scores.py, interpret.py, valuation.py, banks.py, macro.py, guidance.py
data/snapshots/        companies/, macro/
data/guidance/         <ticker>.json
tests/
requirements.txt
README.md
CLAUDE.md
```

## Working agreements
- Ask before adding a dependency. Prefer pandas, numpy, plotly, yfinance, requests, streamlit.
- Keep functions pure and testable; keep Streamlit code thin.
- Update README with run, test and deploy steps as you go.
- Deploy: push to a public GitHub repo, then connect it on Streamlit Community Cloud (free). Do not commit secrets.
- When something cannot be done at zero cost or without data you cannot get, say so plainly and propose the nearest honest alternative.

## Phase 6: review fixes (from an outside review; do in order, one commit per step)
1. DuPont parts on average balances so net margin x turnover x multiplier = ROE.
2. README, About box and repo tidy-up (BUILD_PROMPT.md moved to docs/).
3. GitHub Actions test workflow and badge.
4. Deploy to Streamlit Cloud (owner does this), then put the live link in the README.
5. WACC (not cost of equity) discounts firm cash flow; lenders keep cost of equity.
6. Growth fades linearly to terminal growth (`fade_years`).
7. Terminal reinvestment tied to growth through `ronic`.
8. Full bridge from enterprise value to equity value (minority interest, investments).
9. Starting scenarios no longer collapse on short history.
10. Permanent 10-year history files in data/history/ (owner fills the numbers).
11. Sector notes: Titan gold metal loans, L&T lending arm, NTPC regulated assets.
12. India macro gaps: official source on every empty indicator; values only from opened official documents.
13. Guidance tracker candidates for Titan, Asian Paints and Sun Pharma (owner reviews).
Later item: sum-of-the-parts valuation for L&T (core engineering + listed subsidiaries at market value).
Never fill a data value from memory; anything that cannot be opened goes on the "Data William must enter" list.

## Phase 7: second review fixes (do in order, one commit per step; tests in tests/test_review_fixes_2.py)
1. Titan's gold metal loans treated the same way everywhere (debt, working capital, ROIC); cost of debt keeps total borrowings.
2. Sanity box when the base-case DCF is more than 50% from the price; implied discount rate.
3. Bear and bull change growth and margin only; one-lever-at-a-time tornado table.
4. Default peers in data/peers.json, prefilled, with offline peer snapshots.
5. Small fixes: cut-off WACC caption, India 10-year yield fallback (newer of FRED and manual row), optional market value of minorities.
6. History extraction for Titan, L&T, Tata Steel (stops for owner's PDFs and review).
7. Latest traded price with its time (er/fetch.py `latest_price`, 15-minute cache), currency never unknown for .NS/.BO, shares from info, then fast_info, then the statements. Snapshots carry a dated price.
