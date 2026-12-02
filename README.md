# Macro to Margin

**Live app:** https://macro-to-margin.streamlit.app/

[![tests](https://github.com/singhwilliam15/equity-research-tool/actions/workflows/tests.yml/badge.svg)](https://github.com/singhwilliam15/equity-research-tool/actions/workflows/tests.yml)

Macro to Margin is a Streamlit app that screens any listed company: growth, margins, ROE and ROCE (with DuPont), cash flow and leverage, valuation (multiples and a two-stage DCF with sensitivity) and peer comparison. Built to follow the analysis steps used in the auto sector report: measure, find the driver, test the cause, then check whether the price already reflects it.

## Project brief
See `CLAUDE.md` for the full scope, rules and build phases.

## Run it

```
pip install -r requirements.txt
streamlit run app.py
```

## Data

- **Live ticker:** Yahoo Finance through `yfinance`, NSE form such as `TCS.NS`. Free, but it usually gives only about 4 years and can miss or mislabel lines for Indian companies. Money is converted to Rs crore.
- **Fallback:** if the live fetch fails, the app loads the saved snapshot in `data/snapshots/companies/<ticker>.csv` and says so on screen with its date. Snapshots are real pulls with `source` and `as_of` columns, never estimates. Refresh them with `python scripts/make_snapshots.py`.
- **Upload:** CSV or Excel with a `year` column and any of these columns, one row per fiscal year, all in one money unit (for example Rs crore): the core columns `revenue, ebitda, ebit, net_income, interest, equity, debt, total_assets, current_liabilities, cash, cfo, capex` plus optional ones used by the scores and working-capital ratios (see `er/schema.py`). A blank template is downloadable in the app and a sample is in `sample_data/`.
- **Both:** uploaded values win where they overlap, so you can extend live data back to 10 years from Screener.in or annual reports.

Always check the numbers on the Data tab against the company's filings.

## What the metrics mean

| Metric | Formula |
|---|---|
| ROE | Net income / average equity (closing equity for the first year) |
| ROCE | EBIT / (total assets - current liabilities) |
| Free cash flow | Cash from operations - capex |
| Cash conversion | Cash from operations / net income |
| Interest cover | EBIT / interest expense |
| DuPont | ROE = net margin x asset turnover x equity multiplier (on average balances, so the parts multiply to the ROE shown) |
| ROIC | EBIT x (1 - tax) / (equity + debt - cash); tax = tax / pre-tax income, else statutory 25.17% |
| Incremental ROCE | Change in EBIT / change in capital employed |
| Reinvestment rate | (capex - depreciation + change in working capital) / NOPAT |
| Net debt / EBITDA, DSCR | DSCR = EBITDA / (interest + debt repaid in the year), an approximation |
| Debtor / inventory / payable days | Year-end balance / revenue (or cost of revenue) x 365 |
| Piotroski, Altman Z, Beneish M, Sloan | Standard published formulas, in `er/scores.py`; Altman is for manufacturers only and warns for financials |

The "What it may mean" tab (`er/interpret.py`) turns ratio trends into hypotheses: possible meaning, what to check, and good/bad/depends.

The red-flag list is a prompt for questions, not a verdict.

## Valuation (Phase 2)

The Valuation tab has five parts, each showing its source and date:
1. **Discount rate** = India 10-year G-sec yield + beta x equity risk premium, all editable. The yield is a dated reading stored in `data/snapshots/macro/valuation_inputs.json`. Beta is calculated from 5 years of weekly returns against the Nifty 50, not taken from Yahoo's beta field.
2. **Multiples**: P/E, P/B, P/S, EV/EBITDA, EV/Sales, EV/EBIT now, against the company's own year-end history (split-adjusted) and optional peers.
3. **Scenario DCF**: bear, base, bull and a management-guided case, each with its own growth, margin, capex, depreciation, working capital, discount rate and terminal growth, plus a discount-rate x terminal-growth grid. Starting values come from fixed rules on the company's own history and are meant to be overwritten. The guided case needs a cited source before it appears on the football field.
4. **Reverse view**: the revenue growth the current price needs, holding the base-case drivers fixed.
5. **Football field**: value range per method against the current price.

Banks and NBFCs get a warning: a free-cash-flow DCF does not apply to lenders.

## Global and India tabs (Phase 3)

Both tabs are the same for every company and work with no ticker. Each indicator shows its latest value, the period it refers to, the 5-year range, the direction, its status and its source.

- **Live:** World Bank (GDP, current account, general-government balance), FRED (US 10-year, Fed funds, India 10-year, India reserves) and Yahoo Finance (dollar index, Brent, copper, US steel futures, VIX, USD/INR, Nifty 50).
- **Saved readings:** everything without a stable free feed (IIP, core industries, PMIs, GST, CPI, WPI, repo rate, bank credit, CD ratio, liquidity, FII flows, Nifty P/E, vehicle sales, petrol, power, rural demand) is read from `data/snapshots/macro/macro.csv`. Each row has a period date, a release date, a source and a link. Indicators with no row yet show "No data yet" and are never estimated. Add a row each month from the primary release.
- **Fallback:** if a live fetch fails, the last saved reading is shown, labelled with its date. Refresh the saved copies with `python scripts/make_macro_snapshots.py` (hand-entered rows are kept).
- **Staleness:** a reading older than its normal release cycle is marked STALE, not hidden.
- **Steel:** there is no reliable free steel price. The tab shows US hot-rolled coil futures as a rough proxy and says so.
- **Geopolitical flags:** `data/snapshots/macro/geopolitics.csv`, hand-curated, each with a dated source link and sector tags. Check the link for the latest position.

The Valuation tab now uses the India 10-year yield from this board as its default risk-free rate.

## Quality and management (Phase 4)

The Quality and management tab has six parts: earnings against cash flow, debt trend, capital allocation, promoter holding and pledging, reviewed related-party / auditor / contingent-liability items, and the guidance tracker.

- **Ownership:** promoter holding and pledging come from the BSE shareholding pattern, which blocks automated access. Add rows by hand to `data/snapshots/shareholding/<ticker>.csv` (columns in `er/quality.py`). Until then the tab says so and shows Yahoo's rough insiders figure.
- **Related-party, auditor remarks, contingent liabilities:** shown only when a reviewed item with a source link and page exists in `data/quality/<ticker>.json`. Otherwise the tab says where in the annual report to look.
- **Guidance tracker:** forward statements are pulled from official transcripts by pattern matching (trigger phrase + number + time frame, no LLM), reviewed by hand, and shipped as `data/guidance/<ticker>.json`. Each record keeps its quote, source passage, page and link, and is scored against the later actual with fixed rules (`er.guidance.score`): at-least targets are delivered at 100%, partly at 90%; ranges allow 10% either side. A statement with no completed time frame or no located actual stays "pending".

Adding a company (offline, needs `pip install -r requirements-dev.txt`):
1. `python scripts/extract_guidance.py <TICKER>` downloads the transcripts listed in the script (or uses PDFs you save as `data/guidance/raw/<TICKER>_<YYYY-MM-DD>.pdf`, which is needed for sites like tcs.com that block scripts) and writes candidates.
2. Read the candidates, then write keep/drop decisions and actuals in `data/guidance/review/<TICKER>.json` (see the L&T file).
   If the pattern matcher misses a management statement, add it under `extra_candidates` in the review file (transcript date, page, two anchor phrases): `build_guidance.py` cuts its quote and passage from the saved PDF, so nothing is retyped.
3. `python scripts/build_guidance.py <TICKER>` scores, validates and writes the shipped JSON. Then set `owner_checked` to true after your own check.

## Financial companies are treated separately

Yahoo's industry label routes each financial company to its own view (`er/banks.py` `classify`):

| Type | Tab | Valuation |
|---|---|---|
| Bank (for example HDFC Bank) | Bank view | Price to book against ROE |
| NBFC / credit services (for example Bajaj Finance) | NBFC view | Price to book against ROE |
| Insurer | Insurer note (what to use instead; only meaningful ratios) | Multiples only, no model |
| Asset manager, other financial | General tabs with a caution | Normal tabs, with a caution |

- **Bank view:** NII and a NIM proxy, yield and funding-cost proxies, non-interest share, cost-to-income proxy, ROA, ROE, loan and asset growth. A year with asset growth above 30% (HDFC Bank's July 2023 merger) is flagged and trends start after it.
- **NBFC view** (`er/nbfc.py`): yield on loans, cost of borrowings, spread, NIM proxy, debt to equity, borrowing and loan growth, ROA, ROE. No cost ratios, because Yahoo's operating-expense line is unreliable for NBFCs. Capital is read against the 15% NBFC minimum, banks against 11.5%.
- **Insurers:** not modelled. Premiums, claims, embedded value and solvency are not in free statements.

### Where lender disclosures come from (HDFC Bank is the worked example)

Asset quality, capital, CASA, NIM, credit cost and similar ratios are not in Yahoo. They come from the company's own documents, in two ways, each keeping the page and the exact quote:
1. **Stated** by the company (for example "capital position at 19.7%"), listed from a PDF by `scripts/extract_bank_disclosures.py` and confirmed by a person.
2. **Calculated** here from amounts the company states (for example CASA deposits / total deposits) using `data/banks/inputs/<ticker>.csv` and `er/bankdocs.py`. A ratio is only produced when every input is present in the same unit.

Rows taken from press coverage are kept but marked "secondary" until a company document confirms them. To add a lender or period, save its PDFs (annual report, results presentation, call transcript, exchange filing) in `data/banks/raw/<TICKER>_<YYYY-MM-DD>_<name>.pdf`, run the extractor, then add rows in `scripts/write_bank_disclosures.py` (it looks each quote up in the PDF so none is retyped). Company websites often block scripts, in which case download the PDF yourself. Screener's documents list is a convenient place to find annual reports, but it is not scraped.

## Ten-year history (data/history)

Yahoo gives about four years of statements, which is why the starting scenarios pull short histories toward long-run growth. To extend the record, fill `data/history/<TICKER>.csv` by hand from the company's annual reports (blank templates for the ten showcase companies are already there; `python scripts/make_history_template.py <TICKER>` makes one for any other). The app merges these years underneath the live or saved data, so wherever Yahoo has a value it wins, and the data caption names the history file and its source. Money is in the same unit as the app (Rs crore for Indian companies); a file in a different unit is ignored. Leave a cell empty rather than estimate it.

## Macro link and reconciliation (Phase 5)

The sixth tab connects the top-down and bottom-up views:
1. **Sector map** (`data/sector_map.json`): curated hypotheses about which global and India factors move each of the ten sectors' revenue and costs, shown with the factor's latest dated reading from the Global and India tabs.
2. **Historical link**: correlation of the stock's monthly returns with each factor's monthly change over up to five years, with and without the stock's link to the Nifty 50. Every row has a noise band; correlations inside it are labelled "indistinguishable from noise". It is a hint, not proof.
3. **Top-down range**: nominal GDP growth (World Bank real growth + inflation, editable low/base/high) plus a sector gap you set.
4. **Reconciliation note**: says whether your Valuation-tab base case sits inside, above or below the range, and what could justify that in this sector. It never makes a buy or sell call.

## Hosting (free, Streamlit Community Cloud)

1. Push this repo to GitHub (public).
2. Go to https://share.streamlit.io, choose New app, pick the repo, branch `main`, main file `app.py`. No secrets are needed.
3. Runtime dependencies are in `requirements.txt`; test and offline tooling (`pytest`, `pypdf`) are in `requirements-dev.txt` and are not needed to run the app.
4. Theme and server settings are in `.streamlit/config.toml`.

Keeping data fresh: run `python scripts/make_snapshots.py` (company fallbacks) and `python scripts/make_macro_snapshots.py` (macro fallbacks) now and then, and add the month's hand-entered rows to `data/snapshots/macro/macro.csv`.

`python -m pytest` includes smoke tests that run the whole app with every network call switched off, for all ten showcase companies.

## Cost of equity

Cost of equity = risk-free + beta x equity risk premium (ERP).

- **Risk-free: one figure for every company.** India's 10-year G-sec yield (India tab) minus India's sovereign default spread from Damodaran's table. The spread is removed because the yield already contains it and the country risk premium in the ERP charges for the same risk; counting both would overstate the cost of equity. It is locked on the Valuation tab. To use the raw yield instead, set `risk_free.adjust_for_default_spread` to false in `data/company_assumptions.json`.
- **Beta: per company.** Calculated from five years of weekly returns against the Nifty 50 (the Blume-adjusted value is shown beside it). Override it per company in `data/company_assumptions.json` with a rationale and source.
- **ERP: per company, from where it earns its revenue** (`er/erp.py`). ERP = sum over regions of (revenue share x total ERP of that region), where total ERP = mature-market premium + country risk premium from Damodaran's public table (`data/erp/damodaran_erp.csv`, January 2026 update, built by `scripts/build_erp_table.py`). Revenue shares are calculated from the amounts the company prints in the geographic-segment note of its annual report, with page and quote (`data/erp/revenue_mix.json`, written by `scripts/write_revenue_mix.py`). A company that earns mostly abroad gets a lower premium than one that earns mostly in India. Precedence: an explicit value you set by hand, then the revenue-mix calculation, then the 5.5% market default (which the screen flags). The Valuation tab shows the working in an expander.

To add a company: save its annual report PDF, find the segment note with revenue by region, and add an entry in `scripts/write_revenue_mix.py` mapping each region to a key in the table (a country such as `united_states` or a region such as `region_western_europe`).

Limits: the calculation weights by where revenue is booked, which is a proxy for where operations and risk sit. Foreign operations that a report does not split by region are mapped to the global GDP-weighted average and the note says so.

## Valuation notes

- Enter price and shares in the same unit scale as the statements.
- The DCF is deliberately simple. Most of the value sits in the terminal value, which the sensitivity table makes visible.

## Tests

```
python -m pytest
```

Every ratio and score is tested against a value calculated by hand (see the docstring in `tests/test_phase1.py`).

## Limits

- Banks, NBFCs and other financial companies are covered by their own views: see "Financial companies are treated separately" above.
- ROE here uses book equity and reported net income, with no adjustment for one-offs.
- Live peer comparison depends on Yahoo's coverage for each ticker.

## How this was built
Designed and specified by William Singh; code written with Claude Code (AI assistance) against the brief in `CLAUDE.md`, with every ratio and valuation function checked by unit tests against hand calculations.
