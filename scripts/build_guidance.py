"""Offline step 2 of the guidance tracker: merge reviewed decisions into the shipped JSON.

    python scripts/build_guidance.py LT.NS

Reads data/guidance/candidates/<ticker>.json (from extract_guidance.py) and
data/guidance/review/<ticker>.json (a person's keep/drop decisions and scoring inputs), scores each kept
record with er.guidance.score where a numeric actual is given, validates it, and writes
data/guidance/<ticker>.json. Fails loudly if any record does not validate.
"""
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import guidance

ROOT = Path(__file__).resolve().parent.parent / "data" / "guidance"
REVIEWER = "Claude, first-pass review of extracted candidates (owner check pending)"
APPROVED = "Claude, first-pass review; read against the transcript and approved by the owner"


def extra_candidates(ticker: str, specs: list) -> dict:
    """Management statements the pattern matcher missed, added by the reviewer in review/<ticker>.json.

    Each spec names the saved transcript (call date), the page and two anchors; the quote and a passage of about
    200 characters either side are cut from that PDF page, never retyped.
    """
    import re
    from pypdf import PdfReader
    out = {}
    for sp in specs:
        pdf = ROOT / "raw" / f"{ticker}_{sp['date']}.pdf"
        text = re.sub(r"\s+", " ", PdfReader(pdf).pages[sp["page"] - 1].extract_text() or "")
        a = text.index(sp["start"])
        b = text.index(sp["end"], a) + len(sp["end"])
        c = {k: sp[k] for k in ["id", "company", "ticker", "date", "source", "source_url", "page", "speaker", "metric",
                                "promised_value", "horizon"]}
        c.update(quote=text[a:b], passage=text[max(0, a - 200): b + 200])
        out[c["id"]] = c
    return out


def main(ticker: str) -> None:
    cands = {c["id"]: c for c in json.loads((ROOT / "candidates" / f"{ticker}.json").read_text(encoding="utf8"))}
    review = json.loads((ROOT / "review" / f"{ticker}.json").read_text(encoding="utf8"))
    sources = review.get("actual_sources", {})
    cands.update(extra_candidates(ticker, review.get("extra_candidates", [])))
    records = []
    for cid, d in review["decisions"].items():
        c = cands[cid]
        r = {k: c[k] for k in ["id", "company", "ticker", "date", "source", "source_url", "page", "quote",
                               "passage", "metric", "promised_value", "horizon"]}
        r["speaker"] = c.get("speaker", "")
        r.update({k: d.get(k) for k in ["direction", "target", "unit"]})
        if d.get("horizon"):              # reviewer corrects the first-match horizon where it is wrong
            r["horizon"] = d["horizon"]
        src = sources.get(d.get("actual_source_key", ""), {})
        r["actual_numeric"] = d.get("actual_numeric")
        r["later_actual"] = d.get("later_actual", "")
        r["actual_source"] = src.get("name", "")
        r["actual_source_url"] = src.get("url", "")
        r["actual_page"] = d.get("actual_page")
        r["stated_reason"] = d.get("stated_reason", "")
        r["stated_reason_tags"] = d.get("stated_reason_tags", [])
        r["note"] = d.get("note", "")
        if d.get("actual_numeric") is not None and d.get("direction"):
            tgt = tuple(d["target"]) if isinstance(d["target"], list) else d["target"]
            r["status"] = guidance.score(d["direction"], tgt, d["actual_numeric"])
            r["scoring_basis"] = "computed by er.guidance.score from the numbers above"
        else:
            r["status"] = d.get("status", "pending")
            r["scoring_basis"] = d.get("scoring_basis", "")
        r["reviewed_by"] = APPROVED if review.get("owner_checked") else REVIEWER
        records.append(r)
    problems = {r["id"]: guidance.validate_record(r) for r in records if guidance.validate_record(r)}
    if problems:
        raise SystemExit(f"validation failed: {problems}")
    meta = {"ticker": ticker, "company": records[0]["company"], "built": date.today().isoformat(),
            "owner_checked": bool(review.get("owner_checked", False)),      # only the owner sets this, in the review file
            "method": "Pattern-matched forward statements (trigger phrase + number + time frame) from official "
                      "transcripts, then reviewed by hand. Scoring rules are in er/guidance.py.",
            "sources_reviewed": sorted({(r["source"], r["date"]) for r in records}) and
                                [{"source": s, "date": d_} for s, d_ in sorted({(r["source"], r["date"]) for r in records})]}
    (ROOT / f"{ticker}.json").write_text(json.dumps({"meta": meta, "records": records}, indent=1, ensure_ascii=False),
                                         encoding="utf8")
    print(f"wrote {len(records)} records for {ticker}: " + str(guidance.summarize(records)))


if __name__ == "__main__":
    main(sys.argv[1].upper())
