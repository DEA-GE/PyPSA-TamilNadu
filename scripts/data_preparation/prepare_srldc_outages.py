"""Transmission outages in the Southern Region from SRLDC's monthly System Operation Reports, FY2025-26.

    uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_srldc_outages.py [--import-from <folder or zip>]

Grid-India's Southern Regional Load Despatch Centre (SRLDC) publishes a
monthly *System Operation Report* (file name ``SR Monthly Grid Report_<Month><Year>.pdf``).
Its tables "Major Transmission Element Outages (Lines & ICTs) Planned" and
"... Forced" list every outage of the month of the regional grid's lines,
transformers (ICTs), series capacitors, reactors and HVDC poles, for every
owner (POWERGRID, TANTRANSCO, the other state utilities, generators): element,
owner, voltage, type, outage date and time, revival date and time and the
reason.

An outage that runs over a month end is listed in the month it began, without
a revival time, and again in the month it was revived, with the revival time.
Outages begun before April 2025 are listed in the month of their revival.
The rows are therefore combined per element and outage start, keeping the
revival time when one is known. An outage with no revival in any report was
still running on 31 March 2026 and is left open (empty ``end``).

``--import-from`` copies the twelve PDFs (from a folder or a zip file) into
``data/source/srldc_system_operation_reports_fy2025_26/pdf/`` (gitignored) as
``sor_<YYYY-MM>.pdf``. The parsed rows are written to
``srldc_transmission_outages_fy2025_26.csv`` next to it.

Categories: rows of the planned table are ``planned``, rows of the forced table
``forced``. Elements switched off on SRLDC's instruction for voltage or power
regulation ("H/T ON VOLTAGE REGULATION", "... POWER REGULATION") are
``regulation`` in either table: an operating choice at light load, not a loss
of capability, as in ``prepare_powergrid_outages.py``. The model ignores them.

pypdf is not in requirements.txt, hence the ``uv run --with pypdf`` call. The
tables are read with pypdf's layout mode (columns separated by `` | ``).
"""

from __future__ import annotations

import argparse
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "source" / "srldc_system_operation_reports_fy2025_26"
PDF_DIR = SOURCE / "pdf"
OUTAGES = SOURCE / "srldc_transmission_outages_fy2025_26.csv"
FY_MONTHS = [str(p) for p in pd.period_range("2025-04", "2026-03", freq="M")]
MONTHS = {name: number for number, name in enumerate(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER",
     "NOVEMBER", "DECEMBER"], start=1)}
# The plain-text marker of the outage tables and of the page that follows them (reservoir levels).
TABLE_START = "Transmission Element Outages"
TABLE_END = re.compile(r"\bKAKKI\b|GRID DISTRU", re.I)
SECTION = re.compile(r"Transmission Element Outages.*?\b(Planned|Forced)\b", re.I)
# A table's first row can carry the end of the "S. No." header: "o.1 | ..." or "o. | ...".
ROW = re.compile(r"^(?:o\.\s*\d{0,4}|\d{1,4}) ?\| ([^|]+?) \| (.*)$")
DATE = re.compile(r"(?<!\d)(\d{2})-(\d{2})-(202\d|\d{2})")
TIME = re.compile(r"(?<![\d:])([01]\d|2[0-3]):([0-5]\d)(?![\d:])")
GLUED_TIME = re.compile(r"(\d{2}-\d{2}-\d{2})(\d{2}:\d{2})")  # "02-03-2609:21" -> "02-03-26 09:21"
GLUED_DATE = re.compile(r"(\d{2}:\d{2})(\d{2}-\d{2}-\d{2})")  # "05:5116-10-25" -> "05:51 16-10-25"
REGULATION = re.compile(r"REGULATION", re.I)
OWNERS = (
    "TANTRANSCO", "POWERGRID", "PGCIL", "APTRANSCO", "TGTRANSCO", "KPTCL", "KSEB", "TNPGCL", "TANGEDCO", "NLC",
    "NTPC", "NTECL", "NTPL", "NPCIL", "PED", "KTL", "GREENKO", "APSPCL", "ADANI", "Coastal", "SEIL", "TPTCL",
)


