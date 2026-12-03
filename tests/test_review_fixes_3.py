"""Third review: full-app bug fixes and the valuation summary. Expected numbers are worked out by hand."""
import time

import numpy as np
import pandas as pd
import pytest
from pathlib import Path

from er import data as _data, fetch, valuation as v

APP = str(Path(__file__).resolve().parent.parent / "app.py")


# ------------------------------------------------------------ A7: tests never touch the network
def test_network_is_blocked_and_fails_fast():
    t0 = time.time()
    with pytest.raises(Exception):
        fetch.fetch_macro_series("fred", "INDIRLTLT01STM")
    with pytest.raises(Exception):
        _data.fetch_live("TCS.NS")
    q = fetch.latest_price("TCS.NS")                                   # falls through every Yahoo source to the snapshot
    assert q.kind == "snapshot" and q.price > 0
    assert time.time() - t0 < 2.0


# ------------------------------------------------------------ A1: edits flow into the DCF
from er import valuation_ui as vu
from streamlit.testing.v1 import AppTest


def test_next_value_follows_the_default_until_the_user_edits():
    assert vu.next_value(10.4, 10.4, 9.8) == (9.8, False)
    assert vu.next_value(11.0, 10.4, 9.8) == (11.0, True)
    assert vu.next_value(9.8, 9.8, 9.8) == (9.8, False)


def _open(ticker):
    at = AppTest.from_file(APP, default_timeout=180).run()
    sel = at.sidebar.selectbox[0]
    sel.select(next(o for o in sel.options if f"({ticker})" in o)).run()
    assert not at.exception
    return at


def _wacc_metric(at):
    m = next(x for x in at.metric if x.label.startswith("WACC"))
    return float(m.value.strip("%"))


def test_changing_beta_changes_the_base_discount_rate_input():
    at = _open("TCS.NS")
    before = at.number_input(key="TCS.NS_Base_r").value
    assert abs(before - _wacc_metric(at)) < 0.06
    at.number_input(key="TCS.NS_beta").set_value(1.9).run()
    assert not at.exception
    after = at.number_input(key="TCS.NS_Base_r").value
    assert after > before + 0.5                                         # a higher beta raises the WACC and the DCF follows
    assert abs(after - _wacc_metric(at)) < 0.06
    assert at.number_input(key="TCS.NS_Bear_r").value == pytest.approx(after, abs=0.01)    # every case starts from the same WACC


def test_an_edited_box_keeps_the_user_value_and_says_the_default_moved():
    at = _open("TCS.NS")
    at.number_input(key="TCS.NS_Base_r").set_value(15.0).run()
    at.number_input(key="TCS.NS_beta").set_value(1.9).run()
    assert at.number_input(key="TCS.NS_Base_r").value == 15.0
    assert any("default is now" in c.value and "you entered 15" in c.value for c in at.caption)
