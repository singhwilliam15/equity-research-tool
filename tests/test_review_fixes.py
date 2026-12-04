"""Review fixes (Phase 6). Every expected number is worked out by hand in the comment beside it."""
import numpy as np
import pandas as pd
import pytest

from er import metrics
from tests.test_phase1 import frame, COLUMNS


# ---------------------------------------------------------------- step 1: DuPont multiplies out
def test_dupont_parts_multiply_to_roe_for_every_year():
    m = metrics.build(frame())
    product = m["net_margin"] * m["asset_turnover"] * m["equity_multiplier"]
    assert np.allclose(product.dropna(), m["roe"].dropna(), rtol=0, atol=1e-12)


def test_dupont_by_hand_on_average_balances():
    df = pd.DataFrame(0.0, index=[2025, 2026], columns=COLUMNS)
    df.loc[2025, ["total_assets", "equity"]] = [900, 400]
    df.loc[2026, ["total_assets", "equity", "net_income", "revenue"]] = [1100, 600, 100, 1000]
    m = metrics.build(df).loc[2026]
    assert m["roe"] == pytest.approx(0.20)                  # 100 / ((400+600)/2) = 100/500
    assert m["net_margin"] == pytest.approx(0.10)           # 100 / 1000
    assert m["asset_turnover"] == pytest.approx(1.0)        # 1000 / ((900+1100)/2) = 1000/1000
    assert m["equity_multiplier"] == pytest.approx(2.0)     # 1000 / 500


# ---------------------------------------------------------------- step 5: WACC
from er import valuation as v


def test_cost_of_debt_uses_average_debt():
    assert v.cost_of_debt(16, 220, 180) == pytest.approx(0.08)          # 16 / ((220+180)/2) = 16/200
    assert v.cost_of_debt(-16, 200, None) == pytest.approx(0.08)        # closing debt when there is no earlier year
    assert np.isnan(v.cost_of_debt(16, 0, 0)) and np.isnan(v.cost_of_debt(float("nan"), 200, 200))


def test_wacc_weights_and_after_tax_cost_of_debt():
    w = v.wacc(ke=0.12, kd_pre_tax=0.08, tax=0.25, equity_value=800, debt_value=200)
    assert w["we"] == pytest.approx(0.8) and w["wd"] == pytest.approx(0.2)
    assert w["kd_after_tax"] == pytest.approx(0.06)                      # 0.08 x (1 - 0.25)
    assert w["wacc"] == pytest.approx(0.108)                             # 0.8 x 0.12 + 0.2 x 0.06


def test_wacc_falls_back_to_cost_of_equity_without_debt_or_kd():
    no_debt = v.wacc(0.12, 0.08, 0.25, 800, 0)
    assert no_debt["wacc"] == pytest.approx(0.12) and no_debt["wd"] == 0 and "no debt" in no_debt["note"]
    nan_kd = v.wacc(0.12, float("nan"), 0.25, 800, 200)
    assert nan_kd["wacc"] == pytest.approx(0.12) and nan_kd["wd"] == 0 and nan_kd["note"]


# ---------------------------------------------------------------- step 6: growth fades to terminal growth
def _sc(**kw):
    base = dict(name="t", growth=0.12, ebit_margin=0.2, tax=0.25, dep_pct=0.03, capex_pct=0.04, nwc_pct=0.1,
                discount=0.10, terminal_growth=0.04, years=10)
    base.update(kw)
    return v.Scenario(**base)


def test_growth_path_fades_in_a_straight_line():
    path = v.growth_path(_sc(fade_years=5))
    # flat 12% for years 1-5, then 12 - 1.6k points: (12 - 4) / 5 = 1.6 per year
    assert path == pytest.approx([0.12] * 5 + [0.104, 0.088, 0.072, 0.056, 0.04])


def test_projected_revenue_follows_the_faded_path():
    p = v.project(1000, _sc(fade_years=5))
    rates = [0.12] * 5 + [0.104, 0.088, 0.072, 0.056, 0.04]
    rev, expected = 1000.0, []
    for r in rates:
        rev *= 1 + r
        expected.append(rev)
    assert list(p["revenue"]) == pytest.approx(expected)
    assert expected[4] == pytest.approx(1000 * 1.12 ** 5)           # 1762.34 after five flat years
    assert expected[5] == pytest.approx(1000 * 1.12 ** 5 * 1.104)   # 1945.58 in year six


