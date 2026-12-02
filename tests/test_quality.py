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


def test_shipped_tata_steel_and_sun_items_validate_and_promoter_rows_are_sourced():
    for ticker, promoter in (("TATASTEEL.NS", 33.19), ("SUNPHARMA.NS", 54.5)):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
        last = quality.load_shareholding(ticker).iloc[-1]
        assert last["promoter_pct"] == promoter and pd.isna(last["pledged_pct_of_promoter"]), ticker
        assert str(last["source_url"]).startswith("http")


def test_shipped_britannia_and_ntpc_items_validate_and_missing_data_stays_blank():
    for ticker in ("BRITANNIA.NS", "NTPC.NS"):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
    last = quality.load_shareholding("NTPC.NS").iloc[-1]
    assert last["promoter_pct"] == 51.1 and pd.isna(last["pledged_pct_of_promoter"])
    assert quality.load_shareholding("BRITANNIA.NS") is None       # the report prints no promoter table: left blank


def test_shipped_asian_paints_and_hdfc_bank_items_validate():
    for ticker in ("ASIANPAINT.NS", "HDFCBANK.NS"):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
    assert quality.load_shareholding("ASIANPAINT.NS").iloc[-1]["promoter_pct"] == 52.63
    assert quality.load_shareholding("HDFCBANK.NS") is None       # no promoter holding stated: left blank


def test_shipped_tcs_lt_and_titan_items_validate():
    for ticker in ("TCS.NS", "LT.NS", "TITAN.NS"):
        items = quality.load_items(ticker)
        assert {i["type"] for i in items} == set(quality.ITEM_TYPES), ticker
        assert all(quality.validate_item(i) == [] for i in items), ticker
    promoter = lambda t: quality.load_shareholding(t).iloc[-1]["promoter_pct"]
    assert promoter("TCS.NS") == 71.77
    assert promoter("TITAN.NS") == 48.72                           # 27.88 (TIDCO) + 20.84 (Tata Sons)
    assert promoter("LT.NS") == 0.0                                # the report states the promoter holding is Nil
