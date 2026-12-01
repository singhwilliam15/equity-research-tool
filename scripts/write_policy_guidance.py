"""Records a company's stated guidance policy when its call contains no numeric guidance to track.

    python scripts/write_policy_guidance.py TCS.NS

A company that says "we do not give guidance" is a finding, not a gap: the tracker shows the quote, page and link.
The sentence is cut from the PDF text, so it is never retyped. Needs the PDF in data/guidance/raw/.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from er import bankdocs

CASES = {
    "TCS.NS": dict(
        company="Tata Consultancy Services", pdf=ROOT / "data" / "guidance" / "raw" / "TCS.NS_2026-10-08.pdf",
        call_date="2026-10-08", source="TCS Q2 FY27 earnings call transcript, 8 October 2026 (filed with the exchanges 14 October 2026)",
        url="https://nsearchives.nseindia.com/corporate/TCS_CORPCS_14102026155941_SEInt14102026_signed.pdf",
        anchor="we don't provide any specific revenue or earnings guidance",
        also=["we expect to benefit from enhanced scale efficiency", "growth momentum will continue"]),
}


def clean(s: str) -> str:
    return s.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff").replace("ﬃ", "ffi")


def main(ticker: str) -> None:
    c = CASES[ticker]
    pages = [clean(p.extract_text() or "") for p in PdfReader(c["pdf"]).pages]
    pg, quote = bankdocs.find_sentence(pages, c["anchor"])
    extras = []
    for a in c["also"]:
        hit = bankdocs.find_sentence(pages, a)
        if hit:
            extras.append({"page": hit[0], "quote": hit[1]})
    doc = {"meta": {
        "ticker": ticker, "company": c["company"], "built": date.today().isoformat(), "owner_checked": False,
        "method": "Pattern-matched forward statements (trigger phrase + number + time frame) from official transcripts, "
                  "then reviewed by hand. Scoring rules are in er/guidance.py.",
        "policy": {
            "statement": quote, "page": pg, "source": c["source"], "source_url": c["url"], "date": c["call_date"],
            "finding": "The company says it gives no specific revenue or earnings guidance, and the extractor found no "
                       "forward statement in this call with a number and a time frame, so there is nothing numeric to "
                       "track or score. The qualitative outlook remarks below carry no number or time frame and are "
                       "listed for context only.",
            "qualitative_remarks": extras},
        "sources_reviewed": [{"source": c["source"], "date": c["call_date"]}]}, "records": []}
    (ROOT / "data" / "guidance" / f"{ticker}.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf8")
    print(ticker, "policy found on PDF page", pg, "|", quote[:140], "|", len(extras), "qualitative remarks")


if __name__ == "__main__":
    main(sys.argv[1].upper())