def report_month(path: Path, first_pages: str) -> str:
    """YYYY-MM of a report, from its file name or else its cover page."""
    for text in (path.stem.replace("_", " "), first_pages):
        found = re.search(r"\b(" + "|".join(MONTHS) + r"|APR)[A-Z]*\s*(20\d{2})\b", text.upper())
        if found:
            name = "APRIL" if found.group(1) == "APR" else found.group(1)
            return f"{found.group(2)}-{MONTHS[name]:02d}"
    raise ValueError(f"{path.name}: report month not found")


def import_pdfs(source: Path, target: Path = PDF_DIR) -> list[Path]:
    """Copy the monthly reports from a folder or zip into ``target`` as sor_<YYYY-MM>.pdf."""
    from pypdf import PdfReader

    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(source)
        if folder.suffix.lower() == ".zip":
            with zipfile.ZipFile(folder) as archive:
                archive.extractall(scratch)
            folder = Path(scratch)
        copied = []
        for pdf in sorted(folder.rglob("*.pdf")):
            reader = PdfReader(pdf)
            cover = "\n".join(page.extract_text() or "" for page in reader.pages[:2])
            month = report_month(pdf, cover)
            if month not in FY_MONTHS:
                print(f"skipped {pdf.name}: {month} is outside FY2025-26")
                continue
            destination = target / f"sor_{month}.pdf"
            shutil.copyfile(pdf, destination)
            copied.append(destination)
    return copied


def table_pages(path: Path) -> list[str]:
    """Layout text of the pages holding the transmission outage tables."""
    from pypdf import PdfReader

    reader = PdfReader(path)
    plain = [page.extract_text() or "" for page in reader.pages]
    first = next((i for i, text in enumerate(plain) if TABLE_START in text), None)
    if first is None:
        raise ValueError(f"{path.name}: no transmission outage table")
    last = next((i for i in range(first + 1, len(plain)) if TABLE_END.search(plain[i])), len(plain))
    pages = []
    for page in reader.pages[first:last]:
        text = page.extract_text(extraction_mode="layout")
        pages.append("\n".join(re.sub(r" {2,}", " | ", line.strip()) for line in text.splitlines() if line.strip()))
    return pages


def _timestamp(date: tuple[str, str, str], time: tuple[str, str]) -> pd.Timestamp:
    day, month, year = date
    year = int(year) + (2000 if len(year) == 2 else 0)
    return pd.Timestamp(year=year, month=int(month), day=int(day), hour=int(time[0]), minute=int(time[1]))


