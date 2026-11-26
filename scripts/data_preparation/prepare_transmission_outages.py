"""Transmission outages mapped to the model's circuits, transformers and HVDC poles, FY2025-26.

    python scripts/data_preparation/prepare_transmission_outages.py

Reads the parsed POWERGRID Southern Region-II outage statements
(``data/source/powergrid_sop_fy2025_26/powergrid_sr2_outages_fy2025_26.csv``,
from ``prepare_powergrid_outages.py``) and maps every planned and forced outage
to an element of the model:

- a circuit of the grid workbook (``line_id``), when both its ends and its
  voltage match a workbook circuit. Only circuits between balancing areas or
  to neighbouring states are in the workbook, so outages of circuits inside
  an area are left out;
- a 400/230 kV transformer of the ICT inventory (``bus``, ``ict_id``). The
  765/400 kV transformers are not modelled (both voltages are one bus);
- a pole of the Raigarh-Pugalur (four poles) or Pugalur-Thrissur (two poles)
  HVDC link, as its share of the link.

Outages switched by SRLDC for voltage or power regulation are dropped (see
``prepare_powergrid_outages.py``). Writes:

``data/model_inputs/tn_transmission_outages_FY2025_26.csv``
    One row per mapped outage: source, element, kind, model element, share of
    the element out, category (planned/forced), start, end, reason.
``data/model_inputs/tn_transmission_outages_unmapped_FY2025_26.csv``
    Tamil Nadu and Puducherry outages that match no model element, for review.
``data/model_inputs/transmission_maintenance_norms_FY2025_26.csv``
    Planned outage per element and year, by kind, for the optimised schedule.

Other sources (for example Grid-India's outage reports) can be added as further
inputs with the same mapping.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
POWERGRID = ROOT / "data" / "source" / "powergrid_sop_fy2025_26" / "powergrid_sr2_outages_fy2025_26.csv"
POWERGRID_ELEMENTS = ROOT / "data" / "source" / "powergrid_sop_fy2025_26" / "powergrid_sr2_elements_fy2025_26.csv"
WORKBOOK = ROOT / "data" / "model_inputs" / "TN_9BA_with_interconnectors_pypsa_FY2025-26.xlsx"
ICTS = ROOT / "data" / "source" / "srldc_transmission_elements" / "tn_icts_2026-03.csv"
OUTPUT = ROOT / "data" / "model_inputs" / "tn_transmission_outages_FY2025_26.csv"
UNMAPPED = ROOT / "data" / "model_inputs" / "tn_transmission_outages_unmapped_FY2025_26.csv"
NORMS = ROOT / "data" / "model_inputs" / "transmission_maintenance_norms_FY2025_26.csv"
COVERAGE = {"powergrid": ("2025-04-01", "2025-10-01")}  # months the source covers [start, end)
LONG_OUTAGE_DAYS = 30.0  # longer planned outages are construction works, not routine maintenance

# POWERGRID substation names -> workbook substation codes, most likely first.
ALIASES = {
    "ALMATY": ["ALAMATHI"], "ALMTHY": ["ALAMATHI"],
    "TIRUVALAM": ["THIRUVALAM-PG", "THIRUVALAM-TN"], "TIRUVALEM": ["THIRUVALAM-PG", "THIRUVALAM-TN"],
    "THIRUVALAM": ["THIRUVALAM-PG", "THIRUVALAM-TN"],
    "VALLUR": ["VALLUR"],
    "BHAVINI": ["BHAVINI"], "BHAVNI": ["BHAVINI"],
    "KANCHIPURAM": ["KANCHIPURAM"], "ARANI": ["ARANI"], "CHITTOOR": ["CHITTOOR"],
    "SRIPERUMBUDUR": ["SRIPERUMBUDUR"], "SRIPERMBUDR": ["SRIPERUMBUDUR"], "SRIPERUMDUR": ["SRIPERUMBUDUR"],
    "DHARAMPURI": ["DHARAMAPURI"], "DHARMAPURI": ["DHARAMAPURI"],
    "TUMKUR": ["TUMKUR-PG"], "HOSUR": ["HOSUR-PG", "HOSUR"], "SALEM": ["SALEM-PG", "SALEM"],
    "KARAIKUDI": ["KARAIKUDI-PG"], "MADURAI": ["MADURAI-PG"], "KOLAR": ["KOLAR-PG"],
    "PUGALUR": ["PUGALUR HVDC", "PUGALUR-PG", "PUGALUR"],
    "PUGALUR GIS": ["PUGALUR HVDC", "PUGALUR-PG"], "PUGALUR HVAC": ["PUGALUR HVDC", "PUGALUR-PG"],
    "KARUR": ["PUGALUR-PG", "KARUR PS"], "KARUR PS": ["KARUR PS"],
    "TIRUNELVELI": ["TIRUNELVELI-PG", "ABISHEKAPATTI"], "THIRUNELVELI": ["TIRUNELVELI-PG", "ABISHEKAPATTI"],
    "TUTICORIN PS": ["TUTICORIN-PS"],
    "UDUMALPET": ["MYWADI", "UDUMALPET"], "UDMALPET": ["MYWADI", "UDUMALPET"], "UDUMAPALET": ["MYWADI", "UDUMALPET"],
    "ARASUR": ["ARASUR"],
    "NAGAPATTINAM": ["NAGAPATINAM-PS"], "NAGAPATTANAM": ["NAGAPATINAM-PS"],
    "NEYVELI TS2": ["NLC STG2"], "NEYVELLI TS2": ["NLC STG2"],
    "NEYVELI TS2 EXP": ["NLC STG2 EXP"], "NEYVELLI TS2 EXP": ["NLC STG2 EXP"],
    "NEYVELI": ["NLC STG2", "NLC TNEB"], "NNTPS": ["NNTPP"], "ARIYALUR": ["ARIYALUR"],
    "PUDUCHERRY": ["PONDY"], "SVCHATRAM": ["S V CHATHRAM"], "SVCHATRM": ["S V CHATHRAM"],
    "KARAIKAL": ["KARAIKAL"], "VILLIANUR": ["VILLIANUR"],
    "PALAKKAD": ["PALAKKAD-PG"], "PALLAKAD": ["PALAKKAD-PG"], "EDAMON": ["EDAMON"],
    "TRIVANDRUM": ["TRIVANDRUM-PG"], "KOTTAYAM": ["KOTTAYAM"], "TRICHY": ["TRICHY-PG"],
    "TRICHUR HVDC": ["TRICHUR HVDC"], "KALVINDAPATTU": ["KALIVANTHAPATU"], "KALIVANTHAPATTU": ["KALIVANTHAPATU"],
    "SOMANAHALLI": ["SOMANAHALLI-PG"], "SOMANHALLI": ["SOMANAHALLI-PG"], "NELLORE": ["NELLORE-PG"],
}
# POWERGRID ICT locations -> ICT inventory substations (400/230 kV only).
ICT_SUBSTATIONS = {
    "MADURAI": "MADURAI-PG", "KARAIKUDI": "KARAIKUDI-PG", "KARUR": "PUGALUR-PG", "HOSUR": "HOSUR-PG",
    "ARASUR": "ARASUR-PG", "UDUMALPET": "MYWADI", "THIRUNELVELI": "TIRUNELVELI-PG", "TRICHY": "TRICHY-PG",
    "KALIVANTHPATTU": "KALIVANTHAPATU", "PUDUCHERRY": "PONDY", "TUTICORIN GIS": "TTGS",
}
HVDC_POLES = {"RAIGARH-PUGALUR": ("L0548", 4), "PUGALUR-THRISSUR": ("L0549", 2)}
TN_HINTS = (
    "TANTRANSCO", "TNEB", "NLC", "NNTPS", "NTECL", "NPCIL", "PED", "ALMATY", "ALMTHY", "TIRUVALAM", "THIRUVALAM",
    "KALIVAN", "KALVIN", "SRIPER", "MADURAI", "TRICHY", "KARAIKUDI", "PUGALUR", "KARUR", "SALEM", "HOSUR",
    "ARASUR", "UDUMALPET", "UDMALPET", "UDUMAPALET", "TIRUNELVELI", "THIRUNELVELI", "TUTICORIN", "DHARMAPURI",
    "DHARAMPURI", "NAGAPATT", "ARIYALUR", "PUDUCHERRY", "BHAVINI", "BHAVNI", "KUDAMKULAM", "VALLUR",
)
_VOLTAGE = re.compile(r"^\s*(\d{3})\s*KV[\s-]*", re.I)
_CIRCUIT = re.compile(r"[\s-]+(\d)\s*$")
_ICT = re.compile(r"ICT[- ]?(\d)\s+AT\s+(.+?)\s*$", re.I)
_POLE = re.compile(r"HVDC\s+(.+?)\s+POLE-(\d)", re.I)


def _key(text: str) -> str:
    return " ".join(re.sub(r"\([^)]*\)", " ", text).upper().replace(".", "").split())


def circuit_ends(element: str) -> tuple[float | None, str, str, int | None] | None:
    """Voltage, the two ends and the circuit number of a POWERGRID circuit name."""
    voltage = _VOLTAGE.match(element)
    rest = element[voltage.end():] if voltage else element
    number = _CIRCUIT.search(rest)
    if number:
        rest = rest[: number.start()]
    parts = [_key(part) for part in rest.split("-") if _key(part)]
    if len(parts) != 2:
        return None
    return (float(voltage.group(1)) if voltage else None, parts[0], parts[1],
            int(number.group(1)) if number else None)


def read_circuits(path: Path = WORKBOOK) -> pd.DataFrame:
    circuits = pd.read_excel(path, sheet_name="circuits")
    circuits = circuits[circuits["rated"].astype(bool) & circuits.capacity_mw.gt(0)].copy()
    circuits["kv"] = pd.to_numeric(circuits.kv, errors="coerce")
    return circuits


def match_circuit(element: str, circuits: pd.DataFrame) -> str | None:
    """Workbook line id of a POWERGRID circuit, or None."""
    parsed = circuit_ends(element)
    if parsed is None:
        return None
    kv, a, b, number = parsed
    same_kv = circuits if kv is None else circuits[(circuits.kv - kv).abs() <= 10]
    for code_a in ALIASES.get(a, []):
        for code_b in ALIASES.get(b, []):
            rows = same_kv[((same_kv.frm == code_a) & (same_kv.to == code_b))
                           | ((same_kv.frm == code_b) & (same_kv.to == code_a))]
            if rows.empty:
                continue
            rows = rows.assign(order=pd.to_numeric(rows.circuit, errors="coerce")).sort_values(["order", "line_id"])
            if len(rows) == 1:
                return str(rows.line_id.iloc[0])
            if number is not None:
                exact = rows[rows.order == number]
                if len(exact) == 1:
                    return str(exact.line_id.iloc[0])
                if number <= len(rows):
                    return str(rows.line_id.iloc[number - 1])
            return str(rows.line_id.iloc[0])
    return None


def match_ict(element: str, units: pd.DataFrame) -> tuple[str, int] | None:
    if "765/400" in element:
        return None
    match = _ICT.search(element)
    if not match:
        return None
    bus = ICT_SUBSTATIONS.get(_key(match.group(2)))
    number = int(match.group(1))
    if bus is None or units[(units.bus == bus) & (units.ict_id == number) & (units.kv == "400/230")].empty:
        return None
    return bus, number


def match_pole(element: str) -> tuple[str, float] | None:
    match = _POLE.search(element)
    if not match:
        return None
    link = HVDC_POLES.get(_key(match.group(1)).replace(" ", ""))
    return (link[0], 1.0 / link[1]) if link else None


def map_outages(outages: pd.DataFrame, circuits: pd.DataFrame, units: pd.DataFrame,
                source: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, unmapped = [], []
    for outage in outages[outages.category.isin(["planned", "forced"])].itertuples():
        base = {"source": source, "element": outage.element, "category": outage.category, "code": outage.code,
                "start": outage.start, "end": outage.end, "reason": outage.reason}
        kind = line_id = bus = ict_id = None
        share = 1.0
        if outage.object_type == "CKT":
            line_id = match_circuit(outage.element, circuits)
            kind = "circuit" if line_id else None
        elif outage.object_type == "XMER":
            found = match_ict(outage.element, units)
            if found:
                kind, (bus, ict_id) = "ict", found
        elif outage.object_type == "VALVE_HALL":
            found = match_pole(outage.element)
            if found:
                kind, (line_id, share) = "hvdc_pole", found
        if kind is None:
            if outage.object_type in {"CKT", "XMER", "VALVE_HALL"} and any(h in outage.element.upper() for h in TN_HINTS):
                unmapped.append({**base, "object_type": outage.object_type})
            continue
        rows.append({**base, "kind": kind, "line_id": line_id, "bus": bus, "ict_id": ict_id,
                     "ict_kv": "400/230" if kind == "ict" else None, "share": share})
    return pd.DataFrame(rows), pd.DataFrame(unmapped)


def maintenance_norms(mapped: pd.DataFrame, elements: pd.DataFrame, circuits: pd.DataFrame,
                      units: pd.DataFrame, source: str) -> pd.DataFrame:
    """Planned hours per element and year, and the typical shutdown length, by kind."""
    start, end = (pd.Timestamp(day) for day in COVERAGE[source])
    years = (end - start) / pd.Timedelta(days=365)
    listed = {
        "circuit": {match_circuit(e, circuits) for e in elements.loc[elements.object_type.eq("CKT"), "element"]} - {None},
        "ict": {match_ict(e, units) for e in elements.loc[elements.object_type.eq("XMER"), "element"]} - {None},
    }
    planned = mapped[mapped.category.eq("planned") & mapped.kind.isin(listed)].copy()
    planned["hours"] = (planned.end - planned.start).dt.total_seconds() / 3600.0
    routine = planned[planned.hours <= LONG_OUTAGE_DAYS * 24]
    rows = []
    for kind, members in listed.items():
        own = routine[routine.kind.eq(kind)]
        rows.append({
            "kind": kind,
            "elements_listed": len(members),
            "planned_outages": len(own),
            "planned_hours": float(own.hours.sum()),
            "hours_per_element_year": float(own.hours.sum() / max(len(members), 1) / years),
            "outages_per_element_year": float(len(own) / max(len(members), 1) / years),
            "mean_outage_hours": float(own.hours.mean()) if len(own) else np.nan,
            "median_outage_hours": float(own.hours.median()) if len(own) else np.nan,
            "source": f"{source} {COVERAGE[source][0]} to {COVERAGE[source][1]}, outages over {LONG_OUTAGE_DAYS:.0f} days left out",
        })
    return pd.DataFrame(rows)


def build() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    outages = pd.read_csv(POWERGRID, parse_dates=["start", "end"])
    elements = pd.read_csv(POWERGRID_ELEMENTS)
    circuits = read_circuits()
    units = pd.read_csv(ICTS)
    mapped, unmapped = map_outages(outages, circuits, units, "powergrid")
    mapped = mapped.sort_values(["kind", "line_id", "bus", "ict_id", "start"], na_position="last").reset_index(drop=True)
    norms = maintenance_norms(mapped, elements, circuits, units, "powergrid")
    return mapped, unmapped, norms


def main() -> None:
    mapped, unmapped, norms = build()
    mapped.to_csv(OUTPUT, index=False)
    unmapped.to_csv(UNMAPPED, index=False)
    norms.to_csv(NORMS, index=False)
    counts = mapped.groupby(["kind", "category"]).size().to_dict()
    print(f"{len(mapped)} mapped outages {counts}; {len(unmapped)} Tamil Nadu outages unmapped")
    print(norms.to_string(index=False))


if __name__ == "__main__":
    main()
