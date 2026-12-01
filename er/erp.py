"""Company-specific equity risk premium from where the company earns its revenue.

Method (after Damodaran): a company's premium is the revenue-weighted average of the total equity risk premium of
the countries and regions it sells into,

    ERP_company = sum over regions of ( revenue share_i  x  total ERP_i )

where total ERP_i = mature-market premium + country risk premium_i, from Damodaran's public country table
(data/erp/damodaran_erp.csv, built by scripts/build_erp_table.py). Revenue shares are calculated from the amounts
the company prints in its annual report geographic-segment note, with the page and quote kept
(data/erp/revenue_mix.json). A company with no mix saved falls back to the market default, and says so.

Risk-free rate: India's 10-year yield already contains India's sovereign default spread, which the country risk
premium also charges for. To avoid counting it twice the spread is subtracted once from the risk-free rate,
the same way for every company (`adjusted_risk_free`).
"""
from __future__ import annotations
import json
from pathlib import Path

import pandas as pd

ERP_DIR = Path(__file__).resolve().parent.parent / "data" / "erp"
TABLE_FILE = ERP_DIR / "damodaran_erp.csv"
MIX_FILE = ERP_DIR / "revenue_mix.json"
TOLERANCE = 0.005


def load_table(path: Path | None = None) -> pd.DataFrame:
    return pd.read_csv(path or TABLE_FILE).set_index("key")


def load_mixes(path: Path | None = None) -> dict:
    p = Path(path or MIX_FILE)
    return json.loads(p.read_text(encoding="utf8")).get("companies", {}) if p.exists() else {}


def shares_from_amounts(amounts: dict) -> dict:
    total = float(sum(amounts.values()))
    return {k: float(v) / total for k, v in amounts.items()}


def blended(shares: dict, table: pd.DataFrame) -> dict:
    """Revenue-weighted total premium, with the parts so the screen can show its working."""
    if abs(sum(shares.values()) - 1) > TOLERANCE:
        raise ValueError("revenue shares must add up to 1")
    parts = [{"key": k, "label": table.loc[k, "label"], "share": s, "total_erp": float(table.loc[k, "total_erp"]),
              "crp": float(table.loc[k, "crp"])} for k, s in shares.items()]
    return {"erp": sum(p["share"] * p["total_erp"] for p in parts),
            "crp": sum(p["share"] * p["crp"] for p in parts),
            "mature": float(table.loc["mature_market", "total_erp"]), "parts": parts}


def adjusted_risk_free(rf: float, table: pd.DataFrame, country: str = "india") -> tuple[float, float]:
    """(risk-free less the sovereign default spread, the spread). Applied once, for all companies."""
    spread = float(table.loc[country, "default_spread"])
    return rf - spread, spread


def _amount_in(quote: str, value: float) -> bool:
    q = quote.replace(",", "")
    return any(t in q for t in {f"{value:.2f}", f"{value:g}", f"{value:.1f}", f"{value:.0f}"})


def validate_entry(e: dict, table: pd.DataFrame) -> list[str]:
    p = [f"missing {k}" for k in ("fy", "amounts", "source", "source_url", "page", "quote", "reviewed_by") if not e.get(k)]
    if p:
        return p
    if not str(e["source_url"]).startswith("http"):
        p.append("source_url must be a link")
    for k, v in e["amounts"].items():
        if k not in table.index:
            p.append(f"unknown region key {k}")
        elif float(v) <= 0:
            p.append(f"{k}: amount must be positive")
        elif k in (e.get("calculated") or {}):
            continue                                                # a remainder: its working is written in e["calculated"][k]
        elif not _amount_in(e["quote"], float(v)):
            p.append(f"{k}: amount {v} does not appear in the quote")
    return p


def company_erp(ticker: str, table: pd.DataFrame | None = None, mixes: dict | None = None) -> dict | None:
    """Computed premium and its working for one company, or None if no revenue mix is saved."""
    table = load_table() if table is None else table
    mixes = load_mixes() if mixes is None else mixes
    e = mixes.get(ticker.upper())
    if not e:
        return None
    shares = shares_from_amounts(e["amounts"])
    out = blended(shares, table)
    out.update(fy=e["fy"], source=e["source"], source_url=e["source_url"], page=e["page"], note=e.get("note", ""),
               table_as_of=str(table["as_of"].iloc[0]), table_source=str(table["source"].iloc[0]))
    return out
