"""Daily capacity under outage of Tamil Nadu's hydro and gas stations, and daily coal station generation, FY2025-26, from CEA's daily generation report.

    uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_cea_hydro_gas_outages.py [--download] [--pdf-dir DIR]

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
``generation_mu`` (the day's actual) and ``outage_mw``. The coal and lignite
(``TYPE:THERMAL``) station rows go to
``data/model_inputs/tn_coal_station_daily_generation_FY2025_26.csv`` with the
same columns and ``plant_name``, the model plant (``plant_name`` in
``coal_auxiliary_consumption.csv``; empty for stations the model does not
have). Generation is gross (at the generator terminals).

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
COAL_OUTPUT = ROOT / "data" / "model_inputs" / "tn_coal_station_daily_generation_FY2025_26.csv"
URL = "https://npp.gov.in/public-reports/cea/daily/dgr/{d:%d-%m-%Y}/dgr2-{d:%Y-%m-%d}.pdf"
DAYS = pd.date_range("2025-04-01", "2026-03-31", freq="D")
TYPES = {"TYPE:HYDRO": "hydro", "TYPE:THER (GT)": "gas", "TYPE:THERMAL": "coal"}
NUMBER = r"(-?\d+\.\d+)"
# Station row: name, monitored capacity, today's programme and actual, programme
# and actual since 1 April, then the capacity under outage (rows of stations not
# yet commissioned have one number less, e.g. "KUNDAH PSP 0.00 0.00 0.00 0.00 0.00").
# Coal stations have the coal stock in days (an integer, sometimes blank)
# before the capacity under outage: "METTUR TPS 840.00 16.16 15.98 1733.24 1294.02 12 0.00".
# Names may contain digits ("NORTH CHENNAI TPS STAGE 1").
STATION = re.compile(
    rf"^(?P<name>[A-Z].*?) {NUMBER} {NUMBER} {NUMBER} {NUMBER} {NUMBER}(?: \d+(?= ))?(?: {NUMBER})?(?: .*)?$"
)

# Report station (spaces around hyphens removed) -> model plant. The report
# splits North Chennai into stages from late 2025 and spells some names in
# two ways ("METTUR TPS - II" / "METTUR TPS-II", "NEYVELI ( EXT) TPS").
# Udangudi and Ennore SCTPP were not yet commissioned in FY2025-26.
COAL_PLANTS = (
    (r"^METTUR TPS", "Mettur TPS"),
    (r"^NORTH CHENNAI TPS", "North Chennai TPS"),
    (r"^TUTICORIN TPS$", "Tuticorin TPS"),
    (r"^ITPCL", "ITPCL or Cuddalore TPP"),
    (r"^MUTHIARA", "Muthiara TPP"),
    (r"^NEYVELI TPS ?\(Z\)", "Neyveli TPS (Z)"),
    (r"^OPG", "OPG Power Generation Private Ltd."),
    (r"^TCP", "TCP Limited"),
    (r"^TUTICORIN \(P\)", "Tuticorin (P) TPP"),
    (r"^TUTICORIN TPP ST-IV", "Tuticorin Thermal Power Plant"),
    (r"^NEYVELI \( ?EXT ?\) TPS$", "Neyveli (EXT) TPS I"),
    (r"^NEYVELI NEW TPP", "Neyveli (New) TPP /Neyveli Extension"),
    (r"^NEYVELI TPS-II EXP", "Neyveli (EXT) TPS II"),
    (r"^NEYVELI TPS-II$", "Neyveli TPS II"),
    (r"^NTPL", "Tuticorin Joint Venture"),
    (r"^VALLUR", "Vallur TPP"),
    (r"^(UDANGUDI|ENNORE)", ""),
)


def coal_plant(station: str) -> str | None:
    """Model plant of a report station; "" for stations not modelled, None if unknown."""
    name = re.sub(r"\s*-\s*", "-", station.upper()).strip()
    for pattern, plant in COAL_PLANTS:
        if re.search(pattern, name):
            return plant
    return None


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


def _parse_day(path: Path) -> pd.DataFrame | str:
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        return parse_report(path)
    except Exception as error:  # a damaged download
        return str(error)


def build(pdf_dir: Path = PDF_DIR, workers: int = 4) -> tuple[pd.DataFrame, list[str]]:
    from concurrent.futures import ProcessPoolExecutor

    frames, problems = [], []
    paths = {day: pdf_dir / f"dgr2-{day:%Y-%m-%d}.pdf" for day in DAYS}
    for day, path in paths.items():
        if not path.exists():
            problems.append(f"{day:%Y-%m-%d}: no report")
    present = [day for day, path in paths.items() if path.exists()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        parsed = dict(zip(present, pool.map(_parse_day, [paths[day] for day in present])))
    for day in present:
        frame = parsed[day]
        if isinstance(frame, str):
            problems.append(f"{day:%Y-%m-%d}: {frame}")
            continue
        if frame.empty:
            problems.append(f"{day:%Y-%m-%d}: no Tamil Nadu hydro, gas or coal rows")
            continue
        frames.append(frame.assign(date=day))
    table = pd.concat(frames, ignore_index=True)[["date", "type", "station", "capacity_mw", "generation_mu", "outage_mw"]]
    return table.sort_values(["date", "type", "station"]), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--download", action="store_true", help="fetch the missing reports first")
    parser.add_argument("--pdf-dir", type=Path, default=PDF_DIR, help="folder of the dgr2-<date>.pdf reports")
    parser.add_argument("--workers", type=int, default=4, help="reports parsed in parallel")
    args = parser.parse_args(argv)
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    if args.download:
        missing = download()
        if missing:
            print(f"{len(missing)} report(s) could not be fetched: {[f'{d:%Y-%m-%d}' for d in missing]}")
    table, problems = build(args.pdf_dir, args.workers)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    hydro_gas = table[table.type.isin(["hydro", "gas"])]
    hydro_gas.to_csv(OUTPUT, index=False, date_format="%Y-%m-%d")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(hydro_gas)} rows, {hydro_gas.date.nunique()} days, "
          f"{hydro_gas.station.nunique()} stations")
    coal = table[table.type.eq("coal")].drop(columns="type")
    coal.insert(2, "plant_name", coal.station.map(coal_plant))
    unknown = sorted(coal.station[coal.plant_name.isna()].unique())
    if unknown:
        problems.append(f"coal stations without a model plant: {unknown}")
    coal.to_csv(COAL_OUTPUT, index=False, date_format="%Y-%m-%d")
    print(f"{COAL_OUTPUT.relative_to(ROOT)}: {len(coal)} rows, {coal.date.nunique()} days, "
          f"{coal.station.nunique()} stations, {coal.plant_name.replace('', pd.NA).nunique()} model plants")
    for problem in problems:
        print("  ", problem)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
