"""Monthly price and volume benchmarks from CERC's short-term market reports, FY2025-26.

    python scripts/data_preparation/prepare_cerc_short_term_market.py --import-from <folder>

CERC's Market Monitoring Cell publishes a monthly "Report on Short-term
Transactions of Electricity in India" with an Excel version
(https://www.cercind.gov.in/report_MM-2025.html and report_MM-2026.html). The
folder must hold the twelve workbooks for April 2025 to March 2026, named
``YYYY-MM.xlsx``. Writes, one row per month,

    data/source/cerc_short_term_market_fy2025_26/cerc_short_term_market_monthly_fy2025_26.csv

with prices in INR/MWh and volumes in GWh:

- ``trader_*``: sale price of electricity sold through trading licensees
  (bilateral, all India; Tables 3 and 4): weighted average, round the clock
  (RTC), peak and off-peak contracts;
- ``iex_dam``, ``iex_gdam``, ``iex_rtm``, ``iex_tam``: IEX weighted average
  price of the day-ahead, green day-ahead, real-time and term-ahead markets
  (Tables 5, 6, 8, 10);
- ``dsm_mean``, ``dsm_max``: all-India deviation settlement (DSM) charges, the
  mean and the maximum of the daily averages (Table 42);
- ``tn_*``: Tamil Nadu's short-term volumes (Table 41): bilateral sale and
  purchase, power-exchange sale and purchase (DAM + GDAM + HPDAM + RTM), net.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "source" / "cerc_short_term_market_fy2025_26" / "cerc_short_term_market_monthly_fy2025_26.csv"
MONTHS = pd.period_range("2025-04", "2026-03", freq="M")


def _table_rows(sheet: pd.DataFrame, number: str) -> pd.DataFrame:
    """Rows of one table (``Table-<number>:``) in the sheet that holds Tables 3 to 26."""
    titles = sheet[0].astype(str).str.match(r"^Table-\d+")
    starts = sheet.index[titles]
    first = sheet.index[sheet[0].astype(str).str.startswith(f"Table-{number}:")]
    if first.empty:
        raise ValueError(f"Table-{number} not found")
    begin = first[0]
    end = next((s for s in starts if s > begin), len(sheet))
    return sheet.loc[begin + 1:end - 1]


def _value(rows: pd.DataFrame, label: str, column: int) -> float:
    """The value in ``column`` of the row labelled ``label`` (alternatives separated by "|")."""
    names = rows[1].astype(str).str.strip().str.upper()
    match = rows[names.isin([option.upper() for option in label.split("|")])]
    if match.empty:
        raise ValueError(f"No row {label!r}")
    return float(match.iloc[0, column])


def _sheet(book: pd.ExcelFile, name: str) -> pd.DataFrame:
    """A sheet by name, ignoring spaces, hyphens and case (the workbooks spell them differently)."""
    key = lambda text: "".join(ch for ch in text.lower() if ch.isalnum())
    matches = [sheet for sheet in book.sheet_names if key(sheet) == key(name)]
    if len(matches) != 1:
        raise ValueError(f"Sheet {name!r} not found (or not unique) in {book.sheet_names}")
    return book.parse(matches[0], header=None)


def read_month(path: Path) -> dict:
    book = pd.ExcelFile(path)
    prices = _sheet(book, "Table-3 to 26")
    row = {
        "trader_weighted": _value(_table_rows(prices, "3"), "Weighted Average", 2),
        "trader_rtc": _value(_table_rows(prices, "4"), "RTC", 2),
        "trader_peak": _value(_table_rows(prices, "4"), "PEAK", 2),
        # "Other than Peak" from November 2025
        "trader_off_peak": _value(_table_rows(prices, "4"), "OFF PEAK|Other than Peak", 2),
        "iex_dam": _value(_table_rows(prices, "5"), "Weighted Average", 2),
        "iex_gdam": _value(_table_rows(prices, "6"), "Weighted Average", 2),
        "iex_rtm": _value(_table_rows(prices, "8"), "Weighted Average", 2),
    }
    tam = _table_rows(prices, "10")
    total = tam[tam[1].astype(str).str.strip().str.upper().eq("TOTAL") | tam[0].astype(str).str.strip().str.upper().eq("TOTAL")]
    row["iex_tam"] = float(total.iloc[0, 3]) if not total.empty else float("nan")
    row = {key: value * 1000.0 for key, value in row.items()}  # Rs/kWh -> INR/MWh
    dsm = _sheet(book, "Table 42")
    days = dsm[pd.to_datetime(dsm[0], errors="coerce", format="mixed").notna()]
    daily = pd.to_numeric(days[4], errors="coerce")
    row["dsm_mean"] = float(daily.mean()) * 1000.0
    row["dsm_max"] = float(pd.to_numeric(days[3], errors="coerce").max()) * 1000.0
    entities = _sheet(book, "Table 41")
    tn = entities[entities[0].astype(str).str.strip().eq("Tamil Nadu")]
    if len(tn) != 1:
        raise ValueError(f"{path.name}: expected one Tamil Nadu row in Table 41, found {len(tn)}")
    values = tn.iloc[0, 1:8].astype(float).to_numpy()
    row.update({"tn_bilateral_sale_gwh": values[0], "tn_bilateral_purchase_gwh": values[1],
                "tn_exchange_sale_gwh": values[3], "tn_exchange_purchase_gwh": values[4],
                "tn_net_purchase_gwh": values[6]})
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--import-from", type=Path, required=True, help="folder with YYYY-MM.xlsx workbooks")
    args = parser.parse_args()
    rows = []
    for month in MONTHS:
        path = args.import_from / f"{month}.xlsx"
        if not path.exists():
            raise FileNotFoundError(path)
        rows.append({"month": str(month), **read_month(path)})
    table = pd.DataFrame(rows)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    table.round(2).to_csv(OUTPUT, index=False, lineterminator="\n")
    print(table.round(0).to_string(index=False))


if __name__ == "__main__":
    main()
