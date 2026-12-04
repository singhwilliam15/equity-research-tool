"""Second review fixes. Every expected number is worked out by hand in the comment beside it."""
import numpy as np
import pandas as pd
import pytest

from er import assumptions, metrics, valuation as v
from tests.test_phase1 import frame


# ------------------------------------------------------------ step 1: gold metal loans
def test_apply_gold_metal_loans_reclassifies_debt_only_in_years_with_a_figure():
    df = frame(debt=500.0)                                       # 2025 debt 200, 2026 debt 500
    out = metrics.apply_gold_metal_loans(df, {"by_year": {2026: 200.0}})
    assert out.loc[2026, "debt"] == pytest.approx(300.0) and out.loc[2026, "gold_metal_loans"] == pytest.approx(200.0)
    assert out.loc[2025, "debt"] == 200.0 and np.isnan(out.loc[2025, "gold_metal_loans"])   # no figure: unchanged, not estimated
    assert df.loc[2026, "debt"] == 500.0                                                   # the input is not modified
    none = metrics.apply_gold_metal_loans(df, None)
    assert none.loc[2026, "debt"] == 500.0 and none["gold_metal_loans"].isna().all()


def test_working_capital_nets_gold_loans():
    base = frame(receivables=100.0, inventory=500.0, payables=100.0)
    assert metrics.build(base).loc[2026, "nwc"] == pytest.approx(500.0)                     # 100 + 500 - 100
    adj = metrics.apply_gold_metal_loans(base, {"by_year": {2026: 200.0}})
    assert metrics.build(adj).loc[2026, "nwc"] == pytest.approx(300.0)                      # 100 + 500 - 100 - 200
    assert metrics.build(adj).loc[2025, "nwc"] == pytest.approx(100 + 150 - 90)             # 2025 untouched


def test_roic_rises_when_gold_loans_are_reclassified():
    base = frame(ebit=200.0, tax=25.0, pretax_income=100.0, equity=600.0, debt=500.0, cash=100.0)   # tax 25%
    assert metrics.build(base).loc[2026, "roic"] == pytest.approx(150 / 1000)               # NOPAT 150, capital 600+500-100
    adj = metrics.apply_gold_metal_loans(base, {"by_year": {2026: 250.0}})
    assert metrics.build(adj).loc[2026, "roic"] == pytest.approx(150 / 750)                 # capital 750, ROIC 20%


def test_cost_of_debt_uses_total_borrowings_including_gold():
    assert v.cost_of_debt(60.0, 500.0, 400.0) == pytest.approx(60 / 450)                    # 13.33%
    raw = frame(debt=500.0, interest=60.0)
    raw.loc[2025, "debt"] = 400.0
    adj = metrics.apply_gold_metal_loans(raw, {"by_year": {2026: 200.0}})
    kd_raw = v.cost_of_debt(raw.loc[2026, "interest"], raw["debt"].iloc[-1], raw["debt"].iloc[-2])
    assert kd_raw == pytest.approx(0.13333, abs=1e-4)
    assert raw["debt"].iloc[-1] == 500.0 and adj["debt"].iloc[-1] == 300.0                  # app passes the raw frame to the cost of debt
    assert v.cost_of_debt(60.0, 300.0, 400.0) != pytest.approx(kd_raw)                      # mixing adjusted and raw would be wrong


def test_titan_snapshot_working_capital_with_gold_netted():
    snap = pd.read_csv("data/snapshots/companies/TITAN.NS.csv").set_index("year")
    ca = assumptions.for_company("TITAN.NS")
    adj = metrics.apply_gold_metal_loans(snap, ca["gold_metal_loans"])
    row = adj.loc[2026]
    assert row["receivables"] + row["inventory"] - row["payables"] - row["gold_metal_loans"] == pytest.approx(916 + 42743 - 2864 - 16070)
    nwc = metrics.build(adj).loc[2026, "nwc"]
    assert nwc == pytest.approx(24725.0)
    assert nwc / row["revenue"] == pytest.approx(24725 / 87305, abs=1e-4)                  # 0.2832