def outage_times(dates: list, times: list) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Outage and revival time from a row's dates and times, in reading order.

    A revival needs its own date and time; a lone second date is the expected
    revival and is ignored. Where the layout text puts a column out of order
    (a revival date before the outage date, or the two times swapped), the
    first pairing in which the revival follows the outage is taken.
    """
    if len(dates) < 2 or len(times) < 2:
        return _timestamp(dates[0], times[0]), pd.NaT
    (d0, d1), (t0, t1) = dates[:2], times[:2]
    for (a, ta), (b, tb) in (((d0, t0), (d1, t1)), ((d1, t0), (d0, t1)), ((d0, t1), (d1, t0)), ((d1, t1), (d0, t0))):
        start, end = _timestamp(a, ta), _timestamp(b, tb)
        if end >= start:
            return start, end
    return _timestamp(d0, t0), pd.NaT


def row_owner(text: str) -> str | None:
    """The owner named first in a row. Short names must stand alone ("PED", not "TRIPPED")."""
    found = []
    for name in OWNERS:
        pattern = rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])" if len(name) <= 4 else re.escape(name)
        match = re.search(pattern, text, 0 if len(name) <= 4 else re.I)
        if match:
            found.append((match.start(), name))
    return min(found)[1] if found else None


def element_type(element: str) -> str:
    name = element.upper()
    if re.match(r"^\d{2,3}KV/\d{2,3}KV", name) or "-ICT" in name:
        return "ict"
    if "FSC" in name or "TCSC" in name:
        return "fsc"
    if "REACTOR" in name:
        return "reactor"
    if "HVDC" in name:
        return "hvdc"
    if "BUS" in name:
        return "bus"
    return "line"


def parse_row(line: str) -> dict | None:
    """One table row: element, owner, outage and revival time, reason."""
    match = ROW.match(line)
    if not match:
        return None
    element = " ".join(match.group(1).split())
    rest = GLUED_DATE.sub(r"\1 \2", GLUED_TIME.sub(r"\1 \2", match.group(2)))
    dates, times = DATE.findall(rest), TIME.findall(rest)
    if not dates or not times or not re.search(r"\d{2,3}\s*KV", element, re.I):
        return None
    try:
        start, end = outage_times(dates, times)
    except ValueError:
        return None
    owner = row_owner(rest)
    voltage = re.match(r"^(\d{2,3})\s*KV", element, re.I)
    reason = rest.split("|")[-1].strip()
    if DATE.search(reason) or TIME.search(reason) or len(reason) < 3:
        reason = re.sub(r"\s+", " ", re.sub(r"\|", " ", rest)).strip()
    return {"element": element, "element_type": element_type(element),
            "voltage_kv": float(voltage.group(1)) if voltage else None, "owner": owner,
            "start": start, "end": end, "reason": reason}


def parse_report(pages: list[str], month: str) -> pd.DataFrame:
    """Outage rows of one monthly report, with the table (planned/forced) they came from."""
    rows, section = [], None
    for line in "\n".join(pages).splitlines():
        header = SECTION.search(line)
        if header:
            section = header.group(1).lower()
            continue
        if section is None:
            continue
        row = parse_row(line)
        if row:
            rows.append({"report_month": month, "table": section, **row})
    return pd.DataFrame(rows)


def combine(reports: pd.DataFrame) -> pd.DataFrame:
    """One row per element and outage start, with its revival when any report has it."""
    frame = reports.copy()
    frame["category"] = frame.table.where(~frame.reason.str.contains(REGULATION, na=False), "regulation")
    frame = frame.sort_values(["element", "start", "end", "report_month"], na_position="last")
    months = frame.groupby(["element", "start"]).report_month.agg(lambda m: " ".join(sorted(set(m))))
    first = frame.drop_duplicates(["element", "start"], keep="first").set_index(["element", "start"])
    first["report_months"] = months
    combined = first.reset_index().drop(columns=["report_month"])
    combined["status"] = combined.end.notna().map({True: "revived", False: "open"})
    columns = ["element", "element_type", "voltage_kv", "owner", "table", "category", "start", "end", "status",
               "report_months", "reason"]
    return combined[columns].sort_values(["element", "start"]).reset_index(drop=True)


def build(pdf_dir: Path = PDF_DIR) -> pd.DataFrame:
    parts = []
    for month in FY_MONTHS:
        path = pdf_dir / f"sor_{month}.pdf"
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing; run with --import-from <folder or zip>")
        rows = parse_report(table_pages(path), month)
        print(f"{month}: {len(rows)} rows")
        parts.append(rows)
    return combine(pd.concat(parts, ignore_index=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--import-from", type=Path, help="folder or zip with the monthly System Operation Reports")
    args = parser.parse_args()
    if args.import_from:
        copied = import_pdfs(args.import_from)
        print(f"copied {len(copied)} reports into {PDF_DIR}")
    outages = build()
    outages.to_csv(OUTAGES, index=False)
    counts = outages.groupby("category").size().to_dict()
    print(f"{len(outages)} outages {counts}; {int(outages.status.eq('open').sum())} open -> {OUTAGES.name}")


if __name__ == "__main__":
    main()
