"""Builds the HDFC Bank disclosure files from the bank's own documents.

    python scripts/write_bank_disclosures.py

Needs the two PDFs in data/banks/raw/ (git-ignored; see README for the links). Every quote is looked up in
the PDF text, so nothing is retyped by hand. Writes:
  data/snapshots/banks/HDFCBANK.NS.csv   ratios the bank states (page + quote) and press-coverage rows (secondary)
  data/banks/inputs/HDFCBANK.NS.csv      amounts the bank states, from which ratios are calculated in code

To add a bank or a period: put its PDFs in data/banks/raw/, run `python scripts/extract_bank_disclosures.py <TICKER>`
to list candidate statements, then add rows below.
"""
import csv
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from er import bankdocs, banks

RAW = ROOT / "data" / "banks" / "raw"
T = "HDFCBANK.NS"
CALL = dict(file=RAW / f"{T}_2026-03-31_q4fy26_call.pdf", name="HDFC Bank Q4 FY26 earnings call transcript, 18 April 2026 (filed with the exchanges)",
            url="https://nsearchives.nseindia.com/corporate/HDFCBANK_24042026154113_SEintimationTranscriptofearningscall18April2026.pdf",
            as_of="2026-04-24")
BU = dict(file=RAW / f"{T}_2026-09-30_business_update.pdf", name="HDFC Bank business update for the September 2026 quarter, filed 4 October 2026",
          url="https://nsearchives.nseindia.com/corporate/HDFCBANK_04102026220033_initial_Final_disclosure_Sep2026.pdf",
          as_of="2026-10-04")
ARIHANT = "https://arihantresearch.arihantcapital.com/Mumbai_Research/HDFC_Bank_Result%20Update_Q4FY26.pdf"
HELLO = "https://hellobanker.in/hdfc-bank-q2-results-fy27-net-profit-rises-4-7-to-₹19510-crore-npa-ratio-improves-to-1-11/"
IIFL = "https://www.indiainfoline.com/company/hdfc-bank-ltd/reports/directors-report"
VERIFY = "Secondary source; verify against the bank's results filing."


def pages(doc):
    return [(p.extract_text() or "") for p in PdfReader(doc["file"]).pages]


def need(doc_pages, anchor):
    hit = bankdocs.find_sentence(doc_pages, anchor)
    if hit is None:
        raise SystemExit(f"anchor not found in the PDF: {anchor!r}")
    return hit


def main():
    call, bu = pages(CALL), pages(BU)
    rows = []

    def stated(period, metric, value, doc, doc_pages, anchor, note=""):
        pg, q = need(doc_pages, anchor)
        rows.append(dict(period_end=period, **{metric: value}, basis="stated in bank filing", source=doc["name"],
                         source_url=doc["url"], page=pg, quote=q, as_of=doc["as_of"], note=note))

    stated("2026-03-31", "car_pct", 19.7, CALL, call, "strong capital position at 19.7%",
           "Total capital adequacy. A press summary also gave 19.71%. PDF page number.")
    stated("2026-03-31", "gnpa_pct", 1.15, CALL, call, "extremely healthy at 1.15% gross NPAs",
           "Matches press coverage. The same call mentions a provisioning buffer of almost 125 basis points held against future shocks.")
    stated("2026-03-31", "roa_pct", 1.9, CALL, call, "return on assets continue to be stable at 1.9%", "FY26. PDF page number.")
    stated("2026-03-31", "cost_to_income_pct", 39.5, CALL, call, "cost-to-income declining from 40.5% to 39.5%",
           "FY26, on a core basis as the bank describes it, so it will differ from the proxy computed from Yahoo.")
    stated("2025-03-31", "cost_to_income_pct", 40.5, CALL, call, "cost-to-income declining from 40.5% to 39.5%",
           "FY25 figure quoted in the FY26 call, core basis.")

    def press(period, source, url, as_of, **vals):
        rows.append(dict(period_end=period, **vals, basis="press coverage (secondary)", source=source, source_url=url,
                         as_of=as_of, note=VERIFY))

    press("2025-03-31", "Arihant Capital result update, HDFC Bank Q4 FY26 (prior-year comparison)", ARIHANT, "2026-04-18", gnpa_pct=1.33)
    press("2025-09-30", "Press coverage of HDFC Bank Q2 FY27 results (year-ago comparison)", HELLO, "2026-10-17", gnpa_pct=1.24)
    press("2026-03-31", "Arihant Capital result update, HDFC Bank Q4 FY26", ARIHANT, "2026-04-18", nnpa_pct=0.38)
    press("2026-03-31", "HDFC Bank FY26 directors' report, return on average net worth, as shown by IIFL", IIFL, "2026-12-01", roe_pct=14.29)
    press("2026-06-30", "Press coverage of HDFC Bank Q2 FY27 results (preceding-quarter comparison)", HELLO, "2026-10-17", gnpa_pct=1.17)
    press("2026-09-30", "Press coverage of HDFC Bank Q2 FY27 results", HELLO, "2026-10-17", gnpa_pct=1.11)

    out = ROOT / "data" / "snapshots" / "banks" / f"{T}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=banks.REPORTED_COLUMNS)
        w.writeheader()
        for r in sorted(rows, key=lambda r: r["period_end"]):
            w.writerow({c: r.get(c, "") for c in banks.REPORTED_COLUMNS})

    # amounts the bank states, so ratios can be calculated (all in Rs billion)
    inputs = []

    def amount(period, item, value, anchor):
        pg, q = need(bu, anchor)
        inputs.append(dict(period_end=period, item=item, value=value, unit="Rs billion", source=BU["name"],
                           source_url=BU["url"], page=pg, quote=q, as_of=BU["as_of"]))

    dep = "period end deposits were approximately"
    casa = "period end CASA deposits were approximately"
    adv = "period end gross advances aggregated to approximately"
    amount("2026-09-30", "deposits", 33275, dep)
    amount("2025-09-30", "deposits", 28018, dep)
    amount("2026-09-30", "casa_deposits", 10520, casa)
    amount("2025-09-30", "casa_deposits", 9492, casa)
    amount("2026-09-30", "gross_advances", 32195, adv)
    amount("2025-09-30", "gross_advances", 27692, adv)
    inp = ROOT / "data" / "banks" / "inputs" / f"{T}.csv"
    inp.parent.mkdir(parents=True, exist_ok=True)
    with inp.open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=bankdocs.INPUT_COLUMNS)
        w.writeheader()
        w.writerows(inputs)
    print(f"wrote {len(rows)} disclosure rows and {len(inputs)} input amounts")


if __name__ == "__main__":
    main()
