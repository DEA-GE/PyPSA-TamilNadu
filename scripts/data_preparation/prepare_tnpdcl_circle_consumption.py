"""Electricity consumption per TNPDCL circle and balancing area, FY2024-25.

    python scripts/data_preparation/prepare_tnpdcl_circle_consumption.py
    python scripts/data_preparation/prepare_tnpdcl_circle_consumption.py --report <pdf>

The source is the BEE Annual Energy Audit Report of TNPDCL (formerly
TANGEDCO) for FY2024-25. Table 22 of that report gives, for each of the 45
distribution circles, the billed energy and the number of connections and
connected load per consumer category. With ``--report`` the rows are
extracted again from the PDF (``pdftotext -layout``, from poppler, must be on
the PATH) into data/source/tnpdcl_energy_audit/tnpdcl_circles_FY2024_25.csv;
without it that CSV is read.

The report has no input energy per circle, so circle losses are unknown and
the shares are shares of consumption at the meter. Circle billed energy
includes open-access sales (the 45 circles sum to 100,250 MU, 22,228 MU more
than the 78,022 MU of TNPDCL's own sales). Unmetered agricultural and hut
supply (16,499.71 MU) is one statewide line; it is split over circles by
agricultural connected load.

Circles go to balancing areas by district (data/model_inputs/
Balancing_areas.txt), except Chennai South-1 and South-2, which go to
Chennai South by name: their area is south Chennai and the Chengalpattu
fringe. Writes data/model_inputs/tnpdcl_area_consumption_FY2024_25.csv.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "source" / "tnpdcl_energy_audit"
CIRCLES = SOURCE / "tnpdcl_circles_FY2024_25.csv"
OUTPUT = ROOT / "data" / "model_inputs" / "tnpdcl_area_consumption_FY2024_25.csv"

# Table 19, row 46 "AGRI. & HUT CONSUMPTION".
AGRI_AND_HUT_MU = 16_499.71
# Table 7 statewide agricultural connections and connected load (MW).
AGRI_CONNECTIONS = 2_365_811
AGRI_LOAD_MW = 13_376.93
# Table 18 and 19 totals over all circles.
TOTAL_CONNECTIONS = 33_908_370
CIRCLE_BILLED_MU = 100_249.61

# (circle code, name, balancing area) in the report's order.
CIRCLE_AREAS = [
    (402, "Chennai - Central", "Chennai North"),
    (404, "Chennai - North", "Chennai North"),
    (406, "Chennai - West", "Chennai North"),
    (400, "Chennai - South1", "Chennai South"),
    (401, "Chennai - South2", "Chennai South"),
    (411, "Chengalpattu", "Chennai South"),
    (410, "Kancheepuram", "Chennai South"),
    (430, "CBE/North", "Coimbatore"),
    (432, "CBE/South", "Coimbatore"),
    (434, "Udumalpet", "Coimbatore"),
    (435, "CBE/Metro", "Coimbatore"),
    (438, "Tiruppur", "Coimbatore"),
    (439, "Palladam", "Coimbatore"),
    (482, "Nilgiris", "Coimbatore"),
    (422, "Mettur", "Erode"),
    (424, "Salem", "Erode"),
    (426, "Erode", "Erode"),
    (436, "Gobi", "Erode"),
    (437, "Namakkal", "Erode"),
    (450, "Dindigul", "Madurai"),
    (452, "Madurai", "Madurai"),
    (460, "Sivagangai", "Madurai"),
    (463, "Madurai-Metro", "Madurai"),
    (476, "Theni", "Madurai"),
    (478, "Ramnad", "Madurai"),
    (440, "Perambalur", "Trichy"),
    (442, "Trichy Metro", "Trichy"),
    (443, "Karur", "Trichy"),
    (444, "Thanjavur", "Trichy"),
    (445, "Nagapattinam", "Trichy"),
    (446, "Pudukkottai", "Trichy"),
    (447, "Thiruvarur", "Trichy"),
    (462, "Virudhunagar", "Tirunelveli"),
    (470, "Tuticorin", "Tirunelveli"),
    (472, "Tirunelveli", "Tirunelveli"),
    (474, "Kanyakumari", "Tirunelveli"),
    (412, "Vellore", "Vellore"),
    (413, "Tirupattur", "Vellore"),
    (420, "Dharmapuri", "Vellore"),
    (421, "Krishnagiri", "Vellore"),
    (414, "Tiruvannamalai", "Villupuram"),
    (416, "Viluppuram", "Villupuram"),
    (417, "Kallakurichi", "Villupuram"),
    (418, "Cuddalore", "Villupuram"),
    (408, "Tiruvallur", "Chennai North"),
]

CATEGORIES = [
    "Residential",
    "Agricultural",
    "Commercial/Industrial-LT",
    "Commercial/Industrial-HT",
    "Others",
]
# A circle's sub-total: connections, connected load, input energy (always 0),
# billed energy, T&D loss (minus billed energy) and 0%.
SUBTOTAL = re.compile(r"(\d{4,})\s+([\d.]+)\s+0\s+([\d.]+)\s+-[\d.]+\s+0%")
AGRICULTURAL = re.compile(r"Agricultural\s+(\d+)\s+([\d.]+)")
NUMBERS_ONLY = re.compile(r"^\s*(\d+)\s+([\d.]+)\s*$")
CATEGORY = re.compile("|".join(re.escape(name) for name in CATEGORIES))


def parse_circle_rows(lines: list[str]) -> pd.DataFrame:
    """Circle sub-totals and agricultural rows of Table 22, in report order."""
    start = next(i for i, line in enumerate(lines) if "Table 22: Division wise" in line and "...." not in line)
    rows: list[dict[str, float]] = []
    agri: tuple[int, float] | None = None
    waiting_for_agri = False
    for line in lines[start:]:
        if waiting_for_agri and (match := NUMBERS_ONLY.match(line)):
            agri = (int(match.group(1)), float(match.group(2)))
            waiting_for_agri = False
            continue
        if "Agricultural" in line:
            match = AGRICULTURAL.search(line)
            if match:
                agri = (int(match.group(1)), float(match.group(2)))
            else:
                waiting_for_agri = True
            continue
        if CATEGORY.search(line):
            continue
        match = SUBTOTAL.search(line)
        if match:
            if agri is None:
                raise ValueError(f"No agricultural row before circle sub-total {len(rows) + 1}")
            rows.append(
                {
                    "connections": int(match.group(1)),
                    "connected_load_mw": float(match.group(2)),
                    "billed_mu": float(match.group(3)),
                    "agri_connections": agri[0],
                    "agri_connected_load_mw": agri[1],
                }
            )
            agri = None
            if len(rows) == len(CIRCLE_AREAS):
                break
    if len(rows) != len(CIRCLE_AREAS):
        raise ValueError(f"Found {len(rows)} circles in Table 22, expected {len(CIRCLE_AREAS)}")
    circles = pd.DataFrame(CIRCLE_AREAS, columns=["circle_code", "circle", "balancing_area"])
    return pd.concat([circles, pd.DataFrame(rows)], axis=1)


def check_totals(circles: pd.DataFrame) -> None:
    checks = {
        "connections": (circles["connections"].sum(), TOTAL_CONNECTIONS),
        "billed energy": (circles["billed_mu"].sum(), CIRCLE_BILLED_MU),
        "agricultural connections": (circles["agri_connections"].sum(), AGRI_CONNECTIONS),
        "agricultural load": (circles["agri_connected_load_mw"].sum(), AGRI_LOAD_MW),
    }
    for name, (found, expected) in checks.items():
        if abs(found - expected) > 0.02:
            raise ValueError(f"Circle {name} sum {found:,.2f} differs from the report total {expected:,.2f}")


def extract_report(pdf: Path) -> pd.DataFrame:
    with tempfile.TemporaryDirectory() as tmp:
        text = Path(tmp) / "report.txt"
        subprocess.run(["pdftotext", "-layout", str(pdf), str(text)], check=True)
        lines = text.read_text(encoding="utf-8").splitlines()
    circles = parse_circle_rows(lines)
    check_totals(circles)
    return circles


def area_consumption(circles: pd.DataFrame) -> pd.DataFrame:
    """Consumption per balancing area with agricultural supply spread by connected load."""
    check_totals(circles)
    circles = circles.assign(
        agri_hut_mu=AGRI_AND_HUT_MU * circles["agri_connected_load_mw"] / circles["agri_connected_load_mw"].sum()
    )
    circles["consumption_mu"] = circles["billed_mu"] + circles["agri_hut_mu"]
    areas = circles.groupby("balancing_area", sort=True).agg(
        circles=("circle", "count"),
        connections=("connections", "sum"),
        connected_load_mw=("connected_load_mw", "sum"),
        billed_mu=("billed_mu", "sum"),
        agri_hut_mu=("agri_hut_mu", "sum"),
        consumption_mu=("consumption_mu", "sum"),
    )
    areas["consumption_share"] = areas["consumption_mu"] / areas["consumption_mu"].sum()
    return areas.reset_index()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path, help="BEE annual energy audit report of TNPDCL, FY2024-25 (PDF)")
    args = parser.parse_args()

    if args.report:
        circles = extract_report(args.report)
        SOURCE.mkdir(parents=True, exist_ok=True)
        circles.to_csv(CIRCLES, index=False)
        print(f"Wrote {CIRCLES.relative_to(ROOT)} ({len(circles)} circles)")
    else:
        circles = pd.read_csv(CIRCLES)

    areas = area_consumption(circles)
    areas.round({"connected_load_mw": 2, "billed_mu": 2, "agri_hut_mu": 2, "consumption_mu": 2}).to_csv(
        OUTPUT, index=False
    )
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(areas[["balancing_area", "consumption_mu", "consumption_share"]].to_string(index=False))


if __name__ == "__main__":
    main()