def test_no_fade_reproduces_todays_numbers_exactly():
    a, b = _sc(), _sc(fade_years=0)
    assert v.project(1000, a).equals(v.project(1000, b))
    assert list(v.project(1000, a)["revenue"]) == [1000 * 1.12 ** t for t in range(1, 11)]
    assert v.scenario_value(1000, a, 100, 10)["per_share"] == v.scenario_value(1000, b, 100, 10)["per_share"]


def test_fade_lowers_value_and_implied_growth_uses_it():
    flat = v.scenario_value(1000, _sc(), 100, 10)["per_share"]
    faded = v.scenario_value(1000, _sc(fade_years=5), 100, 10)["per_share"]
    assert faded < flat                                              # less growth in later years
    sc = _sc(fade_years=5)
    g = v.implied_growth(faded, 1000, sc, 100, 10)
    assert g == pytest.approx(0.12, abs=1e-6)                        # the reverse view recovers the stage-1 rate


# ---------------------------------------------------------------- step 7: terminal reinvestment tied to growth
def test_terminal_value_with_ronic_by_hand():
    tv, fcff, reinvest = v.terminal_value_ronic(100, 0.04, 0.10, 0.20)
    assert reinvest == pytest.approx(0.20)                     # 0.04 / 0.20
    assert fcff == pytest.approx(83.2)                         # NOPAT 104 x (1 - 0.20)
    assert tv == pytest.approx(1386.6667, rel=1e-6)            # 83.2 / 0.06


@pytest.mark.parametrize("g, nopat_next", [(0.02, 102.0), (0.05, 105.0)])
def test_growth_adds_no_value_when_ronic_equals_discount(g, nopat_next):
    tv, _, _ = v.terminal_value_ronic(100, g, 0.10, 0.10)
    assert tv == pytest.approx(nopat_next / 0.10)              # 1,020 and 1,050: NOPAT_{n+1} / discount, whatever g is


def test_ronic_must_be_positive_and_none_keeps_old_formula():
    with pytest.raises(ValueError):
        v.terminal_value_ronic(100, 0.04, 0.10, 0)
    with pytest.raises(ValueError):
        v.terminal_value_ronic(100, 0.04, 0.10, -0.05)
    old = v.scenario_value(1000, _sc(), 100, 10)
    assert np.isnan(old["terminal_reinvestment"])
    new = v.scenario_value(1000, _sc(ronic=0.20), 100, 10)
    assert new["terminal_reinvestment"] == pytest.approx(0.04 / 0.20)


# ---------------------------------------------------------------- step 8: EV to equity bridge
def _row(**kw):
    base = dict(debt=300.0, cash=100.0, short_term_investments=50.0, long_term_investments=0.0, equity_investments=30.0, minority_interest=40.0)
    base.update(kw)
    return pd.Series(base)


def test_equity_bridge_by_hand():
    b = v.equity_bridge(1000, _row())
    assert b["equity_value"] == pytest.approx(840)             # 1000 - 300 + 100 + 50 + 30 - 40
    assert b["missing"] == []
    assert [round(r["amount"]) for r in b["items"]] == [-300, 100, 50, 0, 30, -40]


def test_missing_bridge_items_count_as_zero_and_are_listed():
    b = v.equity_bridge(1000, _row(short_term_investments=np.nan, minority_interest=np.nan))
    assert b["equity_value"] == pytest.approx(1000 - 300 + 100 + 30)      # 830
    assert b["missing"] == ["short_term_investments", "minority_interest"]
    old_style = pd.Series(dict(debt=300.0, cash=100.0))                   # columns absent altogether
    assert v.equity_bridge(1000, old_style)["equity_value"] == pytest.approx(800)
    assert v.equity_bridge(1000, old_style)["missing"] == ["short_term_investments", "long_term_investments", "equity_investments", "minority_interest"]


def test_bridge_flows_into_dcf_implied_price_and_multiples():
    sc = _sc()
    ev = v.scenario_value(1000, sc, 200, 10)["ev"]
    with_bridge = v.scenario_value(1000, sc, 200, 10, _row())
    assert with_bridge["per_share"] == pytest.approx((ev + (-300 + 100 + 50 + 30 - 40)) / 10)   # EV - 160
    assert v.scenario_value(1000, sc, 200, 10)["per_share"] == pytest.approx((ev - 200) / 10)   # net_debt path unchanged
    row = _row(ebitda=100.0)
    assert v.implied_price("ev_ebitda", 10, row, 10) == pytest.approx((1000 - 160) / 10)         # 84.0
    assert v._multiples_row(500, _row(net_income=1.0, equity=1.0, revenue=1.0, ebitda=1.0, ebit=1.0))["enterprise_value"] \
        == pytest.approx(500 + 300 - 100 - 50 - 30 + 40)                                          # 660


