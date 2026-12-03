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
