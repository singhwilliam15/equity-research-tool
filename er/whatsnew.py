"""Which filings should exist by now but are not saved yet. Fiscal year n ends on 31 March n (Indian companies)."""
from __future__ import annotations
from datetime import date

# SEBI listing rules: quarterly results within 45 days of quarter end, Q4 and the full year within 60 days.
QUARTER_DUE = {1: (8, 14), 2: (11, 14), 3: (2, 14), 4: (5, 30)}      # (month, day) the results are due
ANNUAL_REPORT_AFTER = (8, 31)                                         # annual reports go out ahead of the AGM, normally by August


def quarter_due_date(fy: int, q: int) -> date:
    """FY n runs April n-1 to March n: Q1 and Q2 results fall due in calendar year n-1, Q3 and Q4 in year n."""
    m, d = QUARTER_DUE[q]
    return date(fy - 1 if q in (1, 2) else fy, m, d)


def due_quarters(today: date, count: int = 8) -> list[tuple[int, int]]:
    """The last `count` (fy, q) pairs whose results should have been filed by `today`, oldest first."""
    out = []
    for fy in range(today.year - 4, today.year + 2):
        for q in (1, 2, 3, 4):
            if quarter_due_date(fy, q) <= today:
                out.append((fy, q))
    return out[-count:]


def due_annual_years(today: date, count: int = 5) -> list[int]:
    out = [fy for fy in range(today.year - 8, today.year + 1)
           if date(fy, *ANNUAL_REPORT_AFTER) <= today]
    return out[-count:]


def missing(today: date, have_annual: set[int], have_quarters: set[tuple[int, int]],
            annual_count: int = 5, quarter_count: int = 8) -> dict:
    return {"annual": [y for y in due_annual_years(today, annual_count) if y not in have_annual],
            "quarters": [fq for fq in due_quarters(today, quarter_count) if fq not in have_quarters]}
