"""Tamil Nadu's 400/230 kV grid substation by substation, 31 March 2026.

    python scripts/data_preparation/prepare_tn_substation_network.py
    uv run --no-project --with pymupdf --with pandas python scripts/data_preparation/prepare_tn_substation_network.py --compendium <pdf>

The model has one 400 kV and one 230 kV bus per balancing area. To give its
corridors and transformer branches impedances that behave like the real grid
(scripts/data_preparation/prepare_grid_equivalent.py), this script builds the
substation-level network they stand for:

- **Lines:** the "Transmission Line Details" of SRLDC's "Compendium of
  Southern Region Transmission Elements 2023" (status 31 May 2023). With
  ``--compendium`` every line with an end in Tamil Nadu is extracted again from
  the PDF into ``tn_lines_2023-05.csv``. The compendium is an internal SRLDC
  document, so only the extracted rows are kept in the repository.
- **Changes to March 2026:** ``tn_line_changes_2023-06_2026-03.csv``, from the
  new lines and LILO tables of SRLDC's annual compendiums 2023-24, 2024-25
  and 2025-26: lines added, and lines removed where a LILO cut them.
  New 230 kV lines are not itemised in these sources, so the 230 kV network
  is that of May 2023 (as in the grid workbook).
- **Lines between areas and to other states** are the grid workbook's
  circuits (data/model_inputs/TN_9BA_with_interconnectors_pypsa_FY2025-26.xlsx,
  sheet ``circuits``), which already include the changes to March 2026; a
  compendium row that is not among them lies inside one area.
- **Transformers:** the units of ``tn_icts_2026-03.csv``.

Every substation gets a balancing area: lines inside an area join
substations of the same area, so each group of substations joined by such
lines is placed by its members whose area is known (the transformer
inventory, the two areas of each workbook circuit, the area named in
``tn_substation_areas.csv``). Puducherry's substations and the other states
are left out: the model joins them through controllable links.

Writes ``tn_substations.csv`` (substation, area, voltage levels, how the
area was found) and data/model_inputs/tn_substation_branches_FY2025_26.csv:
one row per circuit and transformer unit, with its two nodes
(``<substation>|upper`` for 400/765 kV, ``<substation>|lower`` for 230 kV and
below), reactance and resistance in ohm on a 400 kV base and the model
branch it belongs to.
"""

from __future__ import annotations

import argparse
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "source" / "srldc_transmission_elements"
LINES = SOURCE / "tn_lines_2023-05.csv"
CHANGES = SOURCE / "tn_line_changes_2023-06_2026-03.csv"
AREA_HINTS = SOURCE / "tn_substation_areas.csv"
YARDS = SOURCE / "tn_substation_yards.csv"
UNITS = SOURCE / "tn_icts_2026-03.csv"
SUBSTATIONS = SOURCE / "tn_substations.csv"
WORKBOOK = ROOT / "data" / "model_inputs" / "TN_9BA_with_interconnectors_pypsa_FY2025-26.xlsx"
BRANCHES = ROOT / "data" / "model_inputs" / "tn_substation_branches_FY2025_26.csv"

TN_AREAS = ("Chennai North", "Chennai South", "Coimbatore", "Erode", "Madurai", "Tirunelveli", "Trichy",
            "Vellore", "Villupuram")
# Puducherry is part of the AC grid (grid.puducherry: ac): its lines and transformers count like an area's.
GRID_AREAS = TN_AREAS + ("Puducherry",)
VOLTAGES = {"765", "400", "230", "220", "110"}
TOWERS = {"S/C", "D/C", "M/C", "Q/C"}
HEADER = {"Transmission Line Details", "Sno.", "Owner", "Voltage", "(kV)", "From Bus", "To Bus", "ID Tower",
          "Conductor", "Length", "(km)"}
