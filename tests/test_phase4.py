"""Phase 4 tests: guidance tracker, quality measures, and integrity of shipped records. Hand-calculated."""
import json

import numpy as np
import pandas as pd
import pytest

from er import guidance, quality
from er.schema import COLUMNS


# ---------------------------------------------------------------- extraction
PAGE = ("Moderator: Thank you. Now over to the CFO.\n"
        "P Ramakrishnan: We are confident of exceeding our full year FY '26 guidance of 10% growth in group "
        "order inflows. The Board met on Tuesday. We expect capex of Rs 500 crore in FY27 for the new plant.\n"
        "Analyst: Will you grow 15% next year?")


def test_extract_needs_trigger_number_and_timeframe():
    c = guidance.extract_candidates([PAGE], "Co", "CO.NS", "2025-10-29", "Co call", "https://x/y.pdf")
    quotes = [x["quote"] for x in c]
    assert any("10% growth in group order inflows" in q for q in quotes)
    assert any("capex of Rs 500 crore in FY27" in q for q in quotes)
    assert not any("The Board met" in q for q in quotes)                 # no trigger, number or time frame
    assert not any("15% next year" in q for q in quotes)                 # questions are skipped
    first = next(x for x in c if "order inflows" in x["quote"])
    assert first["metric"] == "volume" and first["promised_value"] == "10%" and first["page"] == 1
    assert first["source_url"] == "https://x/y.pdf" and first["quote"] in first["passage"]


def test_metric_classification():
    assert guidance.classify_metric("we plan capex of Rs 500 crore") == "capex"
    assert guidance.classify_metric("net debt to be repaid by FY27") == "debt"
    assert guidance.classify_metric("EBITDA margin of 8.5%") == "margin"
    assert guidance.classify_metric("order inflow growth of 10%") == "volume"
    assert guidance.classify_metric("revenue growth of 15%") == "growth"


def test_parse_values_ignores_years_and_quarters():
    assert guidance.parse_values("guidance of 15% for FY '26 and Q2 FY26") == ["15%"]
    assert guidance.parse_values("growth in the range of 10% to 12% in FY27") == ["10-12%"]
    assert guidance.parse_values("capex of 5,000 crore in 2027") == ["5,000 crore"]
    assert guidance.parse_values("no numbers here in FY27") == []


def test_parse_horizon():
    assert guidance.parse_horizon("target for FY '26 is") == "FY '26"
    assert guidance.parse_horizon("over the next five years we aim") == "over the next"
    assert guidance.parse_horizon("nothing here") == ""


# ------------------------------------------------------------------- scoring
@pytest.mark.parametrize("direction,target,actual,expected", [
    ("at_least", 15, 15, "delivered"), ("at_least", 15, 16, "delivered"),
    ("at_least", 15, 13.5, "partly"),        # exactly 90% of target
    ("at_least", 15, 12, "missed"),          # 80% of target
    ("at_most", 12, 4, "delivered"), ("at_most", 12, 13.2, "partly"), ("at_most", 12, 14, "missed"),
    ("range", (10, 12), 11, "delivered"), ("range", (10, 12), 13, "delivered"),   # above range is fine if higher is better
    ("range", (10, 12), 9.2, "partly"),      # 0.8 below the 10 bound, within 10%
    ("range", (10, 12), 8, "missed"),
    ("around", 8.5, 8.0, "delivered"), ("around", 8.5, 7.0, "partly"), ("around", 8.5, 5.0, "missed"),
])
def test_score_rules(direction, target, actual, expected):
    assert guidance.score(direction, target, actual) == expected


def test_score_range_above_is_partly_when_lower_is_better_and_pending_when_unknown():
    assert guidance.score("range", (10, 12), 13, higher_is_better=False) == "partly"      # 1.0 over 12, within 10%
    assert guidance.score("at_least", 10, None) == "pending"
    assert guidance.score("at_least", 10, float("nan")) == "pending"
    with pytest.raises(ValueError):
        guidance.score("sideways", 10, 10)


def test_reasons_and_recurrence():
    assert guidance.tag_reasons("Raw material costs and a weak demand environment hit us") == ["raw material cost", "weak demand"]
    recs = [{"status": "missed", "date": "2025-10-01", "stated_reason_tags": ["weak demand"]},
            {"status": "partly", "date": "2026-01-10", "stated_reason_tags": ["weak demand", "forex"]},
            {"status": "delivered", "date": "2026-04-10", "stated_reason_tags": ["forex"]},
            {"status": "missed", "date": "2026-01-10", "stated_reason_tags": ["weak demand"]}]
    assert guidance.recurring_reasons(recs) == {"weak demand": ["2025-10-01", "2026-01-10"]}   # two different calls
    assert guidance.recurring_reasons(recs[:1]) == {}


