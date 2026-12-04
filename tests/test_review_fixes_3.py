"""Third review: full-app bug fixes and the valuation summary. Expected numbers are worked out by hand."""
import time

import numpy as np
import pandas as pd
import pytest
from pathlib import Path

from er import data as _data, fetch, valuation as v

APP = str(Path(__file__).resolve().parent.parent / "app.py")


# ------------------------------------------------------------ A7: tests never touch the network
def test_network_is_blocked_and_fails_fast():
    t0 = time.time()
    with pytest.raises(Exception):
        fetch.fetch_macro_series("fred", "INDIRLTLT01STM")
    with pytest.raises(Exception):
        _data.fetch_live("TCS.NS")
    q = fetch.latest_price("TCS.NS")                                   # falls through every Yahoo source to the snapshot
    assert q.kind == "snapshot" and q.price > 0
    assert time.time() - t0 < 2.0


# ------------------------------------------------------------ A1: edits flow into the DCF
from er import valuation_ui as vu
from streamlit.testing.v1 import AppTest


def test_next_value_follows_the_default_until_the_user_edits():
    assert vu.next_value(10.4, 10.4, 9.8) == (9.8, False)
    assert vu.next_value(11.0, 10.4, 9.8) == (11.0, True)
    assert vu.next_value(9.8, 9.8, 9.8) == (9.8, False)


def _open(ticker):
    at = AppTest.from_file(APP, default_timeout=180).run()
    sel = at.sidebar.selectbox[0]
    sel.select(next(o for o in sel.options if f"({ticker})" in o)).run()
    assert not at.exception
    return at


def _wacc_metric(at):
    m = next(x for x in at.metric if x.label.startswith("WACC"))
    return float(m.value.strip("%"))


def test_changing_beta_changes_the_base_discount_rate_input():
    at = _open("TCS.NS")
    before = at.number_input(key="TCS.NS_Base_r").value
    assert abs(before - _wacc_metric(at)) < 0.06
    at.number_input(key="TCS.NS_beta").set_value(1.9).run()
    assert not at.exception
    after = at.number_input(key="TCS.NS_Base_r").value
    assert after > before + 0.5                                         # a higher beta raises the WACC and the DCF follows
    assert abs(after - _wacc_metric(at)) < 0.06
    assert at.number_input(key="TCS.NS_Bear_r").value == pytest.approx(after, abs=0.01)    # every case starts from the same WACC


def test_an_edited_box_keeps_the_user_value_and_says_the_default_moved():
    at = _open("TCS.NS")
    at.number_input(key="TCS.NS_Base_r").set_value(15.0).run()
    at.number_input(key="TCS.NS_beta").set_value(1.9).run()
    assert at.number_input(key="TCS.NS_Base_r").value == 15.0
    assert any("default is now" in c.value and "you entered 15" in c.value for c in at.caption)


# ------------------------------------------------------------ A2: a slow source cannot hold the page, and errors are in plain words
from er import macro


def test_load_board_returns_within_its_budget_when_every_source_hangs():
    def hang(provider, code, country=None):
        time.sleep(20)
    t0 = time.time()
    board = macro.load_board(fetcher=hang, budget=12.0)
    took = time.time() - t0
    assert took < 13.0, took
    live = [r for r in board.values() if r.indicator.provider != "manual"]
    assert live and all(r.status in ("snapshot (live fetch failed)", "missing") for r in live)
    gs = board["in_gsec10"]
    assert gs.status == "snapshot (live fetch failed)" and gs.latest > 0                      # the saved reading is used
    assert "did not respond" in gs.note and "Traceback" not in gs.note


def test_failure_notes_are_plain_words_with_the_technical_text_apart():
    def boom(provider, code, country=None):
        raise RuntimeError("HTTPSConnectionPool(host='fred.stlouisfed.org', port=443): Read timed out. (read timeout=30)")
    gs = macro.load_board(fetcher=boom)["in_gsec10"]
    assert gs.note.startswith("Live source did not respond; showing the saved reading of ")
    assert "HTTPSConnectionPool" not in gs.note and "Read timed out" not in gs.note
    assert "HTTPSConnectionPool" in gs.extra["error"]


BAD = ("HTTPSConnectionPool", "Read timed out", "RuntimeError", "ConnectionError", "TimeoutError", "Traceback")


