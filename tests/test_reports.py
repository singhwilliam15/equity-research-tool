"""Reports pipeline: no network, fake pages, a small PDF built inside the test."""
import io
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from er import historycheck as hc, quarters, reports, whatsnew

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


# ------------------------------------------------------------------ finding links, manifest
def test_link_finder_returns_the_three_labelled_years():
    html = """<html><body>
      <a href="/files/ar-2019.pdf">Annual Report FY2019</a>
      <a href="/files/ar-2021.pdf">Annual Report 2020-21</a>
      <a href="https://cdn.example.com/AR_FY22.pdf"><span>Annual Report FY2022</span></a>
      <a href="/files/other.pdf">Sustainability report 2021 summary</a>
      <a href="/about">About us</a></body></html>"""
    got = reports.find_report_links(html, "https://example.com/investors/", [2019, 2020, 2021, 2022])
    assert got == {2019: "https://example.com/files/ar-2019.pdf", 2021: "https://example.com/files/ar-2021.pdf",
                   2022: "https://cdn.example.com/AR_FY22.pdf"}


def test_manifest_skips_a_file_whose_hash_is_present(tmp_path):
    m = reports.Manifest(tmp_path / "manifest.csv")
    assert m.add("A_AR_FY2019.pdf", "https://x/a.pdf", b"pdf bytes", "2026-12-05") is True
    assert m.add("A_AR_FY2019_again.pdf", "https://x/b.pdf", b"pdf bytes", "2026-12-05") is False
    m.save()
    again = reports.Manifest(tmp_path / "manifest.csv")
    assert len(again.rows) == 1 and again.has_hash(reports.sha256_bytes(b"pdf bytes"))
    assert again.rows[0]["bytes"] == str(len(b"pdf bytes")) and again.rows[0]["sha256"] == reports.sha256_bytes(b"pdf bytes")


def test_inbox_file_names_are_read(tmp_path):
    for n in ("TITAN.NS_AR_FY2019.pdf", "TITAN.NS_Q2FY2026.xml", "TCS.NS_AR_FY2019.pdf", "notes.txt"):
        (tmp_path / n).write_bytes(b"x")
    got = reports.inbox_files("titan.ns", tmp_path)
    assert list(got["annual"]) == [2019] and list(got["quarters"]) == [(2026, 2)]


def test_fetch_plan_refuses_without_permission_and_says_what_to_do_by_hand(tmp_path, capsys):
    import fetch_reports as fr
    reg = {"TITAN.NS": {"ir_annual_reports_url": "https://example.com/ar", "automation_allowed": False}}
    (tmp_path / "TITAN.NS_AR_FY2019.pdf").write_bytes(b"x")
    pl = fr.plan("TITAN.NS", [2017, 2019], reg, tmp_path)
    assert pl == {"allowed": False, "have": [2019], "to_fetch": [2017], "page": "https://example.com/ar"}
    assert fr.parse_years("2017,2019") == [2017, 2019] and fr.parse_years("2016-2018") == [2016, 2017, 2018]


def test_registry_has_every_showcase_company_and_no_automation_yet():
    import json
    from er import reconcile
    reg = json.loads((reports.ROOT / "data" / "ir_pages.json").read_text(encoding="utf8"))["companies"]
    assert set(reg) == set(reconcile.SHOWCASE)
    assert not any(e["automation_allowed"] for e in reg.values())


# ------------------------------------------------------------------ PDF page finder
def _make_pdf(path, pages):
    """A small real PDF: one text line per row, built by hand (no extra library)."""
    objs = []
    n = len(pages)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objs.append("<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>")
    for i, lines in enumerate(pages):
        content = "BT /F1 8 Tf 12 780 Td 10 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents {4 + 2 * i} 0 R /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>")
        objs.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    Path(path).write_bytes(out.getvalue())