Z_BASE_400 = 400.0**2 / 100.0  # ohm per unit on 100 MVA at 400 kV
UPPER_MIN_KV = 320
TRANSFORMER_REACTANCE_PU = 0.125  # on the unit's own rating, as in two_level_grid
MIN_LENGTH_KM = 1.0  # lines listed with 0 km (links inside a plant or substation complex)
# Owners of lines inside Tamil Nadu (a row "A+B" counts if one of them is here).
# Names repeat across states (RENEW, SUZLON), so only these rows are followed.
TN_OWNERS = {"TANTRANSCO", "TANGEDCO", "PGCIL", "NTPL", "NLC", "COASTAL", "ILFS", "NPCIL", "BETAM", "MYTRAH",
             "ORANGE", "GRT", "SPRING-PGLR", "TTGS_JSW", "TTGS_NTPC", "PONDY"}
# Different spellings of one substation in the line list, the grid workbook and
# the transformer inventory.
ALIASES = {
    "ALANDUR": "ALANDUR CMRL",
    "KAYATHAR": "KAYATHAR 400/230/110",
    "VELLALAVIDUTHI": "VELLALVDUTHI",
    "KALIVANDAPATTU": "KALIVANTHAPATU",
    "THENNAMPATTY": "THENAMPATTY",
    "THAPPAGUNDU": "THAPAKUNDU",
}


# ---------------------------------------------------------------- extraction
KV_CELL = re.compile(r"^(765|400|230|220|132|110|66)(@(400|230|220))?$")
RATIO_CELL = re.compile(r"^\d{3}(/\d{2,3})+$")  # "400/230/110" continuing a bus name
DECIMAL = re.compile(r"^\d+(\.\d+)?$")


def _row_start(cells: list[str], j: int) -> bool:
    """Whether cell j starts a row: a number, an owner and a voltage."""
    return (j + 2 < len(cells) and cells[j].isdigit() and not cells[j + 1][:1].isdigit()
            and bool(KV_CELL.match(cells[j + 2])))


def parse_line_cells(cells: list[str]) -> pd.DataFrame:
    """Line rows from the compendium's table cells (one cell per text line, as PyMuPDF gives them).

    A row is: number, owner, kV, from bus, to bus, circuit, tower, conductor,
    length. A bus name may run over two cells ("KAYATHAR", "400/230/110"), a
    mixed conductor over several ("... KUNDAH", "+ SINGLE ACSR ZEBRA"), and
    "765@400" is a 765 kV line operated at 400 kV. Rows that do not fit are
    returned with ``parsed`` False and their cells in ``raw``.
    """
    rows, i = [], 0
    while i < len(cells):
        if not _row_start(cells, i):
            i += 1
            continue
        start = i
        tower_at = next((k for k in range(i + 3, min(i + 10, len(cells))) if cells[k] in TOWERS), None)
        nxt = next((k for k in range(i + 3, len(cells)) if _row_start(cells, k)), len(cells))
        if tower_at is None or tower_at > nxt:
            rows.append({"sno": int(cells[i]), "parsed": False, "raw": "|".join(cells[i:nxt])})
            i = nxt
            continue
        names = cells[i + 3:tower_at]
        circuit = ""
        if names and re.match(r"^\d+[A-Z]?$", names[-1]):
            circuit, names = names[-1], names[:-1]
        merged: list[str] = []
        for cell in names:
            if merged and RATIO_CELL.match(cell):
                merged[-1] = f"{merged[-1]} {cell}"
            else:
                merged.append(cell)
        tail = cells[tower_at + 1:nxt]
        length = tail[-1] if tail and DECIMAL.match(tail[-1]) else ""
        conductor = " ".join(tail[:-1] if length else tail)
        kv = KV_CELL.match(cells[i + 2])
        ok = len(merged) == 2 and bool(conductor)
        rows.append({"sno": int(cells[i]), "owner": cells[i + 1], "kv": int(kv.group(3) or kv.group(1)),
                     "kv_design": int(kv.group(1)), "bus0": merged[0] if ok else None,
                     "bus1": merged[1] if ok else None, "circuit": circuit, "tower": cells[tower_at],
                     "conductor": re.sub(r"\s+", " ", conductor).strip(),
                     "length_km": float(length) if length else np.nan, "parsed": ok,
                     "raw": "" if ok else "|".join(cells[start:nxt])})
        i = nxt
    return pd.DataFrame(rows)


