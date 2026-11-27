"""Transmission outages mapped to the model's circuits, transformers and HVDC poles, FY2025-26.

    python scripts/data_preparation/prepare_transmission_outages.py

Two sources, both parsed into ``data/source``:

- POWERGRID's Southern Region-II outage statements
  (``powergrid_sop_fy2025_26/powergrid_sr2_outages_fy2025_26.csv``, from
  ``prepare_powergrid_outages.py``): POWERGRID's own elements, April-September
  2025, with exact outage codes;
- SRLDC's monthly System Operation Reports
  (``srldc_system_operation_reports_fy2025_26/srldc_transmission_outages_fy2025_26.csv``,
  from ``prepare_srldc_outages.py``): every owner, TANTRANSCO included,
  April 2025-March 2026.

Every planned and forced outage is mapped to an element of the model:

- a circuit of the grid workbook (``line_id``), when both its ends and its
  voltage match a workbook circuit. Only circuits between balancing areas or
  to neighbouring states are in the workbook, so outages of circuits inside
  an area are left out;
- a 400/230 or 400/110 kV transformer of the ICT inventory (``bus``,
  ``ict_id``, ``ict_kv``). The 765/400 kV transformers are not modelled (both
  voltages are one bus);
- a pole of the Raigarh-Pugalur (four poles) or Pugalur-Thrissur (two poles)
  HVDC link, as its share of the link (POWERGRID only; the model does not
  derate the HVDC links, see ``scripts/grid_outages.py``).

The sources overlap on POWERGRID's elements from April to September 2025.
There, an SRLDC outage of a model element that overlaps a POWERGRID outage of
the same element in time is dropped, as the same event. An SRLDC outage that
no report shows revived ends when the same element's next outage starts, or
else at the end of FY2025-26 (it was still out on 31 March 2026).

Outages switched by SRLDC for voltage or power regulation are dropped (see
``prepare_powergrid_outages.py`` and ``prepare_srldc_outages.py``). Writes:

``data/model_inputs/tn_transmission_outages_FY2025_26.csv``
    One row per mapped outage: source, element, kind, model element, share of
    the element out, category (planned/forced), start, end, reason.
``data/model_inputs/tn_transmission_outages_unmapped_FY2025_26.csv``
    Tamil Nadu and Puducherry outages that match no model element, for review.
``data/model_inputs/transmission_maintenance_norms_FY2025_26.csv``
    Planned outage per element and year, by kind, for the optimised schedule.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
POWERGRID = ROOT / "data" / "source" / "powergrid_sop_fy2025_26" / "powergrid_sr2_outages_fy2025_26.csv"
WORKBOOK = ROOT / "data" / "model_inputs" / "TN_9BA_with_interconnectors_pypsa_FY2025-26.xlsx"
ICTS = ROOT / "data" / "source" / "srldc_transmission_elements" / "tn_icts_2026-03.csv"
OUTPUT = ROOT / "data" / "model_inputs" / "tn_transmission_outages_FY2025_26.csv"
UNMAPPED = ROOT / "data" / "model_inputs" / "tn_transmission_outages_unmapped_FY2025_26.csv"
NORMS = ROOT / "data" / "model_inputs" / "transmission_maintenance_norms_FY2025_26.csv"
SRLDC = (ROOT / "data" / "source" / "srldc_system_operation_reports_fy2025_26"
         / "srldc_transmission_outages_fy2025_26.csv")
# Months each source covers [start, end).
COVERAGE = {"powergrid": ("2025-04-01", "2025-10-01"), "srldc": ("2025-04-01", "2026-04-01")}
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
# SRLDC substation names (System Operation Reports) -> workbook substation codes, most likely first.
# The 400 kV PG substations carry "_PG" or no suffix, TANTRANSCO's 230 kV ones "_TN" or "(TN)".
SRLDC_ALIASES = {
    "ACHARAPAKAM": ["ACHARAPAKKAM"], "ALAMATHY": ["ALAMATHI"], "ARASUR": ["ARASUR"], "ARIYALUR": ["ARIYALUR"],
    "ARNI": ["ARANI"], "BHAVANI": ["BHAVINI"], "CHITTOOR": ["CHITTOOR"],
    "CHITTOOR_AP": ["CHITTOOR", "CHITTOOR 220/132"],
    "CUDDAPAH": ["CUDDAPAH"], "DHARMAPURI": ["DHARAMAPURI"], "ECHUR": ["ECHUR"], "EDAMON": ["EDAMON"],
    "GOBI": ["GOBI"], "GUMMIDIPOONDI": ["GUMMIDIPOONDI"], "HOSUR": ["HOSUR", "HOSUR-PG"], "HOSUR_PG": ["HOSUR-PG"],
    "INGUR": ["INGUR"], "KADALANGUDI": ["KADALANGUDY"], "KADAPERI": ["KADAPERI"],
    "KALVENDAPATTU": ["KALIVANTHAPATU"], "KAMUDHI": ["KAMUTHI"], "KANCHIPURAM": ["KANCHIPURAM"],
    "KARAIKUDI": ["KARAIKUDI-PG"], "KARAIKUDI(TN)": ["KARAIKUDI 230/110"], "KARAMADAI": ["KARAMADAI"],
    "KARUR_PS": ["KARUR PS"], "KARUVALUR": ["KARUVALUR"], "KAYATHAR": ["KAYATHAR", "KAYATHAR 230/110"],
    "KAYATHAR(TN)": ["KAYATHAR 230/110"], "KOLAR_AC": ["KOLAR-PG"], "KORATTUR": ["KORATTUR"],
    "KOTTAYAM": ["KOTTAYAM"], "KURUKATHI": ["KURKATHI"], "MADURAI_PG": ["MADURAI-PG"], "MTPS_ST_III": ["MTPS-3"],
    "NAGAPATTNAM_PS": ["NAGAPATINAM-PS"], "NCPS": ["NORTH CHENNAI PS"], "NCTPS_STAGE_II": ["NCTPS STG2"],
    "NELLORE_PG": ["NELLORE-PG"], "NEYVELI_TS_II": ["NLC STG2"], "NEYVELI_TS2_EXP": ["NLC STG2 EXP"],
    "NLC": ["NLC TNEB"], "NLC_TNEB": ["NLC TNEB"], "NNTPP": ["NNTPP"], "OTTAPIDARAM": ["OTTAPIDARAM"], "PALAKKAD": ["PALAKKAD-PG"],
    "PALAVADI": ["PALAVADI"], "PALLIVASAL": ["PALLIVASAL"], "PARAMATHY": ["PARAMATHY"],
    "PUDUCHERRY": ["PONDY"], "PUDUKKOTTAI": ["PUDUKOTAI"], "PUGALUR": ["PUGALUR-PG", "PUGALUR"],
    "PUGALUR(TN)": ["PUGALUR"], "PUGALUR HVDC": ["PUGALUR HVDC"], "RASIPALYAM": ["RASIPALAYAM"],
    "SABARIGIRI": ["SABARIGIRI"], "SALEM": ["SALEM-PG", "SALEM"], "SEMBATTI": ["SEMPATTI"],
    "SRIPERUMBADUR": ["SRIPERUMBUDUR"], "STCMS": ["STCMS"], "SUNGAVARACHATRAM": ["S V CHATHRAM"],
    "THAPPUKUNDU": ["THAPAKUNDU"], "THARAMANI": ["TARAMANI"], "THENI": ["THENI"],
    "THIRUVALAM": ["THIRUVALAM-PG"], "THIRUVALAM_TN": ["THIRUVALAM-TN", "THIRUVALAM 230/110"],
    "TIRUVALAM_TN": ["THIRUVALAM-TN", "THIRUVALAM 230/110"], "TUMKUR": ["TUMKUR-PG"],
    "SOMANAHALLI": ["SOMANAHALLI-PG"], "YERRAANDAHALLI": ["YERANDAHALLI"], "KARAIKAL": ["KARAIKAL"],
    "VILLIANUR": ["VILLIANUR"], "SINGARAPET": ["SINGARAPET"], "PERAMBALUR": ["PERMBALUR"],
    "TIRUVANNAMALAI": ["THIRUVANAMALAI"], "ALUNDUR": ["ALUNDUR"], "MOSUR": ["MOSUR"], "TARAMANI": ["TARAMANI"],
    "TIRUNELVELI": ["TIRUNELVELI-PG"], "TRICHY": ["TRICHY-PG"], "TRIVANDRUM": ["TRIVANDRUM-PG"],
    "TRICHUR": ["TRICHUR HVDC"], "THRISSUR HVDC": ["TRICHUR HVDC"], "TTPS": ["TTPS"],
    "TUTICORIN_PS": ["TUTICORIN-PS"], "UDUMALPET": ["UDUMALPET", "MYWADI"], "UDUMALPET_PG": ["MYWADI"],
    "VALAYAPATTY": ["VALAYAPATTY"], "VALLUR": ["VALLUR"], "VEERAPURAM": ["VEERAPURAM"],
    "VELLALAVIDUTHI": ["VELLALVDUTHI"],
}
# SRLDC transformer locations -> ICT inventory substations (400/230 and 400/110 kV).
SRLDC_ICT_SUBSTATIONS = {
    "ALAMATHY": "ALAMATHI", "ANAIKADAVU": "ANAIKADAVU", "ARASUR_PG": "ARASUR-PG", "HOSUR_PG": "HOSUR-PG",
    "KALVENDAPATTU": "KALIVANTHAPATU", "KAMUDHI": "KAMUTHI", "KANARPATTI": "KANARPATTI",
    "KARAIKUDI": "KARAIKUDI-PG", "KARAMADAI": "KARAMADAI", "KARUR PS": "KARUR PS",
    "KAYATHAR": "KAYATHAR 400/230/110", "KORATTUR": "KORATTUR", "KUDANKULAM": "KKNPP",
    "MADURAI_PG": "MADURAI-PG", "MANALI": "MANALI", "MTPS_ST_III": "MTPS-3", "NEYVELI_TS_II": "NLC STG2",
    "NNTPP": "NNTPP", "NTPL": "NTPL", "PALAVADI": "PALAVADI", "PUDUCHERRY": "PONDY", "PUGALUR": "PUGALUR-PG",
    "PULIYANTHOPE": "PULIYANTHOP", "RASIPALYAM": "RASIPALAYAM", "SALEM_TN": "SALEM-TN",
    "SHOLINGANALLUR": "SHOLINGANALLUR", "SRIPERUMBADUR_TN": "SRIPERUMBUDUR", "SUNGAVARACHATRAM": "S V CHATHRAM",
    "THAPPUKUNDU": "THAPAKUNDU", "THENNAMPATTY": "THENAMPATTY", "THIRUVALAM_TN": "THIRUVALAM-TN 400/230",
    "TIRUNELVELI": "TIRUNELVELI-PG", "TRICHY": "TRICHY-PG", "TTGS": "TTGS", "UDUMALPET_PG": "MYWADI",
    "VELLALAVIDUTHI": "VELLALAVIDUTHI",
}
# Substations outside Tamil Nadu and Puducherry among the names above (ends of interstate ties).
SRLDC_OUTSIDE_TN = {"CHITTOOR", "CHITTOOR_AP", "CUDDAPAH", "EDAMON", "KOLAR_AC", "KOTTAYAM", "NELLORE_PG",
                    "PALAKKAD", "PALLIVASAL", "SABARIGIRI", "TRIVANDRUM", "TRICHUR", "THRISSUR HVDC"}
SRLDC_TN_OWNERS = {"TANTRANSCO", "TNPGCL", "TANGEDCO", "NLC", "NTPL", "NTECL", "NPCIL", "PED"}
SRLDC_TN_PLACES = (set(SRLDC_ALIASES) | set(SRLDC_ICT_SUBSTATIONS) | {
    "MAPS", "KUDANKULAM", "KUDANKULAM 3&4", "MANALI", "SIRUSERI", "VILLIANUR", "KARAIKAL", "BAHOOR", "UDANGUDI",
    "ETTAYAPURAM", "KANARPATTI", "THENNAMPATTY", "SHOLINGANALLUR", "PULIYANTHOPE", "ANAIKADAVU", "VIRUDHUNAGAR",
    "TIRUPPUR", "UDAYATHOOR", "ULUNDURPET", "VEERANAM", "S R PUDUR", "S P KOIL", "THONDAMANDALAM", "NTPL", "SEPC",
    "TTGS", "CEPL", "MEPL", "ILFS", "TIRUPATTUR", "SPRING_PUGALUR", "NLC MINES", "NEYVELI_TS1_EXP", "GURUBARAPALLI",
}) - SRLDC_OUTSIDE_TN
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


def match_circuit(element: str, circuits: pd.DataFrame, aliases: dict | None = None,
                  parse=None) -> str | None:
    """Workbook line id of a circuit name (POWERGRID's by default), or None."""
    aliases = ALIASES if aliases is None else aliases
    parsed = (parse or circuit_ends)(element)
    if parsed is None:
        return None
    kv, a, b, number = parsed
    same_kv = circuits if kv is None else circuits[(circuits.kv - kv).abs() <= 10]
    for code_a in aliases.get(a, []):
        for code_b in aliases.get(b, []):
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


def srldc_circuit_ends(element: str) -> tuple[float | None, str, str, int | None] | None:
    """Voltage, the two ends and the circuit number of an SRLDC line name ("400KV-ALAMATHY-TIRUVALAM_TN-1")."""
    element = re.sub(r"NLC-TNEB", "NLC_TNEB", element, flags=re.I)
    match = re.match(r"^\s*(\d{3})\s*KV-(.+?)\s*$", element, re.I)
    if not match or "/" in element.split("-")[0]:
        return None
    rest = match.group(2)
    number = re.search(r"-\s*(\d)\s*$", rest)
    if number:
        rest = rest[: number.start()]
    parts = [" ".join(part.upper().split()) for part in rest.split("-") if part.strip()]
    if len(parts) != 2:
        return None
    return float(match.group(1)), parts[0], parts[1], int(number.group(1)) if number else None


def match_srldc_ict(element: str, units: pd.DataFrame) -> tuple[str, int, str] | None:
    """Inventory substation, unit number and ratio of an SRLDC transformer name ("400KV/230KV KORATTUR-ICT-3")."""
    match = re.match(r"^\s*400KV/(230|110)KV\s+(.+?)\s*-\s*ICT\s*-?\s*(\d+)\s*$", element, re.I)
    if not match:
        return None
    kv, place, number = f"400/{match.group(1)}", " ".join(match.group(2).upper().split()), int(match.group(3))
    bus = SRLDC_ICT_SUBSTATIONS.get(place)
    if bus is None or units[(units.bus == bus) & (units.ict_id == number) & (units.kv == kv)].empty:
        return None
    return bus, number, kv


def _tamil_nadu(outage) -> bool:
    """An SRLDC element owned by a Tamil Nadu or Puducherry utility, or with an end in the state."""
    if str(outage.owner) in SRLDC_TN_OWNERS:
        return True
    ends = srldc_circuit_ends(outage.element)
    places = set(ends[1:3]) if ends else set()
    ict = re.match(r"^\s*\d{3}KV/\d{3}KV\s+(.+?)\s*-\s*ICT", outage.element, re.I)
    if ict:
        places.add(" ".join(ict.group(1).upper().split()))
    return bool(places & SRLDC_TN_PLACES)


def map_srldc(outages: pd.DataFrame, circuits: pd.DataFrame, units: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Map SRLDC's lines and transformers to model elements (HVDC poles are left to POWERGRID's record)."""
    rows, unmapped = [], []
    for outage in outages[outages.category.isin(["planned", "forced"])].itertuples():
        base = {"source": "srldc", "element": outage.element, "category": outage.category, "code": "",
                "start": outage.start, "end": outage.end, "reason": outage.reason,
                "report_months": outage.report_months}
        kind = line_id = bus = ict_id = ict_kv = None
        if outage.element_type == "line":
            line_id = match_circuit(outage.element, circuits, SRLDC_ALIASES, srldc_circuit_ends)
            kind = "circuit" if line_id else None
        elif outage.element_type == "ict":
            found = match_srldc_ict(outage.element, units)
            if found:
                kind, (bus, ict_id, ict_kv) = "ict", found
        if kind is None:
            if outage.element_type in {"line", "ict"} and _tamil_nadu(outage):
                unmapped.append({**base, "object_type": outage.element_type})
            continue
        rows.append({**base, "kind": kind, "line_id": line_id, "bus": bus, "ict_id": ict_id, "ict_kv": ict_kv,
                     "share": 1.0})
    return pd.DataFrame(rows), pd.DataFrame(unmapped)


def _keys(frame: pd.DataFrame) -> pd.Series:
    ict = frame.kind.eq("ict")
    ids = pd.to_numeric(frame.ict_id, errors="coerce").fillna(0).astype(int).astype(str)
    return (frame.bus.astype(str) + "#" + frame.ict_kv.astype(str) + "#" + ids).where(ict, frame.line_id.astype(str))


def close_open_outages(mapped: pd.DataFrame, end: str) -> pd.DataFrame:
    """Give every SRLDC outage without a reported revival an end.

    A report lists an outage that runs past the month end again in the month
    of its revival, with the revival time. An outage listed without a revival
    and never again was therefore back in service by the end of the last
    month that lists it (or still out at ``end`` when that is the final
    month); it ends then, or earlier when the element's next outage starts.
    """
    frame = mapped.assign(key=_keys(mapped)).sort_values(["key", "start"])
    following = frame.groupby("key").start.shift(-1)
    last_listed = pd.to_datetime(frame.report_months.str.split().str[-1] + "-01") + pd.offsets.MonthBegin(1)
    month_end = last_listed.clip(upper=pd.Timestamp(end))
    bound = pd.concat([following, month_end], axis=1).min(axis=1)
    open_ = frame.end.isna()
    frame.loc[open_, "end"] = bound[open_]
    reason = np.where(following.lt(month_end), "next outage",
                      np.where(month_end.ge(pd.Timestamp(end)), "still out at year end", "end of last listed month"))
    frame["revival"] = np.where(open_, reason, "reported")
    return frame.drop(columns="key").sort_index()


def merge_sources(powergrid: pd.DataFrame, srldc: pd.DataFrame) -> pd.DataFrame:
    """POWERGRID's record plus the SRLDC outages that do not repeat one of its outages."""
    if powergrid.empty:
        return srldc
    pg = powergrid.assign(key=_keys(powergrid))
    sr = srldc.assign(key=_keys(srldc))
    keep = []
    for row in sr.itertuples():
        same = pg[pg.key.eq(row.key)]
        keep.append(not ((same.start < row.end) & (same.end > row.start)).any())
    return pd.concat([pg[pg.columns.drop("key")], sr.loc[keep, sr.columns.drop("key")]], ignore_index=True)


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


def maintenance_norms(mapped: pd.DataFrame, listed: dict[str, set], start: str, end: str,
                      label: str) -> pd.DataFrame:
    """Planned hours per element and year, and the typical shutdown length, by kind.

    ``listed`` holds the model elements of each kind the record covers; the
    rates are per listed element and year of ``start``-``end``.
    """
    years = (pd.Timestamp(end) - pd.Timestamp(start)) / pd.Timedelta(days=365)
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
            "source": f"{label} {start} to {end}, outages over {LONG_OUTAGE_DAYS:.0f} days left out",
        })
    return pd.DataFrame(rows)