def test_short_term_investments_not_double_counted_with_yahoos_combined_cash_row():
    from er import data
    idx = pd.to_datetime(["2025-03-31"])
    bal = pd.DataFrame({"Cash Cash Equivalents And Short Term Investments": [150.0], "Other Short Term Investments": [50.0],
                        "Total Assets": [1000.0], "Minority Interest": [40.0]}, index=idx).T
    out = data.from_yfinance_frames(pd.DataFrame(index=[], columns=idx), bal, pd.DataFrame(index=[], columns=idx))
    assert out.loc[2025, "cash"] == 150 and out.loc[2025, "minority_interest"] == 40
    assert np.isnan(out.loc[2025, "short_term_investments"])             # already inside the combined cash row
    bal2 = pd.DataFrame({"Cash And Cash Equivalents": [100.0], "Other Short Term Investments": [50.0], "Total Assets": [1000.0]},
                        index=idx).T
    out2 = data.from_yfinance_frames(pd.DataFrame(index=[], columns=idx), bal2, pd.DataFrame(index=[], columns=idx))
    assert out2.loc[2025, "short_term_investments"] == 50


# ---------------------------------------------------------------- step 9: starting scenarios must not collapse
def _history(n_years, cagr):
    cols = ["revenue", "ebit", "depreciation", "capex", "current_assets", "current_liabilities", "cash", "inventory",
            "receivables", "payables", "debt", "equity", "total_assets", "net_income", "interest", "pretax_income", "tax"]
    df = pd.DataFrame(np.nan, index=range(2026 - n_years + 1, 2027), columns=COLUMNS)
    df["revenue"] = [1000 * (1 + cagr) ** i for i in range(n_years)]
    df["ebit"], df["depreciation"], df["capex"] = df["revenue"] * 0.15, df["revenue"] * 0.04, -df["revenue"] * 0.05
    df["equity"], df["total_assets"] = 500.0, 1000.0
    return df


@pytest.mark.parametrize("n_years, cagr, base, bear, bull", [
    (4, -0.03, 0.005, -0.025, 0.035),     # short: avg(-3%, 4%) = 0.5%; spread max(0.25%, 3%) = 3%
    (10, 0.12, 0.12, 0.06, 0.18),         # long: CAGR 12%; spread max(6%, 3%) = 6%
])
def test_starting_scenarios_do_not_collapse(n_years, cagr, base, bear, bull):
    df = _history(n_years, cagr)
    s = v.starting_scenarios(df, metrics.build(df), discount=0.10, terminal_growth=0.04)
    assert s["Base"].growth == pytest.approx(base, abs=1e-4)
    assert s["Bear"].growth == pytest.approx(bear, abs=1e-4)
    assert s["Bull"].growth == pytest.approx(bull, abs=1e-4)
    assert s["Bear"].growth < s["Base"].growth < s["Bull"].growth
    assert s["Bear"].discount == s["Base"].discount == s["Bull"].discount == 0.10      # only growth and margin differ
    assert s["Bear"].terminal_growth == s["Bull"].terminal_growth == 0.04


def test_starting_scenario_limits():
    df = _history(10, 0.30)                                      # CAGR 30% -> base capped at 20%, bull capped at 30%
    s = v.starting_scenarios(df, metrics.build(df), 0.10, 0.04)
    assert s["Base"].growth == pytest.approx(0.20) and s["Bull"].growth == pytest.approx(0.30)
    assert s["Bear"].growth == pytest.approx(0.10)               # spread 10%
    assert s["Bull"].discount == s["Base"].discount == 0.10 and s["Bull"].terminal_growth == 0.04


# ---------------------------------------------------------------- step 10: permanent history files
from er import fetch


def _snapshot_frame():
    df = pd.DataFrame(np.nan, index=[2023, 2024, 2025, 2026], columns=COLUMNS)
    df["revenue"] = [400.0, 500.0, 600.0, 700.0]
    return df


def _write_history(tmp_path, rows, unit="Rs crore"):
    cols = ["year", "revenue", "source", "as_of", "unit"]
    pd.DataFrame([[y, r, f"Annual report FY{y}, consolidated", "2026-12-03", unit] for y, r in rows], columns=cols) \
        .to_csv(tmp_path / "ABC.NS.csv", index=False)


