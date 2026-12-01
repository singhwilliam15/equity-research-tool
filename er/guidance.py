"""Guidance tracker: find forward statements, store them as reviewed records, score them later.

No LLM. Candidates are found by pattern matching: a sentence needs a forward-looking trigger phrase,
a number and a time frame. Every candidate is then reviewed by a person before it is shipped in
data/guidance/<ticker>.json. Scoring against later results uses fixed, documented rules.

Record fields (CLAUDE.md): company, date, source_url, quote, metric, promised_value, horizon,
later_actual, status, stated_reason. Extra fields keep each record tied to its source passage and
to who checked it.
"""
from __future__ import annotations
import json
import re
from pathlib import Path

import pandas as pd

GUIDANCE_DIR = Path(__file__).resolve().parent.parent / "data" / "guidance"
STATUSES = ("delivered", "partly", "missed", "pending")
METRICS = ("growth", "margin", "volume", "capex", "debt")
REASONS = {
    "raw material cost": ["raw material", "input cost", "commodity", "material cost", "steel price", "crude"],
    "weak demand": ["weak demand", "demand slowdown", "slowdown", "muted demand", "soft demand", "demand environment",
                    "subdued", "lower demand", "demand weakness"],
    "supply chain": ["supply chain", "logistic", "shipping", "supply constraint", "delivery delay", "project delay"],
    "forex": ["forex", "currency", "rupee", "exchange rate", "foreign exchange"],
    "one-off": ["one-off", "one off", "one-time", "one time", "exceptional", "non-recurring"],
    # two additions to the brief's five, because they came up in the first batch of real misses
    "execution delay": ["execution progress", "pending clearances", "delays arising", "slower execution"],
    "geopolitical disruption": ["west asia", "conflict", "war ", "sanction"],
}

# ------------------------------------------------------------------ patterns
TRIGGERS = [
    r"\bwe expect\b", r"\bwe are expecting\b", r"\bguidance\b", r"\bguide\b", r"\btargets?\b", r"\btargeting\b",
    r"\bcapex of\b", r"\bcapital expenditure of\b", r"\baim(s|ing)? (to|for)\b", r"\bconfident (of|about|that)\b",
    r"\bon track to\b", r"\bwe (will|should) (achieve|deliver|reach|be able)\b", r"\baspiration(al)?\b",
    r"\bwe (are )?(planning|looking) (to|at|for)\b", r"\bwe anticipate\b", r"\boutlook\b", r"\bwe project\b",
]
TIME = (r"\bFY ?'?\d{2,4}\b|\b20\d{2}\b|\bQ[1-4] ?(FY)? ?'?\d{2}\b|\bH[12] ?(FY)? ?'?\d{2}\b|"
        r"\bnext (\d+ |few |two |three |five )?(years?|quarters?|months?)\b|\bover the next\b|"
        r"\b(this|current|coming|full)[- ](fiscal|financial)?[- ]?(year|quarter)\b|\bfull[- ]year\b|"
        r"\bby (the )?end of\b|\bin the (coming|next) (year|quarter)s?\b")
NUMBER = r"\d[\d,]*(?:\.\d+)?"
VALUE = (rf"({NUMBER})\s*(?:%|per ?cent)?\s*(?:-|to|–|and)\s*({NUMBER})\s*(%|per ?cent|bps|basis points|crore|billion|bn|million|trillion|lakh crore)"
         rf"|({NUMBER})\s*(%|per ?cent|bps|basis points|lakh crore|crore|cr\b|billion|bn|million|trillion|x\b|times)")
SPEAKER = re.compile(r"^\s*([A-Z][A-Za-z.\-' ]{2,45}?):\s", re.M)


def _norm(text: str) -> str:
    text = text.replace("’", "'").replace("–", "-").replace("—", "-").replace(" ", " ")
    return re.sub(r"[ \t]+", " ", text)


def split_sentences(text: str) -> list[str]:
    flat = re.sub(r"\s*\n\s*", " ", _norm(text))
    parts = re.split(r"(?<=[.?!])\s+(?=[A-Z0-9\"'(])", flat)
    return [p.strip() for p in parts if p.strip()]


def classify_metric(sentence: str) -> str:
    s = sentence.lower()
    if re.search(r"capex|capital expenditure|capital outlay|investment of", s):
        return "capex"
    if re.search(r"\bdebt\b|borrowing|leverage|net cash|repay|gearing", s):
        return "debt"
    if re.search(r"margin|ebit|pbdit|profitab", s):
        return "margin"
    if re.search(r"volume|order inflow|order book|units|deal wins|tcv", s):
        return "volume"
    return "growth"


def parse_values(sentence: str) -> list[str]:
    """Numbers with a unit, ignoring years, fiscal-year tokens and quarter labels."""
    s = re.sub(r"\bFY ?'?\d{2,4}\b|\bQ[1-4] ?(FY)? ?'?\d{2,4}\b|\bH[12] ?(FY)? ?'?\d{2,4}\b|\b(19|20)\d{2}\b", " ", sentence)
    out = []
    for m in re.finditer(VALUE, s, flags=re.I):
        if m.group(1):
            out.append(f"{m.group(1)}-{m.group(2)} {m.group(3)}".replace("per cent", "%").replace("percent", "%").replace(" %", "%"))
        else:
            out.append(f"{m.group(4)} {m.group(5)}".replace("per cent", "%").replace("percent", "%").replace(" %", "%"))
    return out


def parse_horizon(sentence: str) -> str:
    m = re.search(TIME, sentence, flags=re.I)
    return m.group(0).strip() if m else ""