def model_elements(circuits: pd.DataFrame, units: pd.DataFrame) -> dict[str, set]:
    """Every workbook AC circuit and every 400/230 and 400/110 kV unit of the ICT inventory."""
    ac = circuits[circuits.circuit.astype(str).ne("Bipole")]
    icts = units[units.kv.isin(["400/230", "400/110"])]
    return {"circuit": set(ac.line_id.astype(str)),
            "ict": {f"{u.bus}#{u.kv}#{int(u.ict_id)}" for u in icts.itertuples()}}


def build() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    circuits = read_circuits()
    units = pd.read_csv(ICTS)
    powergrid, unmapped_pg = map_outages(pd.read_csv(POWERGRID, parse_dates=["start", "end"]), circuits, units,
                                         "powergrid")
    srldc_record = pd.read_csv(SRLDC, parse_dates=["start", "end"])
    srldc, unmapped_sr = map_srldc(srldc_record, circuits, units)
    srldc = close_open_outages(srldc, COVERAGE["srldc"][1])
    powergrid["revival"] = "reported"
    mapped = merge_sources(powergrid, srldc)
    mapped = mapped.sort_values(["kind", "line_id", "bus", "ict_id", "start"], na_position="last").reset_index(drop=True)
    unmapped = pd.concat([unmapped_pg, unmapped_sr], ignore_index=True)
    listed = model_elements(circuits, units)
    norm_record = mapped.assign(key=_keys(mapped))
    norm_record = norm_record[norm_record.key.isin(listed["circuit"] | listed["ict"])]
    norms = maintenance_norms(norm_record, listed, *COVERAGE["srldc"], "POWERGRID SR-II and SRLDC")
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
