"""Refresh the live indicators in data/snapshots/macro/macro.csv. Hand-entered rows are kept.
Run: python scripts/make_macro_snapshots.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from er import macro

for key, status in macro.refresh_snapshot().items():
    print(f"{key:14s} {status}")