# ------------------------------------------------------------ step 2: sanity box and implied discount rate
def flat(**kw):
    """FCFF 150 a year, no growth, no capex, no working capital: EV = 150 / r whatever the horizon."""
    base = dict(name="Flat", growth=0.0, ebit_margin=0.20, tax=0.25, dep_pct=0.0, capex_pct=0.0, nwc_pct=0.0,
                discount=0.10, terminal_growth=0.0, years=10)
    base.update(kw)
    return v.Scenario(**base)


def test_flat_scenario_is_worth_140():
    assert v.scenario_value(1000, flat(), 100, 10)["per_share"] == pytest.approx(140.0)      # (1500 - 100) / 10


def test_implied_discount_rate_recovers_the_discount_rate_and_solves_a_higher_price():
    assert v.implied_discount_rate(140, 1000, flat(), 100, 10) == pytest.approx(0.10, abs=1e-6)
    assert v.implied_discount_rate(290, 1000, flat(), 100, 10) == pytest.approx(0.05, abs=1e-6)   # (2900+100) = 150 / r


def test_implied_discount_rate_is_nan_when_out_of_range():
    assert np.isnan(v.implied_discount_rate(5000, 1000, flat(), 100, 10))        # needs r below the 4% floor
    assert np.isnan(v.implied_discount_rate(1, 1000, flat(), 100, 10))           # needs r above the 30% ceiling


def test_sanity_box_appears_only_beyond_a_50_percent_gap():
    assert v.needs_sanity_box(584, 4566) is True                    # -87%
    assert v.needs_sanity_box(6900, 4566) is True                   # +51%
    assert v.needs_sanity_box(6800, 4566) is False                  # +49%
    assert v.needs_sanity_box(2300, 4566) is False                  # -49.6%
    assert v.needs_sanity_box(float("nan"), 100) is False and v.needs_sanity_box(100, 0) is False


def test_growth_cannot_help_note_uses_paise():
    note = v.growth_cannot_help_note(flat(nwc_pct=0.28, ebit_margin=0.20))        # profit 0.20 x 0.75 = 15 paise
    assert "28 paise of working capital" in note and "15 paise of after-tax profit" in note and "lowers value" in note
    assert "lowers value" not in v.growth_cannot_help_note(flat(nwc_pct=0.05))


# ------------------------------------------------------------ step 3: lever table
def test_lever_values_on_the_flat_scenario():
    lv = v.lever_table(1000, flat(), 100, 10)
    assert lv.loc["EBIT margin", "high"] == pytest.approx(155.0)                # FCFF 1000 x 0.22 x 0.75 = 165, EV 1650
    assert lv.loc["EBIT margin", "low"] == pytest.approx(125.0)                 # FCFF 135, EV 1350
    assert lv.loc["Discount rate", "high"] == pytest.approx(156.6667, abs=1e-3)  # EV 150 / 0.09 = 1666.67
    assert lv.loc["Discount rate", "low"] == pytest.approx(126.3636, abs=1e-3)   # EV 150 / 0.11 = 1363.64
    assert lv.loc["EBIT margin", "swing"] == pytest.approx(30.0)
    assert lv.loc["Discount rate", "swing"] == pytest.approx(30.30, abs=0.01)
    assert (lv["base"] - 140.0).abs().max() < 1e-9


def test_lever_table_is_sorted_by_swing_largest_first():
    lv = v.lever_table(1000, flat(), 100, 10)
    assert list(lv["swing"]) == sorted(lv["swing"], reverse=True)
    idx = list(lv.index)
    assert idx.index("Discount rate") < idx.index("EBIT margin")                # 30.30 beats 30.00
    assert set(idx) == {"Revenue growth", "EBIT margin", "Discount rate", "Terminal growth"}


def test_lever_table_leaves_nan_when_a_move_is_invalid():
    lv = v.lever_table(1000, flat(discount=0.0505, terminal_growth=0.05), 100, 10)    # discount -1 point goes below terminal growth
    assert np.isnan(lv.loc["Discount rate", "swing"])                              # 4.05% is below 5% terminal growth
    assert not np.isnan(lv.loc["EBIT margin", "swing"]) and list(lv.index)[0] in ("Revenue growth", "EBIT margin")
    assert np.isnan(lv["swing"].iloc[-1])                                           # invalid rows sort last