def extract_compendium(pdf: Path) -> pd.DataFrame:
    import fitz  # PyMuPDF

    cells = []
    for page in fitz.open(pdf):
        text = page.get_text("text")
        if "Transmission Line Details" not in text or "Inter-Connecting Transformer" in text:
            continue
        cells += [c.strip() for c in text.splitlines()
                  if c.strip() and c.strip() not in HEADER and not c.strip().startswith("Compendium of Southern")]
    return parse_line_cells(cells)


# ------------------------------------------------------------------- inputs
def canonical(name: object) -> str:
    name = re.sub(r"\s+", " ", str(name)).strip()
    return ALIASES.get(name, name)


def read_workbook_circuits(path: Path = WORKBOOK) -> pd.DataFrame:
    """The grid workbook's circuits between areas and to other states, with the compendium row of each."""
    circuits = pd.read_excel(path, sheet_name="circuits")
    circuits["sno"] = pd.to_numeric(circuits.source.str.extract(r"row (\d+)$")[0], errors="coerce")
    circuits["tie"] = ~(circuits.ba_from.isin(GRID_AREAS) & circuits.ba_to.isin(GRID_AREAS))
    circuits["frm"] = circuits.frm.map(canonical)
    circuits["to"] = circuits["to"].map(canonical)
    return circuits


def read_changes(path: Path = CHANGES) -> pd.DataFrame:
    changes = pd.read_csv(path, dtype={"circuit": str})
    unknown = set(changes.change) - {"add", "remove", "rename"}
    if unknown:
        raise ValueError(f"Unknown line changes {sorted(unknown)}")
    for column in ("bus0", "bus1"):
        changes[column] = changes[column].map(lambda v: canonical(v) if isinstance(v, str) else v)
    return changes


def read_yards(units: pd.DataFrame, path: Path = YARDS) -> pd.DataFrame:
    """Each transformer substation's 400 kV and 230 kV bus in the line list (default: its own name)."""
    given = pd.read_csv(path)
    yards = pd.DataFrame({"substation": sorted(set(units.bus))}).merge(given, on="substation", how="left")
    for level in ("upper", "lower"):
        yards[level] = yards[level].fillna(yards.substation).map(canonical)
    return yards


def compendium_rows(lines: pd.DataFrame, changes: pd.DataFrame) -> pd.DataFrame:
    """Compendium lines after the changes to March 2026: removals dropped, renamed ends replaced."""
    lines = lines.copy()
    lines["bus0"], lines["bus1"] = lines.bus0.map(canonical), lines.bus1.map(canonical)
    for row in changes[changes.change.eq("rename")].itertuples():
        target = lines.sno.eq(row.sno)
        if not target.any():
            raise ValueError(f"Renamed line {row.sno} is not in the compendium rows")
        for column in ("bus0", "bus1"):
            if isinstance(getattr(row, column), str):
                lines.loc[target, column] = getattr(row, column)
    removed = changes.loc[changes.change.eq("remove"), "sno"].astype(int)
    missing = sorted(set(removed) - set(lines.sno))
    if missing:
        raise ValueError(f"Removed lines {missing} are not in the compendium rows")
    return lines[~lines.sno.isin(removed)].assign(source=lambda f: "compendium 2023 row " + f.sno.astype(str))


def added_rows(changes: pd.DataFrame) -> pd.DataFrame:
    added = changes[changes.change.eq("add")].copy()
    added["sno"] = np.nan
    return added[["sno", "owner", "kv", "bus0", "bus1", "circuit", "tower", "conductor", "length_km", "source"]]