def test_page_finder_locates_the_consolidated_balance_sheet_on_page_3(tmp_path):
    numbers = [f"Line {i} {1000 + 17 * i}  {900 + 13 * i}" for i in range(30)]
    pages = [["Index", "Consolidated Balance Sheet 3", "Consolidated Cash Flow Statement 5"],       # contents page: headings, few numbers
             ["Independent Auditor's Report on the Consolidated Balance Sheet", "We have audited the accounts"],
             ["Consolidated Balance Sheet as at 31 March 2019"] + numbers,
             ["Notes to accounts", "Note 1 General"],
             ["Consolidated Cash Flow Statement for the year"] + numbers]
    pdf = tmp_path / "T_AR_FY2019.pdf"
    _make_pdf(pdf, pages)
    text = reports.read_pdf_pages(pdf)
    assert len(text) == 5
    found = reports.find_statement_pages(text)
    assert found["balance_sheet"] == 3 and found["cash_flow"] == 5 and found["profit_and_loss"] is None


# ------------------------------------------------------------------ XBRL
SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:in-capmkt="http://www.sebi.gov.in/xbrl/in-capmkt">
<xbrli:context id="OneD"><xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
<xbrli:context id="FourD"><xbrli:period><xbrli:startDate>2026-04-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
<in-capmkt:RevenueFromOperations contextRef="OneD" unitRef="INR" decimals="2">1000</in-capmkt:RevenueFromOperations>
<in-capmkt:ProfitLossForPeriod contextRef="OneD" unitRef="INR" decimals="2">120</in-capmkt:ProfitLossForPeriod>
<in-capmkt:RevenueFromOperations contextRef="FourD" unitRef="INR" decimals="2">1900</in-capmkt:RevenueFromOperations>
<in-capmkt:NameOfCompany contextRef="OneD">Test Ltd</in-capmkt:NameOfCompany>
</xbrli:xbrl>"""


def test_xbrl_maps_revenue_and_net_income_for_the_quarter_not_the_half_year():
    facts = reports.parse_xbrl(SAMPLE)
    assert {f["tag"] for f in facts} == {"RevenueFromOperations", "ProfitLossForPeriod"}
    got = reports.map_facts(facts)
    assert got["revenue"]["value"] == 1000 and got["net_income"]["value"] == 120
    assert got["revenue"]["tag"] == "RevenueFromOperations" and got["revenue"]["end"] == "2026-09-30"


# ------------------------------------------------------------------ checks
def test_balance_sheet_check_five_percent_fails_half_percent_passes():
    base = {"total_assets": 1000.0, "total_liabilities": 600.0, "equity": 380.0, "minority_interest": 20.0}
    assert hc.balance_check(base) is None
    off5 = dict(base, total_assets=1050.0)
    assert "differ" in hc.balance_check(off5)
    off05 = dict(base, total_assets=1005.0)
    assert hc.balance_check(off05) is None


def _row(report_fy, fy, col, val, period):
    return {"report_fy": report_fy, "fy": fy, "column": col, "value": val, "file": "f.pdf", "page": 100, "label": "x", "period": period}


def test_comparative_that_differs_by_two_percent_is_flagged_restated():
    rv = pd.DataFrame([_row(2019, 2019, "revenue", 1000.0, "current"), _row(2020, 2019, "revenue", 980.0, "comparative"),
                       _row(2019, 2018, "revenue", 900.0, "current"), _row(2019, 2018, "revenue", 900.0, "comparative")])
    flags = hc.restated_flags(rv)
    assert len(flags) == 1 and "restated?" in flags[0] and "2.0%" in flags[0]
    ok = pd.DataFrame([_row(2019, 2019, "revenue", 1000.0, "current"), _row(2020, 2019, "revenue", 995.0, "comparative")])
    assert hc.restated_flags(ok) == []


def test_hundredfold_jump_is_a_unit_problem():
    wide = pd.DataFrame({"revenue": [1000.0, 1100.0, 110000.0]}, index=[2018, 2019, 2020])
    flags = hc.unit_jump_flags(wide)
    assert len(flags) == 1 and "100x" in flags[0] and "unit problem" in flags[0]
    assert hc.unit_jump_flags(pd.DataFrame({"revenue": [1000.0, 1100.0, 1210.0]}, index=[2018, 2019, 2020])) == []


def test_year_checks_catch_negative_revenue_and_ebitda_below_ebit():
    out = hc.year_checks(2019, {"revenue": -5.0, "ebitda": 10.0, "ebit": 20.0})
    assert len(out) == 2


# ------------------------------------------------------------------ approval
def test_anything_but_yes_changes_nothing(tmp_path):
    review_dir, hist = tmp_path / "review", tmp_path / "hist"
    review_dir.mkdir(); hist.mkdir()
    pd.DataFrame([_row(2019, 2019, "revenue", 1000.0, "current")]).to_csv(review_dir / "X.NS.csv", index=False)
    (hist / "X.NS.csv").write_text("year,revenue,source,as_of,unit\n2019,,,,\n", encoding="utf8")
    before = (hist / "X.NS.csv").read_text(encoding="utf8")
    for ans in ("", "no", "y", "yes please", "YESS"):
        assert hc.approve("X.NS", ans, hist, review_dir) is False
    assert (hist / "X.NS.csv").read_text(encoding="utf8") == before and not (hist / "citations").exists()
    assert hc.approve("X.NS", "yes", hist, review_dir, today="2026-12-05") is True
    saved = pd.read_csv(hist / "X.NS.csv")
    assert saved.loc[0, "revenue"] == 1000 and "page 100" in saved.loc[0, "source"] and saved.loc[0, "as_of"] == "2026-12-05"
    assert (hist / "citations" / "X.NS.csv").exists()


# ------------------------------------------------------------------ quarters and what's new
def test_quarter_table_has_year_on_year_growth():
    rows = []
    for fy in (2025, 2026):
        for q in (1, 2):
            base = 100.0 * (1 if fy == 2025 else 1.2)
            rows.append({"fy": fy, "q": q, "period_end": "", "revenue": base, "pretax_income": base * 0.2, "interest": base * 0.01,
                         "depreciation": base * 0.02, "tax": 0, "net_income": base * 0.15, "source": "s", "as_of": "d", "unit": "Rs crore"})
    t = quarters.table(pd.DataFrame(rows))
    assert list(t.index) == ["Q1 FY2025", "Q2 FY2025", "Q1 FY2026", "Q2 FY2026"]
    assert t.loc["Q2 FY2026", "revenue_yoy"] == pytest.approx(0.2) and np.isnan(t.loc["Q1 FY2025", "revenue_yoy"])
    assert t.loc["Q1 FY2026", "ebitda_margin"] == pytest.approx(0.23)


def test_whats_new_dates():
    assert whatsnew.quarter_due_date(2026, 2) == date(2025, 11, 14) and whatsnew.quarter_due_date(2026, 4) == date(2026, 5, 30)
    due = whatsnew.due_quarters(date(2026, 12, 5), 3)
    assert due == [(2026, 4), (2027, 1), (2027, 2)]
    m = whatsnew.missing(date(2026, 12, 5), {2022, 2023, 2024, 2025}, {(2027, 2)}, 5, 3)
    assert m["annual"] == [2026] and m["quarters"] == [(2026, 4), (2027, 1)]


def test_growth_tab_shows_last_8_quarters_when_a_file_exists(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    rows = [{"fy": fy, "q": q, "period_end": "", "revenue": 100.0 + 10 * i, "pretax_income": 25.0, "interest": 1.0, "depreciation": 2.0,
             "tax": 5.0, "net_income": 20.0, "source": "TCS.NS_Q1FY2025.xml, tags RevenueFromOperations", "as_of": "2026-12-05", "unit": "Rs crore"}
            for i, (fy, q) in enumerate([(2025, 1), (2025, 2), (2025, 3), (2025, 4), (2026, 1), (2026, 2), (2026, 3), (2026, 4)])]
    pd.DataFrame(rows).to_csv(tmp_path / "TCS.NS.csv", index=False)
    monkeypatch.setattr(quarters, "QUARTER_DIR", tmp_path)
    app = str(Path(__file__).resolve().parent.parent / "app.py")
    at = AppTest.from_file(app, default_timeout=240).run()
    sel = at.sidebar.selectbox[0]
    sel.select(next(o for o in sel.options if "(TCS.NS)" in o)).run()
    assert not at.exception
    assert any(m.value == "**Last 8 quarters**" for m in at.markdown)
    assert any("Quarterly results from XBRL filings" in c.value for c in at.caption)
