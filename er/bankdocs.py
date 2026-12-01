"""Get bank disclosures from the bank's own documents (results presentations, call transcripts, annual
reports, exchange filings) and calculate ratios from the amounts they give.

Two routes, both keeping the page and the exact quote:
  1. stated   a ratio the bank prints (for example "capital position at 19.7%"), found by pattern matching
              and then confirmed by a person;
  2. calculated   a ratio worked out here from amounts the bank prints (for example CASA deposits / total
              deposits), from data/banks/inputs/<ticker>.csv.
Nothing is estimated: a ratio is only produced when every input it needs is present in the same unit.
"""
from __future__ import annotations
import re
from pathlib import Path

import pandas as pd

INPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "banks" / "inputs"
INPUT_COLUMNS = ["period_end", "item", "value", "unit", "source", "source_url", "page", "quote", "as_of"]

PCT = r"(\d{1,3}(?:\.\d+)?)\s?(?:%|per ?cent)"
PATTERNS = {
    "gnpa_pct": r"gross\s+(?:NPAs?|non[- ]performing)|\bGNPAs?\b",
    "nnpa_pct": r"net\s+(?:NPAs?|non[- ]performing)|\bNNPAs?\b",
    "pcr_pct": r"provision\s+coverage|\bPCR\b",
    "casa_pct": r"\bCASA\b",
    "car_pct": r"capital\s+adequacy|\bCRAR\b|capital\s+position",
    "cet1_pct": r"\bCET\s?1\b|common\s+equity\s+tier",
    "nim_pct": r"net\s+interest\s+margins?|\bNIMs?\b",
    "credit_cost_pct": r"credit\s+costs?|cost\s+of\s+credit",
    "cost_to_income_pct": r"cost[- ]to[- ]income",
    "roa_pct": r"return\s+on\s+(?:average\s+)?assets|\bROA\b",
    "roe_pct": r"return\s+on\s+(?:average\s+)?(?:equity|net\s+worth)|\bROE\b",
}
BASIS_WORDS = ["total assets", "average assets", "interest[- ]earning", "core basis", "on a core", "standalone",
               "consolidated", "annualised", "annualized", "full year", "quarter"]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("’", "'").replace(" ", " ")).strip()


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+(?=[A-Z0-9\"'(])", _norm(text)) if s.strip()]


def find_sentence(pages: list[str], anchor: str) -> tuple[int, str] | None:
    """First sentence (1-based PDF page, exact text) that contains `anchor`, ignoring case and spacing."""
    a = _norm(anchor).lower()
    for i, page in enumerate(pages, start=1):
        for s in split_sentences(page):
            if a in s.lower():
                return i, s
    return None


def find_snippet(pages: list[str], start: str, end: str) -> tuple[int, str] | None:
    """Text from `start` through `end` on the first page that has both (for table rows that are not sentences)."""
    for i, page in enumerate(pages, start=1):
        t = _norm(page)
        a = t.find(start)
        if a >= 0:
            b = t.find(end, a)
            if b >= 0:
                return i, t[a: b + len(end)]
    return None


def candidates(pages: list[str], source: str, source_url: str, period_end: str) -> list[dict]:
    """Ratio statements in a document: one candidate per metric keyword with the percentages that follow it.

    `values` lists every percentage within 40 characters before or 90 after the keyword, because a sentence such
    as "cost-to-income declining from 40.5% to 39.5%" holds a prior and a current figure, and some print the
    number first ("1.15% gross NPAs"). The list is deliberately generous and noisy: a person picks the right
    figure and confirms what it measures (a growth rate is not a ratio).
    """
    out = []
    for pg, page in enumerate(pages, start=1):
        for sent in split_sentences(page):
            if sent.endswith("?") or len(sent) > 900:
                continue
            for metric, pat in PATTERNS.items():
                for m in re.finditer(pat, sent, flags=re.I):
                    # percentages just before ("1.15% gross NPAs") or after ("capital adequacy of 19.7%") the keyword
                    vals = [float(x) for x in re.findall(PCT, sent[max(m.start() - 40, 0): m.end() + 90], flags=re.I)]
                    if not vals:
                        continue
                    hints = [w.replace("[- ]", " ") for w in BASIS_WORDS if re.search(w, sent, flags=re.I)]
                    out.append({"metric": metric, "values": vals, "page": pg, "quote": sent, "basis_hints": hints,
                                "source": source, "source_url": source_url, "period_end": period_end})
                    break
    return out


