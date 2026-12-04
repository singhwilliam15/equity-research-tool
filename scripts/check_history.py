"""Run the checks on data/history/review/<TICKER>.csv and print every failure. Never changes a figure.
Usage: python scripts/check_history.py TITAN.NS"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import historycheck


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print(__doc__)
        return 2
    t = argv[0].upper()
    review = historycheck.load_review(t)
    problems = historycheck.run_checks(review)
    print(f"{t}: {len(review)} figures in the review file.")
    if problems:
        print(f"{len(problems)} problem(s):")
        for p in problems:
            print("  - " + p)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