def test_no_caption_shows_raw_error_text(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("HTTPSConnectionPool(host='fred.stlouisfed.org', port=443): Read timed out. (read timeout=30)")
    monkeypatch.setattr(fetch, "fetch_macro_series", boom)
    monkeypatch.setattr(_data, "fetch_live", boom)
    import streamlit as st
    st.cache_data.clear()
    at = _open("TCS.NS")
    shown = [e.value for group in (at.caption, at.markdown, at.warning, at.info, at.error, at.text) for e in group]
    assert shown
    for text in shown:
        assert not any(b in text for b in BAD), text[:200]
    assert any("did not respond" in t for t in shown)                  # plain words are there
    assert any("HTTPSConnectionPool" in c.value for c in at.code)       # the detail sits in a code block inside an expander


# ---------------- A3: lenders show the reported ROE, and growth windows start after a merger ----------------
def test_cagr_window_starts_after_a_merger_year():
    from er import banks
    years = [2022, 2023, 2024, 2025]
    assets = pd.Series([100.0, 110.0, 203.5, 213.5], index=years)          # +85% in 2024
    d = pd.DataFrame({"asset_growth": assets.pct_change()}, index=years)
    d["structural_break"] = d["asset_growth"] > banks.BREAK_GROWTH
    rev = pd.Series([50.0, 55.0, 100.0, 110.0], index=years)
    got, brk = banks.cagr_after_breaks(rev, d)
    assert brk == [2024]
    assert got == pytest.approx((110.0 / 100.0) ** (1 / 1) - 1)            # 2024 -> 2025 only
    assert got != pytest.approx((110.0 / 50.0) ** (1 / 3) - 1)


def test_hdfc_overview_shows_reported_roe_with_source():
    at = _open("HDFCBANK.NS")
    text = " ".join(m.value for m in at.markdown) + " " + " ".join(c.value for c in at.caption)
    assert "ROE: **14.3% (reported)**" in text
    assert "ROE, calculated from Yahoo; differs from reported: **8.9%**" in text
    assert "Annual Report" in text and "page 460" in text


# ---------------- A4: top-down growth weighted by where the company earns ----------------
def test_weighted_growth_half_us_half_india_is_eight_percent():
    from er import reconcile
    out = reconcile.weighted_nominal_growth({"united_states": 0.5, "india": 0.5}, {"us": 0.05, "india": 0.11})
    assert out["value"] == pytest.approx(0.08)


def test_region_grouping_and_world_fallback():
    from er import reconcile
    assert reconcile.region_of("region_north_america") == "us" and reconcile.region_of("qatar") == "world"
    out = reconcile.weighted_nominal_growth({"india": 0.6, "global": 0.4}, {"india": 0.10, "world": 0.05})
    assert out["value"] == pytest.approx(0.08)
    out = reconcile.weighted_nominal_growth({"united_states": 1.0}, {"us": None, "world": None})
    assert out["value"] is None


def test_macro_link_tab_for_tcs_shows_the_weighting_expander(monkeypatch):
    def fake(provider, code, country=None, timeout=15):
        idx = pd.to_datetime([f"{y}-12-31" for y in range(2019, 2025)])
        val = 6.0 if code.startswith("NY.") else 4.0           # real growth 6, inflation 4 -> nominal 10
        return fetch.Fetched(pd.Series(val, index=idx), "2025-01-01", "fake", False, {})
    monkeypatch.setattr(fetch, "fetch_macro_series", fake)
    at = _open("TCS.NS")
    assert any("weighted by region" in e.label for e in at.expander)


# ---------------- A5: no "n/ax", "nan" or "None" shown as a value ----------------
import re
_JUNK = re.compile(r"n/ax|\bnan\b|\bNone\b(?! of)|\bNaN\b")


def _all_text(at):
    groups = (at.caption, at.markdown, at.warning, at.info, at.error, at.text, at.success, at.subheader, at.header)
    return [e.value for g in groups for e in g]


@pytest.mark.parametrize("ticker", ["TITAN.NS", "TCS.NS"])
def test_no_junk_values_in_text_offline(ticker):
    at = _open(ticker)
    bad = [t for t in _all_text(at) if _JUNK.search(t)]
    assert not bad, bad[0][:300]


def test_sanity_box_says_own_history_unavailable_without_year_end_prices():
    at = _open("TITAN.NS")
    box = [t for t in _all_text(at) if "P/E the price implies" in t]
    assert box, "Titan's base case is far from its price, so the sanity box should be present"
    assert "own-history P/E not available (no year-end prices)" in box[0]


# ---------------- A6: scores shown only where they apply ----------------
def test_lender_scores_tab_replaces_piotroski():
    at = _open("HDFCBANK.NS")
    p = [x for x in at.metric if x.label == "Piotroski F-score"]
    assert p and p[0].value == "Not meaningful for lenders"
    assert any("Not meaningful for lenders" in t for t in _all_text(at))


def test_utility_scores_tab_warns_but_keeps_the_number():
    at = _open("NTPC.NS")
    assert any("Read with care for regulated utilities: high leverage is part of the regulated model" in w.value
               for w in at.warning)
    p = [x for x in at.metric if x.label == "Piotroski F-score"]
    assert p and "Not meaningful" not in p[0].value and p[0].value.strip() != ""


# ---------------- A8: the bottom-up comparison uses the average growth including the fade ----------------
def _fade_scenario():
    return v.Scenario("Base", growth=0.12, ebit_margin=0.2, tax=0.25, dep_pct=0.03, capex_pct=0.04, nwc_pct=0.1,
                      discount=0.11, terminal_growth=0.04, years=10, fade_years=5)


def test_growth_path_and_compound_average_with_a_five_year_fade():
    sc = _fade_scenario()
    assert v.growth_path(sc) == pytest.approx([.12, .12, .12, .12, .12, .104, .088, .072, .056, .04])
    expected = np.prod([1 + r for r in [.12] * 5 + [.104, .088, .072, .056, .04]]) ** 0.1 - 1
    assert v.average_growth(sc) == pytest.approx(expected)
    assert 0.0955 < v.average_growth(sc) < 0.0957                              # about 9.56%


def test_position_is_judged_on_the_average_not_the_stage_1_rate():
    from er import reconcile
    avg = v.average_growth(_fade_scenario())
    rng = {"low": 0.06, "high": 0.11}
    assert reconcile.position(0.12, rng["low"], rng["high"])["label"] == "above"      # stage-1 alone says above
    assert reconcile.position(avg, rng["low"], rng["high"])["label"] == "inside"      # the average is inside
    note = reconcile.reconciliation_note("Co", "Sector", avg, rng, {}, stage1=0.12)
    assert "stage-1 rate 12.0%" in note and "averages 9.6%" in note


# ---------------- B3-B6: blended range, verdict, rating, your own number ----------------
METHODS = {"dcf": {"low": 1800, "mid": 2260, "high": 2840},
           "own_history": {"low": 2000, "mid": 2300, "high": 2600},
           "peers": {"low": 1500, "mid": 2150, "high": 2800}}
W = {"dcf": 0.5, "own_history": 0.25, "peers": 0.25}


def test_blended_range_by_hand():
    out = v.blended_fair_value(METHODS, W)
    assert out["low"] == pytest.approx(1775) and out["mid"] == pytest.approx(2242.5) and out["high"] == pytest.approx(2770)
    assert out["methods_used"] == ["dcf", "own_history", "peers"] and sum(out["weights_used"].values()) == pytest.approx(1)


def test_blend_renormalises_when_a_method_is_missing():
    out = v.blended_fair_value({k: METHODS[k] for k in ("dcf", "own_history")}, W)
    assert out["weights_used"]["dcf"] == pytest.approx(2 / 3) and out["weights_used"]["own_history"] == pytest.approx(1 / 3)
    assert out["mid"] == pytest.approx(2273.3333, abs=1e-3)
    assert v.blended_fair_value({}, W)["mid"] is None


@pytest.mark.parametrize("price,label,upside,rating", [(2501.30, "Fairly valued", -0.1035, "Hold"),
                                                         (1500, "Undervalued", 0.495, "Buy"),
                                                         (3000, "Overvalued", -0.2525, "Sell")])
def test_verdict_and_rating(price, label, upside, rating):
    b = v.blended_fair_value(METHODS, W)
    out = v.valuation_verdict(price, b["low"], b["mid"], b["high"])
    assert out["label"] == label and out["upside_to_mid"] == pytest.approx(upside, abs=5e-4)
    assert v.rating_for(out["upside_to_mid"]) == rating


def test_your_own_number_against_the_price():
    hi = v.your_number_verdict(2501.30, 2800)
    assert hi["upside"] == pytest.approx(0.1194, abs=5e-4) and hi["label"] == "Undervalued on your number"
    mid = v.your_number_verdict(2501.30, 2600)
    assert mid["upside"] == pytest.approx(0.0394, abs=5e-4) and mid["label"] == "About fairly valued on your number"
    assert v.your_number_verdict(2501.30, 2000)["label"] == "Overvalued on your number"


def test_methods_from_football_rows():
    rows = [{"method": "P/E: own history", "low": 1900, "high": 2500}, {"method": "EV/EBITDA: own history", "low": 2100, "high": 2700},
            {"method": "P/E: peers", "low": 1000, "high": 2000}]
    out = v.methods_from_football({"Bear": 1800, "Base": 2260, "Bull": 2840}, rows)
    assert out["dcf"] == {"low": 1800, "mid": 2260, "high": 2840}
    assert out["own_history"] == {"low": 2000, "mid": 2300, "high": 2600}
    assert out["peers"] == {"low": 1000, "mid": 1500, "high": 2000}


def _summary_line(at):
    hits = [m.value for m in at.markdown if "against this analysis" in m.value]
    return hits[0] if hits else None


def test_summary_box_sits_above_discount_rate_and_rating_is_hidden_until_ticked():
    at = _open("TCS.NS")
    heads = [h.value for h in at.subheader]
    assert "Valuation summary" in heads and "1. Discount rate" in heads
    assert heads.index("Valuation summary") < heads.index("1. Discount rate")
    assert [x.label for x in at.number_input][:3].count("Current market price (Rs)") == 1
    assert any(x.label == "Your fair value per share (Rs), optional" and x.value is None for x in at.number_input)
    line = _summary_line(at)
    assert line and any(w in line for w in ("Undervalued", "Fairly valued", "Overvalued"))
    assert not any("Rating on this analysis" in m.value for m in at.markdown)
    assert any("Not investment advice" in c.value for c in at.caption)
    cb = next(c for c in at.checkbox if c.label == "Show a research-note style rating")
    assert cb.value is False
    cb.check().run()
    assert any("Rating on this analysis: " in m.value for m in at.markdown)


def test_changing_beta_changes_the_central_value():
    at = _open("TCS.NS")
    before = _summary_line(at)
    beta = next(n for n in at.number_input if n.label == "Beta (this company)")
    beta.set_value(round(beta.value + 0.5, 2)).run()
    assert not at.exception
    assert _summary_line(at) != before


def test_your_number_verdict_appears_on_the_page():
    at = _open("TCS.NS")
    price = next(n for n in at.number_input if n.label == "Current market price (Rs)").value
    next(n for n in at.number_input if n.label == "Your fair value per share (Rs), optional").set_value(price * 1.2).run()
    assert any("Undervalued on your number" in m.value for m in at.markdown)


# ---------------- prompt 4, step 1: ticker input ----------------
from er import tickers as tk


def _has(*present):
    return lambda t: t in present


def test_bare_name_gets_ns_first_then_bo():
    r = tk.resolve("  eternal ", _has("ETERNAL.NS"), aliases={})
    assert r["ticker"] == "ETERNAL.NS" and r["found"] and any("NSE" in m for m in r["messages"])
    r = tk.resolve("abc", _has("ABC.BO"), aliases={})
    assert r["ticker"] == "ABC.BO" and any("BSE" in m for m in r["messages"])
    assert tk.resolve("zzz", _has(), aliases={})["found"] is False
    assert tk.resolve("tcs.ns", _has(), aliases={})["ticker"] == "TCS.NS"


def test_renamed_listing_resolves_through_the_alias_file_and_says_so():
    al = tk.load_aliases()
    assert al["ZOMATO"]["now"] == "ETERNAL" and al["ZOMATO"]["source_url"].startswith("https://nsearchives.nseindia.com")
    r = tk.resolve("ZOMATO", _has("ETERNAL.NS"))
    assert r["ticker"] == "ETERNAL.NS" and r["messages"][0].startswith("ZOMATO is now listed as ETERNAL (")
    assert tk.resolve("zomato.ns", _has("ETERNAL.NS"))["ticker"] == "ETERNAL.NS"


class _FakeSearch:
    def __init__(self, query, max_results=8, news_count=0):
        self.quotes = [{"symbol": "ETERNAL.NS", "longname": "Eternal Limited"}, {"symbol": "ZOMAF", "shortname": "x"},
                       {"symbol": "ETERNAL.BO", "shortname": "ETERNAL"}, {"symbol": "ETERNAL.NS", "longname": "dup"}]


class _FakeYF:
    Search = _FakeSearch


class _BrokenYF:
    @staticmethod
    def Search(*a, **k):
        raise RuntimeError("down")


def test_name_search_returns_nse_and_bse_suggestions_only():
    out = tk.search_by_name("zomato", _FakeYF)
    assert [h["ticker"] for h in out] == ["ETERNAL.NS", "ETERNAL.BO"] and out[0]["name"] == "Eternal Limited"
    assert tk.search_by_name("zomato", _BrokenYF) == []


def test_display_name_falls_back_in_order():
    assert tk.display_name({"longName": "Eternal Limited"}, "ETERNAL.NS") == "Eternal Limited"
    assert tk.display_name({"shortName": "ETERNAL"}, "ETERNAL.NS") == "ETERNAL"
    assert tk.display_name({}, "ETERNAL.NS", {"longName": "Eternal Limited"}) == "Eternal Limited"
    assert tk.display_name({}, "ETERNAL.NS") == "ETERNAL.NS"


def test_no_failure_message_has_a_doubled_full_stop(monkeypatch):
    def boom(_):
        raise RuntimeError("No financial statements returned for X. Use the NSE form 'MARUTI.NS' or upload a file instead.")
    monkeypatch.setattr(_data, "fetch_live", boom)
    r = fetch._fetch_core("NOSUCH.NS")
    assert r.data is None and ".." not in r.meta["note"] and ".." not in r.meta["error"]
    assert ".." not in __import__("inspect").getsource(_data.fetch_live).replace("...", "")


def test_typing_a_bare_name_in_the_app_finds_the_ns_listing_and_says_which():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.sidebar.selectbox[0].select("Other: type a ticker").run()
    at.sidebar.text_input[0].set_value("tcs").run()
    assert not at.exception
    assert any("TCS.NS was used" in c.value for c in at.sidebar.caption)


# ---------------- prompt 4, step 2: sector map ----------------
def test_unmatched_industry_gives_no_map_and_internet_retail_gets_the_new_one():
    from er import reconcile, macro
    assert reconcile.sector_for("XYZ.NS", "Industrials-ish", "Unheard Of Industry") is None
    assert reconcile.sector_for("ETERNAL.NS", "Consumer Cyclical", "Internet Retail") == "Consumer internet and platforms"
    assert reconcile.sector_for("SWIGGY.NS", "Consumer Cyclical", "Internet Retail") == "Consumer internet and platforms"
    assert reconcile.sector_for("MARUTI.NS", "Consumer Cyclical", "Auto Manufacturers") == "Consumer Durables"
    sm = reconcile.load_sector_map()["Consumer internet and platforms"]
    for r in sm["revenue"] + sm["cost"]:
        assert r["factor"] in macro.BY_KEY and r["effect"] in ("+", "-", "mixed") and r["why"]
    assert sm["above_justified_by"] and sm["below_justified_by"]


def test_macro_link_tab_shows_no_map_until_one_is_picked(monkeypatch):
    from er import reconcile
    monkeypatch.setattr(reconcile, "sector_for", lambda *a, **k: None)
    at = _open("TCS.NS")
    assert any("No sector map selected: pick the nearest" in i.value for i in at.info)
    assert not any(s.value.startswith("1. What moves this sector") for s in at.subheader)


# ---------------- prompt 4, step 3: scaling companies ----------------
def _flat(**kw):
    base = dict(name="x", growth=0.0, ebit_margin=0.02, tax=0.25, dep_pct=0.0, capex_pct=0.0, nwc_pct=0.0,
                discount=0.10, terminal_growth=0.0, years=10, fade_years=0, ronic=None)
    base.update(kw)
    return v.Scenario(**base)


def test_margin_path_moves_in_a_straight_line_then_stays():
    sc = _flat(ebit_margin=0.02, target_margin=0.12, margin_years=5, years=7)
    assert v.margin_path(sc) == pytest.approx([.04, .06, .08, .10, .12, .12, .12])
    assert v.margin_path(_flat(ebit_margin=0.02, target_margin=0.12, margin_years=0)) == [0.02] * 10
    assert v.margin_path(_flat(ebit_margin=0.02)) == [0.02] * 10


def test_normalised_tax():
    assert v.normalised_tax(0.405, 366) == pytest.approx(0.2517)
    assert v.normalised_tax(0.25, 1000) == pytest.approx(0.25)
    assert v.normalised_tax(0.10, -50) == pytest.approx(0.2517)
    assert "outside" in v.tax_choice(0.405, 366)[1] and "not positive" in v.tax_choice(0.1, -50)[1]


def test_scaling_detection():
    from er import metrics
    idx = [2023, 2024, 2025, 2026]
    df = pd.DataFrame({"revenue": [10000.0, 20000.0, 35000.0, 54364.0]}, index=idx)
    m = pd.DataFrame({"ebit_margin": [-0.05, -0.02, 0.0, 0.01]}, index=idx)
    assert metrics.is_scaling_company(df.iloc[-4:], m) is True
    df2 = pd.DataFrame({"revenue": [10000.0, 11000.0, 12000.0]}, index=[2024, 2025, 2026])
    m2 = pd.DataFrame({"ebit_margin": [0.2, 0.21, 0.22]}, index=[2024, 2025, 2026])
    assert metrics.is_scaling_company(df2, m2) is False
    r = fetch.load_snapshot("TCS.NS")
    assert metrics.is_scaling_company(r.data, metrics.build(r.data)) is False
    # revenue 10,000 to 54,364 over 3 years is a CAGR of about 75.8%, margin 1%
    d3 = pd.DataFrame({"revenue": [10000.0, 20000.0, 35000.0, 54364.0]}, index=idx)
    m3 = pd.DataFrame({"ebit_margin": [0.01, 0.01, 0.01, 0.01]}, index=idx)
    assert metrics.is_scaling_company(d3, m3) is True


def test_valuation_rises_when_the_margin_heads_to_a_target():
    flat = v.scenario_value(1000, _flat(), 0.0, 10.0)
    assert flat["ev"] == pytest.approx(150.0) and flat["per_share"] == pytest.approx(15.0)
    sc = _flat(target_margin=0.12, margin_years=5, years=6)
    out = v.scenario_value(1000, sc, 0.0, 10.0)
    fcff = [1000 * m_ * 0.75 for m_ in (.04, .06, .08, .10, .12, .12)]
    pv = sum(f / 1.1 ** (t + 1) for t, f in enumerate(fcff))
    tv = 1000 * 0.12 * 0.75 / 0.10                                   # terminal FCFF 90 over (10% - 0%)
    expected = pv + tv / 1.1 ** 6
    assert out["ev"] == pytest.approx(expected) and out["per_share"] == pytest.approx(expected / 10)
    assert out["per_share"] > 5 * flat["per_share"]


# ---------------- prompt 4, step 4: flags that fit net-cash and platform companies ----------------
def _flag_inputs(net_debt, cover):
    from er import metrics
    idx = [2024, 2025, 2026]
    df = pd.DataFrame({"debt": [100.0] * 3, "cash": [100.0, 100.0, 100.0 - net_debt], "short_term_investments": [0.0] * 3}, index=idx)
    m = pd.DataFrame({"cfo_to_net_income": [1.0] * 3, "ebitda_margin": [0.2] * 3, "interest_cover": [5, 5, cover],
                      "debt_to_equity": [0.1] * 3, "fcf": [10.0] * 3, "roce": [0.2] * 3}, index=idx)
    return metrics, df, m


def test_interest_cover_flag_skipped_for_net_cash_and_fires_for_net_debt():
    metrics, df, m = _flag_inputs(net_debt=-500, cover=2)
    df.loc[2026, "cash"] = 600.0                                              # debt 100 - cash 600 = -500
    out = metrics.red_flags(df, m)
    assert not any("Interest cover is below 3x" in f for f in out) and any("Net cash company" in f for f in out)
    metrics, df, m = _flag_inputs(net_debt=500, cover=2)
    df.loc[2026, "cash"] = -400.0                                             # debt 100 - cash(-400) = +500
    assert any("Interest cover is below 3x" in f for f in metrics.red_flags(df, m))


def test_treasury_investments_count_as_cash_for_the_flag():
    from er import metrics
    df = pd.DataFrame({"debt": [100.0], "cash": [10.0], "short_term_investments": [20.0], "long_term_investments": [200.0]}, index=[2026])
    assert metrics.net_debt_with_treasury(df) == pytest.approx(-130.0)


def test_loss_year_text_instead_of_n_a():
    from er import metrics
    s = pd.Series([-400.0, -200.0, 50.0, 300.0], index=[2023, 2024, 2025, 2026])
    assert metrics.loss_start_note(s) == "not meaningful (loss in FY2023), profitable since FY2025"
    assert metrics.loss_start_note(pd.Series([10.0, 20.0], index=[2025, 2026])) is None


def test_altman_note_when_market_value_supplies_over_half_the_score():
    from er import scores
    idx = [2025, 2026]
    df = pd.DataFrame({"total_assets": [1000.0, 1000.0], "current_assets": [500.0, 500.0], "current_liabilities": [300.0, 300.0],
                       "retained_earnings": [0.0, 0.0], "ebit": [10.0, 10.0], "total_liabilities": [400.0, 400.0],
                       "revenue": [500.0, 500.0], "equity": [600.0, 600.0]}, index=idx)
    big = scores.altman_z(df, market_cap=40000.0)
    assert "Mostly driven by market value" in big["market_note"]
    small = scores.altman_z(df, market_cap=300.0)
    assert small["market_note"] == ""


# ---------------- prompt 4, step 5: long-term treasury investments in the bridge ----------------
def test_bridge_adds_long_term_treasury_investments():
    row = pd.Series(dict(debt=100.0, cash=50.0, short_term_investments=200.0, long_term_investments=300.0,
                         equity_investments=0.0, minority_interest=0.0))
    b = v.equity_bridge(1000, row)
    assert b["equity_value"] == pytest.approx(1450) and b["missing"] == []
    assert any(r["item"].startswith("Long-term treasury investments") and r["amount"] == 300 for r in b["items"])


def test_yahoo_row_mapping_picks_the_non_equity_method_line():
    assert _data._MAP["long_term_investments"] == ["Investmentin Financial Assets"]
    assert "Investmentin Financial Assets" not in _data._MAP["equity_investments"] + _data._MAP["short_term_investments"]


# ---------------- prompt 4, step 6: default peers by industry ----------------
def test_eternal_industry_gives_swiggy_as_a_default_peer():
    from er import peers
    got = peers.load("ETERNAL.NS", industry="Internet Retail")
    assert got["source"] == "industry list" and [p["ticker"] for p in got["peers"]] == ["SWIGGY.NS"]
    assert all(p["reason"] for p in got["peers"])
    assert peers.default_text("ETERNAL.NS", industry="Internet Retail") == "SWIGGY.NS"


def test_company_list_beats_the_industry_list_and_unknown_industry_gives_none():
    from er import peers
    own = peers.load("TCS.NS", industry="Internet Retail")
    assert own["source"] == "company list" and "INFY.NS" in [p["ticker"] for p in own["peers"]]
    assert peers.load("NEW.NS", industry="Unheard Of")["peers"] == []
    other = peers.load("INFY.NS", industry="Information Technology Services")
    assert "TCS.NS" in [p["ticker"] for p in other["peers"]] and "INFY.NS" not in [p["ticker"] for p in other["peers"]]


# ---------------- prompt 4, step 7: Eternal ----------------
def test_eternal_opens_with_the_new_sector_map_banner_no_target_and_no_verdict():
    at = _open("ETERNAL.NS")
    assert any("still scaling" in w.value for w in at.warning)
    assert any("No peer with a positive EBIT margin" in i.value for i in at.info)
    assert any("Set a target margin first" in i.value for i in at.info)
    assert not any("against this analysis" in m.value for m in at.markdown)
    assert any("outside 15% to 35%" in c.value and "25.17%" in c.value for c in at.caption)
    assert at.selectbox(key="ETERNAL.NS_rec_sector").value == "Consumer internet and platforms"
    assert any("Long-term treasury investments" in str(d.value.index.tolist()) for d in at.dataframe)


# ---------------- Overview tab content ----------------
def test_overview_helpers_by_hand():
    from er import overview, metrics
    idx = [2024, 2025, 2026]
    df = pd.DataFrame({"revenue": [100.0, 120.0, 150.0], "net_income": [-10.0, 5.0, 20.0], "ebitda": [10.0, 20.0, 30.0],
                       "debt": [50.0] * 3, "cash": [100.0] * 3}, index=idx)
    m = pd.DataFrame({"revenue_growth": [None, .2, .25], "ebitda_margin": [.1, 20 / 120, .2], "cfo_to_net_income": [1, 1, 2.0],
                      "roce": [.1, .15, .2], "fcf": [1.0, 2.0, 3.0]}, index=idx)
    cards = {c["label"]: c for c in overview.latest_cards(df, m)}
    assert cards["Revenue"]["value"] == 150 and cards["Revenue"]["change"] == pytest.approx(0.25)
    assert cards["Net debt (negative = net cash)"]["value"] == -50
    hl = overview.highlights(df, m)
    assert any("grew 25.0%" in h for h in hl) and any("net cash" in h for h in hl) and any("loss in FY2024" in h for h in hl)


# ---------------- prompt 5: Overview summary, pure functions ----------------
from er import summary as sm_


def _days(end, values):
    return pd.Series(values, index=pd.date_range(end=end, periods=len(values), freq="D"))


def test_price_strip_by_hand():
    idx = pd.to_datetime(["2025-12-01", "2026-03-01", "2026-06-01", "2026-09-01", "2026-11-30", "2026-12-01"])
    prices = pd.Series([90.0, 120.0, 80.0, 105.0, 98.0, 100.0], index=idx)
    nifty = pd.Series([200.0, 205.0, 210.0], index=pd.to_datetime(["2025-12-01", "2026-06-01", "2026-12-01"]))
    out = sm_.price_strip(prices, nifty, 100.0)
    assert out["day_change"] == pytest.approx(2.0) and out["day_change_pct"] == pytest.approx(100 / 98 - 1)
    assert out["low_52w"] == 80 and out["high_52w"] == 120 and out["pos_in_range"] == pytest.approx(0.5)
    assert out["ret_1y"] == pytest.approx(100 / 90 - 1) and out["index_ret_1y"] == pytest.approx(0.05)
    assert out["rel_1y"] == pytest.approx((100 / 90 - 1 - 0.05) * 100) and round(out["rel_1y"], 2) == 6.11
    assert pd.isna(sm_.price_strip(None, None, 100.0)["day_change"])


def test_tile_status_rules():
    assert sm_.tile_status("returns_spread", 45.1) == "green" and sm_.tile_status("returns_spread", 3) == "amber"
    assert sm_.tile_status("returns_spread", -2) == "amber"
    assert sm_.tile_status("net_debt_ebitda", -0.4) == "green" and sm_.tile_status("net_debt_ebitda", 2.0) == "amber"
    assert sm_.tile_status("net_debt_ebitda", 3.5) == "red"
    assert sm_.tile_status("cfo_ni", 1.1) == "green" and sm_.tile_status("cfo_ni", 0.5) == "amber"
    assert sm_.tile_status("growth_margin", 0.0, growth=0.1) == "green" and sm_.tile_status("growth_margin", -0.02, growth=0.1) == "amber"
    assert sm_.worst("green", "amber") == "amber" and sm_.worst("green", "red", "amber") == "red" and sm_.worst("grey") == "grey"


def test_projection_table_by_hand():
    idx = [2025, 2026]
    df = pd.DataFrame({"revenue": [900.0, 1000.0], "ebit": [180.0, 200.0]}, index=idx)
    m = pd.DataFrame({"revenue_growth": [0.1, 0.1111], "ebit_margin": [0.2, 0.2], "fcf": [100.0, 120.0]}, index=idx)
    sc = _flat(growth=0.10, ebit_margin=0.20, years=10)
    t = sm_.projection_table(df, m, sc, 3)
    assert list(t.columns) == ["FY2025A", "FY2026A", "FY2027E", "FY2028E", "FY2029E"]
    assert t.loc["Revenue", ["FY2027E", "FY2028E", "FY2029E"]].tolist() == pytest.approx([1100, 1210, 1331])
    assert t.loc["EBIT", ["FY2027E", "FY2028E", "FY2029E"]].tolist() == pytest.approx([220, 242, 266.2])
    t2 = sm_.projection_table(df, m, _flat(growth=0.10, ebit_margin=0.20, target_margin=0.30, margin_years=5, years=10), 3)
    assert t2.loc["EBIT margin", "FY2027E"] == pytest.approx(0.22)


def test_peer_rank_exchange_label_and_strengths():
    assert sm_.peer_rank({"pe": 18.7}, [{"pe": 25}, {"pe": 22}, {"pe": 15}], "pe", True) == (2, 4)
    assert sm_.peer_rank({"pe": float("nan")}, [{"pe": 25}], "pe", True) == (0, 0)
    assert sm_.exchange_label("NSI", "TCS.NS") == "NSE" and sm_.exchange_label(None, "TCS.NS") == "NSE"
    assert sm_.exchange_label(None, "X.BO") == "BSE" and sm_.exchange_label("BSE", "X.BO") == "BSE"
    tiles = [{"status": "green", "strength": f"s{i}"} for i in range(5)] + [{"status": "amber", "check": f"c{i}"} for i in range(5)]
    s, c = sm_.strengths_and_checks(tiles, ["red flag A"], 3)
    assert s == ["s0", "s1", "s2"] and c == ["red flag A", "c0", "c1"]
    assert sm_.strengths_and_checks([], [], 3) == ([], [])


# ---------------- prompt 5: Overview summary, through the app ----------------
def _verdict_text(at):
    return [m.value for m in at.markdown if "fair-value range" in m.value and m.value.startswith("###")]


def test_overview_verdict_matches_the_valuation_summary_and_follows_a_beta_edit():
    at = _open("TCS.NS")
    for _ in range(2):
        lines = [m.value for m in at.markdown if "fair-value range" in m.value]
        ov = next(x for x in lines if x.startswith("### :") and "against this analysis" not in x)
        val = next(x for x in lines if "against this analysis" in x)
        central = lambda s: re.search(r"central value Rs ([\d,]+)", s).group(1)
        label = lambda s: re.search(r"\*\*([A-Za-z ]+)\*\*", s).group(1)
        assert central(ov) == central(val) and label(ov) == label(val)
        beta = next(n for n in at.number_input if n.label == "Beta (this company)")
        beta.set_value(round(beta.value + 0.6, 2)).run()


def test_overview_has_no_years_warning_no_key_ratios_and_a_collapsed_description():
    at = _open("TCS.NS")
    text = _all_text(at)
    assert not any("years of data" in t and "Only" in t for t in text)
    assert not any("Key ratios" in t for t in text)
    assert not any(e.label.startswith("Full company description") and e.proto.expanded for e in at.expander)
    assert any(e.label == "Year by year" for e in at.expander)
    titles = " ".join(m.value for m in at.markdown)
    for tab in ("Growth and margins", "Returns", "Cash and leverage", "Scores", "Quality and management", "Macro link",
                "Peers", "Valuation detail"):
        assert f"**{tab}**" in titles, tab
    assert any("More in the Returns tab" in c.value for c in at.caption)


def test_overview_for_a_lender_has_lender_tiles_and_no_piotroski_tile():
    at = _open("HDFCBANK.NS")
    titles = " ".join(m.value for m in at.markdown)
    for t in ("Asset quality", "Capital and funding", "Margin", "Returns and valuation"):
        assert f"**{t}**" in titles, t
    assert "**Scores**" not in titles and "Piotroski" not in titles.split("What the analysis says")[1].split("Actuals and the Base-case")[0]


def test_overview_for_eternal_asks_for_a_target_margin():
    at = _open("ETERNAL.NS")
    assert any("Set a target margin on the Valuation tab to see a verdict." in i.value for i in at.info)
    assert any("From the Valuation tab assumptions; educational, not investment advice." in c.value for c in at.caption)
