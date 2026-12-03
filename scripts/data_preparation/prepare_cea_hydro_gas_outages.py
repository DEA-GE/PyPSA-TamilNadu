"""Daily capacity under outage of Tamil Nadu's hydro and gas stations, FY2025-26, from CEA's daily generation report.

    uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_cea_hydro_gas_outages.py [--download]

The Central Electricity Authority publishes a Daily Generation Report on the
National Power Portal. Its Sub-Report 2 ("Region wise, state wise, sector
wise, type wise, station wise, unit wise generation report",
``https://npp.gov.in/public-reports/cea/daily/dgr/<DD-MM-YYYY>/dgr2-<YYYY-MM-DD>.pdf``)
lists every monitored station with its capacity, the day's programmed and
actual generation, the generation since 1 April and the capacity under
outage (MW). Coal and nuclear units also get a row each with the outage
reason; hydro and gas stations only have the station row, so the capacity
under outage has no reason and no planned/forced split.

``--download`` fetches the 365 reports of FY2025-26 into
``data/source/cea_dgr_fy2025_26/pdf/`` (gitignored); reports already there are
kept. The Tamil Nadu hydro (``TYPE:HYDRO``) and gas (``TYPE:THER (GT)``)
station rows are written to
``data/model_inputs/tn_hydro_gas_station_outages_FY2025_26.csv``: one row per
report date and station with ``type``, ``station``, ``capacity_mw``,
``generation_mu`` (the day's actual) and ``outage_mw``.

The report is the source of NITI ICED's hydro forced-outage dashboard. NITI
splits the hydro outages by reason (technical, reserve shutdown / low
schedule, no demand, raw water unavailability), but only up to July 2019.

pypdf is not in requirements.txt, hence the ``uv run --with pypdf`` call.
"""

from __future__ import annotations

import argparse
import logging
import re
import time
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "source" / "cea_dgr_fy2025_26"
PDF_DIR = SOURCE / "pdf"
OUTPUT = ROOT / "data" / "model_inputs" / "tn_hydro_gas_station_outages_FY2025_26.csv"
URL = "https://npp.gov.in/public-reports/cea/daily/dgr/{d:%d-%m-%Y}/dgr2-{d:%Y-%m-%d}.pdf"
DAYS = pd.date_range("2025-04-01", "2026-03-31", freq="D")
TYPES = {"TYPE:HYDRO": "hydro", "TYPE:THER (GT)": "gas"}
NUMBER = r"(-?\d+\.\d+)"
# Station row: name, monitored capacity, today's programme and actual, programme
# and actual since 1 April, then the capacity under outage (rows of stations not
# yet commissioned have one number less, e.g. "KUNDAH PSP 0.00 0.00 0.00 0.00 0.00").
STATION = re.compile(rf"^(?P<name>[A-Z][^\d]*?) {NUMBER} {NUMBER} {NUMBER} {NUMBER} {NUMBER}(?: {NUMBER})?(?: .*)?$")


def download(days: pd.DatetimeIndex = DAYS, pause_s: float = 0.5) -> list[pd.Timestamp]:
    """Fetch the missing reports; return the days that could not be fetched."""
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    missing = []
    for day in days:
        path = PDF_DIR / f"dgr2-{day:%Y-%m-%d}.pdf"
        if path.exists() and path.stat().st_size > 20_000:
            continue
        request = urllib.request.Request(URL.format(d=day), headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                path.write_bytes(response.read())
        except OSError:
            missing.append(day)
        time.sleep(pause_s)
    return missing


def parse_report(path: Path) -> pd.DataFrame:
    """Tamil Nadu hydro and gas station rows of one report."""
    from pypdf import PdfReader

    lines = []
    for page in PdfReader(path).pages:
        text = page.extract_text(extraction_mode="layout") or ""
        page_lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
        # Drop the repeated column header (down to "PROG. ACTUAL ...") and the
        # footer, so that a state header split by a page break still reads
        # as "<STATE>" followed by "STATE TOTAL ...".
        header_end = next((i for i, line in enumerate(page_lines[:12]) if line.startswith("PROG. ACTUAL")), -1)
        lines.extend(line for line in page_lines[header_end + 1:] if not line.startswith("https://npp.gov.in"))
    rows = []
    in_state = False
    kind = None
    for i, line in enumerate(lines):
        following = lines[i + 1] if i + 1 < len(lines) else ""
        if line == "TAMIL NADU" and following.startswith("STATE TOTAL"):
            in_state, kind = True, None
            continue
        if not in_state:
            continue
        # The next state (or region) header ends Tamil Nadu's section.
        if (following.startswith("STATE TOTAL") or line.startswith("REGION TOTAL")) and not re.search(r"\d", line):
            break
        if line.startswith("TYPE:"):
            kind = TYPES.get(re.split(r" -?\d", line, maxsplit=1)[0])
            continue
        if line.startswith("SECTOR:"):
            kind = None
            continue
        if kind is None or line.startswith("Unit "):
            continue
        match = STATION.match(line)
        if not match:
            continue
        values = [float(v) for v in match.groups()[1:] if v is not None]
        if len(values) < 6:
            # A station not yet commissioned (Kundah PSP) has a blank capacity
            # and no outage column; its trial generation is not modelled.
            continue
        rows.append({
            "type": kind, "station": match.group("name").strip(), "capacity_mw": values[0],
            "generation_mu": values[2], "outage_mw": values[5],
        })
    return pd.DataFrame(rows)


def build(pdf_dir: Path = PDF_DIR) -> tuple[pd.DataFrame, list[str]]:
    frames, problems = [], []
    for day in DAYS:
        path = pdf_dir / f"dgr2-{day:%Y-%m-%d}.pdf"
        if not path.exists():
            problems.append(f"{day:%Y-%m-%d}: no report")
            continue
        try:
            frame = parse_report(path)
        except Exception as error:  # a damaged download
            problems.append(f"{day:%Y-%m-%d}: {error}")
            continue
        if frame.empty:
            problems.append(f"{day:%Y-%m-%d}: no Tamil Nadu hydro or gas rows")
            continue
        frames.append(frame.assign(date=day))
    table = pd.concat(frames, ignore_index=True)[["date", "type", "station", "capacity_mw", "generation_mu", "outage_mw"]]
    return table.sort_values(["date", "type", "station"]), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--download", action="store_true", help="fetch the missing reports first")
    args = parser.parse_args(argv)
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    if args.download:
        missing = download()
        if missing:
            print(f"{len(missing)} report(s) could not be fetched: {[f'{d:%Y-%m-%d}' for d in missing]}")
    table, problems = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUTPUT, index=False, date_format="%Y-%m-%d")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(table)} rows, {table.date.nunique()} days, "
          f"{table.station.nunique()} stations")
    for problem in problems:
        print("  ", problem)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
