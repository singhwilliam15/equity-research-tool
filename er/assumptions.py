"""Per-company cost-of-equity assumptions: the risk-free rate is fixed for all, beta and ERP are per company."""
from __future__ import annotations
import json
from pathlib import Path

ASSUMPTIONS_FILE = Path(__file__).resolve().parent.parent / "data" / "company_assumptions.json"
BLUME_WEIGHT = 0.67          # adjusted beta = 0.67 x raw + 0.33 (pulls a raw estimate toward 1)


def load_all(path: Path | None = None) -> dict:
    p = Path(path or ASSUMPTIONS_FILE)
    if not p.exists():
        return {"default_erp": {"value": 0.055, "as_of": "n/a", "source": "built-in default"}, "companies": {}}
    return json.loads(p.read_text(encoding="utf8"))


def for_company(ticker: str, path: Path | None = None) -> dict:
    """Resolved inputs for one company: {'erp', 'erp_basis', 'beta_override', 'rationale', 'source'}.

    erp_basis says whether the ERP is company-specific or the market default, so the screen can say so.
    """
    doc = load_all(path)
    entry = doc.get("companies", {}).get(ticker.upper(), {})
    default = doc.get("default_erp", {})
    erp = entry.get("erp")
    return {
        "erp": float(erp) if erp is not None else float(default.get("value", 0.055)),
        "erp_basis": "company-specific" if erp is not None else "market default",
        "erp_source": entry.get("source") if erp is not None else default.get("source", ""),
        "beta_override": float(entry["beta"]) if entry.get("beta") is not None else None,
        "rationale": entry.get("rationale", ""),
        "source": entry.get("source", ""),
    }


def validate(path: Path | None = None) -> list[str]:
    """Problems with the file: a company-specific value must come with a rationale and a source."""
    doc = load_all(path)
    p = []
    d = doc.get("default_erp", {})
    if not (0 < float(d.get("value", 0)) < 0.2):
        p.append("default_erp.value must be between 0 and 0.2")
    for t, e in doc.get("companies", {}).items():
        if e.get("erp") is not None and not (0 < float(e["erp"]) < 0.2):
            p.append(f"{t}: erp {e['erp']} is not a plausible fraction")
        if e.get("beta") is not None and not (0 < float(e["beta"]) < 3):
            p.append(f"{t}: beta {e['beta']} is not plausible")
        if (e.get("erp") is not None or e.get("beta") is not None) and not (e.get("rationale") and e.get("source")):
            p.append(f"{t}: a company-specific beta or ERP needs a rationale and a source")
    return p


def adjusted_beta(raw: float) -> float:
    """Blume-adjusted beta: 0.67 x raw + 0.33."""
    return BLUME_WEIGHT * raw + (1 - BLUME_WEIGHT)
