"""Show the reviewed figures and the check results; copy them into data/history/<TICKER>.csv only if you type yes.
Usage: python scripts/approve_history.py TITAN.NS"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import historycheck


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print(__doc__)
        return 2
    t = argv[0].upper()
    review = historycheck.load_review(t)
    if review.empty:
        print(f"Nothing to approve: data/history/review/{t}.csv is empty or missing.")
        return 1
    pd.set_option("display.width", 200, "display.max_columns", 30)
    print(historycheck.wide_from_review(review).to_string())
    problems = historycheck.run_checks(review)
    print(f"\n{len(problems)} check problem(s)." + ("" if not problems else "\n  - " + "\n  - ".join(problems)))
    ans = input("\nType yes to copy these into data/history and commit (anything else changes nothing): ")
    if historycheck.approve(t, ans, commit=True):
        print("Approved and committed.")
        return 0
    print("Nothing changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