def tag_reasons(text: str) -> list[str]:
    t = text.lower()
    return [name for name, kws in REASONS.items() if any(k in t for k in kws)]


def extract_candidates(pages: list[str], company: str, ticker: str, call_date: str, source_title: str,
                       source_url: str) -> list[dict]:
    """Candidate forward statements from the text of a document (one string per page).

    A candidate needs a trigger phrase, a number with a unit, and a time frame. Questions are skipped.
    Speaker labels ("Name:") are kept so a reviewer can drop analyst statements.
    """
    trig = re.compile("|".join(TRIGGERS), re.I)
    tim = re.compile(TIME, re.I)
    out = []
    speaker = ""
    for page_no, page in enumerate(pages, start=1):
        text = _norm(page)
        marks = [(m.start(), m.group(1).strip()) for m in SPEAKER.finditer(text)]
        sentences = split_sentences(text)
        # attribute each sentence to the latest speaker label seen before it on the page
        pos = 0
        for i, sent in enumerate(sentences):
            at = text.find(sent[:40], pos)
            if at >= 0:
                pos = at
                for start, name in marks:
                    if start <= at:
                        speaker = name
            if sent.endswith("?") or len(sent) < 25 or len(sent) > 700:
                continue
            if not (trig.search(sent) and tim.search(sent) and parse_values(sent)):
                continue
            ctx = " ".join(sentences[max(i - 1, 0): i + 2])
            out.append({
                "company": company, "ticker": ticker, "date": call_date, "source": source_title,
                "source_url": source_url, "page": page_no, "speaker": speaker,
                "quote": SPEAKER.sub("", sent).strip(), "passage": SPEAKER.sub("", ctx).strip(),
                "metric": classify_metric(sent), "promised_value": ", ".join(parse_values(sent)[:2]),
                "horizon": parse_horizon(sent),
            })
    return out


# ------------------------------------------------------------------- scoring
def score(direction: str, target: float | tuple[float, float], actual: float, higher_is_better: bool = True) -> str:
    """delivered / partly / missed against a numeric target. 'pending' if actual is missing.

    Rules (fixed, so every record is judged the same way):
      at_least  delivered if actual >= target; partly if actual >= 90% of target; else missed
      at_most   delivered if actual <= target; partly if actual <= 110% of target; else missed
      range     delivered if inside (low, high), or above high when higher is better;
                partly if within 10% of the nearest bound; else missed
      around    delivered within +/-10% of target; partly within +/-25%; else missed
    """
    if actual is None or pd.isna(actual):
        return "pending"
    if direction == "at_least":
        return "delivered" if actual >= target else "partly" if actual >= 0.9 * target else "missed"
    if direction == "at_most":
        return "delivered" if actual <= target else "partly" if actual <= 1.1 * target else "missed"
    if direction == "range":
        lo, hi = target
        if lo <= actual <= hi or (higher_is_better and actual > hi):
            return "delivered"
        bound = lo if actual < lo else hi
        return "partly" if abs(actual - bound) <= 0.10 * abs(bound) else "missed"
    if direction == "around":
        dev = abs(actual - target) / abs(target) if target else float("inf")
        return "delivered" if dev <= 0.10 else "partly" if dev <= 0.25 else "missed"
    raise ValueError(f"unknown direction {direction}")


def recurring_reasons(records: list[dict], min_records: int = 2) -> dict[str, list[str]]:
    """Stated reasons given for missed or partly-delivered records in at least `min_records` different
    calls (different dates). Returns {reason: [dates]}."""
    seen: dict[str, set[str]] = {}
    for r in records:
        if r.get("status") in ("missed", "partly"):
            for reason in r.get("stated_reason_tags", []) or []:
                seen.setdefault(reason, set()).add(str(r.get("date")))
    return {k: sorted(v) for k, v in seen.items() if len(v) >= min_records}


def summarize(records: list[dict]) -> dict:
    scored = [r for r in records if r.get("status") in ("delivered", "partly", "missed")]
    out = {"total": len(records), "scored": len(scored),
           **{s: sum(r.get("status") == s for r in records) for s in STATUSES}}
    out["hit_rate"] = (out["delivered"] / len(scored)) if scored else float("nan")
    return out


# ---------------------------------------------------------------- validation
REQUIRED = ["company", "date", "source_url", "quote", "passage", "metric", "promised_value", "horizon",
            "later_actual", "status", "stated_reason", "page", "reviewed_by"]


def validate_record(r: dict) -> list[str]:
    """Problems with one shipped record; an empty list means it is fit to show."""
    p = [f"missing {k}" for k in REQUIRED if k not in r]
    if p:
        return p
    if not str(r["source_url"]).startswith("http"):
        p.append("source_url must be a link")
    if not r["quote"].strip():
        p.append("empty quote")
    elif _norm(r["quote"]).strip() not in _norm(r["passage"]):
        p.append("quote is not inside the stored source passage")
    if r["metric"] not in METRICS:
        p.append(f"metric must be one of {METRICS}")
    if r["status"] not in STATUSES:
        p.append(f"status must be one of {STATUSES}")
    if r["status"] != "pending" and (r["later_actual"] in (None, "") or not r.get("actual_source")):
        p.append("scored records need later_actual and actual_source")
    if not str(r["reviewed_by"]).strip():
        p.append("not reviewed")
    return p


def load_guidance(ticker: str, directory: Path | None = None) -> dict | None:
    p = Path(directory or GUIDANCE_DIR) / f"{ticker.upper()}.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf8"))