# ------------------------------------------------------------ Tamil Nadu
def tamil_nadu_owner(lines: pd.DataFrame) -> pd.Series:
    return lines.owner.astype(str).str.split("+").map(lambda owners: bool(set(owners) & TN_OWNERS))


def tamil_nadu_substations(lines: pd.DataFrame, circuits: pd.DataFrame, yards: pd.DataFrame,
                           units: pd.DataFrame) -> set[str]:
    """Substations in Tamil Nadu: reached from the known ones over lines that are not interstate ties.

    Known: both buses of the transformer substations in Tamil Nadu's areas and
    both ends of the workbook's circuits between Tamil Nadu areas (the
    workbook does not say which end of a tie is in Tamil Nadu). A compendium
    row that is a workbook tie does not lead on; any other row from a Tamil
    Nadu substation ends in Tamil Nadu.
    """
    tn_units = units[units.area.isin(GRID_AREAS)]
    known = set(yards.loc[yards.substation.isin(tn_units.bus), ["upper", "lower"]].stack())
    inside = ~circuits.tie
    known |= set(circuits.loc[inside, "frm"]) | set(circuits.loc[inside, "to"])
    ties = set(circuits.loc[circuits.tie, "sno"].dropna().astype(int))
    neighbours = defaultdict(set)
    for row in lines[tamil_nadu_owner(lines)].itertuples():
        if row.sno in ties:
            continue
        neighbours[row.bus0].add(row.bus1)
        neighbours[row.bus1].add(row.bus0)
    found, queue = set(known), list(known)
    while queue:
        bus = queue.pop()
        for other in neighbours[bus] - found:
            found.add(other)
            queue.append(other)
    return found


