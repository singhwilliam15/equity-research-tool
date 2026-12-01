"""Writes data/quality/<ticker>.json and the shareholding snapshot from an owner-supplied annual report.

    python scripts/write_quality_items.py RELIANCE.NS

Every quote is cut from the PDF page text (never retyped) and kept with a longer passage around it.
Pledge and the FII / DII split are left blank where the report does not state them.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from er import quality

URL = "https://www.ril.com/reports/RIL-Integrated-Annual-Report-2025-26.pdf"
SRC = "Reliance Industries Integrated Annual Report 2025-26"
BY = "Claude, first-pass; owner check pending"

# (type, summary, page, start anchor, end anchor)
CASES = {
    "RELIANCE.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "RELIANCE.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        items=[
            ("related_party", "Board states there were no materially significant related-party transactions with a conflict of interest",
             72, "There were no materially significant related party transactions", "at large."),
            ("related_party", "Largest related-party contract: sales of Rs 2,05,081 crore to Reliance International Limited, a wholly-owned subsidiary",
             84, "aggregate value of sales by the Company to RINL for FY 2025-26", "crore;"),
            ("auditor_remark", "Statutory auditors' report carries no qualification, reservation, adverse remark or disclaimer",
             82, "The Auditors’ Report does not contain any qualification", "further comments."),
            ("auditor_remark", "Key audit matters: litigation with the Government of India and a Level 3 fair-value investment of Rs 77,852 crore",
             91, "Due to complexity involved in these litigation matters", "key audit matter."),
            ("contingent_liability", "Standalone contingent liabilities: guarantees on behalf of subsidiaries, associates and joint ventures Rs 17,617 crore",
             127, "On behalf of Subsidiaries/ Associates/ Joint Ventures / Others", "17,617"),
            ("contingent_liability", "SEBI order on 2007 Reliance Petroleum share trades: Rs 447.27 crore disgorgement, Supreme Court judgment reserved",
             127, "On December 16, 2010, SEBI issued a show cause notice", "reserved the same for judgement."),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=49.11, page=71, anchor="Total Shareholding of Promoter and Promoter Group"),
    ),
}


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("ﬁ", "fi").replace("ﬂ", "fl"))


def cut(pages, page, a, b):
    t = squash(pages[page - 1])
    i = t.index(squash(a))
    j = t.index(squash(b), i) + len(squash(b))
    quote = t[i:j]
    return quote, t[max(0, i - 200): j + 200]


def main(ticker: str) -> None:
    c = CASES[ticker]
    pages = [p.extract_text() or "" for p in PdfReader(c["pdf"]).pages]
    items = []
    for typ, summary, pg, a, b in c["items"]:
        q, passage = cut(pages, pg, a, b)
        it = dict(type=typ, fy=c["fy"], summary=summary, quote=q, passage=passage, source=SRC, source_url=URL,
                  page=pg, reviewed_by=BY)
        bad = quality.validate_item(it)
        if bad:
            raise SystemExit(f"{typ} p{pg}: {bad}")
        items.append(it)
    out = ROOT / "data" / "quality"
    out.mkdir(exist_ok=True)
    (out / f"{ticker}.json").write_text(json.dumps({"items": items}, indent=1, ensure_ascii=False), encoding="utf8")
    s = c["shareholding"]
    sq = squash(pages[s["page"] - 1])
    assert squash(s["anchor"]) in sq and "49.11%" in sq
    sh = quality.SHAREHOLDING_DIR
    sh.mkdir(parents=True, exist_ok=True)
    row = (f"{s['date']},{s['promoter_pct']},,,,\"{SRC}, page {s['page']} (distribution of shareholding as on 31 March 2026; "
           f"pledge and FII/DII split not stated)\",{URL},{date.today().isoformat()}")
    (sh / f"{ticker}.csv").write_text(",".join(quality.SHAREHOLDING_COLUMNS) + "\n" + row + "\n", encoding="utf8")
    print(ticker, len(items), "items;", "promoter", s["promoter_pct"])


if __name__ == "__main__":
    main(sys.argv[1].upper())
