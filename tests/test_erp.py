"""Company equity risk premium from the annual-report revenue mix, and the risk-free adjustment. Hand-calculated."""
import json

import pandas as pd
import pytest

from er import assumptions, erp, valuation as v


def table():
    rows = [("mature_market", "Mature market", 0.0423, 0.0, 0.0), ("india", "India", 0.0708, 0.0285, 0.0187),
            ("united_states", "United States", 0.0446, 0.0023, 0.0023), ("global", "Global", 0.0561, 0.0138, 0.0093)]
    t = pd.DataFrame(rows, columns=["key", "label", "total_erp", "crp", "default_spread"]).set_index("key")
    t["as_of"], t["source"] = "2026-01-01", "Damodaran test table"
    return t


def entry(**kw):
    e = dict(fy="FY26", amounts={"india": 600.0, "united_states": 400.0}, source="Annual report", source_url="https://x",
             page=10, quote="Revenue India 600.00 United States 400.00 Total 1,000.00", reviewed_by="me", note="")
    e.update(kw)
    return e


# ------------------------------------------------------------------- the method
def test_shares_are_calculated_from_amounts_not_typed():
    assert erp.shares_from_amounts({"india": 600, "united_states": 400}) == pytest.approx({"india": 0.6, "united_states": 0.4})


def test_blended_erp_is_the_revenue_weighted_total_premium():
    b = erp.blended({"india": 0.6, "united_states": 0.4}, table())
    assert b["erp"] == pytest.approx(0.6 * 0.0708 + 0.4 * 0.0446)                     # 6.03%
    assert b["crp"] == pytest.approx(0.6 * 0.0285 + 0.4 * 0.0023)                     # country premium part only
    assert b["mature"] == pytest.approx(0.0423)
    assert [p["key"] for p in b["parts"]] == ["india", "united_states"]


def test_a_mostly_foreign_company_gets_a_lower_premium_than_a_domestic_one():
    domestic = erp.blended({"india": 0.95, "united_states": 0.05}, table())["erp"]
    exporter = erp.blended({"india": 0.10, "united_states": 0.90}, table())["erp"]
    assert exporter < domestic


def test_shares_must_add_up_to_one():
    with pytest.raises(ValueError):
        erp.blended({"india": 0.6, "united_states": 0.3}, table())


def test_risk_free_is_reduced_once_by_the_sovereign_default_spread():
    rf, spread = erp.adjusted_risk_free(0.0738, table())
    assert spread == pytest.approx(0.0187) and rf == pytest.approx(0.0738 - 0.0187)    # 5.51%
    # cost of equity: the same fixed rf for any company, beta and ERP differ
    ke_a = v.discount_rate(rf, 1.2, 0.0603)
    ke_b = v.discount_rate(rf, 0.8, 0.05)
    assert ke_a == pytest.approx(0.0551 + 1.2 * 0.0603) and ke_b == pytest.approx(0.0551 + 0.8 * 0.05)


# ---------------------------------------------------------------- validation
def test_validate_entry():
    assert erp.validate_entry(entry(), table()) == []
    assert any("does not appear in the quote" in p for p in erp.validate_entry(entry(amounts={"india": 999.0, "united_states": 1.0}), table()))
    assert any("unknown region key" in p for p in erp.validate_entry(entry(amounts={"narnia": 100.0}, quote="100.00"), table()))
    assert erp.validate_entry(entry(source_url="n/a"), table())
    assert any("missing page" in p for p in erp.validate_entry(entry(page=None), table()))


# ------------------------------------------------------- precedence in assumptions
def write_assumptions(tmp_path, companies=None):
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"default_erp": {"value": 0.055, "as_of": "x", "source": "default"}, "companies": companies or {}}))
    return p


def test_erp_precedence_explicit_then_revenue_mix_then_default(tmp_path):
    mixes = {"MIX.NS": entry()}
    p = write_assumptions(tmp_path, {"HAND.NS": {"erp": 0.08, "rationale": "r", "source": "s"}})
    mixed = assumptions.for_company("MIX.NS", p, table(), mixes)
    assert mixed["erp"] == pytest.approx(0.6 * 0.0708 + 0.4 * 0.0446) and mixed["erp_basis"].startswith("revenue-weighted")
    assert "60.0% India" in mixed["rationale"] and "page 10" in mixed["erp_source"]
    hand = assumptions.for_company("HAND.NS", p, table(), {"HAND.NS": entry()})          # explicit wins over a saved mix
    assert hand["erp"] == pytest.approx(0.08) and hand["erp_basis"].startswith("company-specific")
    none = assumptions.for_company("NONE.NS", p, table(), mixes)
    assert none["erp"] == pytest.approx(0.055) and none["erp_basis"] == "market default"


def test_risk_free_policy_defaults_to_adjusting(tmp_path):
    assert assumptions.risk_free_policy(write_assumptions(tmp_path))["adjust_for_default_spread"] is True
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"risk_free": {"adjust_for_default_spread": False}, "companies": {}}))
    assert assumptions.risk_free_policy(p)["adjust_for_default_spread"] is False