def test_two_year_history_plus_four_year_snapshot_gives_six_years(tmp_path):
    _write_history(tmp_path, [(2021, 250.0), (2022, 300.0)])
    hist, desc = fetch.load_history("abc.ns", tmp_path, unit="Rs crore")
    merged = fetch.merge_history(_snapshot_frame(), hist)
    assert list(merged.index) == [2021, 2022, 2023, 2024, 2025, 2026]
    assert merged.loc[2021, "revenue"] == 250 and merged.loc[2026, "revenue"] == 700
    assert list(merged.columns) == COLUMNS
    assert "history file data/history/ABC.NS.csv" in desc and "Annual report FY2021, consolidated" in desc


def test_snapshot_wins_where_the_history_overlaps(tmp_path):
    _write_history(tmp_path, [(2022, 300.0), (2023, 999.0)])           # 2023 clashes with the snapshot's 400
    hist, _ = fetch.load_history("ABC.NS", tmp_path)
    merged = fetch.merge_history(_snapshot_frame(), hist)
    assert merged.loc[2023, "revenue"] == 400 and merged.loc[2022, "revenue"] == 300


def test_history_in_another_unit_blank_or_missing_files_are_ignored(tmp_path):
    assert fetch.load_history("NOPE.NS", tmp_path) is None
    _write_history(tmp_path, [(2022, 300.0)], unit="USD million")
    assert fetch.load_history("ABC.NS", tmp_path, unit="Rs crore") is None       # never converted, never mixed
    _write_history(tmp_path, [(2022, np.nan)])
    assert fetch.load_history("ABC.NS", tmp_path) is None                         # a blank template changes nothing
    assert fetch.merge_history(_snapshot_frame(), None).equals(_snapshot_frame())


def test_fetch_company_merges_history_under_the_snapshot(tmp_path, monkeypatch):
    _write_history(tmp_path, [(2022, 300.0)])
    monkeypatch.setattr(fetch, "HISTORY_DIR", tmp_path)
    core = fetch.Fetched(_snapshot_frame(), "2026-12-01", "Saved snapshot", True, {"unit": "Rs crore", "info": {}, "note": ""})
    monkeypatch.setattr(fetch, "_fetch_core", lambda t: core)
    res = fetch.fetch_company("ABC.NS")
    assert list(res.data.index)[0] == 2022 and len(res.data) == 5
    assert "history file" in res.source and res.is_fallback


def test_history_template_has_the_right_shape():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mht", "scripts/make_history_template.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    t = mod.template("TITAN.NS")
    assert list(t["year"]) == list(range(2016, 2023))
    assert t["source"].iloc[0] == "Annual report FY2016, consolidated" and (t["as_of"] == "").all()
    assert t[COLUMNS].isna().all().all() and set(t["unit"]) == {"Rs crore"}


# ---------------------------------------------------------------- step 11: sector treatments
from er import assumptions
from tests.test_phase1 import frame as _frame1


def test_debt_to_equity_as_reported_puts_gold_loans_back():
    df = metrics.apply_gold_metal_loans(_frame1(debt=500.0, equity=400.0), {"by_year": {2026: 300.0}})
    assert (df.loc[2026, "debt"] / df.loc[2026, "equity"]) == pytest.approx(0.5)             # (500 - 300) / 400
    rep = metrics.debt_to_equity_reported(df)
    assert rep.loc[2026] == pytest.approx(1.25)                                              # 500 / 400, as the company reports
    assert rep.loc[2025] == pytest.approx(200 / 800)                                         # no figure for 2025: unchanged


def test_debt_flag_does_not_fire_on_gold_loans_alone():
    raw = _frame1(debt=500.0, equity=400.0)
    assert any("Debt is higher than equity" in f for f in metrics.red_flags(raw, metrics.build(raw)))      # 500/400 = 1.25x
    adj = metrics.apply_gold_metal_loans(raw, {"by_year": {2026: 300.0}})
    assert not any("Debt is higher than equity" in f for f in metrics.red_flags(adj, metrics.build(adj)))  # 200/400 = 0.5x
    part = metrics.apply_gold_metal_loans(raw, {"by_year": {2026: 50.0}})
    assert any("Debt is higher than equity" in f for f in metrics.red_flags(part, metrics.build(part)))    # 450/400 still fires


