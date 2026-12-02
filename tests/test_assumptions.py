"""Per-company cost-of-equity assumptions: fixed risk-free, company-specific beta and ERP."""
import json

import pytest

from er import assumptions, valuation as v


def write(tmp_path, companies=None, default=0.055):
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"default_erp": {"value": default, "as_of": "2026-12-01", "source": "default"},
                             "companies": companies or {}}))
    return p


def test_company_without_entry_gets_market_default_and_says_so(tmp_path):
    a = assumptions.for_company("NOMIX.NS", write(tmp_path))
    assert a["erp"] == pytest.approx(0.055) and a["erp_basis"] == "market default" and a["beta_override"] is None


def test_company_specific_erp_and_beta_override(tmp_path):
    p = write(tmp_path, {"TCS.NS": {"erp": 0.06, "beta": 0.9, "rationale": "Mostly dollar revenue", "source": "analyst note"}})
    a = assumptions.for_company("tcs.ns", p)
    assert a["erp"] == pytest.approx(0.06) and a["erp_basis"].startswith("company-specific")
    assert a["beta_override"] == pytest.approx(0.9) and a["rationale"] == "Mostly dollar revenue"
    assert assumptions.for_company("NOMIX.NS", p)["erp_basis"] == "market default"           # others unaffected


def test_cost_of_equity_uses_fixed_rf_and_company_beta_and_erp(tmp_path):
    p = write(tmp_path, {"A.NS": {"erp": 0.06, "beta": 1.2, "rationale": "r", "source": "s"},
                         "B.NS": {"erp": 0.05, "beta": 0.8, "rationale": "r", "source": "s"}})
    rf = 0.0738
    ka = v.discount_rate(rf, assumptions.for_company("A.NS", p)["beta_override"], assumptions.for_company("A.NS", p)["erp"])
    kb = v.discount_rate(rf, assumptions.for_company("B.NS", p)["beta_override"], assumptions.for_company("B.NS", p)["erp"])
    assert ka == pytest.approx(0.0738 + 1.2 * 0.06)                                       # 14.58%
    assert kb == pytest.approx(0.0738 + 0.8 * 0.05)                                       # 11.38%


def test_validate_requires_rationale_and_source(tmp_path):
    assert assumptions.validate(write(tmp_path)) == []
    bad = write(tmp_path, {"X.NS": {"erp": 0.06}})
    assert any("rationale and a source" in m for m in assumptions.validate(bad))
    assert any("plausible" in m for m in assumptions.validate(write(tmp_path, {"X.NS": {"erp": 0.9, "rationale": "r", "source": "s"}})))


def test_blume_adjusted_beta():
    assert assumptions.adjusted_beta(0.9) == pytest.approx(0.67 * 0.9 + 0.33)             # 0.933
    assert assumptions.adjusted_beta(1.0) == pytest.approx(1.0)


def test_shipped_file_is_valid():
    assert assumptions.validate() == []
