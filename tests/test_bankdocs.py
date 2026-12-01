"""Tests for getting bank disclosures from documents and calculating ratios from stated amounts."""
import numpy as np
import pandas as pd
import pytest

from er import bankdocs, banks

PAGES = [
    "Intro text. We have a strong capital position at 19.7%. Our asset quality is extremely healthy at 1.15% gross NPAs. "
    "Is the CASA ratio 34%?",
    "The cost-to-income ratio declined from 40.5% to 39.5% on a core basis. Net interest margin was 3.4% on total assets.",
]


# ------------------------------------------------------------------ finding
def test_find_sentence_returns_page_and_exact_text():
    page, s = bankdocs.find_sentence(PAGES, "STRONG capital  position")
    assert page == 1 and s == "We have a strong capital position at 19.7%."
    assert bankdocs.find_sentence(PAGES, "not in the document") is None


def test_candidates_see_numbers_before_and_after_the_keyword_and_skip_questions():
    c = bankdocs.candidates(PAGES, "doc", "https://x", "2026-03-31")
    by = {(x["metric"], x["page"]): x for x in c}
    assert by[("car_pct", 1)]["values"] == [19.7]
    assert by[("gnpa_pct", 1)]["values"] == [1.15]                                   # number printed before 'gross NPAs'
    assert by[("cost_to_income_pct", 2)]["values"] == [40.5, 39.5]                  # prior and current, left to a person
    assert "core basis" in by[("cost_to_income_pct", 2)]["basis_hints"]
    assert by[("nim_pct", 2)]["values"] == [3.4] and "total assets" in by[("nim_pct", 2)]["basis_hints"]
    assert not any(x["metric"] == "casa_pct" for x in c)                              # the CASA line is a question


# ----------------------------------------------------------------- calculating
def test_ratio_pct():
    assert bankdocs.ratio_pct(10520, 33275) == pytest.approx(31.6153, abs=1e-3)       # 10,520 / 33,275
    assert np.isnan(bankdocs.ratio_pct(1, 0)) and np.isnan(bankdocs.ratio_pct(np.nan, 5))


def inputs(rows):
    base = dict(unit="Rs billion", source="Doc", source_url="https://x", page=1, as_of="2026-10-04")
    df = pd.DataFrame([{**base, **r} for r in rows])
    df["period_end"] = pd.to_datetime(df["period_end"])
    return df


def test_calculated_rows_from_stated_amounts():
    df = inputs([dict(period_end="2026-09-30", item="deposits", value=33275, quote="deposits 33,275 billion"),
                 dict(period_end="2026-09-30", item="casa_deposits", value=10520, quote="CASA 10,520 billion"),
                 dict(period_end="2026-09-30", item="gross_advances", value=32195, quote="advances 32,195 billion")])
    out = bankdocs.calculated_rows(df, banks.REPORTED_COLUMNS)
    by = {c: out[c].dropna().iloc[0] for c in ("casa_pct", "cd_ratio_pct") if out[c].notna().any()}
    assert by["casa_pct"] == pytest.approx(10520 / 33275 * 100, abs=0.01)             # 31.61
    assert by["cd_ratio_pct"] == pytest.approx(32195 / 33275 * 100, abs=0.01)         # 96.75
    assert (out["basis"] == "calculated from bank filing").all()
    assert "casa_deposits 10,520 / deposits 33,275" in out.loc[out["casa_pct"].notna(), "calc"].iloc[0]


def test_nothing_is_calculated_when_an_input_or_unit_is_missing():
    one = inputs([dict(period_end="2026-09-30", item="casa_deposits", value=10520, quote="q")])
    assert bankdocs.calculated_rows(one, banks.REPORTED_COLUMNS).empty
    mixed = inputs([dict(period_end="2026-09-30", item="deposits", value=33275, quote="q"),
                    dict(period_end="2026-09-30", item="casa_deposits", value=10520, quote="q", unit="Rs crore")])
    assert bankdocs.calculated_rows(mixed, banks.REPORTED_COLUMNS).empty              # different units: refuse
    assert bankdocs.calculated_rows(None, banks.REPORTED_COLUMNS).empty


def test_cost_to_income_and_credit_cost_from_amounts():
    df = inputs([dict(period_end="2026-03-31", item="opex", value=40, quote="q"),
                 dict(period_end="2026-03-31", item="nii", value=100, quote="q"),
                 dict(period_end="2026-03-31", item="other_income", value=60, quote="q"),
                 dict(period_end="2026-03-31", item="provisions", value=8, quote="q"),
                 dict(period_end="2026-03-31", item="avg_advances", value=2000, quote="q")])
    out = bankdocs.calculated_rows(df, banks.REPORTED_COLUMNS)
    assert out["cost_to_income_pct"].dropna().iloc[0] == pytest.approx(25.0)           # 40 / (100 + 60)
    assert out["credit_cost_pct"].dropna().iloc[0] == pytest.approx(0.4)              # 8 / 2000


def test_validate_inputs():
    ok = inputs([dict(period_end="2026-09-30", item="deposits", value=33275, quote="deposits were 33,275 billion")])
    assert bankdocs.validate_inputs(ok) == []
    bad = inputs([dict(period_end="2026-09-30", item="deposits", value=99999, quote="deposits were 33,275 billion")])
    assert any("does not appear in its quote" in p for p in bankdocs.validate_inputs(bad))
    nolink = inputs([dict(period_end="2026-09-30", item="deposits", value=1, quote="1", source_url="n/a")])
    assert any("source link" in p for p in bankdocs.validate_inputs(nolink))


# ------------------------------------------------------ the shipped HDFC data
def test_shipped_inputs_validate_and_give_the_expected_ratios():
    inp = bankdocs.load_inputs("HDFCBANK.NS")
    assert bankdocs.validate_inputs(inp) == []
    r = banks.load_reported("HDFCBANK.NS")
    calc = r[r["basis"] == "calculated from bank filing"].set_index("period_end")
    assert calc.loc["2026-09-30", "casa_pct"].dropna().iloc[0] == pytest.approx(31.62, abs=0.011)   # 10,520 / 33,275
    assert calc.loc["2025-09-30", "casa_pct"].dropna().iloc[0] == pytest.approx(33.88, abs=0.01)    # 9,492 / 28,018
    assert calc.loc["2026-09-30", "cd_ratio_pct"].dropna().iloc[0] == pytest.approx(96.75, abs=0.01)  # 32,195 / 33,275


def test_every_stated_figure_is_in_its_quote_and_has_a_page():
    r = banks.load_reported("HDFCBANK.NS")
    stated = r[r["basis"] == "stated in bank filing"]
    assert len(stated) >= 5 and banks.validate_reported(r) == []
    got = {(row["period_end"].strftime("%Y-%m-%d"), c): row[c] for _, row in stated.iterrows() for c in banks.REPORTED_LABELS if pd.notna(row[c])}
    assert got[("2026-03-31", "car_pct")] == 19.7 and got[("2026-03-31", "gnpa_pct")] == 1.15
    assert got[("2026-03-31", "roa_pct")] == 1.9 and got[("2026-03-31", "cost_to_income_pct")] == 39.5
    assert got[("2025-03-31", "cost_to_income_pct")] == 40.5
    assert stated["page"].notna().all() and stated["source_url"].str.startswith("http").all()


def test_press_rows_are_marked_secondary():
    r = banks.load_reported("HDFCBANK.NS")
    sec = r[r["basis"] == "press coverage (secondary)"]
    assert len(sec) >= 4 and sec["note"].str.contains("verify", case=False).all()
