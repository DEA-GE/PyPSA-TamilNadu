"""Outages of POWERGRID's Southern Region-II transmission elements, FY2025-26.

    uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_powergrid_outages.py [--download]

POWERGRID files a monthly "Standard of Performance" outage statement for each
of its regions with CERC. Southern Region-II covers its elements in Tamil Nadu,
Karnataka, Kerala and Puducherry: 765, 400, 230 and 220 kV circuits, ICTs, bus
and line reactors and the HVDC poles. Every outage of the month is one row:
element, outage code, outage and restoration date and time, duration,
attribution and the reason in words. Elements without an outage are listed
with zero duration, so each month also gives the element inventory.

The statements are text PDFs at
``https://apps.powergrid.in/cerc/docs/sop/Southern%20Region%20II/<folder>/SR2_<month>_<yy>.pdf``
(April-September 2025 in folder OCT2025). October 2025-March 2026 was not
published at the time of writing (26 November 2026). ``--download`` fetches
the PDFs into ``data/source/powergrid_sop_fy2025_26/pdf/`` (gitignored); the
parsed rows are written to ``data/source/powergrid_sop_fy2025_26/``.

Outage codes: four letters, the last one the attribution (T = POWERGRID, U =
other utility, C = system constraint, D = deemed available). The first three
letters give the kind, sorted here into:

- ``planned``: shutdowns availed for works (OSP, LCS, SCS) and works that
  could not be taken up after the element was released (GOM);
- ``forced``: trips (OMS, LAR, LMA, LHW, LEF, SEF, SBB, GOV, OSF, LPP);
- ``regulation``: switched off on SRLDC's instruction for voltage or power
  regulation (SVR, LVR, SPR, LPR). These are operating choices of the load
  dispatcher at light load, not a loss of capability, so the model ignores
  them.
"""

from __future__ import annotations

import argparse
import re
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "source" / "powergrid_sop_fy2025_26"
PDF_DIR = SOURCE / "pdf"
OUTAGES = SOURCE / "powergrid_sr2_outages_fy2025_26.csv"
ELEMENTS = SOURCE / "powergrid_sr2_elements_fy2025_26.csv"
BASE_URL = "https://apps.powergrid.in/cerc/docs/sop/Southern%20Region%20II"
# Month -> (filing folder, file name). The folder is the filing half-year.
FILES = {
    "2025-04": ("OCT2025", "SR2_Apr_25.pdf"),
    "2025-05": ("OCT2025", "SR2_May_25.pdf"),
    "2025-06": ("OCT2025", "SR2_Jun_25.pdf"),
    "2025-07": ("OCT2025", "SR2_July_25.pdf"),
    "2025-08": ("OCT2025", "SR2_Aug_25.pdf"),
    "2025-09": ("OCT2025", "SR2_Sept_25.pdf"),
}
CATEGORIES = {
    "planned": ("OSP", "LCS", "SCS", "GOM"),
    "forced": ("OMS", "LAR", "LMA", "LHW", "LEF", "SEF", "SBB", "GOV", "OSF", "LPP"),
    "regulation": ("SVR", "LVR", "SPR", "LPR"),
}
ATTRIBUTION = {"T": "powergrid", "U": "other utility", "C": "system constraint", "D": "deemed available"}
TYPES = r"(?:BSR|CKT|LNR|XMER|VALVE_HALL|[A-Z_]{2,12})"
DATE = r"(\d{2}-\d{2}-\d{4}) (\d{2}:\d{2}:\d{2})"
NUMBER = r"(-?\d+(?:\.\d+)?)"
OUTAGE_ROW = re.compile(
    rf"^({TYPES}) (.+?) ([A-Z]{{4}}) {DATE} {DATE} {NUMBER} {NUMBER} {NUMBER} {NUMBER} {NUMBER}(?: \*(.*))?$"
)
IDLE_ROW = re.compile(rf"^({TYPES}) (.+?) 00:00:00 00:00:00 0\.00 0\.00 0\.00 0\.00 0\.00\s*$")
VOLTAGE = re.compile(r"(\d{3})\s*KV", re.I)


def category(code: str) -> str:
    for name, prefixes in CATEGORIES.items():
        if code[:3] in prefixes:
            return name
    raise ValueError(f"Unknown POWERGRID outage code {code!r}")


def download(months: list[str] | None = None) -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    for month, (folder, name) in FILES.items():
        if months and month not in months:
            continue
        target = PDF_DIR / name
        if target.exists():
            continue
        with urllib.request.urlopen(f"{BASE_URL}/{folder}/{name}", timeout=120) as response:
            data = response.read()
        if not data.startswith(b"%PDF"):
            raise RuntimeError(f"{name}: the server did not return a PDF")
        target.write_bytes(data)


def pdf_text(path: Path) -> str:
    from pypdf import PdfReader  # only needed when parsing

    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def element_voltage(name: str) -> float | None:
    match = VOLTAGE.search(name)
    return float(match.group(1)) if match else None


def parse(text: str, month: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Outage rows and the listed elements of one monthly statement."""
    outages, elements = [], []
    for line in text.splitlines():
        line = " ".join(line.split())
        match = OUTAGE_ROW.match(line)
        if match:
            kind, element, code, d0, t0, d1, t1, days, ists, others, constraint, deemed, reason = match.groups()
            outages.append({
                "month": month,
                "object_type": kind,
                "element": element.strip(),
                "voltage_kv": element_voltage(element),
                "code": code,
                "category": category(code),
                "attribution": ATTRIBUTION.get(code[-1], code[-1]),
                "start": pd.to_datetime(f"{d0} {t0}", format="%d-%m-%Y %H:%M:%S"),
                "end": pd.to_datetime(f"{d1} {t1}", format="%d-%m-%Y %H:%M:%S"),
                "days": float(days),
                "reason": (reason or "").strip(),
            })
            elements.append((month, kind, element.strip()))
            continue
        match = IDLE_ROW.match(line)
        if match:
            elements.append((month, match.group(1), match.group(2).strip()))
    frame = pd.DataFrame(outages)
    listed = pd.DataFrame(elements, columns=["month", "object_type", "element"]).drop_duplicates()
    return frame, listed


def build(pdf_dir: Path = PDF_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    outage_parts, element_parts = [], []
    for month, (_, name) in FILES.items():
        path = pdf_dir / name
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing; run with --download")
        rows, listed = parse(pdf_text(path), month)
        outage_parts.append(rows)
        element_parts.append(listed)
    outages = pd.concat(outage_parts, ignore_index=True)
    # A statement repeats a row when an outage is split between attributions.
    outages = outages.drop_duplicates(subset=["element", "code", "start", "end"]).sort_values(["element", "start"])
    listed = pd.concat(element_parts, ignore_index=True)
    elements = (
        listed.groupby(["object_type", "element"]).month.agg(lambda months: " ".join(sorted(set(months))))
        .rename("months_listed").reset_index()
    )
    elements["voltage_kv"] = elements.element.map(element_voltage)
    return outages.reset_index(drop=True), elements


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--download", action="store_true", help="fetch the monthly PDFs first")
    args = parser.parse_args()
    if args.download:
        download()
    outages, elements = build()
    outages.to_csv(OUTAGES, index=False)
    elements.to_csv(ELEMENTS, index=False)
    counts = outages.groupby("category").size().to_dict()
    print(f"{len(outages)} outages {counts}; {len(elements)} elements -> {OUTAGES.name}, {ELEMENTS.name}")


if __name__ == "__main__":
    main()