# ------------------------------------------------------------------ areas
class _Groups:
    """Union-find over substation names."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self.parent.setdefault(item, item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def join(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)


def assign_areas(internal: pd.DataFrame, circuits: pd.DataFrame, yards: pd.DataFrame, units: pd.DataFrame,
                 hints: pd.DataFrame, substations: set[str]) -> pd.DataFrame:
    """Balancing area of every Tamil Nadu substation.

    Lines inside an area (``internal``) and the two buses of a transformer
    substation join substations into groups of one area. Each group's area is
    the one all its members' evidence allows: the transformer inventory, the
    pair of areas of every workbook circuit a member ends, and the hints.
    """
    groups = _Groups()
    for name in substations:
        groups.find(name)
    for row in internal.itertuples():
        groups.join(row.bus0, row.bus1)
    for row in yards.itertuples():
        if row.upper in substations and row.lower in substations:
            groups.join(row.upper, row.lower)
    evidence: dict[str, list[tuple[set[str], str]]] = defaultdict(list)
    area_of_unit = units.drop_duplicates("bus").set_index("bus").area
    for row in yards.itertuples():
        area = area_of_unit.get(row.substation)
        if area in GRID_AREAS:
            for name in {row.upper, row.lower} & substations:
                evidence[name].append(({area}, f"transformer inventory ({row.substation})"))
    for row in circuits.itertuples():
        pair = {row.ba_from, row.ba_to} & set(GRID_AREAS)
        for name in (row.frm, row.to):
            if name in substations:
                evidence[name].append((pair, f"workbook circuit {row.line_id}"))
    for row in hints.itertuples():
        name = canonical(row.substation)
        if name in substations:
            evidence[name].append(({row.area}, f"hint: {row.basis}"))
    members = defaultdict(list)
    for name in substations:
        members[groups.find(name)].append(name)
    rows = []
    for root, names in members.items():
        allowed, basis = set(GRID_AREAS), []
        for name in names:
            for areas, why in evidence.get(name, []):
                allowed &= areas
                basis.append(f"{name}: {why}")
        area = next(iter(allowed)) if len(allowed) == 1 else None
        status = "ok" if area else ("conflict" if not allowed else "ambiguous")
        for name in sorted(names):
            rows.append({"substation": name, "area": area, "group": root, "group_size": len(names),
                         "status": status, "candidates": ";".join(sorted(allowed)),
                         "basis": " | ".join(basis[:3]) + (" | ..." if len(basis) > 3 else "")})
    return pd.DataFrame(rows).sort_values(["area", "substation"], na_position="first").reset_index(drop=True)


# ------------------------------------------------------------- parameters
# Positive-sequence R and X in per unit per km per circuit on 100 MVA, from the
# compendium's "Transmission Line Parameters" (page 110); the 220 kV values
# serve 230 kV lines, re-based to 230 kV as in the grid workbook.
LINE_PARAMETERS = {
    (765, "HEXA", "ZEBRA", None): (2.096e-6, 4.360e-5),
    (765, "QUAD", "BERSIMIS", None): (1.951e-6, 4.880e-5),
    (400, "TWIN", "MOOSE", "S/C"): (1.862e-5, 2.075e-4),
    (400, "TWIN", "MOOSE", None): (1.800e-5, 1.923e-4),  # D/C and M/C
    (400, "TWIN", "LAPWING", "S/C"): (1.230e-5, 1.910e-4),
    (400, "TWIN", "LAPWING", None): (1.204e-5, 1.905e-4),
    (400, "TWIN", "AAAC MOOSE", None): (1.934e-5, 2.065e-4),
    (400, "TWIN", "HTLS", None): (1.76e-5, 1.96e-4),
    (400, "TRIPLE", "ZEBRA", None): (1.401e-5, 1.870e-4),
    (400, "QUAD", "ZEBRA", None): (1.050e-5, 1.590e-4),
    (400, "QUAD", "BERSIMIS", None): (7.416e-6, 1.560e-4),
    (400, "QUAD", "MOOSE", "S/C"): (9.167e-6, 1.580e-4),
    (400, "QUAD", "MOOSE", None): (9.177e-6, 1.582e-4),
    (400, "QUAD", "AAAC MOOSE", None): (9.790e-6, 1.676e-4),
    (220, "TWIN", "MOOSE", None): (4.304e-5, 5.819e-4),
    (220, "SINGLE", "ZEBRA", None): (1.440e-4, 8.220e-4),
    (220, "SINGLE", "DRAKE", None): (1.800e-4, 8.220e-4),
    (220, "SINGLE", "MOOSE", None): (1.547e-4, 8.249e-4),
    (220, "SINGLE", "KUNDAH", None): (1.547e-4, 8.249e-4),
    (220, "SINGLE", "AAAC ZEBRA", None): (1.547e-4, 8.249e-4),
    (220, "SINGLE", "HTLS", None): (1.16e-4, 8.80e-4),
}
# Smaller or unlisted conductors take the nearest listed one of the same bundle.
CONDUCTOR_FALLBACK = {"DEER": "DRAKE", "PANTHER": "DRAKE", "MINK": "DRAKE", "COYOTE": "DRAKE", "ERANAD": "HTLS",
                      "ACCC DRAKE": "HTLS", "AL59 MOOSE": "MOOSE", "AAAC MOOSE": "MOOSE", "INVAR": "HTLS",
                      "GAP": "HTLS", "LAPWING": "MOOSE", "BERSIMIS": "MOOSE", "ZEBRA": "MOOSE"}
# Underground XLPE cable (Chennai), any size: about 0.02 ohm/km and 0.11 ohm/km
# at 220 kV. Not in the compendium's table; assumed.
CABLE_220 = (0.02 / 484.0, 0.11 / 484.0)
BUNDLES = ("SINGLE", "TWIN", "TRIPLE", "QUAD", "HEXA")


def _table_level(kv: int) -> int:
    return 765 if kv >= 765 else 400 if kv >= UPPER_MIN_KV else 220


def section_parameters(kv_design: int, section: str, tower: str) -> tuple[float, float]:
    """Per-km R and X (per unit on 100 MVA at the table's voltage) of one conductor section."""
    words = section.replace("AL-59", "AL59").replace("AL 59", "AL59").split()
    if "UGC" in words:
        return CABLE_220
    bundle = words[0] if words and words[0] in BUNDLES else "SINGLE"
    rest = [w for w in words if w not in BUNDLES and w != "ACSR"]
    kind = " ".join(rest).replace("KUNDA ", "KUNDAH ") if rest else "ZEBRA"
    last = rest[-1] if rest else "ZEBRA"
    level = _table_level(kv_design)
    for name in (kind, last, CONDUCTOR_FALLBACK.get(kind), CONDUCTOR_FALLBACK.get(last)):
        for key in ((level, bundle, name, tower), (level, bundle, name, None)):
            if key in LINE_PARAMETERS:
                return LINE_PARAMETERS[key]
    defaults = {765: (765, "HEXA", "ZEBRA", None), 400: (400, "QUAD" if bundle == "QUAD" else "TWIN", "MOOSE", None),
                220: (220, "TWIN", "MOOSE", None) if bundle == "TWIN" else (220, "SINGLE", "ZEBRA", None)}
    return LINE_PARAMETERS[defaults[level]]


def line_impedance(kv: int, conductor: str, tower: str, length_km: float,
                   kv_design: int | None = None) -> tuple[float, float]:
    """Resistance and reactance (ohm on a 400 kV base) of a circuit from its conductor and length.

    The table's per-unit values give ohm at the table's voltage (765, 400 or
    220 kV), which are referred to 400 kV from the operating voltage: a 230 kV
    line takes the 220 kV values as in the grid workbook, a 765 kV line run at
    400 kV keeps its ohm. A circuit of several conductor sections takes their
    mean per-km values.
    """
    kv_design = int(kv_design or kv)
    sections = [s.strip() for s in str(conductor).split("+") if s.strip()] or ["ZEBRA"]
    r_pu, x_pu = np.array([section_parameters(kv_design, s, str(tower)) for s in sections]).mean(axis=0)
    ohm_per_pu = _table_level(kv_design) ** 2 / 100.0 * (400.0 / kv) ** 2
    return r_pu * length_km * ohm_per_pu, x_pu * length_km * ohm_per_pu


# ---------------------------------------------------------------- branches
def node(substation: str, kv: int) -> str:
    level = "765" if kv >= 765 else "400" if kv >= UPPER_MIN_KV else "230"
    return f"{substation}|{level}"


def model_line_names(model_lines: pd.DataFrame, circuits: pd.DataFrame) -> dict[str, tuple[str, str, str]]:
    """Model branch, its bus0 area and its bus1 area for every workbook circuit, as two_level_grid splits them."""
    rated = circuits[circuits.rated.astype(bool) & circuits.capacity_mw.gt(0)]
    level = pd.Series(np.where(pd.to_numeric(rated.kv, errors="coerce") >= UPPER_MIN_KV, "upper", "lower"),
                      index=rated.line_id)
    names = {}
    for line in model_lines.itertuples():
        ids = str(line.line_ids).split()
        levels = set(level.reindex(ids).dropna())
        main = "upper" if "upper" in levels else "lower"
        for circuit in ids:
            if circuit not in level.index:
                continue
            own = level[circuit]
            label = line.Index if own == main else f"{line.Index} ({'400' if own == 'upper' else '230'} kV)"
            names[circuit] = (label, line.bus0, line.bus1)
    return names


def build_branches(internal: pd.DataFrame, circuits: pd.DataFrame, units: pd.DataFrame, yards: pd.DataFrame,
                   areas: pd.Series, dedicated: set[str], model_lines: pd.DataFrame,
                   power_factor: float = 0.95) -> pd.DataFrame:
    """Every circuit and transformer unit of the substation network, with its model branch.

    ``model_branch`` names the model line or transformer branch a circuit or
    unit belongs to (empty inside an area); ``sign`` is +1 when the branch's
    bus0 end is the model branch's bus0 side.
    """
    rows = []
    for row in internal.itertuples():
        design = getattr(row, "kv_design", row.kv)
        r, x = line_impedance(int(row.kv), row.conductor, row.tower, max(row.length_km, MIN_LENGTH_KM),
                              int(design) if design == design else int(row.kv))
        rows.append({"branch": f"line {row.source}" + (f" ckt {row.circuit}" if str(row.circuit) not in ("", "nan") else ""),
                     "kind": "line", "bus0": node(row.bus0, row.kv), "bus1": node(row.bus1, row.kv), "kv": row.kv,
                     "x_ohm": x, "r_ohm": r, "rating_mw": np.nan, "model_branch": "", "sign": 0,
                     "source": row.source})
    names = model_line_names(model_lines, circuits)
    ac = circuits[~circuits.tie & pd.to_numeric(circuits.kv, errors="coerce").lt(800)
                  & ~circuits.circuit.astype(str).str.contains("Bipole") & circuits.rated.astype(bool)]
    for row in ac.itertuples():
        label, area0, _ = names[row.line_id]
        kv = int(row.kv)
        sign = 1 if areas[row.frm] == area0 else -1
        rows.append({"branch": f"circuit {row.line_id}", "kind": "line", "bus0": node(row.frm, kv),
                     "bus1": node(row.to, kv), "kv": kv, "x_ohm": row.x_ohm, "r_ohm": row.r_ohm,
                     "rating_mw": row.capacity_mw, "model_branch": label, "sign": sign,
                     "source": f"grid workbook {row.line_id}"})
    yard = yards.set_index("substation")
    for unit in units[units.area.isin(GRID_AREAS)].itertuples():
        if unit.bus in dedicated:
            continue
        x = TRANSFORMER_REACTANCE_PU * 400.0**2 / unit.mva
        upper, lower = yard.at[unit.bus, "upper"], yard.at[unit.bus, "lower"]
        if unit.kv == "765/400":
            bus0, bus1, branch = f"{unit.bus}|765", f"{upper}|400", ""
        else:
            bus0, bus1, branch = f"{upper}|400", f"{lower}|230", f"{unit.area} ICT 400/230+110 kV"
        rows.append({"branch": f"ICT {unit.bus} {unit.kv} #{unit.ict_id}", "kind": "transformer", "bus0": bus0,
                     "bus1": bus1, "kv": unit.kv, "x_ohm": x, "r_ohm": x / 40.0, "rating_mw": unit.mva * power_factor,
                     "model_branch": branch, "sign": 1 if branch else 0, "source": "tn_icts_2026-03.csv"})
    branches = pd.DataFrame(rows)
    substation = lambda n: n.rsplit("|", 1)[0]
    branches["area0"] = branches.bus0.map(lambda n: areas.get(substation(n)))
    branches["area1"] = branches.bus1.map(lambda n: areas.get(substation(n)))
    return branches


def main_island(branches: pd.DataFrame) -> pd.DataFrame:
    """Keep the branches of the largest connected part (radial plant and pooling buses cut off are dropped)."""
    groups = _Groups()
    for row in branches.itertuples():
        groups.join(row.bus0, row.bus1)
    roots = branches.bus0.map(groups.find)
    largest = roots.value_counts().idxmax()
    return branches[roots.eq(largest)].reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--compendium", type=Path, help="SRLDC element compendium PDF; re-extracts the line rows")
    args = parser.parse_args()

    circuits = read_workbook_circuits()
    changes = read_changes()
    units = pd.read_csv(UNITS)
    yards = read_yards(units)
    if args.compendium:
        lines = extract_compendium(args.compendium)
        bad = lines[~lines.parsed]
        if not bad.empty:
            raise ValueError(f"Unparsed compendium rows: {bad.sno.tolist()[:20]}")
        rows = compendium_rows(lines, changes)
        tn = tamil_nadu_substations(rows, circuits, yards, units)
        keep = (lines.bus0.map(canonical).isin(tn) | lines.bus1.map(canonical).isin(tn)) & tamil_nadu_owner(lines)
        lines.loc[keep, ["sno", "owner", "kv", "kv_design", "bus0", "bus1", "circuit", "tower", "conductor",
                         "length_km"]].to_csv(LINES, index=False, lineterminator="\n")
    lines = pd.read_csv(LINES, dtype={"circuit": str})
    rows = compendium_rows(lines, changes)
    tn = tamil_nadu_substations(rows, circuits, yards, units)
    in_workbook = set(circuits.sno.dropna().astype(int))
    inside = rows[rows.bus0.isin(tn) & rows.bus1.isin(tn) & ~rows.sno.isin(in_workbook) & tamil_nadu_owner(rows)]
    added = added_rows(changes)
    tn |= set(added.bus0) | set(added.bus1)  # lines built since May 2023 are inside Tamil Nadu
    internal = pd.concat([inside, added], ignore_index=True)
    areas = assign_areas(internal, circuits, yards, units, pd.read_csv(AREA_HINTS), tn)
    unresolved = areas[areas.status.ne("ok")]
    if not unresolved.empty:
        raise ValueError("No single area for: " + ", ".join(f"{r.substation} ({r.candidates or 'none'})"
                                                            for r in unresolved.itertuples()))
    area = areas.set_index("substation").area
    dedicated = set(pd.read_csv(ROOT / "data" / "source" / "srldc_transmission_elements" /
                                "tn_plant_connection_levels.csv").dedicated_transformers.dropna())
    model_lines = pd.read_csv(ROOT / "model" / "lines.csv", index_col="name")
    links = pd.read_csv(ROOT / "model" / "links.csv", index_col="name")
    ties = links[links.bus1.eq("Puducherry") & links.index.str.endswith(" →")]
    ties = ties.set_axis(ties.index.str.replace(" (AC tie) →", "", regex=False))  # as two_level_grid.puducherry_lines
    model_lines = pd.concat([model_lines, ties[["bus0", "bus1", "line_ids"]]])
    branches = build_branches(internal, circuits, units, yards, area, dedicated, model_lines)
    connected = main_island(branches)
    dropped = sorted((set(branches.bus0) | set(branches.bus1)) - set(connected.bus0) - set(connected.bus1))
    levels = pd.concat([connected.bus0, connected.bus1]).str.rsplit("|", n=1, expand=True).groupby(0)[1].agg(
        lambda s: ";".join(sorted(set(s))))
    areas = areas.assign(levels=areas.substation.map(levels).fillna(""))
    areas.drop(columns=["group", "status"]).to_csv(SUBSTATIONS, index=False, lineterminator="\n")
    connected.to_csv(BRANCHES, index=False, lineterminator="\n")
    print(f"Wrote {SUBSTATIONS.name}: {len(areas)} substations; {BRANCHES.name}: {len(connected)} branches "
          f"({(connected.kind == 'line').sum()} circuits, {(connected.kind == 'transformer').sum()} transformer units)")
    print(f"Left out, not joined to the main grid: {len(dropped)} buses ({', '.join(dropped[:8])}{' ...' if len(dropped) > 8 else ''})")
    nodes = pd.concat([connected.bus0, connected.bus1]).drop_duplicates()
    table = pd.DataFrame({"area": nodes.str.rsplit("|", n=1).str[0].map(area),
                          "level": nodes.str.rsplit("|", n=1).str[1]}).value_counts().unstack(fill_value=0)
    print(table.to_string())


if __name__ == "__main__":
    main()