def test_bear_and_bull_keep_base_discount_and_terminal_growth():
    from tests.test_review_fixes import _history
    df = _history(10, 0.12)
    s = v.starting_scenarios(df, metrics.build(df), discount=0.11, terminal_growth=0.035)
    for case in ("Bear", "Base", "Bull"):
        assert s[case].discount == 0.11 and s[case].terminal_growth == 0.035
    assert s["Bear"].ebit_margin == pytest.approx(s["Base"].ebit_margin - 0.02)
    assert s["Bull"].ebit_margin == pytest.approx(s["Base"].ebit_margin + 0.02)


# ------------------------------------------------------------ step 4: default peers and offline peer snapshots
import json
from pathlib import Path

from er import data as _data, fetch, peers
from er.reconcile import SHOWCASE


def _offline(monkeypatch):
    def boom(ticker):
        raise RuntimeError("network off")
    monkeypatch.setattr(_data, "fetch_live", boom)


def test_every_showcase_company_has_peers_with_a_reason_and_a_snapshot():
    for t in SHOWCASE:
        entry = peers.load(t, industry=fetch.load_snapshot(t).meta["info"].get("industry"))   # Eternal uses the industry list
        assert entry["peers"], t
        for p in entry["peers"]:
            assert p["reason"].strip(), p
            assert fetch.snapshot_path(p["ticker"]).exists(), p["ticker"]            # peer snapshots are shipped
    assert peers.load("DMART.NS")["peers"] == [] and peers.default_text("DMART.NS") == ""     # other tickers: empty box
    assert peers.default_text("TCS.NS") == "INFY.NS, HCLTECH.NS, WIPRO.NS, TECHM.NS"
    assert peers.default_text("TCS.NS", include_self=True).startswith("TCS.NS, ")


def test_peer_snapshots_carry_price_and_share_count(monkeypatch):
    _offline(monkeypatch)
    r = fetch.fetch_company("WIPRO.NS")
    assert r.is_fallback and r.data is not None
    assert r.meta["info"]["currentPrice"] > 0 and r.meta["info"]["sharesOutstanding"] > 0 and r.meta["divisor"] == 1e7


def test_football_field_has_a_peer_row_with_the_network_off(monkeypatch):
    _offline(monkeypatch)
    for t in SHOWCASE:
        res = fetch.fetch_company(t)
        assert res.data is not None, t                                              # the company itself still loads
        table, warns, notes = peers.peer_multiples([p["ticker"] for p in peers.load(t, industry=res.meta["info"].get("industry"))["peers"]], fetch.fetch_company)
        assert table is not None and len(table) >= 1, (t, warns)
        assert all("saved snapshot" in n or "converted" in n for n in notes)
        last = res.data.dropna(how="all").iloc[-1]
        shares = 10.0
        rows = v.football_rows({}, None, last, shares, None, table)
        if t == "ETERNAL.NS":
            continue          # its only peer (Swiggy) has no positive earnings or EBITDA, so no peer multiple range exists
        assert any("peers" in r["method"] for r in rows), t


def test_peer_multiple_by_hand():
    class R:                                                          # one peer: price 100, 10 shares, EPS 5 -> P/E 20
        data = pd.DataFrame({"net_income": [50.0], "equity": [400.0], "revenue": [1000.0], "ebitda": [200.0], "ebit": [150.0],
                             "debt": [100.0], "cash": [50.0]}, index=[2026])
        meta = {"info": {"currentPrice": 100.0, "sharesOutstanding": 100.0}, "divisor": 10.0}
        is_fallback, as_of = False, "2026-12-03"
    table, warns, notes = peers.peer_multiples(["X.NS"], lambda t: R())
    assert table.loc["X.NS", "pe"] == pytest.approx(20.0) and not warns and not notes


# ------------------------------------------------------------ step 5: small fixes
from er import macro


def test_wacc_caption_is_not_cut_off():
    src = "Yahoo Finance via yfinance, as of 2026-12-03. Units: Rs crore. Fiscal years 2023 to 2026. (SAVED SNAPSHOT, not live.)"
    cap = v.wacc_caption("Rs crore", 1_000_000.0, 5000.0, -300.0, src, 2025, 2026, 0.25)
    assert src in cap                                                 # the whole source, not its first 80 characters
    assert "fiscal years 2025 and 2026" in cap and "Fiscal ye)" not in cap
    assert not cap.rstrip(". ").endswith(("Fiscal ye)", "Fiscal ye"))
    assert "fiscal year 2026" in v.wacc_caption("Rs crore", 1.0, 1.0, 1.0, "S", None, 2026, 0.25)
    assert "300" in cap and "1,000,000" in cap