# ---------------------------------------------------------------- calculated
# metric -> (numerator item, denominator item). All items must share a unit within a period.
CALC = {
    "casa_pct": ("casa_deposits", "deposits"),
    "cd_ratio_pct": ("gross_advances", "deposits"),
    "gnpa_pct": ("gnpa_amount", "gross_advances"),
    "nnpa_pct": ("nnpa_amount", "net_advances"),
    "pcr_pct": ("npa_provisions", "gnpa_amount"),
    "credit_cost_pct": ("loan_loss_provisions", "avg_advances"),
    "nim_pct": ("nii", "avg_interest_earning_assets"),
    "cost_to_income_pct": ("opex", "total_income"),
}


# derived balances: an average needs the same item a year earlier
AVERAGED = {"avg_advances": "advances", "avg_interest_earning_assets": "interest_earning_assets"}


def ratio_pct(numerator: float, denominator: float) -> float:
    return float(numerator) / float(denominator) * 100 if denominator and pd.notna(numerator) and pd.notna(denominator) else float("nan")


def load_inputs(ticker: str, directory: Path | None = None) -> pd.DataFrame | None:
    p = Path(directory or INPUT_DIR) / f"{ticker.upper()}.csv"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    if d.empty:
        return None
    d["period_end"] = pd.to_datetime(d["period_end"])
    return d


def validate_inputs(d: pd.DataFrame) -> list[str]:
    p = [f"missing column {c}" for c in INPUT_COLUMNS if c not in d.columns]
    if p:
        return p
    for i, r in d.iterrows():
        if not str(r["source_url"]).startswith("http"):
            p.append(f"row {i}: needs a source link")
        if pd.isna(r["page"]) or pd.isna(r["quote"]) or not str(r["quote"]).strip():
            p.append(f"row {i}: needs a page and the quote it came from")
        elif not _amount_in(str(r["quote"]), r["value"]):
            p.append(f"row {i}: value {r['value']} does not appear in its quote")
    return p


def _amount_in(quote: str, value) -> bool:
    """True if the number appears in the quote, ignoring thousands separators."""
    q = quote.replace(",", "")
    v = f"{float(value):g}"
    return v in q or f"{float(value):.1f}" in q or f"{float(value):.0f}" in q


def calculated_rows(inputs: pd.DataFrame | None, reported_columns: list[str]) -> pd.DataFrame:
    """Disclosure-format rows (basis 'calculated') for every metric whose inputs exist in the same unit."""
    rows = []
    if inputs is None or inputs.empty:
        return pd.DataFrame(columns=reported_columns)
    for period, g in inputs.groupby("period_end"):
        vals = g.set_index("item")
        items = {}
        for it in vals.index.unique():
            sub = vals.loc[[it]] if not isinstance(vals.loc[it], pd.Series) else vals.loc[[it]]
            items[it] = sub.iloc[-1]
        # average balances: opening = the same item about a year earlier in the inputs
        for avg, base in AVERAGED.items():
            if avg in items or base not in items:
                continue
            prev = inputs[(inputs["item"] == base) & ((period - inputs["period_end"]).dt.days.between(355, 375))]
            if prev.empty:
                continue
            cur, old = items[base], prev.iloc[-1]
            if cur["unit"] != old["unit"]:
                continue
            a = cur.copy()
            a["value"] = (cur["value"] + old["value"]) / 2
            a["_desc"] = f"{base} average of {cur['value']:,.0f} and {old['value']:,.0f}"
            a["page"] = f"{cur['page']}, {old['page']}"
            a["quote"] = f"{cur['quote']} | {old['quote']}"
            items[avg] = a
        if "total_income" not in items and "nii" in items and "other_income" in items:
            a, b = items["nii"], items["other_income"]
            if a["unit"] == b["unit"]:
                items["total_income"] = a.copy()
                items["total_income"]["value"] = a["value"] + b["value"]
        for metric, (n, dn) in CALC.items():
            if n in items and dn in items and items[n]["unit"] == items[dn]["unit"]:
                a, b = items[n], items[dn]
                val = ratio_pct(a["value"], b["value"])
                if pd.isna(val):
                    continue
                row = {c: float("nan") for c in reported_columns}
                row.update({
                    "period_end": period, metric: round(val, 2), "basis": "calculated from bank filing",
                    "calc": f"{a.get('_desc', n)} {a['value']:,.0f} / {b.get('_desc', dn)} {b['value']:,.0f} {a['unit']}",
                    "source": a["source"] if a["source"] == b["source"] else f"{a['source']}; {b['source']}",
                    "source_url": a["source_url"], "page": str(a["page"]) if a["page"] == b["page"] else f"{a['page']}, {b['page']}",
                    "quote": a["quote"] if a["quote"] == b["quote"] else f"{a['quote']} | {b['quote']}",
                    "as_of": a["as_of"], "note": "Worked out from the amounts the bank states; the bank's own ratio may use a slightly different base."})
                rows.append(row)
    return pd.DataFrame(rows, columns=reported_columns)