# -------------------------------------------------------------- shipped data
def test_shipped_table_has_mature_india_and_global_with_a_date_and_source():
    t = erp.load_table()
    assert {"mature_market", "india", "united_states", "global"} <= set(t.index)
    assert 0.03 < t.loc["mature_market", "total_erp"] < 0.06 and t.loc["india", "total_erp"] > t.loc["mature_market", "total_erp"]
    assert t["as_of"].notna().all() and t["source"].str.contains("Damodaran").all()
    assert (t["total_erp"] - t["crp"] - t.loc["mature_market", "total_erp"]).abs().max() < 0.002      # total = mature + country premium


def test_shipped_hdfc_revenue_mix_is_sourced_and_gives_the_expected_erp():
    t, mixes = erp.load_table(), erp.load_mixes()
    assert erp.validate_entry(mixes["HDFCBANK.NS"], t) == []
    r = erp.company_erp("HDFCBANK.NS", t, mixes)
    s = 365298.71 / (365298.71 + 4755.94)                                                 # domestic share, annual report p470
    assert r["parts"][0]["share"] == pytest.approx(s)
    assert r["erp"] == pytest.approx(s * t.loc["india", "total_erp"] + (1 - s) * t.loc["global", "total_erp"])
    assert t.loc["global", "total_erp"] < r["erp"] < t.loc["india", "total_erp"]
    assert assumptions.for_company("HDFCBANK.NS")["erp_basis"].startswith("revenue-weighted")
    assert assumptions.for_company("NOMIX.NS")["erp_basis"] == "market default"             # no annual report mix saved


def test_a_calculated_remainder_is_allowed_only_when_its_working_is_written_down():
    e = entry(amounts={"india": 60.0, "global": 40.0}, quote="India 60.00 Outside India 100.00 of which named 60.00")
    assert any("does not appear in the quote" in p for p in erp.validate_entry(e, table()))
    e["calculated"] = {"global": "Outside India 100.00 less named 60.00 = 40.00"}
    assert erp.validate_entry(e, table()) == []


def test_shipped_annual_report_mixes_validate_and_match_the_printed_totals():
    t, mixes = erp.load_table(), erp.load_mixes()
    for k in ("RELIANCE.NS", "TATASTEEL.NS", "SUNPHARMA.NS", "BRITANNIA.NS", "NTPC.NS"):
        assert erp.validate_entry(mixes[k], t) == [], k
        assert erp.company_erp(k, t, mixes)["erp"] > t.loc["global", "total_erp"] * 0.9      # sanity: a blend of India and abroad
    a = lambda k, r: mixes[k]["amounts"][r]
    assert a("RELIANCE.NS", "india") + a("RELIANCE.NS", "global") == 1175919                  # printed total, p169
    ts = mixes["TATASTEEL.NS"]["amounts"]
    assert sum(ts.values()) == pytest.approx(232139.94, abs=0.01)                             # consolidated revenue, p537
    assert sum(mixes["SUNPHARMA.NS"]["amounts"].values()) == pytest.approx(582201.1, abs=0.1)  # Rs million, p303
    assert sum(mixes["BRITANNIA.NS"]["amounts"].values()) == pytest.approx(19151.59, abs=0.01)
    assert sum(mixes["NTPC.NS"]["amounts"].values()) == pytest.approx(185474.14, abs=0.01)
    assert erp.company_erp("SUNPHARMA.NS", t, mixes)["erp"] < erp.company_erp("NTPC.NS", t, mixes)["erp"]   # abroad-heavy < domestic
    ap = mixes["ASIANPAINT.NS"]["amounts"]                                                      # business revenue, p11
    assert erp.validate_entry(mixes["ASIANPAINT.NS"], t) == []
    assert ap["india"] + ap["global"] == pytest.approx(30830.4 + 1332.4 + 3353.6)               # 35,516.4
    assert assumptions.for_company("ASIANPAINT.NS")["erp_basis"].startswith("revenue-weighted")
    assert assumptions.for_company("NOMIX.NS")["erp_basis"] == "market default"


def test_shipped_tcs_lt_titan_mixes_validate_and_match_the_printed_totals():
    t, mixes = erp.load_table(), erp.load_mixes()
    for k in ("TCS.NS", "LT.NS", "TITAN.NS"):
        assert erp.validate_entry(mixes[k], t) == [], k
        assert assumptions.for_company(k)["erp_basis"].startswith("revenue-weighted"), k
    assert sum(mixes["TCS.NS"]["amounts"].values()) == pytest.approx(267021)                  # consolidated revenue, p226
    assert sum(mixes["LT.NS"]["amounts"].values()) == pytest.approx(285874.36, abs=0.01)      # p684
    assert sum(mixes["TITAN.NS"]["amounts"].values()) == pytest.approx(88136)                 # p434
    # TCS: 118,893 US + 16,105 rest of Americas = Americas 1,34,998; 46,444 UK + 41,023 = Europe 87,467
    a = mixes["TCS.NS"]["amounts"]
    assert a["united_states"] + a["region_north_america"] == 134998 and a["united_kingdom"] + a["region_western_europe"] == 87467
    # an exporter earns a lower premium than a domestic company
    r = lambda k: erp.company_erp(k, t, mixes)["erp"]
    assert r("TCS.NS") < r("LT.NS") < r("TITAN.NS")