def _fred(date_str, status="snapshot (live fetch failed)"):
    ind = macro.Indicator("in_gsec10", "10-year G-sec yield", "india", "Money", "%", "monthly", "fred", "X")
    return macro.Reading(ind, latest=7.38, latest_date=pd.Timestamp(date_str), source="FRED (St. Louis Fed), series X",
                         as_of="2026-12-01", status=status)


def _snap(date_str, value=6.50):
    return pd.DataFrame([{"key": "in_gsec10_manual", "date": pd.Timestamp(date_str), "value": value,
                          "source": "RBI weekly statistical supplement", "as_of": "2026-12-03",
                          "source_url": "https://example.org/rbi", "note": ""}])


def test_manual_gsec_reading_wins_when_newer():
    r = macro.risk_free_reading(_fred("2026-10-01"), _snap("2026-11-28"))
    assert r.latest == pytest.approx(6.50) and r.latest_date == pd.Timestamp("2026-11-28")
    assert r.status == "manual entry" and "28 Nov 2026" in r.note and "01 Oct 2026" in r.note and r.source_url


def test_fred_reading_wins_when_newer_or_equal_or_no_manual_row():
    r = macro.risk_free_reading(_fred("2026-12-01"), _snap("2026-11-28"))
    assert r.latest == pytest.approx(7.38) and "28 Nov 2026" in r.note
    assert macro.risk_free_reading(_fred("2026-11-28"), _snap("2026-11-28")).latest == pytest.approx(7.38)       # tie: FRED
    none = macro.risk_free_reading(_fred("2026-10-01"), pd.DataFrame(columns=macro.SNAP_COLUMNS))
    assert none.latest == pytest.approx(7.38)


def test_manual_gsec_is_used_when_fred_is_missing():
    ind = macro.Indicator("in_gsec10", "x", "india", "Money", "%", "monthly", "fred", "X")
    r = macro.risk_free_reading(macro.Reading(ind), _snap("2026-11-28"))
    assert r.latest == pytest.approx(6.50) and "no FRED reading" in r.note


def test_fred_fetch_uses_a_short_timeout_and_does_not_retry(monkeypatch):
    import requests
    calls = []

    def fake_get(url, headers=None, timeout=None):
        calls.append(timeout)
        raise requests.Timeout("slow")
    monkeypatch.setattr(requests, "get", fake_get)
    with pytest.raises(RuntimeError):
        fetch.fetch_macro_series("fred", "X")
    assert calls == [6]                                                  # one try, 6 seconds, then the saved reading


def test_minority_interest_at_market_value_replaces_book():
    last = pd.Series({"debt": 0.0, "cash": 0.0, "minority_interest": 100.0})
    book = v.equity_bridge(1000.0, last)
    assert book["equity_value"] == pytest.approx(900.0) and "market value" not in str(book["items"])
    mkt = v.equity_bridge(1000.0, last, minority_market=300.0)
    assert mkt["equity_value"] == pytest.approx(700.0)                               # deducts 300, not 100
    assert [r for r in mkt["items"] if r["key"] == "minority_interest"][0]["amount"] == -300.0
    assert "market value" in [r for r in mkt["items"] if r["key"] == "minority_interest"][0]["item"]
    row = v.with_market_minority(last, 300.0)                                        # the way the app does it
    again = v.equity_bridge(1000.0, row)
    assert again["equity_value"] == pytest.approx(700.0) and "market value" in str(again["items"])
    assert last["minority_interest"] == 100.0                                        # the original row is untouched


def test_minority_market_value_is_read_from_the_assumptions_file_and_ships_empty(tmp_path):
    import json
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"companies": {"R.NS": {"minority_interest_market": {"value": 300, "as_of": "2026-09-30", "source": "doc"}},
                                           "S.NS": {"minority_interest_market": {"value": None, "as_of": "", "source": ""}}}}))
    assert assumptions.for_company("R.NS", p)["minority_interest_market"]["value"] == 300.0
    assert assumptions.for_company("S.NS", p)["minority_interest_market"] is None
    assert assumptions.for_company("RELIANCE.NS")["minority_interest_market"] is None      # nothing is filled from memory


