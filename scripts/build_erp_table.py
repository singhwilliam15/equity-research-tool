"""Build data/erp/damodaran_erp.csv from Damodaran's public country risk premium workbook.

    python scripts/build_erp_table.py

Source: Aswath Damodaran, "Country Default Spreads and Risk Premiums" (NYU Stern), a public dataset he updates
each January and July. The workbook is downloaded to data/erp/raw/ctryprem.xlsx (git-ignored) if missing.
Output rows: the mature-market premium, every country, each region (GDP-weighted using his GDP weights) and a
global GDP-weighted average. Re-run after each update and commit the CSV.
"""
import re
import sys
import warnings
from pathlib import Path

import pandas as pd
import requests

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "erp" / "raw" / "ctryprem.xlsx"
OUT = ROOT / "data" / "erp" / "damodaran_erp.csv"
URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/ctryprem.xlsx"
PAGE = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ctryprem.html"
UA = {"User-Agent": "equity-research-app (educational project)"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def main() -> None:
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(URL, headers=UA, timeout=60)
        r.raise_for_status()
        RAW.write_bytes(r.content)
        modified = r.headers.get("last-modified", "")
    else:
        modified = ""
    sheet = pd.read_excel(RAW, sheet_name="ERPs by country", header=None)
    update = str(sheet.iloc[1, 1])[:10]                                   # "Date of update"
    mature = float(sheet.iloc[2, 4])                                      # mature equity market premium
    h = sheet.index[sheet.iloc[:, 0].astype(str).str.strip() == "Country"][0]
    c = sheet.iloc[h + 1:, :6].copy()
    c.columns = ["country", "region", "rating", "default_spread", "total_erp", "crp"]
    c = c[pd.to_numeric(c["total_erp"], errors="coerce").notna() & c["region"].apply(lambda v: isinstance(v, str))]
    c = c.drop_duplicates("country")                                      # the sheet repeats a few countries
    for col in ("default_spread", "total_erp", "crp"):
        c[col] = pd.to_numeric(c[col])
    w = pd.read_excel(RAW, sheet_name="Regional Weighted Averages")[["Country", "GDP (in millions) in 2024"]]
    w = w.drop_duplicates("Country").rename(columns={"Country": "country", "GDP (in millions) in 2024": "gdp"})
    c = c.merge(w, on="country", how="left")
    src = (f"Damodaran, Country Default Spreads and Risk Premiums, update of {update} (NYU Stern); "
           f"mature-market premium {mature:.2%}" + (f"; file last modified {modified}" if modified else ""))
    rows = [dict(key="mature_market", label="Mature market", kind="mature", total_erp=mature, crp=0.0, default_spread=0.0)]
    for _, r in c.iterrows():
        rows.append(dict(key=slug(r["country"]), label=r["country"], kind="country", total_erp=r["total_erp"],
                         crp=r["crp"], default_spread=r["default_spread"]))
    g = c.dropna(subset=["gdp"])
    for region, d in g.groupby("region"):
        rows.append(dict(key="region_" + slug(region), label=f"{region} (GDP-weighted)", kind="region",
                         total_erp=(d.total_erp * d.gdp).sum() / d.gdp.sum(), crp=(d.crp * d.gdp).sum() / d.gdp.sum(),
                         default_spread=(d.default_spread * d.gdp).sum() / d.gdp.sum()))
    rows.append(dict(key="global", label="Global (GDP-weighted)", kind="region",
                     total_erp=(g.total_erp * g.gdp).sum() / g.gdp.sum(), crp=(g.crp * g.gdp).sum() / g.gdp.sum(),
                     default_spread=(g.default_spread * g.gdp).sum() / g.gdp.sum()))
    out = pd.DataFrame(rows)
    out["source"], out["source_url"], out["as_of"] = src, PAGE, update
    out.to_csv(OUT, index=False)
    print(f"wrote {len(out)} rows to {OUT}; mature {mature:.4f}; India {out.loc[out.key == 'india', 'total_erp'].iloc[0]:.4f}; "
          f"global {out.loc[out.key == 'global', 'total_erp'].iloc[0]:.4f}")


if __name__ == "__main__":
    sys.exit(main())
