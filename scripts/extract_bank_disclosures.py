"""List candidate ratio statements in a bank's own PDFs (annual report, results presentation, call transcript).

    python scripts/extract_bank_disclosures.py HDFCBANK.NS

Reads every PDF named <TICKER>_<YYYY-MM-DD>_<anything>.pdf in data/banks/raw/ (the date is the period end the
document refers to). Download the files by hand from the bank's investor-relations page, an exchange filing or
Screener's documents list, and save them there. Writes data/banks/candidates/<TICKER>.json for review; nothing is
shipped until a person adds a row (with the exact quote) in scripts/write_bank_disclosures.py.
"""
import json
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from er import bankdocs

RAW = ROOT / "data" / "banks" / "raw"


def main(ticker: str) -> None:
    files = sorted(RAW.glob(f"{ticker}_*.pdf"))
    if not files:
        raise SystemExit(f"No PDFs named {ticker}_<YYYY-MM-DD>_*.pdf in {RAW}. Save the bank's documents there first.")
    allc = []
    for f in files:
        period = f.stem.split("_")[1]
        pages = [(p.extract_text() or "") for p in PdfReader(f).pages]
        c = bankdocs.candidates(pages, f.stem, "", period)
        print(f"{f.name}: {len(pages)} pages, {len(c)} candidate statements")
        for x in c:
            print(f"   p{x['page']:>3} {x['metric']:<20} {x['values']}  {x['basis_hints']}")
        allc += c
    out = ROOT / "data" / "banks" / "candidates"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{ticker}.json").write_text(json.dumps(allc, indent=1, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    main(sys.argv[1].upper())