# ------------------------------------------------------------ review round 3: currency conversion and period length
def test_convert_currency_uses_year_end_rate_for_balance_and_average_for_income():
    idx = pd.date_range("2024-04-01", "2025-03-31", freq="D")
    fx = pd.Series([80.0] * 183 + [90.0] * 182, index=idx)                 # 80 for Apr-Sep, 90 for Oct-Mar
    raw = pd.DataFrame({"revenue": [100.0], "cfo": [10.0], "total_assets": [1000.0], "shares_out": [10.0]}, index=[2025])
    out = fetch.convert_currency(raw, {2025: "2025-03-31"}, fx)
    avg = (183 * 80 + 182 * 90) / 365                                       # 84.9863
    assert out.loc[2025, "revenue"] == pytest.approx(100 * avg) and out.loc[2025, "cfo"] == pytest.approx(10 * avg)
    assert out.loc[2025, "total_assets"] == pytest.approx(1000 * 90.0)      # last rate on or before 31 March
    assert out.loc[2025, "shares_out"] == 10.0                              # a share count is not money
    assert raw.loc[2025, "revenue"] == 100.0                                # input untouched


def test_convert_currency_leaves_nan_when_the_year_has_no_rate_or_date():
    fx = pd.Series([80.0], index=pd.to_datetime(["2020-01-01"]))
    raw = pd.DataFrame({"revenue": [100.0, 200.0]}, index=[2025, 2026])
    out = fetch.convert_currency(raw, {2025: "2025-03-31"}, fx)           # 2026 has no date; 2025 has no recent rate
    assert out["revenue"].isna().all()


def test_latest_period_months_and_the_twelve_month_rule():
    ok = {2024: "2024-03-31", 2025: "2025-03-31"}
    assert fetch.latest_period_months(ok) == pytest.approx(12.0, abs=0.1)
    assert fetch.period_is_twelve_months(fetch.latest_period_months(ok))
    long = {2022: "2022-12-31", 2024: "2024-03-31"}                         # 15 months
    assert fetch.latest_period_months(long) == pytest.approx(15.0, abs=0.1)
    assert not fetch.period_is_twelve_months(15.0) and not fetch.period_is_twelve_months(27.0)
    assert fetch.period_is_twelve_months(None) and fetch.latest_period_months({2025: "2025-03-31"}) is None


def test_a_peer_with_a_long_period_is_left_out_with_a_note():
    class R:
        data = pd.DataFrame({"net_income": [50.0], "equity": [400.0], "revenue": [1000.0], "ebitda": [200.0],
                             "ebit": [150.0], "debt": [100.0], "cash": [50.0]}, index=[2026])
        meta = {"info": {"currentPrice": 100.0, "sharesOutstanding": 100.0}, "divisor": 10.0,
                "period_ends": {2023: "2022-12-31", 2024: "2024-03-31"}}
        is_fallback, as_of = False, "2026-12-03"
    table, warns, _ = peers.peer_multiples(["LONG.NS"], lambda t: R())
    assert table is None and "not 12" in warns[0] and "LONG.NS" in warns[0]


def test_nestle_is_left_out_and_infosys_is_in_rupees_offline(monkeypatch):
    _offline(monkeypatch)
    n = fetch.fetch_company("NESTLEIND.NS")
    assert not fetch.period_is_twelve_months(fetch.latest_period_months(n.meta["period_ends"]))
    i = fetch.fetch_company("INFY.NS")                                       # saved in rupees, with the conversion note
    assert i.data["revenue"].iloc[-1] > 100000 and "converted" in i.meta["fx_note"]
    table, warns, notes = peers.peer_multiples(["INFY.NS", "NESTLEIND.NS"], fetch.fetch_company)
    assert list(table.index) == ["INFY.NS"] and any("NESTLEIND" in w for w in warns)
    assert 5 < table.loc["INFY.NS", "pe"] < 80                               # a sensible rupee P/E, not a USD/INR mismatch


def test_infosys_and_indigo_paints_are_default_peers():
    assert "INFY.NS" in peers.default_text("TCS.NS") and "INDIGOPNTS.NS" in peers.default_text("ASIANPAINT.NS")
    assert fetch.snapshot_path("INFY.NS").exists() and fetch.snapshot_path("INDIGOPNTS.NS").exists()
