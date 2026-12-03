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