def test_summarize_counts_and_hit_rate():
    recs = [{"status": s} for s in ["delivered", "delivered", "missed", "partly", "pending"]]
    s = guidance.summarize(recs)
    assert (s["total"], s["scored"], s["delivered"], s["pending"]) == (5, 4, 2, 1)
    assert s["hit_rate"] == pytest.approx(0.5)
    assert np.isnan(guidance.summarize([{"status": "pending"}])["hit_rate"])


# ---------------------------------------------------------------- validation
def good_record(**kw):
    r = {"company": "Co", "date": "2026-01-01", "source_url": "https://x", "quote": "We expect 10% growth in FY27.",
         "passage": "Intro. We expect 10% growth in FY27. Outro.", "metric": "growth", "promised_value": "10%",
         "horizon": "FY27", "later_actual": "", "status": "pending", "stated_reason": "", "page": 3,
         "reviewed_by": "someone"}
    r.update(kw)
    return r


def test_validate_record_accepts_good_and_rejects_bad():
    assert guidance.validate_record(good_record()) == []
    assert "quote is not inside the stored source passage" in guidance.validate_record(good_record(quote="Invented."))
    assert "source_url must be a link" in guidance.validate_record(good_record(source_url="n/a"))
    assert guidance.validate_record(good_record(status="missed"))                    # scored but no actual or source
    assert guidance.validate_record(good_record(status="missed", later_actual="12%", actual_source="Q4 call")) == []
    assert "not reviewed" in guidance.validate_record(good_record(reviewed_by=" "))
    assert guidance.validate_record(good_record(metric="vibes"))


# ------------------------------------------------------- shipped guidance data
def shipped():
    out = {}
    for p in guidance.GUIDANCE_DIR.glob("*.json"):
        out[p.stem] = json.loads(p.read_text(encoding="utf8"))
    return out


def test_every_shipped_record_validates_and_is_linked_to_its_source():
    files = shipped()
    assert files, "no guidance files shipped"
    for t, doc in files.items():
        assert doc["meta"]["ticker"] == t
        for r in doc["records"]:
            assert guidance.validate_record(r) == [], (t, r["id"])
            assert r["source_url"].startswith("http") and r["page"]


def test_shipped_statuses_match_the_scoring_rules():
    for doc in shipped().values():
        for r in doc["records"]:
            if r.get("actual_numeric") is not None:
                tgt = tuple(r["target"]) if isinstance(r["target"], list) else r["target"]
                assert r["status"] == guidance.score(r["direction"], tgt, r["actual_numeric"]), r["id"]


def test_lt_known_records():
    by = {r["id"]: r for r in shipped()["LT.NS"]["records"]}
    assert by["LT.NS-004"]["status"] == "missed" and by["LT.NS-004"]["actual_numeric"] == 12   # 12 < 90% of 15
    assert "West Asia" in by["LT.NS-004"]["stated_reason"]
    assert by["LT.NS-006"]["status"] == "delivered"                                          # 4% <= 12%
    assert by["LT.NS-012"]["status"] == "pending"                                            # FY27 not complete


# --------------------------------------------------------- quality measures
def qframe():
    df = pd.DataFrame(index=[2023, 2024, 2025, 2026], columns=COLUMNS, dtype=float)
    df["net_income"] = [100.0, 120.0, 140.0, 160.0]
    df["cfo"] = [60.0, 90.0, 110.0, 120.0]
    df["capex"] = [-30.0, -40.0, -50.0, -50.0]
    df["dividends_paid"] = [-20.0, -25.0, -30.0, -35.0]
    df["buybacks"] = [0.0, np.nan, -10.0, 0.0]
    df["debt_repayment"] = [-10.0, -10.0, -20.0, -20.0]
    df["debt_issued"] = [15.0, 5.0, 10.0, 10.0]
    return df


def test_earnings_vs_cash_three_year_ratio():
    # last 3 years: CFO 90+110+120 = 320 ; NI 120+140+160 = 420 -> 76.2%
    r = quality.earnings_vs_cash(qframe(), 3)
    assert r["cum_ratio"] == pytest.approx(320 / 420)
    assert "normal range" in r["flag"]
    assert r["table"].loc[2026, "gap"] == 40 and r["table"].loc[2026, "cfo_to_ni"] == pytest.approx(0.75)


