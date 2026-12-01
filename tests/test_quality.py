"""Shipped quality data checks (offline)."""
import pandas as pd

from er import quality




def test_shipped_reliance_items_validate_and_promoter_row_is_sourced():
    items = quality.load_items("RELIANCE.NS")
    assert {i["type"] for i in items} == set(quality.ITEM_TYPES)
    assert all(quality.validate_item(i) == [] for i in items)
    sh = quality.load_shareholding("RELIANCE.NS")
    last = sh.iloc[-1]
    assert last["promoter_pct"] == 49.11 and pd.isna(last["pledged_pct_of_promoter"])   # pledge not stated, left blank
    assert str(last["source_url"]).startswith("http")
