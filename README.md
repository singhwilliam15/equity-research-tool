# Equity Research Screener

A Streamlit app that screens any listed company: growth, margins, ROE and ROCE (with DuPont), cash flow and leverage, valuation (multiples and a two-stage DCF with sensitivity) and peer comparison. Built to follow the analysis steps used in the auto sector report: measure, find the driver, test the cause, then check whether the price already reflects it.

## Project brief
See `CLAUDE.md` for the full scope, rules and build phases. Paste `BUILD_PROMPT.md` into Claude Code to start.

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
| DuPont | ROE = net margin x asset turnover x equity multiplier (on closing equity) |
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
1. **Discount rate** = India 10-year G-sec yield + beta x equity risk premium, all editable. The yield is a dated reading stored in `data/snapshots/macro/valuation_inputs.json` (Phase 3 will fetch it live). Beta is calculated from 5 years of weekly returns against the Nifty 50, not taken from Yahoo's beta field.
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

## Valuation notes

- Enter price and shares in the same unit scale as the statements.
- The DCF is deliberately simple. Most of the value sits in the terminal value, which the sensitivity table makes visible.

## Tests

```
python -m pytest
```

Every ratio and score is tested against a value calculated by hand (see the docstring in `tests/test_phase1.py`).

## Deploy (free)

Push to a public GitHub repo, then on https://share.streamlit.io choose "New app", pick the repo, branch `main`, main file `app.py`. No secrets are needed.

## Limits

- Banks and financial companies need different metrics (NIM, GNPA, capital ratios); this screener is for non-financial companies.
- ROE here uses book equity and reported net income, with no adjustment for one-offs.
- Live peer comparison depends on Yahoo's coverage for each ticker.
