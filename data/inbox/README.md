# Inbox for downloaded filings (the files themselves are git-ignored)

Save files here by hand when automatic download is not allowed (see docs/SOURCES.md):

- Annual reports: `<TICKER>_AR_FY<year>.pdf`, e.g. `TITAN.NS_AR_FY2019.pdf` (FY2019 = year to 31 March 2019).
- Quarterly results (XBRL): `<TICKER>_Q<n>FY<year>.xml`, e.g. `TITAN.NS_Q2FY2026.xml` (Q1 = April to June).

Then run `scripts/extract_report.py`, `scripts/check_history.py`, `scripts/approve_history.py` (annual reports) or
`scripts/extract_quarters.py` (XBRL). Only the extracted figures and their citations are committed, never these files.
