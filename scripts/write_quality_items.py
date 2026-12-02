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

BY = "Claude, first-pass; owner check pending"

# (type, summary, page, start anchor, end anchor)
CASES = {
    "RELIANCE.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "RELIANCE.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Reliance Industries Integrated Annual Report 2025-26", url="https://www.ril.com/reports/RIL-Integrated-Annual-Report-2025-26.pdf",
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
        shareholding=dict(date="2026-03-31", promoter_pct=49.11, page=71, anchor="Total Shareholding of Promoter and Promoter Group", check="49.11%"),
        later=[dict(date="2026-09-30", promoter_pct=50.44, pledged=0.0, fii=16.50, dii=21.45, url="https://www.ril.com/sites/default/files/2026-10/SHP30092026.pdf",
                    source="Reliance Industries shareholding pattern as on 30 Sep 2026 (Reg 31): FPI Cat I 15.98 + Cat II 0.52; DII = mutual funds 10.31 + insurance 9.47 + banks 0.05 + provident/pension funds 1.62; no promoter shares encumbered")],
    ),
    "TATASTEEL.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "TATASTEEL.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Tata Steel Integrated Report & Annual Accounts 2025-26", url="https://www.tatasteel.com/investors/",
        items=[
            ("related_party", "Board states no materially significant related-party transaction with a potential conflict of interest",
             176, "The Company has not entered into any materially significant related party transaction", "at large."),
            ("auditor_remark", "Statutory auditor's report carries no qualification, reservation, adverse remark or disclaimer",
             160, "The said report does not contain any qualification", "disclaimer."),
            ("auditor_remark", "Key audit matter: assessment of litigations and related contingent-liability disclosures",
             288, "Assessment of litigations and related disclosures of contingent liabilities", "key audit matter."),
            ("contingent_liability", "Standalone: income-tax disputes pending in appeal of Rs 3,982.47 crore, possible but not probable",
             381, "As at March 31, 2026, there are matters and/or disputes pending in appeal amounting to", "4,093.71 crore)."),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=33.19, page=39, anchor="Promoter and Promoter Group 414,35,94,780 33.19", check="33.19"),
        later=[dict(date="2026-06-30", promoter_pct=32.94, pledged=0.0, fii=18.90, dii=26.20, url="https://www.tatasteel.com/media/26190/tsl-shp-june-30-2026.pdf",
                    source="Tata Steel shareholding pattern as on 30 Jun 2026 (Reg 31): no promoter shares pledged; FPI Cat I 18.27 + Cat II 0.63; DII = mutual funds 14.71 + insurance 9.47 + banks 0.13 + provident/pension funds 1.89")],
    ),
    "SUNPHARMA.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "SUNPHARMA.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Sun Pharmaceutical Industries Annual Report 2025-26", url="https://www.sunpharma.com/investors",
        items=[
            ("related_party", "Company states it entered no materially significant related-party transaction with a potential conflict",
             96, "the Company did not enter into any materially significant related party transaction", "interests of the Company."),
            ("auditor_remark", "Statutory auditor's report for FY2026 issued with an unmodified opinion",
             58, "Report for the financial year 2025-26 has been issued", "unmodified opinion."),
            ("auditor_remark", "Key audit matter: tax litigations and recognition of deferred tax assets",
             150, "Tax litigations and recognition of deferred tax assets", "Key Audit Matter."),
            ("contingent_liability", "Standalone: disputed income tax (company appeals) Rs 5,608.5 million vs 13,457.5 million a year earlier",
             201, "b Liabilities disputed", "5,608.5 13,457.5"),
            ("contingent_liability", "Standalone: Drug Price Equalisation Account demand of Rs 3,474.2 million",
             201, "c Drug Price Equalisation Account", "3,474.2 3,474.2"),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=54.5, page=100, anchor="Promoters & Promoter Group 1,307,119,535 54.5", check="54.5"),
        later=[dict(date="2026-06-30", promoter_pct=54.48, pledged=1.65, fii=14.54, dii=21.79, url="https://sunpharma.com/wp-content/uploads/2026/07/Share-Holding-Pattern_30-June-2026.pdf",
                    source="Sun Pharma shareholding pattern, quarter ended 30 Jun 2026 (date taken from the company's file name; the filing text does not print it): promoter shares encumbered 21,524,530 = 1.65% of promoter holding; FPI Cat I 14.15 + Cat II 0.39; DII = mutual funds 12.84 + insurance 7.02 + banks 0.05 + provident/pension funds 1.88")],
    ),
    "BRITANNIA.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "BRITANNIA.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Britannia Industries Annual Report 2025-26", url="https://nsearchives.nseindia.com/annual_reports/AR_32044_BRITANNIA_2025_2026_A_8821120_16092026190351.pdf",
        items=[
            ("related_party", "Board states all related-party transactions were at arm's length and none were material",
             26, "All the Related Party Transactions were in the ordinary course", "during the year."),
            ("auditor_remark", "Statutory auditors' reports carry no qualification, reservation, adverse remark or disclaimer",
             27, "The Statutory Auditors have issued their Reports with an unmodified opinion", "for FY 2025-26."),
            ("auditor_remark", "Key audit matter: litigation and contingent-liability judgements, rated high management judgement",
             83, "The aforesaid assessment requires the Management to make judgements", "is considered to be high."),
            ("contingent_liability", "Standalone: claims not acknowledged as debts Rs 42.20 crore (Rs 12.22 crore a year earlier); bank guarantees Rs 66.47 crore",
             108, "Claims / demands against the Company not acknowledged as debts", "49.69)"),
        ],
        shareholding=None,
    ),
    "NTPC.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "NTPC.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="NTPC Integrated Annual Report 2025-26", url="https://ntpc.co.in/sites/default/files/annual-report/complete-reports/Annual%20Report%202025-26%20%283%29.pdf",
        items=[
            ("related_party", "Related-party transactions are approved by the Audit Committee, Board or shareholders; details are in the notes to accounts",
             85, "all related party transactions are approved by the Audit Committee", "Notes to Accounts of the Company."),
            ("auditor_remark", "Statutory auditors issued an unmodified opinion on standalone and consolidated statements",
             87, "The Statutory Auditors have issued unmodified opinion", "31st March 2026."),
            ("auditor_remark", "Emphasis of matter: transfer of coal mining business to wholly owned subsidiary NTPC Mining Limited",
             172, "Emphasis of Matter We draw attention", "(Refer Note No. 2(h))"),
            ("contingent_liability", "Standalone: claims by government agencies and others Rs 1,320.02 crore (Rs 1,109.63 crore a year earlier)",
             165, "Claims by government agencies / others", "1,320.02 1,109.63"),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=51.10, page=84, anchor="Promoters 4,95,53,46,251 51.10", check="51.10"),
        later=[dict(date="2026-03-31", promoter_pct=51.10, pledged=0.0, fii=16.54, dii=28.82, url="https://ntpc.co.in/sites/default/files/compliances-reports/Shareholding%20Pattern_Website.pdf",
                    source="NTPC shareholding pattern as on 31 Mar 2026 (Reg 31, BSE XBRL print of 15 Apr 2026): no promoter shares pledged or encumbered; FPI Cat I 15.96 + Cat II 0.58; DII = mutual funds 17.83 + insurance 8.54 + banks 0.02 + provident/pension funds 2.43. The company's file is a rolling one and may be replaced by a later quarter")],
    ),
    "ASIANPAINT.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "ASIANPAINT.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Asian Paints Integrated Annual Report 2025-26", url="https://www.asianpaints.com/investors",
        items=[
            ("related_party", "Board states no materially significant related-party transactions with a potential conflict of interest",
             115, "There are no materially significant related party transactions", "at large."),
            ("auditor_remark", "Statutory auditor issued an unmodified opinion on the FY2026 financial statements",
             113, "has issued an unmodified opinion on the financial statements", "for the financial year 2025-26"),
            ("auditor_remark", "Key audit matter: revenue recognition, cut-off risk",
             180, "Revenue recognition (Refer note 1.4(e) and 22A", "cut- off can result in material misstatement of results for the year."),
            ("contingent_liability", "Standalone: income-tax disputes under appeal Rs 156.62 crore (Rs 112.99 crore a year earlier)",
             217, "Income Tax 156.62 112.99", "112.99"),
            ("contingent_liability", "Standalone: Competition Commission of India complaint on alleged abuse of dominance, financial impact not estimable; total contingent liabilities Rs 488.74 crore",
             217, "C. During the year, one of the competitors", "Total 488.74 443.61"),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=52.63, page=153, anchor="Total Shareholding of Promoter(s) and Promoter(s) Group (A) 50,47,85,198 52.63", check="52.63"),
        later=[dict(date="2026-09-30", promoter_pct=52.65, pledged=10.37, fii=13.76, dii=20.02,
                    url="https://www.asianpaints.com/content/dam/asianpaints/website/secondary-navigation/investors/shareholding-pattern/2026-2027/Shareholding-Pattern-30th-September-2026.pdf",
                    source="Asian Paints shareholding pattern as on 30 Sep 2026 (Reg 31): promoter pledged 52,344,227 shares = 10.37% of promoter holding; FPI Cat I 13.47 + Cat II 0.29; DII = mutual funds 9.93 + insurance 9.46 + banks 0.03 + provident/pension funds 0.60")],
    ),
    "HDFCBANK.NS": dict(
        pdf=ROOT / "data" / "banks" / "raw" / "HDFCBANK.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="HDFC Bank Integrated Annual Report 2025-26", url="https://www.hdfc.bank.in/about-us/investor-relations/annual-reports",
        items=[
            ("related_party", "Bank states no materially significant related-party transactions with a potential conflict; all were placed before the Audit Committee",
             364, "the Bank has not entered into any materially significant related party transactions", "for approval."),
            ("auditor_remark", "Auditors' report for FY2026 carries no qualifications, reservations or adverse remarks",
             310, "The Auditor's Report for the FY 2025-26 does not contain any qualifications", "adverse remarks."),
            ("auditor_remark", "Key audit matter: identification of non-performing advances and provisioning; gross NPA Rs 34,061.19 crore, contingent provision Rs 15,675.72 crore",
             370, "Identification of Non-performing Advances", "15,675.72 crore"),
            ("contingent_liability", "Standalone: tax claims not acknowledged as debts, appeals pending; Bank expects a favourable outcome (no amount in this description)",
             478, "Claims against the Bank not acknowledged as debts", "taxation laws."),
        ],
        shareholding=None,
    ),
    "TCS.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "TCS.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Tata Consultancy Services Integrated Annual Report 2025-26",
        url="https://www.bseindia.com/xml-data/corpfiling/AttachHis/ad42e748-d73c-4c79-8c52-bcf1b1399bc1.pdf",
        items=[
            ("related_party", "Board states related-party transactions were at arm's length and approved by the Audit Committee; material ones approved by shareholders at the 30th AGM",
             91, "are at arm’s length basis and were approved by the members of the Audit Committee", "Listing Regulations."),
            ("auditor_remark", "Auditors' opinion on the consolidated statements: true and fair view; no qualification stated in the opinion paragraph",
             158, "In our opinion and to the best of our information", "for the year then ended."),
            ("auditor_remark", "Key audit matter: revenue recognition on fixed-price contracts (percentage of completion)",
             159, "Revenue recognition-Fixed price contracts", "as a key audit"),
            ("contingent_liability", "Consolidated: direct-tax demands contested Rs 583 crore (Rs 1,073 crore a year earlier)",
             225, "received from direct tax authorities in India and other jurisdictions is", "tax consultants."),
            ("contingent_liability", "Consolidated: indirect-tax demands contested Rs 1,446 crore (Rs 1,190 crore a year earlier)",
             227, "The Company and its subsidiaries have ongoing disputes with tax authorities mainly", "tax consultants."),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=71.77, page=96, anchor="Promoters and Promoter Group 2,59,65,58,628 71.77", check="71.77"),
    ),
    "LT.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "LT.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Larsen & Toubro Integrated Annual Report 2025-26",
        url="https://www.bseindia.com/xml-data/corpfiling/AttachHis/825f9859-e7f2-4e90-8583-01a38850f795.pdf",
        items=[
            ("related_party", "Board states there were no related-party transactions with a conflict of interest",
             425, "There were no Related Party Transactions that have any conflict of interest.", "conflict of interest."),
            ("auditor_remark", "Auditors' opinion on the standalone statements: true and fair view",
             484, "In our opinion and to the best of our information", "ended on that date."),
            ("auditor_remark", "Key audit matter: impairment of trade receivables and contract assets (expected credit losses)",
             485, "Impairment of Trade Receivables and Contract Assets Key audit matter description", "Ind AS 109."),
            ("contingent_liability", "Standalone: claims not acknowledged as debts Rs 9,186.77 crore (Rs 4,522.82 crore a year earlier)",
             543, "(a) Claims against the Company not acknowledged as debts", "9186.77 4522.82"),
            ("contingent_liability", "Standalone: guarantees for performance obligations of subsidiaries and joint ventures Rs 1,10,893.28 crore",
             543, "(f) Corporate and bank guarantees for performance obligations", "110893.28 114248.77"),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=0.0, page=535, anchor="The Company’s Promoter shareholding is Nil", check="Nil"),
    ),
    "TITAN.NS": dict(
        pdf=ROOT / "data" / "erp" / "raw" / "TITAN.NS_2026-03-31_annual_report.pdf", fy="FY2026",
        src="Titan Company Limited Annual Report 2025-26", url="https://www.titancompany.in/sites/default/files/2026-07/Titan%20AR%202026.pdf",
        items=[
            ("related_party", "Board states no materially significant related-party transactions with promoters, directors or KMP that may conflict with the company's interest",
             126, "There are no materially significant Related Party Transactions", "at large."),
            ("auditor_remark", "Statutory auditors' report is unmodified: no qualification, reservation or adverse remark",
             135, "is unmodified, i.e., it does not contain any qualification", "adverse remark."),
            ("auditor_remark", "Key audit matter: revenue recognition (jewellery and watches, retail cash-and-carry sales)",
             269, "Revenue recognition See Note 2(ix) and Note 19", "revenue recognized."),
            ("contingent_liability", "Standalone: contingent liabilities not provided for Rs 177 crore (Rs 251 crore a year earlier), mostly indirect tax",
             336, "Contingent liabilities not provided for", "251 crore)"),
        ],
        shareholding=dict(date="2026-03-31", promoter_pct=48.72, page=419, anchor="Tata Sons Private Limited 19 20.84 19 20.84", check="48.72"),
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
        it = dict(type=typ, fy=c["fy"], summary=summary, quote=q, passage=passage, source=c['src'], source_url=c['url'],
                  page=pg, reviewed_by=BY)
        bad = quality.validate_item(it)
        if bad:
            raise SystemExit(f"{typ} p{pg}: {bad}")
        items.append(it)
    out = ROOT / "data" / "quality"
    out.mkdir(exist_ok=True)
    (out / f"{ticker}.json").write_text(json.dumps({"items": items}, indent=1, ensure_ascii=False), encoding="utf8")
    s = c["shareholding"]
    if s is None:
        print(ticker, len(items), "items; no promoter holding is stated in the report, left blank")
        return
    sq = squash(pages[s["page"] - 1])
    assert squash(s["anchor"]) in sq and s["check"] in sq
    sh = quality.SHAREHOLDING_DIR
    sh.mkdir(parents=True, exist_ok=True)
    row = (f"{s['date']},{s['promoter_pct']},,,,\"{c['src']}, page {s['page']} (distribution of shareholding as on 31 March 2026; "
           f"pledge and FII/DII split not stated)\",{c['url']},{date.today().isoformat()}")
    rows = [] if any(l["date"] == s["date"] for l in c.get("later", [])) else [row]
    for later in c.get("later", []):                  # later quarters, read from the exchange shareholding-pattern filing
        vals = [later["date"], later["promoter_pct"], later["pledged"], later["fii"], later["dii"]]
        rows.append(",".join("" if v is None else str(v) for v in vals) + f',"{later["source"]}",{later["url"]},{date.today().isoformat()}')
    (sh / f"{ticker}.csv").write_text(",".join(quality.SHAREHOLDING_COLUMNS) + "\n" + "\n".join(rows) + "\n", encoding="utf8")
    print(ticker, len(items), "items;", "promoter", s["promoter_pct"])


if __name__ == "__main__":
    main(sys.argv[1].upper())
