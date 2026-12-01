"""Writes data/snapshots/banks/HDFCBANK.NS.csv from the rows below (so the CSV is always well-formed).

Add rows here (or edit the CSV) only from the bank's own results or reliable coverage, with a source link.
Blank means not recorded; nothing is estimated. Run: python scripts/write_bank_disclosures.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import banks

ARIHANT = "https://arihantresearch.arihantcapital.com/Mumbai_Research/HDFC_Bank_Result%20Update_Q4FY26.pdf"
HELLO = "https://hellobanker.in/hdfc-bank-q2-results-fy27-net-profit-rises-4-7-to-₹19510-crore-npa-ratio-improves-to-1-11/"
VERIFY = "Secondary source; verify against the bank's results filing."

ROWS = [
    dict(period_end="2025-03-31", gnpa_pct=1.33, source="Arihant Capital result update, HDFC Bank Q4 FY26 (prior-year comparison)",
         source_url=ARIHANT, as_of="2026-04-18", note=VERIFY),
    dict(period_end="2025-09-30", gnpa_pct=1.24, source="Press coverage of HDFC Bank Q2 FY27 results (year-ago comparison)",
         source_url=HELLO, as_of="2026-10-17", note=VERIFY),
    dict(period_end="2026-03-31", gnpa_pct=1.15, nnpa_pct=0.38, source="Arihant Capital result update, HDFC Bank Q4 FY26",
         source_url=ARIHANT, as_of="2026-04-18", note=VERIFY + " Ex-agriculture GNPA was reported lower, at 0.91%."),
    dict(period_end="2026-03-31", roe_pct=14.29,
         source="HDFC Bank FY26 directors' report / management discussion (return on average net worth), as shown by IIFL",
         source_url="https://www.indiainfoline.com/company/hdfc-bank-ltd/reports/directors-report", as_of="2026-12-01",
         note="Return on average net worth 14.29% for FY26; a separate summary gives 14.3%. Consolidated FY26 profit was reported around Rs 76,026 crore, "
              "which is higher than the Rs 70,479 crore in Yahoo's statements, so the derived ROE here is lower than the reported one."),
    dict(period_end="2026-03-31", roa_pct=1.9,
         source="HDFC Bank Q4 FY26 earnings call transcript, 18 April 2026 (return on assets stable at 1.9%)",
         source_url="https://nsearchives.nseindia.com/corporate/HDFCBANK_24042026154113_SEintimationTranscriptofearningscall18April2026.pdf",
         as_of="2026-04-24", note="A Whalesbook summary also gives 1.9%. One data aggregator showed other figures; verify in the results filing."),
    dict(period_end="2026-06-30", gnpa_pct=1.17, source="Press coverage of HDFC Bank Q2 FY27 results (preceding-quarter comparison)",
         source_url=HELLO, as_of="2026-10-17", note=VERIFY),
    dict(period_end="2026-09-30", gnpa_pct=1.11, source="Press coverage of HDFC Bank Q2 FY27 results",
         source_url=HELLO, as_of="2026-10-17",
         note=VERIFY + " NIM differed between sources (3.16% on one basis, 3.32% on another), so NIM is left blank."),
]

out = Path(__file__).resolve().parent.parent / "data" / "snapshots" / "banks" / "HDFCBANK.NS.csv"
out.parent.mkdir(parents=True, exist_ok=True)
with out.open("w", newline="", encoding="utf8") as f:
    w = csv.DictWriter(f, fieldnames=banks.REPORTED_COLUMNS)
    w.writeheader()
    for r in ROWS:
        w.writerow({c: r.get(c, "") for c in banks.REPORTED_COLUMNS})
print(f"wrote {len(ROWS)} rows to {out}")
