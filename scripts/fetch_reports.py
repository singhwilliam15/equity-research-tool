"""Download annual-report PDFs into data/inbox/ for a ticker, ONLY from sources marked automation_allowed in data/ir_pages.json
(which follows docs/SOURCES.md). For every other source it prints where William should download by hand.

Usage: python scripts/fetch_reports.py TITAN.NS --years 2017,2019,2021,2022   (or --years 2016-2022)
Politeness: one request every 3 seconds, a clear User-Agent, no logins, no workarounds. A blocked request stops the run."""
import argparse
import json
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import reports


def parse_years(text: str) -> list[int]:
    if "-" in text:
        a, b = text.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in text.split(",")]


def load_registry(path: Path | None = None) -> dict:
    p = Path(path or reports.ROOT / "data" / "ir_pages.json")
    return json.loads(p.read_text(encoding="utf8"))["companies"]


def plan(ticker: str, years: list[int], registry: dict, inbox: Path | None = None) -> dict:
    """What would happen, without any network: {'allowed': bool, 'have': [years], 'to_fetch': [years], 'page': url|None}."""
    e = registry.get(ticker.upper(), {})
    have = reports.inbox_files(ticker, inbox)["annual"]
    todo = [y for y in years if y not in have]
    return {"allowed": bool(e.get("automation_allowed")), "have": [y for y in years if y in have], "to_fetch": todo,
            "page": e.get("ir_annual_reports_url")}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": reports.USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--years", default="2016-2022")
    a = ap.parse_args(argv)
    t = a.ticker.upper()
    years = parse_years(a.years)
    pl = plan(t, years, load_registry())
    if pl["have"]:
        print(f"Already in the inbox: {', '.join(f'FY{y}' for y in pl['have'])}")
    if not pl["to_fetch"]:
        print("Nothing to fetch.")
        return 0
    if not pl["allowed"]:
        print(f"Automatic download is NOT allowed for {t} (see docs/SOURCES.md). Download these by hand")
        print(f"from {pl['page'] or 'the company investor-relations page'} and save each as data/inbox/{t}_AR_FY<year>.pdf:")
        for y in pl["to_fetch"]:
            print(f"  FY{y}: save as data/inbox/{t}_AR_FY{y}.pdf")
        return 0
    manifest = reports.Manifest()
    html = get(pl["page"]).decode("utf8", "ignore")
    links = reports.find_report_links(html, pl["page"], pl["to_fetch"])
    for y in pl["to_fetch"]:
        if y not in links:
            print(f"FY{y}: not found on the page. Download by hand from {pl['page']}")
            continue
        time.sleep(reports.MIN_SECONDS_BETWEEN_REQUESTS)
        data = get(links[y])
        dest = reports.ar_path(t, y)
        if not manifest.add(dest.name, links[y], data, date.today().isoformat()):
            print(f"FY{y}: same file already in the manifest, skipped")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"FY{y}: saved {dest.name} ({len(data):,} bytes) from {links[y]}")
    manifest.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
