"""Builds the HDFC Bank disclosure files from the bank's own documents.

    python scripts/write_bank_disclosures.py

Needs the PDFs in data/banks/raw/ (git-ignored): the FY26 integrated annual report, the Q4 FY26 earnings-call
transcript and the Sep 2026 business update. Every quote is cut from the PDF text, so nothing is retyped. Writes:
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
AR = dict(file=RAW / f"{T}_2026-03-31_annual_report.pdf", as_of="2026-07-10",
          name="HDFC Bank Integrated Annual Report 2025-26 (standalone financial statements)",
          url="https://www.hdfc.bank.in/about-us/investor-relations/annual-reports")
CALL = dict(file=RAW / f"{T}_2026-03-31_q4fy26_call.pdf", as_of="2026-04-24",
            name="HDFC Bank Q4 FY26 earnings call transcript, 18 April 2026 (filed with the exchanges)",
            url="https://nsearchives.nseindia.com/corporate/HDFCBANK_24042026154113_SEintimationTranscriptofearningscall18April2026.pdf")
BU = dict(file=RAW / f"{T}_2026-09-30_business_update.pdf", as_of="2026-10-04",
          name="HDFC Bank business update for the September 2026 quarter, filed 4 October 2026",
          url="https://nsearchives.nseindia.com/corporate/HDFCBANK_04102026220033_initial_Final_disclosure_Sep2026.pdf")
HELLO = "https://hellobanker.in/hdfc-bank-q2-results-fy27-net-profit-rises-4-7-to-₹19510-crore-npa-ratio-improves-to-1-11/"
VERIFY = "Secondary source; verify against the bank's results filing."


def pages(doc):
    return [(p.extract_text() or "") for p in PdfReader(doc["file"]).pages]


def main():
    ar, call, bu = pages(AR), pages(CALL), pages(BU)
    rows = []

    def add(period, doc, pg, quote, note="", **vals):
        rows.append(dict(period_end=period, **vals, basis="stated in bank filing", source=doc["name"],
                         source_url=doc["url"], page=pg, quote=quote, as_of=doc["as_of"], note=note))

    def sentence(doc_pages, anchor):
        hit = bankdocs.find_sentence(doc_pages, anchor)
        if hit is None:
            raise SystemExit(f"anchor not found: {anchor!r}")
        return hit

    def snippet(doc_pages, start, end):
        hit = bankdocs.find_snippet(doc_pages, start, end)
        if hit is None:
            raise SystemExit(f"snippet not found: {start!r} .. {end!r}")
        return hit

    # ---- annual report (primary): capital, asset quality, returns, margin, CASA, cost to income
    pg, q = snippet(ar, "Capital adequacy ratios under Basel III", "Total 19.71% 19.55%")
    add("2026-03-31", AR, pg, q, "Basel III total capital adequacy and CET1, FY26.", car_pct=19.71, cet1_pct=17.28)
    add("2025-03-31", AR, pg, q, "Prior-year column of the same Basel III table.", car_pct=19.55, cet1_pct=17.23)
    pg, q = snippet(ar, "Gross non-performing assets to gross advances", "Provision coverage ratio4 67.21% 67.86%")
    add("2026-03-31", AR, pg, q, "FY26. Coverage excludes write-offs and is based on specific provisions.",
        gnpa_pct=1.15, nnpa_pct=0.38, pcr_pct=67.21)
    add("2025-03-31", AR, pg, q, "Prior-year column of the same table.", gnpa_pct=1.33, nnpa_pct=0.43, pcr_pct=67.86)
    pg, q = snippet(ar, "Net interest income as a percentage to average interest earning assets 3.50% 3.67%",
                    "Return on Equity Ratio8 14.29% 14.56%")
    add("2026-03-31", AR, pg, q, "Business ratios, standalone. NIM is on average interest-earning assets; on working "
        "funds the same table gives 3.34%.", nim_pct=3.50, roa_pct=1.94, roe_pct=14.29)
    add("2025-03-31", AR, pg, q, "Prior-year column of the same table (3.48% on working funds).", nim_pct=3.67,
        roa_pct=1.91, roe_pct=14.56)
    pg, q = sentence(ar, "CASA Deposits accounted for 34.1 per cent of Total Deposits")
    add("2026-03-31", AR, pg, q, "CASA share of total deposits at 31 March 2026.", casa_pct=34.1)
    pg, q = sentence(ar, "Cost to Income Ratio was lower at 38.0 per cent")
    add("2026-03-31", AR, pg, q, "As reported, including certain transaction gains and a gratuity provision.", cost_to_income_pct=38.0)
    add("2025-03-31", AR, pg, q, "Prior-year figure quoted in the same sentence.", cost_to_income_pct=40.5)
    # ---- call transcript: the core-basis cost to income (a different measure, kept for transparency)
    pg, q = sentence(call, "cost-to-income declining from 40.5% to 39.5%")
    add("2026-03-31", CALL, pg, q, "On a core basis as the management describes it; the annual report's reported "
        "figure of 38.0% includes certain gains.", cost_to_income_pct=39.5)

    def press(period, source, url, as_of, **vals):
        rows.append(dict(period_end=period, **vals, basis="press coverage (secondary)", source=source, source_url=url,
                         as_of=as_of, note=VERIFY))

    # quarterly figures the annual report does not cover stay as press-sourced until the results filings are added
    press("2025-09-30", "Press coverage of HDFC Bank Q2 FY27 results (year-ago comparison)", HELLO, "2026-10-17", gnpa_pct=1.24)
    press("2026-06-30", "Press coverage of HDFC Bank Q2 FY27 results (preceding-quarter comparison)", HELLO, "2026-10-17", gnpa_pct=1.17)
    press("2026-09-30", "Press coverage of HDFC Bank Q2 FY27 results", HELLO, "2026-10-17", gnpa_pct=1.11)

    out = ROOT / "data" / "snapshots" / "banks" / f"{T}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    order = {"stated in bank filing": 0, "calculated from bank filing": 1, "press coverage (secondary)": 2}
    with out.open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=banks.REPORTED_COLUMNS)
        w.writeheader()
        for r in sorted(rows, key=lambda r: (r["period_end"], order[r["basis"]])):   # primary rows first within a period
            w.writerow({c: r.get(c, "") for c in banks.REPORTED_COLUMNS})

    # ---- amounts the bank states, so ratios can be calculated
    inputs = []

    def amount(period, item, value, unit, doc, pg, quote):
        inputs.append(dict(period_end=period, item=item, value=value, unit=unit, source=doc["name"],
                           source_url=doc["url"], page=pg, quote=quote, as_of=doc["as_of"]))

    for item, anchor, vals in [("deposits", "period end deposits were approximately", (33275, 28018)),
                               ("casa_deposits", "period end CASA deposits were approximately", (10520, 9492)),
                               ("gross_advances", "period end gross advances aggregated to approximately", (32195, 27692))]:
        pg, q = sentence(bu, anchor)
        amount("2026-09-30", item, vals[0], "Rs billion", BU, pg, q)
        amount("2025-09-30", item, vals[1], "Rs billion", BU, pg, q)
    pg, q = sentence(ar, "Advances stood at")
    amount("2026-03-31", "advances", 2937166, "Rs crore", AR, pg, q)
    pg, q = snippet(ar, "74,671 29,37,166", "Dividend Per Share (J)")
    amount("2025-03-31", "advances", 2619609, "Rs crore", AR, pg, q)
    pg_h, head = snippet(ar, "H Crore 2016 -17", "2025-26")
    pg_r, row = snippet(ar, "Loan loss provisions 3,145.30", "11,404.74")
    assert pg_h == pg_r, "table header and row are on different pages"
    amount("2026-03-31", "loan_loss_provisions", 11404.74, "Rs crore", AR, pg_r, f"{head} ... {row} (last column is 2025-26)")
    inp = ROOT / "data" / "banks" / "inputs" / f"{T}.csv"
    inp.parent.mkdir(parents=True, exist_ok=True)
    with inp.open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=bankdocs.INPUT_COLUMNS)
        w.writeheader()
        w.writerows(inputs)
    print(f"wrote {len(rows)} disclosure rows and {len(inputs)} input amounts")


if __name__ == "__main__":
    main()