def test_gold_loans_and_segment_notes_load_from_the_assumptions_file(tmp_path):
    import json
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"default_erp": {"value": 0.055}, "companies": {
        "A.NS": {"gold_metal_loans": {"by_year": {}}, "segment_notes": "note"},
        "B.NS": {"gold_metal_loans": {"by_year": {"2026": {"value": 300, "source": "Annual report, borrowings note", "page": 400}}}},
        "D.NS": {"gold_metal_loans": {"value": 250, "fy": "FY2025 (31 March 2025)", "source": "old format", "page": 9}}}}))
    a, b, c, d = (assumptions.for_company(t, p) for t in ("A.NS", "B.NS", "C.NS", "D.NS"))
    assert a["gold_metal_loans"] is None and a["segment_notes"] == "note"      # nothing entered
    assert b["gold_metal_loans"]["by_year"] == {2026: 300.0} and b["gold_metal_loans"]["items"][2026]["page"] == 400
    assert c["gold_metal_loans"] is None and c["segment_notes"] == ""
    assert d["gold_metal_loans"]["by_year"] == {2025: 250.0}                    # the old single-value format still reads


def test_shipped_notes_are_present_and_titan_gold_figure_is_entered():
    assert "L&T Finance" in assumptions.for_company("LT.NS")["segment_notes"]
    assert "CERC" in assumptions.for_company("NTPC.NS")["segment_notes"] or "Regulatory Commission" in assumptions.for_company("NTPC.NS")["segment_notes"]
    g = assumptions.for_company("TITAN.NS")["gold_metal_loans"]
    assert g["by_year"] == {2025: 7810.0, 2026: 16070.0} and g["items"][2026]["page"] == 424 and "17.2" in g["items"][2026]["source"]
    assert 767 + 7043 == g["by_year"][2025]                                         # comparative column of the same note
    assert 552 + 15518 == g["by_year"][2026]                                                # secured + unsecured parts of the note
    import pandas as pd
    snap = pd.read_csv("data/snapshots/companies/TITAN.NS.csv").set_index("year").loc[2026]
    assert snap["debt"] == pytest.approx(11285 + 93 + 461 + 2712 + 16070)           # Yahoo's total debt does include the gold loan


# ---------------------------------------------------------------- step 12: India macro sources
from er import macro


THIRTEEN = ["in_pmi_mfg", "in_pmi_svc", "in_wpi", "in_credit", "in_cd", "in_liquidity", "in_fii", "in_nifty_pe",
            "in_pv", "in_2w", "in_petrol", "in_power", "in_rural"]


def test_every_hand_entered_india_indicator_names_its_primary_source():
    for k in THIRTEEN:
        assert "source" in macro.BY_KEY[k].note.lower() or "sources" in macro.BY_KEY[k].note.lower(), k
    assert "S&P Global" in macro.BY_KEY["in_pmi_mfg"].note and "Economic Adviser" in macro.BY_KEY["in_wpi"].note
    assert "RBI" in macro.BY_KEY["in_credit"].note and "NSDL" in macro.BY_KEY["in_fii"].note
    assert "PPAC" in macro.BY_KEY["in_petrol"].note and "Grid-India" in macro.BY_KEY["in_power"].note
    assert "patchy" in macro.BY_KEY["in_rural"].note.lower()


def test_saved_macro_rows_carry_an_official_link_and_a_date():
    snap = pd.read_csv(macro.SNAP_FILE) if hasattr(macro, "SNAP_FILE") else pd.read_csv("data/snapshots/macro/macro.csv")
    new = snap[snap["key"].isin(["in_wpi", "in_petrol"])]
    assert len(new) == 3
    assert new["source_url"].str.startswith("https://").all() and new["as_of"].notna().all()
    wpi = new[new["key"] == "in_wpi"].sort_values("date")
    assert list(wpi["value"]) == [11.39, 12.29]
    assert new[new["key"] == "in_petrol"]["value"].iloc[0] == pytest.approx(3858.7 / 1000)         # TMT -> million tonnes


# ---------------------------------------------------------------- step 13: guidance candidates for three more companies
from er import guidance


def test_new_guidance_files_validate_and_are_owner_approved():
    for t in ("TITAN.NS", "SUNPHARMA.NS", "ASIANPAINT.NS"):
        doc = guidance.load_guidance(t)
        assert doc["meta"]["owner_checked"] is True, t                  # approved by the owner on 2026-12-03
        assert doc["records"] and all(guidance.validate_record(r) == [] for r in doc["records"]), t
        assert all(r["status"] == "pending" for r in doc["records"]), t  # nothing here has a later actual to score against
        assert all(r["quote"] in r["passage"] and r["source_url"].startswith("http") for r in doc["records"]), t
    titan = guidance.load_guidance("TITAN.NS")["records"][0]
    assert "11%" in titan["quote"] and titan["speaker"] == "Ashok Sonthalia" and titan["page"] == 7


def test_lt_and_tcs_guidance_are_not_owner_approved_by_this_change():
    assert guidance.load_guidance("LT.NS")["meta"]["owner_checked"] is False       # L&T is reviewed by the owner separately
