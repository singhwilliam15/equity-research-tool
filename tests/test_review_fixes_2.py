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
