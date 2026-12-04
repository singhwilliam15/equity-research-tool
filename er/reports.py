"""Reports pipeline, part 1: find links, keep a manifest, locate statement pages in a PDF, read XBRL result files.

Runs on William's computer through Claude Code; the public app never calls it. Nothing here estimates a figure."""
from __future__ import annotations
import csv
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOX = ROOT / "data" / "inbox"
USER_AGENT = "equity-research-tool/0.1 (educational project; contact via the GitHub repository)"
MIN_SECONDS_BETWEEN_REQUESTS = 3.0


# --------------------------------------------------------------------- inbox file names
AR_NAME = re.compile(r"^(?P<ticker>[A-Z0-9&\-\.]+)_AR_FY(?P<fy>\d{4})\.pdf$", re.I)
XBRL_NAME = re.compile(r"^(?P<ticker>[A-Z0-9&\-\.]+)_Q(?P<q>[1-4])FY(?P<fy>\d{4})\.xml$", re.I)


def ar_path(ticker: str, fy: int, inbox: Path | None = None) -> Path:
    return Path(inbox or INBOX) / f"{ticker.upper()}_AR_FY{fy}.pdf"


def inbox_files(ticker: str, inbox: Path | None = None) -> dict:
    """What is in the inbox for a ticker: {'annual': {fy: path}, 'quarters': {(fy, q): path}}."""
    out = {"annual": {}, "quarters": {}}
    for p in sorted(Path(inbox or INBOX).glob("*")):
        m = AR_NAME.match(p.name)
        if m and m["ticker"].upper() == ticker.upper():
            out["annual"][int(m["fy"])] = p
        m = XBRL_NAME.match(p.name)
        if m and m["ticker"].upper() == ticker.upper():
            out["quarters"][(int(m["fy"]), int(m["q"]))] = p
    return out


