"""Writes data/erp/revenue_mix.json from annual-report geographic-segment notes.

    python scripts/write_revenue_mix.py

Each company's amounts are the revenue by region printed in its annual report; the quote is cut from the PDF text
so it is never retyped. Needs the PDFs in data/banks/raw/ or data/erp/raw/ (git-ignored).
To add a company: save its annual report PDF, find the geographic revenue table, and add an entry below mapping each
reported region to a key in data/erp/damodaran_erp.csv (a country such as `india`, or a region such as `region_asia`).
"""
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from er import erp

HDFC_AR = ROOT / "data" / "banks" / "raw" / "HDFCBANK.NS_2026-03-31_annual_report.pdf"
AR_URL = "https://www.hdfc.bank.in/about-us/investor-relations/annual-reports"


def page_text(pdf: Path, page: int) -> str:
    return re.sub(r"\s+", " ", PdfReader(pdf).pages[page - 1].extract_text() or "")


def snippet(text: str, start: str, end: str) -> str:
    a = text.index(start)
    b = text.index(end, a) + len(end)
    return text[a:b]


def main() -> None:
    table = erp.load_table()
    t = page_text(HDFC_AR, 470)
    quote = snippet(t, "Geographic segments:", "Capital expenditure 4,955.55 16.51 4,972.06")
    entries = {
        "HDFCBANK.NS": dict(
            fy="FY2026 (year to 31 March 2026)", unit="Rs crore",
            amounts={"india": 365298.71, "global": 4755.94},
            source="HDFC Bank Integrated Annual Report 2025-26, standalone financial statements, geographic segments",
            source_url=AR_URL, page=470, quote=quote, reviewed_by="Claude, first-pass; owner check pending",
            note="Domestic operations (branches in India) are mapped to India. Foreign operations (branches in Hong Kong, "
                 "Bahrain, Singapore and the Dubai International Financial Centre, plus offshore banking units in India) "
                 "are mapped to the global GDP-weighted average because the report does not split them further."),
    }
    for t_, e in entries.items():
        problems = erp.validate_entry(e, table)
        if problems:
            raise SystemExit(f"{t_}: {problems}")
    doc = {"_about": "Revenue by region from annual-report geographic-segment notes. Shares are calculated from the "
                     "amounts; keys refer to data/erp/damodaran_erp.csv. Companies not listed use the market default ERP.",
           "companies": entries}
    (ROOT / "data" / "erp" / "revenue_mix.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf8")
    for k, e in entries.items():
        r = erp.company_erp(k, table, entries)
        print(k, f"ERP {r['erp']:.4f}", [(p["key"], round(p["share"], 4)) for p in r["parts"]])


if __name__ == "__main__":
    main()
