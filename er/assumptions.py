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


def for_company(ticker: str, path: Path | None = None, table=None, mixes: dict | None = None) -> dict:
    """Resolved inputs for one company: {'erp', 'erp_basis', 'beta_override', 'rationale', 'source'}.

    ERP precedence: (1) an explicit value in the assumptions file, (2) the revenue-weighted premium worked out from
    the company's annual-report revenue mix (er/erp.py), (3) the market default. erp_basis says which, so the
    screen can say so.
    """
    from . import erp as erp_mod
    doc = load_all(path)
    entry = doc.get("companies", {}).get(ticker.upper(), {})
    default = doc.get("default_erp", {})
    explicit = entry.get("erp")
    mix = None
    if explicit is None:
        try:
            mix = erp_mod.company_erp(ticker, table, mixes)
        except (FileNotFoundError, KeyError, ValueError):
            mix = None
    if explicit is not None:
        value, basis, src = float(explicit), "company-specific (set by hand)", entry.get("source", "")
        rationale = entry.get("rationale", "")
    elif mix is not None:
        value, basis = mix["erp"], "revenue-weighted from the annual report"
        split = ", ".join(f"{p['share']:.1%} {p['label']} ({p['total_erp']:.2%})" for p in mix["parts"])
        rationale = (f"Revenue mix {mix['fy']}: {split}. Premiums from {mix['table_source']}.")
        src = f"{mix['source']}, page {mix['page']} ({mix['source_url']})"
    else:
        value, basis = float(default.get("value", 0.055)), "market default"
        src, rationale = default.get("source", ""), ""
    return {
        "erp": value, "erp_basis": basis, "erp_source": src,
        "beta_override": float(entry["beta"]) if entry.get("beta") is not None else None,
        "rationale": rationale, "source": entry.get("source", ""), "mix": mix,
        "gold_metal_loans": gold_metal_loans(entry), "minority_interest_market": minority_interest_market(entry),
        "segment_notes": entry.get("segment_notes", "") or "",
    }


def gold_metal_loans(entry: dict) -> dict | None:
    """Gold metal loans by fiscal year: {'by_year': {2026: 16070.0}, 'items': {2026: {'fy', 'source', 'page'}}} or None.

    Reads the new format {"by_year": {"2026": {"value", "source", "page"}}} and the old single-value format
    {"value", "fy": "FY2026 ...", "source", "page"}; the old format needs a year in its fy text."""
    import re
    g = entry.get("gold_metal_loans") or {}
    by_year, items = {}, {}
    for y, rec in (g.get("by_year") or {}).items():
        if rec and rec.get("value") is not None:
            by_year[int(y)] = float(rec["value"])
            items[int(y)] = {"fy": rec.get("fy", f"FY{y}"), "source": rec.get("source", ""), "page": rec.get("page")}
    if g.get("value") is not None:
        found = re.search(r"(20\d\d)", str(g.get("fy", "")))
        if found:
            y = int(found.group(1))
            by_year.setdefault(y, float(g["value"]))
            items.setdefault(y, {"fy": g.get("fy", ""), "source": g.get("source", ""), "page": g.get("page")})
    return {"by_year": by_year, "items": items} if by_year else None


def minority_interest_market(entry: dict) -> dict | None:
    """{'value', 'as_of', 'source'} when the market value of minority stakes has been entered, else None.
    Same unit as the statements. Nothing is filled by default."""
    g = entry.get("minority_interest_market") or {}
    if g.get("value") is None:
        return None
    return {"value": float(g["value"]), "as_of": g.get("as_of", ""), "source": g.get("source", "")}


def risk_free_policy(path: Path | None = None) -> dict:
    """Whether India's sovereign default spread is subtracted from the risk-free rate (default: yes, once, for all)."""
    return {"adjust_for_default_spread": bool(load_all(path).get("risk_free", {}).get("adjust_for_default_spread", True))}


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
