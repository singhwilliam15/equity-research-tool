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


def page_text(pdf: Path, page: int, layout: bool = False) -> str:
    pg = PdfReader(pdf).pages[page - 1]
    return re.sub(r"\s+", " ", (pg.extract_text(extraction_mode="layout") if layout else pg.extract_text()) or "")


def snippet(text: str, start: str, end: str) -> str:
    a = text.index(start)
    b = text.index(end, a) + len(end)
    return text[a:b]


RAW = ROOT / "data" / "erp" / "raw"
OWNER = "Claude, first-pass; owner check pending"


def raw_pdf(ticker: str) -> Path:
    return RAW / f"{ticker}_2026-03-31_annual_report.pdf"


def other_companies() -> dict:
    """Owner-supplied FY2025-26 annual reports. Each quote is cut from the PDF page; amounts are as printed."""
    out = {}
    # Reliance: consolidated note 37 (V), secondary segment information (external turnover)
    out["RELIANCE.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore", amounts={"india": 748203, "global": 427716},
        source="Reliance Industries Integrated Annual Report 2025-26, consolidated financial statements, note 37 (V) secondary segment information",
        source_url="https://www.ril.com/reports/RIL-Integrated-Annual-Report-2025-26.pdf", page=169,
        quote=snippet(page_text(raw_pdf("RELIANCE.NS"), 169), "Secondary Segment Information", "Total 11,75,919 10,71,174"),
        reviewed_by=OWNER,
        note="External turnover within India is mapped to India. 'Outside India' is mapped to the global GDP-weighted average "
             "because the report does not name the countries.")
    # Tata Steel: consolidated note 43, revenue by geographical location of customers
    ts = page_text(raw_pdf("TATASTEEL.NS"), 537)
    out["TATASTEEL.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore",
        amounts={"india": 130808.88, "region_asia": 8508.48, "united_kingdom": 15313.57,
                 "region_western_europe": 53720.85, "global": 23788.16},
        calculated={"global": "Outside India 101,331.06 less Asia 8,508.48, UK 15,313.57 and other European countries 53,720.85 "
                              "= 23,788.16, the part of overseas revenue the report does not name"},
        source="Tata Steel Integrated Report & Annual Accounts 2025-26, consolidated financial statements, note 43 segment reporting (revenue by location of customers)",
        source_url="https://www.tatasteel.com/investors/", page=537,
        quote=snippet(ts, "Details of revenue based on geographical location of customers", "53,720.85 crore"),
        reviewed_by=OWNER,
        note="'Other European countries' is mapped to the Western Europe GDP-weighted average (includes the Netherlands). The "
             "remainder of overseas revenue, which the report does not name, is calculated and mapped to the global average.")
    # Sun Pharma: consolidated note 52 segment reporting (Rs million)
    out["SUNPHARMA.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs million",
        amounts={"india": 196941.9, "united_states": 176198.6, "global": 116837.2 + 92223.4},
        source="Sun Pharmaceutical Industries Annual Report 2025-26, consolidated financial statements, note 52 segment reporting (revenue by geography)",
        source_url="https://www.sunpharma.com/investors", page=303,
        quote=snippet(page_text(raw_pdf("SUNPHARMA.NS"), 303), "Revenue by geography", "582,201.1 520,412.5"),
        calculated={"global": "Emerging markets 116,837.2 plus Rest of the world 92,223.4 = 209,060.6"},
        reviewed_by=OWNER,
        note="Emerging markets and Rest of the world are not split by country in the report, so together they are mapped to the "
             "global GDP-weighted average. This is a simplification: emerging markets alone would carry a higher premium.")
    # Britannia: consolidated, revenue by geographical market (Rs crore)
    out["BRITANNIA.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore", amounts={"india": 18043.67, "global": 1107.92},
        source="Britannia Industries Annual Report 2025-26, consolidated financial statements, segment information (revenue by geographical market)",
        source_url="https://nsearchives.nseindia.com/annual_reports/AR_32044_BRITANNIA_2025_2026_A_8821120_16092026190351.pdf", page=156,
        quote=snippet(page_text(raw_pdf("BRITANNIA.NS"), 156), "Revenue by Geographical Market", "19,151.59 17,942.67"),
        reviewed_by=OWNER,
        note="'Outside India' is mapped to the global GDP-weighted average because the report does not name the countries.")
    # NTPC: consolidated, disaggregation of revenue by geographical market (Rs crore, total column)
    out["NTPC.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore", amounts={"india": 184227.40, "global": 1246.74},
        source="NTPC Integrated Annual Report 2025-26, consolidated financial statements, revenue from contracts with customers by geographical markets",
        source_url="https://ntpc.co.in/sites/default/files/annual-report/complete-reports/Annual%20Report%202025-26%20%283%29.pdf", page=255,
        quote=snippet(page_text(raw_pdf("NTPC.NS"), 255), "India 1,75,773.99", "Outside India - - 1,246.74 959.63 1,246.74 959.63"),
        reviewed_by=OWNER,
        note="The total column is used. Outside-India revenue (mainly export of energy to Nepal and Bangladesh and consultancy) is "
             "mapped to the global GDP-weighted average.")
    # Asian Paints: consolidated revenue by business (Rs crore); the report has no geographic note in the financial statements
    out["ASIANPAINT.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore",
        amounts={"india": 30830.4 + 1332.4, "global": 3353.6},
        calculated={"india": "Decorative and home décor 30,830.4 plus Industrial 1,332.4 = 32,162.8, treated as India"},
        source="Asian Paints Integrated Annual Report 2025-26, business overview: revenue by business (Decorative, International, Industrial)",
        source_url="https://www.asianpaints.com/investors", page=11,
        quote=snippet(page_text(raw_pdf("ASIANPAINT.NS"), 11), "Decorative and Home décor", "3.8% share of revenue"),
        reviewed_by=OWNER,
        note="Not from an audited geographic note: the report prints revenue by business. International (13 countries across Africa, "
             "the Middle East, Asia and the South Pacific) is mapped to the global GDP-weighted average. Industrial is assumed to be "
             "Indian, which the report does not state, so the premium may be slightly understated. The regional figures on page 14 "
             "do not add to the international total, so they are not used.")
    # TCS: consolidated segment information, revenue by location of customers (Rs crore)
    out["TCS.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore",
        amounts={"india": 15775, "united_states": 118893, "region_north_america": 134998 - 118893,
                 "united_kingdom": 46444, "region_western_europe": 87467 - 46444, "global": 28781},
        calculated={"united_states": "Footnote (1), page 227: revenue in the United States of America Rs 1,18,893 crore (inside Americas 1,34,998)",
                    "region_north_america": "Americas 1,34,998 less United States 1,18,893 = 16,105, the rest of the Americas",
                    "united_kingdom": "Footnote (2), page 227: revenue in the United Kingdom Rs 46,444 crore (inside Europe 87,467)",
                    "region_western_europe": "Europe 87,467 less United Kingdom 46,444 = 41,023, the rest of Europe"},
        source="Tata Consultancy Services Integrated Annual Report 2025-26, consolidated financial statements, segment information, page 226 (geographical revenue by location of customers)",
        source_url="https://www.bseindia.com/xml-data/corpfiling/AttachHis/ad42e748-d73c-4c79-8c52-bcf1b1399bc1.pdf", page=226,
        quote=snippet(page_text(raw_pdf("TCS.NS"), 226, layout=True), "Americas (1) 1,34,998", "Total 2,67,021"),
        reviewed_by=OWNER,
        note="The report prints Americas, Europe, India and Others. The US and UK are named in footnotes (page 227); the rest of the "
             "Americas is mapped to the North America region average (it also holds Latin America and Canada, so this is a simplification) and "
             "the rest of Europe to the Western Europe average. 'Others' is mapped to the global average.")
    # L&T: consolidated segment note, geographical information (revenue by location of project, Rs crore)
    out["LT.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore",
        amounts={"india": 132136.15, "united_states": 37275.84, "saudi_arabia": 72734.71, "united_arab_emirates": 11258.34,
                 "qatar": 7989.22, "oman": 3195.01, "united_kingdom": 2480.38, "uzbekistan": 2234.93, "kuwait": 1986.08,
                 "germany": 1532.22, "australia": 1518.42, "netherlands": 1022.12, "bangladesh": 439.18, "global": 10071.76},
        source="Larsen & Toubro Integrated Annual Report 2025-26, consolidated financial statements, segment information (b) geographical information",
        source_url="https://www.bseindia.com/xml-data/corpfiling/AttachHis/825f9859-e7f2-4e90-8583-01a38850f795.pdf", page=684,
        quote=snippet(page_text(raw_pdf("LT.NS"), 684), "India (i) 132136.15", "Total (i+ii) 285874.36"),
        reviewed_by=OWNER,
        note="Revenue is by location of the project, except service industries where it is by location of the customer. "
             "'Other countries' is mapped to the global GDP-weighted average.")
    # Titan: consolidated segment note f), geographical information (revenue including other income, Rs crore)
    out["TITAN.NS"] = dict(
        fy="FY2026 (year to 31 March 2026)", unit="Rs crore", amounts={"india": 83768, "global": 4368},
        source="Titan Company Limited Annual Report 2025-26, consolidated financial statements, segment information f) geographical information",
        source_url="https://www.titancompany.in/sites/default/files/2026-07/Titan%20AR%202026.pdf", page=434,
        quote=snippet(page_text(raw_pdf("TITAN.NS"), 434), "f) Geographical information", "Total 88,136 60,942"),
        reviewed_by=OWNER,
        note="Revenue includes other income. 'Others' (outside India) is mapped to the global GDP-weighted average because no market "
             "outside India is more than 10% of segment revenue, so the report names none.")
    return out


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
    entries.update(other_companies())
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
