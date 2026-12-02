"""Transformer (ICT) N-1 violations in the Southern Region from SRLDC's quarterly reports, FY2025-26.

    uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_srldc_ict_constraints.py [--import-from <folder or zip>]

SRLDC's quarterly report (``qtr0<q>2526.pdf``, section 6(e)(ii) "ICT
constraints") lists, for each 400/220 and 400/230 kV substation whose
transformers were loaded beyond their N-1 secure limit, the share of the time
in each month of the quarter that N-1 was violated: the load was such that
losing one transformer would overload the others. A substation absent from
the table had no violation in that quarter (or under 1% of the time).

``--import-from`` copies the four PDFs (from a folder or a zip file) into
``data/source/srldc_quarterly_reports_fy2025_26/pdf/`` (gitignored) as
``quarterly_<YYYY>q<q>.pdf``. The table is written to
``ict_n_minus_1_violations_fy2025_26.csv`` next to it: one row per substation
and month, with the share of time (%), and for Tamil Nadu and Puducherry the
ICT inventory substation and model area.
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
SOURCE = ROOT / "data" / "source" / "srldc_quarterly_reports_fy2025_26"
PDF_DIR = SOURCE / "pdf"
OUTPUT = SOURCE / "ict_n_minus_1_violations_fy2025_26.csv"
ICTS = ROOT / "data" / "source" / "srldc_transmission_elements" / "tn_icts_2026-03.csv"
QUARTERS = {1: "2025q1", 2: "2025q2", 3: "2025q3", 4: "2025q4"}  # FY2025-26 quarters (Apr-Jun ... Jan-Mar)
MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10,
          "NOV": 11, "DEC": 12}
ENTRY = re.compile(
    r"(?P<kv>\d{3}kV/\d{3}kV(?:/\d{3}kV)?)\s+(?P<name>[A-Za-z][\w .&-]*?)\s*\((?P<config>[^)]*MVA[^)]*)\)"
    r"(?P<body>.*?)N-1\s+violated\s+for\s+(?P<shares>.*?)(?=\s*Figure|$)", re.I)
SHARE = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*in\s*([A-Za-z]{3})[\s-]*(\d{2})")
# Report names of Tamil Nadu and Puducherry substations -> ICT inventory substations.
TN_SUBSTATIONS = {
    "ARASUR": "ARASUR-PG", "KALVINDAPATTU": "KALIVANTHAPATU", "KALIVANDAPATTU": "KALIVANTHAPATU",
    "KARAMADAI": "KARAMADAI", "KUDANKULAM": "KKNPP", "NLC_TS2": "NLC STG2", "NNTPS": "NNTPP",
    "PUGALUR_PG": "PUGALUR-PG", "SALEM_TN": "SALEM-TN", "THIRUVALLAM_TN": "THIRUVALAM-TN 400/230",
    "UDUMALAPET_PG": "MYWADI", "UDUMULPET_PG": "MYWADI", "UDUMALPET_PG": "MYWADI", "HOSUR_PG": "HOSUR-PG",
    "MADURAI_PG": "MADURAI-PG", "TRICHY_PG": "TRICHY-PG", "KARAIKUDI_PG": "KARAIKUDI-PG",
    "TIRUNELVELI_PG": "TIRUNELVELI-PG", "PUDUCHERRY": "PONDY", "SRIPERUMBUDUR": "SRIPERUMBUDUR",
}


def import_pdfs(source: Path, target: Path = PDF_DIR) -> list[Path]:
    """Copy qtr0<q>2526.pdf from a folder or zip into ``target``."""
    target.mkdir(parents=True, exist_ok=True)
    copied = []
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(source)
        if folder.suffix.lower() == ".zip":
            with zipfile.ZipFile(folder) as archive:
                archive.extractall(scratch)
            folder = Path(scratch)
        for pdf in sorted(folder.rglob("qtr0*2526.pdf")):
            quarter = int(pdf.stem[4])
            destination = target / f"quarterly_{QUARTERS[quarter]}.pdf"
            shutil.copyfile(pdf, destination)
            copied.append(destination)
    return copied


def ict_section(text: str) -> str:
    """The ICT constraints table (between its heading and the low-voltage nodes), whitespace collapsed."""
    text = " ".join(text.split())
    starts = [m.end() for m in re.finditer(r"1\.2\.?\s*ICT Constraints", text, re.I)]
    for start in starts:
        end = re.search(r"1\.3\.?\s*Nodes Experiencing Low", text[start:], re.I)
        section = text[start: start + end.start()] if end else ""
        if "N-1 violated" in section:
            return section
    raise ValueError("ICT constraints table not found")


def parse_section(section: str, quarter: str) -> pd.DataFrame:
    rows = []
    for entry in ENTRY.finditer(section):
        name = " ".join(entry.group("name").split())
        for share, month, year in SHARE.findall(entry.group("shares")):
            rows.append({
                "quarter": quarter, "substation": name, "kv": entry.group("kv").replace("kV", "").replace("KV", ""),
                "configuration": " ".join(entry.group("config").split()),
                "month": f"20{year}-{MONTHS[month.upper()]:02d}", "violated_pct": float(share),
            })
    return pd.DataFrame(rows)


def build(pdf_dir: Path = PDF_DIR) -> pd.DataFrame:
    from pypdf import PdfReader

    parts = []
    for quarter in QUARTERS.values():
        path = pdf_dir / f"quarterly_{quarter}.pdf"
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing; run with --import-from <folder or zip>")
        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        parts.append(parse_section(ict_section(text), quarter))
    table = pd.concat(parts, ignore_index=True)
    units = pd.read_csv(ICTS)
    area = units.drop_duplicates("bus").set_index("bus").area
    key = table.substation.str.upper().str.replace(" ", "_")
    table["bus"] = key.map(TN_SUBSTATIONS)
    table["area"] = table.bus.map(area)
    return table.sort_values(["month", "substation"]).reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--import-from", type=Path, help="folder or zip with the quarterly reports")
    args = parser.parse_args()
    if args.import_from:
        print(f"copied {len(import_pdfs(args.import_from))} reports into {PDF_DIR}")
    table = build()
    table.to_csv(OUTPUT, index=False)
    tn = table[table.bus.notna()]
    print(f"{len(table)} substation-months ({table.substation.nunique()} substations); "
          f"Tamil Nadu/Puducherry: {len(tn)} rows, {tn.substation.nunique()} substations -> {OUTPUT.name}")
    print(tn.pivot_table(index="bus", columns="month", values="violated_pct").fillna(0).astype(int).to_string())


if __name__ == "__main__":
    main()