def test_earnings_vs_cash_flags_low_and_missing():
    df = qframe()
    df["cfo"] = [10.0, 20.0, 30.0, 40.0]
    assert "tied up in receivables" in quality.earnings_vs_cash(df, 3)["flag"]       # 90/420 = 21%
    assert np.isnan(quality.earnings_vs_cash(qframe().iloc[:2], 3)["cum_ratio"])


def test_capital_allocation_shares():
    # 2025+2026 only has full data when 2024 buyback is NaN -> window 3 uses years with CFO, capex, dividends present
    a = quality.capital_allocation(qframe(), 3)
    # years 2024-2026: CFO 90+110+120 = 320 ; capex 40+50+50 = 140 ; dividends 25+30+35 = 90 ; buybacks 0+10+0 = 10
    assert a["years_used"] == [2024, 2025, 2026]
    assert a["shares"]["Capex"] == pytest.approx(140 / 320)
    assert a["shares"]["Dividends"] == pytest.approx(90 / 320)
    assert a["shares"]["Buybacks"] == pytest.approx(10 / 320)
    assert a["shares"]["Left over"] == pytest.approx((320 - 140 - 90 - 10) / 320)
    assert a["payout_ratio"] == pytest.approx(100 / 420)         # (90 + 10) / net income 420
    assert a["reinvestment_rate"] == pytest.approx(140 / 320)
    assert a["net_borrowing"] == pytest.approx((5 + 10 + 10) - (10 + 20 + 20))   # raised 25, repaid 50 -> -25


def test_capital_allocation_leaves_out_years_without_dividends():
    df = qframe()
    df.loc[2026, "dividends_paid"] = np.nan
    a = quality.capital_allocation(df, 3)
    assert 2026 not in a["years_used"]


def test_allocation_reading_is_hedged_and_flags_overspend():
    df = qframe()
    df["dividends_paid"] = [-100.0] * 4
    text = quality.allocation_reading(quality.capital_allocation(df, 3))
    assert "Possible meaning only" in text and "exceeded net income" in text.lower() or "Spending exceeded" in text


def test_pledge_flag_levels():
    assert "high" in quality.pledge_flag({"pledged_pct_of_promoter": 30.0})
    assert "some pledge" in quality.pledge_flag({"pledged_pct_of_promoter": 4.0})
    assert "No promoter shares pledged" in quality.pledge_flag({"pledged_pct_of_promoter": 0.0})
    assert "not recorded" in quality.pledge_flag({"pledged_pct_of_promoter": np.nan})


def test_shareholding_loader(tmp_path):
    assert quality.load_shareholding("NONE.NS", tmp_path) is None
    (tmp_path / "X.NS.csv").write_text(",".join(quality.SHAREHOLDING_COLUMNS) + "\n")
    assert quality.load_shareholding("X.NS", tmp_path) is None                       # header only = nothing saved
    (tmp_path / "X.NS.csv").write_text(",".join(quality.SHAREHOLDING_COLUMNS) +
                                       "\n2026-09-30,50.1,0,18,20,BSE,https://b,2026-10-20\n")
    assert quality.load_shareholding("X.NS", tmp_path)["promoter_pct"].iloc[0] == 50.1


def test_validate_item_and_loader(tmp_path):
    item = {"type": "auditor_remark", "fy": "FY26", "summary": "Emphasis of matter", "quote": "Emphasis of Matter",
            "passage": "Text. Emphasis of Matter. More.", "source": "Annual report", "source_url": "https://a",
            "page": 120, "reviewed_by": "someone"}
    assert quality.validate_item(item) == []
    assert quality.validate_item({**item, "type": "gossip"})
    assert quality.validate_item({**item, "quote": "Not in passage"})
    (tmp_path / "Z.NS.json").write_text(json.dumps({"items": [item]}))
    assert quality.load_items("Z.NS", tmp_path) == [item] and quality.load_items("Q.NS", tmp_path) == []


def test_shipped_quality_items_validate():
    for p in quality.QUALITY_DIR.glob("*.json"):
        for i in json.loads(p.read_text(encoding="utf8")).get("items", []):
            assert quality.validate_item(i) == [], (p.name, i.get("summary"))


def test_lt_revenue_miss_is_confirmed_by_independent_snapshot_data():
    d = pd.read_csv("data/snapshots/companies/LT.NS.csv").set_index("year")
    growth = d["revenue"].pct_change().loc[2026] * 100
    rec = next(r for r in shipped()["LT.NS"]["records"] if r["id"] == "LT.NS-004")
    assert abs(growth - rec["actual_numeric"]) < 0.5            # 11.8% in Yahoo data vs 12% stated by management
    assert growth < 0.9 * rec["target"]                          # so 'missed' holds on the app's own numbers too
