"""Find the consolidated balance sheet, profit and loss and cash-flow pages of an annual report in the inbox and write their
text for review. Claude Code then reads those pages and fills data/history/review/<TICKER>.csv.

Usage: python scripts/extract_report.py TITAN.NS 2019
Writes data/history/review/<TICKER>_FY<year>_pages.txt. Prints the page numbers. Nothing is estimated or filled here."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import reports, historycheck

REVIEW_FORMAT = ("Fill data/history/review/<TICKER>.csv with columns " + ",".join(historycheck.REVIEW_COLUMNS) + ". "
                 "One row per figure: value in Rs crore as printed (convert only if the report says lakh or million and say so in label), "
                 "file = the PDF name, page = PDF page number, label = the line exactly as printed, "
                 "period = current for this report's year, comparative for the prior-year column. "
                 "Only lines that clearly match a schema column; leave the rest out.")


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 2:
        print(__doc__)
        return 2
    ticker, fy = argv[0].upper(), int(argv[1])
    pdf = reports.ar_path(ticker, fy)
    if not pdf.exists():
        print(f"{pdf.name} is not in data/inbox/. Download it by hand and save it there with exactly that name.")
        return 1
    pages = reports.read_pdf_pages(pdf)
    found = reports.find_statement_pages(pages)
    print(f"{pdf.name}: {len(pages)} pages")
    for k, v in found.items():
        print(f"  {k}: {'page ' + str(v) if v else 'NOT FOUND (a scanned or image-only PDF has no text to search)'}")
    out = historycheck.REVIEW_DIR / f"{ticker}_FY{fy}_pages.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf8") as f:
        for k, v in found.items():
            if v:
                f.write(f"\n===== {k}: {pdf.name}, PDF page {v} =====\n{pages[v - 1]}\n")
    print(f"Page text written to {out}\n{REVIEW_FORMAT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
