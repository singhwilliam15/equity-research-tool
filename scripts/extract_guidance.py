"""Offline step 1 of the guidance tracker: download official transcripts and list candidate statements.

    python scripts/extract_guidance.py TCS.NS
    python scripts/extract_guidance.py LT.NS

Needs pypdf (offline use only; the app itself does not import it). Raw PDFs go to data/guidance/raw/
and candidates to data/guidance/candidates/<ticker>.json; both are git-ignored working files.
A person then reviews the candidates and writes the shipped file data/guidance/<ticker>.json.
"""
import json
import sys
from io import BytesIO
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import guidance

ROOT = Path(__file__).resolve().parent.parent / "data" / "guidance"
UA = {"User-Agent": "equity-research-app (educational project)"}

TCS = "https://www.tcs.com/content/dam/tcs/investor-relations/financial-statements/"
SOURCES = {
    "TCS.NS": ("Tata Consultancy Services", [
        ("Q1 FY26 earnings call", "2025-07-10", TCS + "2025-26/q1/Management%20Commentary/Transcript%20of%20the%20Q1%202025-26%20Earnings%20Conference%20Call%20held%20at%201900%20hrs%20IST%20on%20Jul%2010,%202025.pdf"),
        ("Q2 FY26 earnings call", "2025-10-09", TCS + "2025-26/q2/Management%20Commentary/Transcript%20of%20the%20Q2%202025-26%20Earnings%20Conference%20Call%20held%20at%201900%20hrs%20IST%20on%20October%209,%202025.pdf"),
        ("Q3 FY26 earnings call", "2026-01-12", TCS + "2025-26/q3/Management%20Commentary/Transcript%20of%20the%20Q3%202025-26%20Earnings%20Conference%20Call%20held%20on%20Jan%2012,%202026.pdf"),
        ("Q1 FY27 earnings call", "2026-07-09", TCS + "2026-27/q1/Management%20Commentary/Transcript%20of%20the%20Q1%202026-27%20Earnings%20Conference%20Call%20held%20on%20Jul%209,%202026.pdf"),
        # tcs.com blocks scripts; this one was saved by hand from the exchange filing (same document)
        ("Q2 FY27 earnings call", "2026-10-08", "https://nsearchives.nseindia.com/corporate/TCS_CORPCS_14102026155941_SEInt14102026_signed.pdf"),
    ]),
    "LT.NS": ("Larsen & Toubro", [
        ("Q2 FY26 earnings call", "2025-10-29", "https://investors.larsentoubro.com/upload/Analysttrans/FY2026AnalysttransL&T%20Q2FY26%20Earnings%20Call%20Transcript%20.pdf"),
        ("Q4 FY26 earnings call", "2026-05-05", "https://investors.larsentoubro.com/upload/Analysttrans/FY2026AnalysttransL&T%20Q4%20FY26%20Earnings%20Call%20Transcript.pdf"),
        ("Q1 FY27 earnings call", "2026-07-28", "https://investors.larsentoubro.com/upload/Analysttrans/FY2027AnalysttransL&T-Earnings-Jul28-2026.pdf"),
    ]),
    "ASIANPAINT.NS": ("Asian Paints", [
        ("Q4 FY26 investor conference", "2026-05-29", "https://www.asianpaints.com/content/dam/asianpaints/website/secondary-navigation/investors/announcements-pdfs/2026-2027/Regulation-30-Transcript-of-the-Investor-Conference-29-05-2026.pdf"),
        ("Q2 FY27 investor conference", "2026-10-29", "https://www.asianpaints.com/content/dam/asianpaints/website/secondary-navigation/investors/announcements-pdfs/2026-2027/Regulation-30-Transcript-of-the-Investor-Conference-29-10-2026.pdf"),
    ]),
    "TITAN.NS": ("Titan Company", [
        ("Q1 FY26 earnings call", "2025-08-07", "https://www.titancompany.in/sites/default/files/2025-08/SEtranscriptQ1.pdf"),
        ("Q2 FY27 earnings call", "2026-11-05", "https://nsearchives.nseindia.com/corporate/TITAN_11112026143915_SEearningcalltranscriptsQ2.pdf"),
    ]),
    "SUNPHARMA.NS": ("Sun Pharmaceutical Industries", [
        ("Q2 FY26 earnings call", "2025-11-05", "https://sunpharma.com/wp-content/uploads/2025/11/FY26-Q2-Earnings-Call-Transcript.pdf"),
        ("Q3 FY26 earnings call", "2026-01-31", "https://sunpharma.com/wp-content/uploads/2026/02/FY26-Q3-Earnings-Call-Transcript.pdf"),
        ("Q1 FY27 earnings call", "2026-07-31", "https://sunpharma.com/wp-content/uploads/2026/08/FY27-Q1-Earnings-Call-Transcript.pdf"),
    ]),
}
# extra transcripts can be added here as "TICKER": [(title, date, url)] once their official links are known
EXTRA = json.loads((ROOT / "sources_extra.json").read_text(encoding="utf8")) if (ROOT / "sources_extra.json").exists() else {}


def main(ticker: str) -> None:
    from pypdf import PdfReader
    company, docs = SOURCES[ticker]
    docs = docs + [tuple(x) for x in EXTRA.get(ticker, [])]
    (ROOT / "raw").mkdir(parents=True, exist_ok=True)
    (ROOT / "candidates").mkdir(parents=True, exist_ok=True)
    allc = []
    for title, call_date, url in docs:
        local = ROOT / "raw" / f"{ticker}_{call_date}.pdf"
        try:
            if local.exists():            # a PDF saved by hand wins (some sites, e.g. tcs.com, block scripts)
                content = local.read_bytes()
            else:
                r = requests.get(url, headers=UA, timeout=60)
                r.raise_for_status()
                content = r.content
                local.write_bytes(content)
            pages = [(p.extract_text() or "") for p in PdfReader(BytesIO(content)).pages]
        except Exception as e:
            print(f"SKIP {title}: {e}")
            continue
        cands = guidance.extract_candidates(pages, company, ticker, call_date, f"{company} {title} transcript", url)
        print(f"{title} ({call_date}): {len(pages)} pages, {sum(len(p) for p in pages)} chars, {len(cands)} candidates")
        allc += cands
    for i, c in enumerate(allc, start=1):
        c["id"] = f"{ticker}-{i:03d}"
    (ROOT / "candidates" / f"{ticker}.json").write_text(json.dumps(allc, indent=1, ensure_ascii=False), encoding="utf8")
    print(f"wrote {len(allc)} candidates")


if __name__ == "__main__":
    main(sys.argv[1].upper())