# --------------------------------------------------------------------- finding links
def find_report_links(html: str, base_url: str, years: list[int]) -> dict:
    """{fy: absolute pdf url} for the requested fiscal years, from the links on an investor-relations page.

    A link matches a year when its text or address names it as FY2019, FY 2019, 2018-19, 2018-2019 or 2019 and it points at
    a PDF. Fiscal year 2019 is the year to 31 March 2019. A year with no match is left out (the caller says so)."""
    from urllib.parse import urljoin
    links = []
    for m in re.finditer(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        href, text = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        if ".pdf" in href.lower():
            links.append((urljoin(base_url, href), (text + " " + href).lower()))
    found = {}
    for y in years:
        short = str(y)[2:]
        patterns = [rf"fy\s*-?{y}\b", rf"\b{y - 1}\s*-\s*{y}\b", rf"\b{y - 1}\s*-\s*{short}\b", rf"fy\s*-?{short}\b"]
        for pat in patterns:                                        # most specific label first
            hit = [u for u, t in links if re.search(pat, t)]
            if hit:
                found[y] = hit[0]
                break
    return found


# --------------------------------------------------------------------- manifest
MANIFEST_COLUMNS = ["file", "url", "bytes", "sha256", "downloaded"]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Manifest:
    """data/inbox/manifest.csv: file, url, size, SHA-256 and download date of everything fetched automatically."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path or INBOX / "manifest.csv")
        self.rows: list[dict] = []
        if self.path.exists():
            with open(self.path, newline="", encoding="utf8") as f:
                self.rows = list(csv.DictReader(f))

    def has_hash(self, sha: str) -> bool:
        return any(r["sha256"] == sha for r in self.rows)

    def add(self, file: str, url: str, content: bytes, today: str) -> bool:
        """Record a download. False (and nothing recorded) if a file with the same hash is already listed."""
        sha = sha256_bytes(content)
        if self.has_hash(sha):
            return False
        self.rows.append({"file": file, "url": url, "bytes": str(len(content)), "sha256": sha, "downloaded": today})
        return True

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", newline="", encoding="utf8") as f:
            w = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS)
            w.writeheader()
            w.writerows(self.rows)


# --------------------------------------------------------------------- locating statements in a PDF
HEADINGS = {
    "balance_sheet": [r"consolidated\s+balance\s+sheet"],
    "profit_and_loss": [r"consolidated\s+statement\s+of\s+profit\s+and\s+loss", r"consolidated\s+profit\s+and\s+loss"],
    "cash_flow": [r"consolidated\s+(statement\s+of\s+)?cash\s+flows?"],
}


def _numbers(text: str) -> int:
    return len(re.findall(r"\b\d[\d,]*\.?\d*\b", text))


def find_statement_pages(pages: list[str]) -> dict:
    """{statement: 1-based page number} for the consolidated balance sheet, profit and loss and cash-flow pages.

    A page counts when it carries the heading AND is mostly numbers (a table of contents or an auditor's report that
    only names the statement has far fewer). Among those, the page with the most numbers wins. Missing: None."""
    out = {}
    for name, pats in HEADINGS.items():
        best, best_n = None, 0
        for i, txt in enumerate(pages, start=1):
            low = re.sub(r"\s+", " ", txt.lower())
            if any(re.search(p, low) for p in pats):
                n = _numbers(txt)
                if n >= 25 and n > best_n:
                    best, best_n = i, n
        out[name] = best
    return out


def read_pdf_pages(path: Path) -> list[str]:
    from pypdf import PdfReader
    return [(p.extract_text() or "") for p in PdfReader(str(path)).pages]


# --------------------------------------------------------------------- XBRL
# Standard Ind AS element names (in-capmkt taxonomy) as used in results filings; the element name is kept as the
# citation. Verify against the first real file: a name that does not appear simply maps nothing.
XBRL_TAGS = {
    "RevenueFromOperations": "revenue",
    "ProfitLossForPeriod": "net_income",
    "ProfitBeforeTax": "pretax_income",
    "TaxExpense": "tax",
    "FinanceCosts": "interest",
    "DepreciationDepletionAndAmortisationExpense": "depreciation",
}


def parse_xbrl(content: bytes) -> list[dict]:
    """Every numeric fact in an XBRL instance: [{tag, value, context, start, end}] (tag without its namespace)."""
    from lxml import etree
    root = etree.fromstring(content)
    ctx = {}
    for c in root.iter():
        if isinstance(c.tag, str) and c.tag.endswith("}context"):
            s = next((e.text for e in c.iter() if isinstance(e.tag, str) and e.tag.endswith("}startDate")), None)
            e_ = next((e.text for e in c.iter() if isinstance(e.tag, str) and (e.tag.endswith("}endDate") or e.tag.endswith("}instant"))), None)
            ctx[c.get("id")] = (s, e_)
    facts = []
    for el in root.iter():
        if not isinstance(el.tag, str) or el.get("contextRef") is None or el.text is None:
            continue
        try:
            val = float(el.text.replace(",", ""))
        except ValueError:
            continue
        s, e_ = ctx.get(el.get("contextRef"), (None, None))
        facts.append({"tag": el.tag.split("}")[-1], "value": val, "context": el.get("contextRef"), "start": s, "end": e_})
    return facts


def map_facts(facts: list[dict], tags: dict | None = None) -> dict:
    """{schema column: {'value', 'tag', 'start', 'end'}} using the facts of the quarter itself: among the contexts of a
    tag, the one that ends last and, for equal end dates, the shortest duration (a quarter, not year-to-date)."""
    from datetime import date
    tags = tags or XBRL_TAGS

    def days(f):
        try:
            return (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days
        except (TypeError, ValueError):
            return 10 ** 6
    out = {}
    for tag, col in tags.items():
        cand = [f for f in facts if f["tag"] == tag]
        if not cand:
            continue
        last_end = max((f["end"] or "") for f in cand)
        pick = min((f for f in cand if (f["end"] or "") == last_end), key=days)
        out[col] = {"value": pick["value"], "tag": tag, "start": pick["start"], "end": pick["end"]}
    return out
