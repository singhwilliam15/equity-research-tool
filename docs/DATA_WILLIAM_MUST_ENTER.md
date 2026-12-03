# Data William must enter

Nothing below is filled from memory. Each item needs a document that has been opened, with page or URL.

- **Titan FY2025 gold on loan**, from the FY2025 annual report borrowings note (consolidated). Until it is entered only FY2026 is reclassified (data/company_assumptions.json, `gold_metal_loans.by_year`).
- **Reliance: market value of minority stakes** in Jio Platforms and Reliance Retail, from the latest disclosed stake-sale or listing valuations, with source. Enter it in data/company_assumptions.json under `RELIANCE.NS.minority_interest_market` as `{value (Rs crore), as_of, source}`. Until then the book minority interest is used.
- **India 10-year G-sec yield, a dated official reading** for `in_gsec10_manual` in data/snapshots/macro/macro.csv (columns: key,date,value in percent,source,as_of,source_url,note). Use the RBI Weekly Statistical Supplement (https://www.rbi.org.in/Scripts/WSSViewDetail.aspx?TYPE=Section&PARAM1=15) or the FBIL daily benchmark (https://www.fbil.org.in/). Search snippets for late November 2026 disagreed with each other (about 6.5 against about 7.9 to 8.0), so nothing was entered. The app uses the saved FRED reading of 7.38% (1 Oct 2026) until a newer official row exists.
