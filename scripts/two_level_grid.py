"""Two voltage levels per Tamil Nadu balancing area.

The built network has one bus per balancing area. Every inter-area corridor is
a single line whose rating is the sum of all its circuits, whatever their
voltage. Power arriving at an area on a 400 kV line can therefore reach the
area's load without passing a transformer. In reality it must pass the 400/230
and 400/110 kV inter-connecting transformers (ICTs), and Grid-India names N-1
of those transformers as the limit of Tamil Nadu's import capability.

With ``grid.two_level`` on, this module rebuilds the Tamil Nadu grid at run
time (model/ stays unchanged):

- every Tamil Nadu area keeps its bus as the lower level (230 kV and below:
  all loads, storage, hydro, wind, solar and the smaller plants) and gets an
  upper-level bus ``<area> 400kV`` (400 and 765 kV);
- each inter-area corridor is split by circuit voltage into a 400 kV line
  (400/765 kV circuits) between the upper buses and a 230 kV line (230/220/110
  kV circuits) between the lower buses. Ratings and reactances come from the
  corridor's own circuits in the grid workbook, so the two lines together
  have the corridor's original rating and parallel reactance; ``s_max_pu`` is
  kept;
- each interstate tie is split the same way: its 400/765 kV and HVDC part
  lands on the upper bus, its 230/220/110 kV part on the lower bus;
- each area's upper and lower buses are joined by one transformer branch with
  the area's 400/230 and 400/110 kV ICT capacity on 31 March 2026
  (data/source/srldc_transmission_elements/tn_icts_2026-03.csv). Its rating
  is the MVA total times the power factor, usable up to the N-1 secure part
  (``transformer_n_minus_1``): ``substation`` (the default) drops the largest
  unit of every substation, as each substation must survive the loss of its own
  largest transformer (the criterion behind Grid-India's limits); ``area``
  drops only the area's largest unit; ``none`` uses all units.
  ``transformer_n_minus_1_exempt`` lists substations (ICT inventory names)
  whose units all count in ``substation`` mode, for substations that SRLDC
  records as operated beyond N-1 (data/source/srldc_quarterly_reports_fy2025_26).
  Its reactance is
  ``transformer_reactance_pu`` on each unit's own rating, in parallel;
- plants that connect at 400 or 765 kV (data/source/srldc_transmission_elements/
  tn_plant_connection_levels.csv) move to the upper bus, and so do scenario
  technologies whose site sets ``connection_kv`` of 320 kV or more
  (scripts/scenario_technologies.py);
- interstate renewable pooling stations: the wind and solar plants on the
  230 kV collection bus of an interstate pooling station (Tuticorin-II GIS and
  Karur PS) reach the 400 kV grid only through the station's own
  transformers, as no state 230 kV line ends at that bus. Where such plants
  are in the network (``ists_re_plants.enabled``, which must run first), they
  move to the upper bus and the station's transformers (the row's
  ``dedicated_transformers``) leave the area's transformer branch; their own
  limit is not modelled. Without the plants the transformers stay in the
  branch, because the plants' capacity is then part of the area fleets at the
  lower bus.

765/400 kV transformers are not modelled; 765 kV circuits join the 400 kV
level.

``reactances`` chooses the reactances of the corridors and transformer
branches: ``circuits`` (the default) uses the parallel reactance of each
branch's own circuits or units; ``equivalent`` uses the values fitted to the
substation-level network (``equivalent``, column ``x_<equivalent_key>``;
scripts/data_preparation/prepare_grid_equivalent.py), which inside an area
keeps the impedance between substations that one bus per voltage level
loses. Ratings are unchanged.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pypsa

ROOT = Path(__file__).resolve().parents[1]
UPPER_SUFFIX = " 400kV"
UPPER_KIND = "TN balancing area (400 kV)"
TN_KIND = "TN balancing area"
UPPER_MIN_KV = 320  # 320 kV VSC HVDC, 400 kV, 765 kV and ±800 kV
ICT_RATIOS = ("400/230", "400/110")
BASE_KV = 400.0  # the workbook gives all impedances in ohm on a 400 kV base
# network.meta key: substations whose transformers left the area branches
# (they serve only plants moved to the upper bus); grid_outages skips them.
DEDICATED_KEY = "two_level_dedicated_transformers"
SECTION_KEYS = {
    "two_level", "circuits", "transformers", "plant_levels",
    "transformer_reactance_pu", "transformer_power_factor", "transformer_n_minus_1",
    "transformer_n_minus_1_exempt", "transformer_sps_relief_mw", "transformer_forced_outage",
    "reactances", "equivalent", "equivalent_key",
    "puducherry",
    "line_length_factor",
}
DEFAULTS = {
    "two_level": False,
    "circuits": "data/model_inputs/TN_9BA_with_interconnectors_pypsa_FY2025-26.xlsx",
    "transformers": "data/source/srldc_transmission_elements/tn_icts_2026-03.csv",
    "plant_levels": "data/source/srldc_transmission_elements/tn_plant_connection_levels.csv",
    "transformer_reactance_pu": 0.125,
    "transformer_power_factor": 0.95,
    "transformer_n_minus_1": "substation",
    "transformer_n_minus_1_exempt": [],
    "transformer_sps_relief_mw": {},
    "transformer_forced_outage": "n_minus_1",
    "reactances": "circuits",
    "equivalent": "data/model_inputs/tn_grid_equivalent_FY2025_26.csv",
    "equivalent_key": "mixed",
    "puducherry": "link",
    "line_length_factor": 1.25,
}
N_MINUS_1 = ("substation", "area", "none")
# After a forced transformer outage (scripts/grid_outages.py): n_minus_1 keeps
# the N-1 rule on the units left; rating lets them run to their rating.
FORCED_OUTAGE = ("n_minus_1", "rating")
REACTANCES = ("circuits", "pypsa_eur", "equivalent")
PUDUCHERRY_CHOICES = ("link", "ac")
PUDUCHERRY = "Puducherry"
PUDUCHERRY_KIND = "Puducherry (AC grid)"
EQUIVALENT_KEYS = ("uniform", "load", "generation", "mixed")
# Pooling stations the substation-network fit leaves out (prepare_grid_equivalent.py).
EQUIVALENT_DEDICATED = {"TTGS", "KARUR PS"}


class TwoLevelGridError(ValueError):
    """Invalid two-level grid settings or inputs."""


def _resolve(path: str | Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else ROOT / path


def validate_section(section: Mapping[str, Any]) -> None:
    unknown = set(section) - SECTION_KEYS
    if unknown:
        raise TwoLevelGridError(f"Unknown grid keys {sorted(unknown)}; known: {sorted(SECTION_KEYS)}")
    if not isinstance(section.get("two_level", False), bool):
        raise TwoLevelGridError("grid.two_level must be true or false")
    mode = _n_minus_1_mode(section.get("transformer_n_minus_1", DEFAULTS["transformer_n_minus_1"]))
    exempt = section.get("transformer_n_minus_1_exempt", []) or []
    if not isinstance(exempt, (list, tuple)) or not all(isinstance(name, str) for name in exempt):
        raise TwoLevelGridError("grid.transformer_n_minus_1_exempt must be a list of substation names")
    if exempt and mode != "substation":
        raise TwoLevelGridError("grid.transformer_n_minus_1_exempt needs transformer_n_minus_1: substation")
    relief = section.get("transformer_sps_relief_mw", {}) or {}
    if not isinstance(relief, Mapping) or not all(
            isinstance(k, str) and isinstance(v, (int, float)) and v >= 0 for k, v in relief.items()):
        raise TwoLevelGridError("grid.transformer_sps_relief_mw must map substation names to MW >= 0")
    if relief and mode != "substation":
        raise TwoLevelGridError("grid.transformer_sps_relief_mw needs transformer_n_minus_1: substation")
    if section.get("transformer_forced_outage", DEFAULTS["transformer_forced_outage"]) not in FORCED_OUTAGE:
        raise TwoLevelGridError(f"grid.transformer_forced_outage must be one of {list(FORCED_OUTAGE)}")
    for key in ("transformer_reactance_pu", "transformer_power_factor"):
        value = section.get(key, DEFAULTS[key])
        if not isinstance(value, (int, float)) or not 0 < value <= 1:
            raise TwoLevelGridError(f"grid.{key} must be a number in (0, 1]")
    if section.get("reactances", DEFAULTS["reactances"]) not in REACTANCES:
        raise TwoLevelGridError(f"grid.reactances must be one of {list(REACTANCES)}")
    factor = section.get("line_length_factor", DEFAULTS["line_length_factor"])
    if not isinstance(factor, (int, float)) or factor <= 0:
        raise TwoLevelGridError("grid.line_length_factor must be a positive number")
    if section.get("puducherry", DEFAULTS["puducherry"]) not in PUDUCHERRY_CHOICES:
        raise TwoLevelGridError(f"grid.puducherry must be one of {list(PUDUCHERRY_CHOICES)}")
    if section.get("equivalent_key", DEFAULTS["equivalent_key"]) not in EQUIVALENT_KEYS:
        raise TwoLevelGridError(f"grid.equivalent_key must be one of {list(EQUIVALENT_KEYS)}")


def _n_minus_1_mode(value: Any) -> str:
    """``substation``, ``area`` or ``none``; true/false (earlier configs) mean area/none."""
    if isinstance(value, bool):
        return "area" if value else "none"
    if value not in N_MINUS_1:
        raise TwoLevelGridError(f"grid.transformer_n_minus_1 must be one of {list(N_MINUS_1)}")
    return value


def read_circuits(path: str | Path) -> pd.DataFrame:
    """Rated circuits of the grid workbook, indexed by line id, with a voltage level."""
    circuits = pd.read_excel(_resolve(path), sheet_name="circuits")
    circuits = circuits[circuits["rated"].astype(bool) & circuits.capacity_mw.gt(0)].set_index("line_id")
    kv = pd.to_numeric(circuits.kv, errors="coerce")
    circuits["level"] = np.where(kv >= UPPER_MIN_KV, "upper", "lower")
    return circuits


def _parallel(values: pd.Series) -> float:
    values = values[values > 0]
    return float(1.0 / (1.0 / values).sum()) if len(values) else 0.0


def _ids(text: Any) -> list[str]:
    return str(text).split() if isinstance(text, str) else []


def split_corridors(network: pypsa.Network, circuits: pd.DataFrame, upper: Mapping[str, str]) -> list[dict]:
    """Replace every inter-area line by a 400 kV and a 230 kV line built from its circuits."""
    lines = network.lines[network.lines.bus0.isin(upper) & network.lines.bus1.isin(upper)]
    report = []
    for name, line in lines.iterrows():
        own = circuits.reindex(_ids(line.get("line_ids"))).dropna(subset=["capacity_mw"])
        if own.empty:
            raise TwoLevelGridError(f"Line {name} has no rated circuits in the workbook")
        groups = {level: group for level, group in own.groupby("level")}
        main = "upper" if "upper" in groups else "lower"
        attrs = line.to_dict()
        network.remove("Line", name)
        for level, group in groups.items():
            buses = (upper[line.bus0], upper[line.bus1]) if level == "upper" else (line.bus0, line.bus1)
            label = name if level == main else f"{name} ({'400' if level == 'upper' else '230'} kV)"
            network.add(
                "Line", label, bus0=buses[0], bus1=buses[1],
                x=_parallel(group.x_ohm), r=_parallel(group.r_ohm), b=float(group.b_siemens.fillna(0).sum()),
                s_nom=float(group.capacity_mw.sum()), s_max_pu=attrs["s_max_pu"], length=attrs.get("length", 0.0),
                carrier=attrs.get("carrier", "AC"), line_ids=" ".join(group.index),
            )
            report.append({"component": "Line", "name": label, "level": level, "bus0": buses[0], "bus1": buses[1],
                           "rating_mw": float(group.capacity_mw.sum()), "circuits": len(group)})
    return report


def split_ties(network: pypsa.Network, circuits: pd.DataFrame, upper: Mapping[str, str]) -> list[dict]:
    """Move the 400/765 kV and HVDC part of every interstate link to the upper bus."""
    links = network.links
    ties = links[(links.bus0.isin(upper) ^ links.bus1.isin(upper)) & links.carrier.isin(["AC", "DC"])]
    report = []
    for name, link in ties.iterrows():
        tn_end = "bus0" if link.bus0 in upper else "bus1"
        if link.carrier == "DC":
            ratings = {"upper": float(link.p_nom)}
            members = {"upper": _ids(link.get("line_ids"))}
        else:
            own = circuits.reindex(_ids(link.get("line_ids"))).dropna(subset=["capacity_mw"])
            if own.empty:
                raise TwoLevelGridError(f"Link {name} has no rated circuits in the workbook")
            ratings = own.groupby("level").capacity_mw.sum().to_dict()
            members = {level: group.index.tolist() for level, group in own.groupby("level")}
        main = "upper" if "upper" in ratings else "lower"
        for level, rating in ratings.items():
            bus = upper[link[tn_end]] if level == "upper" else link[tn_end]
            if level == main:
                network.links.loc[name, [tn_end, "p_nom"]] = [bus, rating]
                network.links.loc[name, "line_ids"] = " ".join(members[level])
                label = name
            else:
                label = name.replace(" (AC tie)", " (AC tie, 230 kV)")
                attrs = {key: link[key] for key in ("bus0", "bus1", "carrier", "p_min_pu", "p_max_pu",
                                                     "marginal_cost", "efficiency", "length") if key in link}
                attrs[tn_end] = bus
                network.add("Link", label, **{**attrs, "p_nom": rating, "line_ids": " ".join(members[level])})
            report.append({"component": "Link", "name": label, "level": level, "bus0": network.links.at[label, "bus0"],
                           "bus1": network.links.at[label, "bus1"], "rating_mw": rating, "circuits": None})
    return report


def transformer_branches(units: pd.DataFrame, areas: list[str], reactance_pu: float, power_factor: float,
                         n_minus_1: str | bool, exempt: list[str] | tuple = (),
                         sps_relief_mw: Mapping[str, float] | None = None) -> pd.DataFrame:
    """One transformer branch per area: rating, N-1 share and reactance (ohm on 400 kV).

    ``sps_relief_mw``: per substation, the load a special protection scheme
    sheds when one of its transformers trips. The substation may then carry
    its N-1 secure capacity plus that relief, up to its largest unit.
    """
    mode = _n_minus_1_mode(n_minus_1)
    units = units[units.kv.isin(ICT_RATIOS) & units.area.isin(areas)]
    relief = dict(sps_relief_mw or {})
    unknown = sorted((set(exempt) | set(relief)) - set(units.bus)) if (exempt or relief) else []
    if unknown:
        raise TwoLevelGridError(f"transformer_n_minus_1_exempt or transformer_sps_relief_mw names unknown "
                                f"substations {unknown}")
    missing = sorted(set(areas) - set(units.area))
    if missing:
        raise TwoLevelGridError(f"No 400/230 or 400/110 kV transformers listed for {missing}")
    grouped = units.groupby("area").mva
    total, largest = grouped.sum(), grouped.max()
    if mode == "substation":
        by_substation = units.groupby(["area", "bus"]).mva
        largest_unit = by_substation.max()
        buses = largest_unit.index.get_level_values("bus")
        exempt_rows = buses.isin(list(exempt))
        relief_mva = pd.Series([relief.get(bus, 0.0) / power_factor for bus in buses], index=largest_unit.index)
        dropped = (largest_unit - relief_mva.clip(upper=largest_unit)).where(~exempt_rows, 0.0)
        secure = (by_substation.sum() - dropped).groupby(level="area").sum()
    elif mode == "area":
        secure = total - largest
    else:
        secure = total
    x = (reactance_pu * BASE_KV**2 / units.mva).groupby(units.area).apply(_parallel)
    return pd.DataFrame({
        "mva": total, "units": grouped.count(), "largest_mva": largest, "secure_mva": secure,
        "s_nom": total * power_factor,
        "s_max_pu": secure / total,
        "x": x, "r": x / 40.0,  # X/R of about 40 for large power transformers
    }).reindex(areas)


def plants_on_upper_level(network: pypsa.Network, levels: pd.DataFrame, areas: list[str]) -> pd.Index:
    generators = network.generators[network.generators.bus.isin(areas)]
    if generators.empty:
        return pd.Index([])
    pattern = "|".join(f"(?:{p})" for p in levels.loc[levels.level >= UPPER_MIN_KV, "pattern"])
    return generators.index[generators.index.str.contains(pattern, regex=True)]


def scenario_components_on_upper_level(network: pypsa.Network, areas: list[str]) -> dict[str, pd.Index]:
    """Scenario generators and storage units at an area bus whose site connects at 320 kV or more."""
    found = {}
    for component in ("Generator", "StorageUnit"):
        static = network.components[component].static
        if "connection_kv" not in static:
            continue
        kv = pd.to_numeric(static.connection_kv, errors="coerce")
        found[component] = static.index[static.bus.isin(areas) & kv.ge(UPPER_MIN_KV)]
    return found


def dedicated_transformers(network: pypsa.Network, levels: pd.DataFrame, areas: list[str]) -> list[str]:
    """Substations whose transformers serve only plants that move to the upper bus, where those plants exist.

    ``dedicated_transformers`` holds the substation names (ICT inventory, ``;``
    between several) of a row's pooling station; the row counts only when its
    pattern matches a generator at a lower bus.
    """
    if "dedicated_transformers" not in levels:
        return []
    generators = pd.Index(network.generators.index[network.generators.bus.isin(areas)], dtype=object)
    rows = levels[levels.level.ge(UPPER_MIN_KV) & levels.dedicated_transformers.notna()]
    found = set()
    for row in rows.itertuples():
        if generators.str.contains(row.pattern, regex=True).any():
            found.update(name.strip() for name in str(row.dedicated_transformers).split(";") if name.strip())
    return sorted(found)


def apply_two_level_grid(network: pypsa.Network, settings: Mapping[str, Any] | None) -> pd.DataFrame:
    """Rebuild the Tamil Nadu grid with two voltage levels; returns a component report (empty when off)."""
    settings = {**DEFAULTS, **(settings or {})}
    validate_section(settings)
    if not settings["two_level"]:
        return pd.DataFrame()
    areas = network.buses.index[network.buses.kind.eq(TN_KIND)].tolist()
    if not areas:
        raise TwoLevelGridError("The network has no buses of kind 'TN balancing area'")
    upper = {area: area + UPPER_SUFFIX for area in areas}
    for area in areas:
        bus = network.buses.loc[area]
        network.add("Bus", upper[area], v_nom=bus.v_nom, x=bus.x, y=bus.y, carrier=bus.carrier, kind=UPPER_KIND)

    circuits = read_circuits(settings["circuits"])
    grid_areas = list(areas)
    if settings["puducherry"] == "ac":
        puducherry_lines(network, circuits)
        bus = network.buses.loc[PUDUCHERRY]
        upper[PUDUCHERRY] = PUDUCHERRY + UPPER_SUFFIX
        network.buses.loc[PUDUCHERRY, "kind"] = PUDUCHERRY_KIND
        network.add("Bus", upper[PUDUCHERRY], v_nom=bus.v_nom, x=bus.x, y=bus.y, carrier=bus.carrier,
                    kind=PUDUCHERRY_KIND)
        grid_areas.append(PUDUCHERRY)
    report = split_corridors(network, circuits, upper) + split_ties(network, circuits, upper)

    units = pd.read_csv(_resolve(settings["transformers"]))
    levels = pd.read_csv(_resolve(settings["plant_levels"]))
    dedicated = dedicated_transformers(network, levels, areas)
    unknown = sorted(set(dedicated) - set(units.bus))
    if unknown:
        raise TwoLevelGridError(f"dedicated_transformers names unknown substations {unknown}")
    for substation in dedicated:
        own = units[units.bus.eq(substation) & units.kv.isin(ICT_RATIOS)]
        report.append({"component": "Transformer", "name": substation, "level": "pooling station, left out",
                       "bus0": None, "bus1": None, "circuits": len(own),
                       "rating_mw": float(own.mva.sum()) * settings["transformer_power_factor"]})
    branches = transformer_branches(units[~units.bus.isin(dedicated)], grid_areas, settings["transformer_reactance_pu"],
                                    settings["transformer_power_factor"], settings["transformer_n_minus_1"],
                                    settings["transformer_n_minus_1_exempt"] or [],
                                    settings["transformer_sps_relief_mw"] or {})
    for area, row in branches.iterrows():
        name = f"{area} ICT 400/230+110 kV"
        network.add("Line", name, bus0=upper[area], bus1=area, x=row.x, r=row.r, s_nom=row.s_nom,
                    s_max_pu=row.s_max_pu, carrier="AC")
        report.append({"component": "Line", "name": name, "level": "transformer", "bus0": upper[area], "bus1": area,
                       "rating_mw": row.s_nom * row.s_max_pu, "circuits": int(row.units)})

    moved = plants_on_upper_level(network, levels, areas)
    network.generators.loc[moved, "bus"] = network.generators.loc[moved, "bus"].map(upper)
    for name in moved:
        report.append({"component": "Generator", "name": name, "level": "upper",
                       "bus0": network.generators.at[name, "bus"], "bus1": None,
                       "rating_mw": float(network.generators.at[name, "p_nom"]), "circuits": None})
    for component, names in scenario_components_on_upper_level(network, areas).items():
        static = network.components[component].static
        static.loc[names, "bus"] = static.loc[names, "bus"].map(upper)
        for name in names:
            report.append({"component": component, "name": name, "level": "upper (scenario site)",
                           "bus0": static.at[name, "bus"], "bus1": None,
                           "rating_mw": float(static.at[name, "p_nom"]), "circuits": None})
    if dedicated:
        network.meta = {**(network.meta or {}), DEDICATED_KEY: dedicated}
    if settings["reactances"] == "pypsa_eur":
        report += pypsa_eur_reactances(network, circuits, settings["line_length_factor"])
    if settings["reactances"] == "equivalent":
        if settings["puducherry"] != "ac":
            raise TwoLevelGridError("grid.reactances: equivalent is fitted with Puducherry in the AC grid "
                                    "(grid.puducherry: ac)")
        report += apply_equivalent(network, settings["equivalent"], settings["equivalent_key"], dedicated)
    return pd.DataFrame(report)


def _haversine_km(network: pypsa.Network, bus0: str, bus1: str) -> float:
    buses = network.buses
    lon0, lat0, lon1, lat1 = np.radians([buses.at[bus0, "x"], buses.at[bus0, "y"], buses.at[bus1, "x"], buses.at[bus1, "y"]])
    a = np.sin((lat1 - lat0) / 2) ** 2 + np.cos(lat0) * np.cos(lat1) * np.sin((lon1 - lon0) / 2) ** 2
    return float(2 * 6371.0 * np.arcsin(np.sqrt(a)))


def pypsa_eur_reactances(network: pypsa.Network, circuits: pd.DataFrame, length_factor: float) -> list[dict]:
    """Corridor reactances as PyPSA-Eur's clustering aggregates lines (pypsa.clustering.spatial.aggregatelines).

    Each circuit keeps its reactance per kilometre but is stretched to the
    distance between the two buses it joins (straight line between the area
    buses' coordinates times ``line_length_factor``, 1.25 as in PyPSA-Eur);
    the corridor takes the parallel combination. Inside an area a substation is
    on average some distance from the area's centre, which the circuit's own
    length leaves out; this puts it back. Resistance is scaled the same way;
    transformer branches keep their units' reactance.
    """
    report = []
    corridors = network.lines[network.lines.line_ids.notna() & ~network.lines.index.str.contains(" ICT ")]
    for name, line in corridors.iterrows():
        own = circuits.reindex(_ids(line.line_ids)).dropna(subset=["capacity_mw"])
        length = _haversine_km(network, line.bus0, line.bus1) * length_factor
        stretch = length / own.length_km.where(own.length_km > 0)
        if stretch.isna().any():
            raise TwoLevelGridError(f"Corridor {name} has circuits without a length")
        before = float(line.x)
        network.lines.loc[name, ["x", "r", "length"]] = [_parallel(own.x_ohm * stretch), _parallel(own.r_ohm * stretch),
                                                          length]
        report.append({"component": "Line", "name": name, "level": "PyPSA-Eur reactance", "bus0": line.bus0,
                       "bus1": line.bus1, "rating_mw": None, "circuits": len(own), "x_before": before,
                       "x_after": float(network.lines.at[name, "x"])})
    return report


def puducherry_lines(network: pypsa.Network, circuits: pd.DataFrame) -> None:
    """Replace the controllable ties to Puducherry by AC lines of the same circuits.

    The built network makes Puducherry a neighbour joined by pairs of one-way
    links, without load, so power could pass through it at will. As AC lines
    (rating = sum of circuits, ``s_max_pu`` 0.7 as for the corridors, parallel
    reactance) the flow follows the impedances; split_corridors then splits
    them by voltage like any corridor.
    """
    links = network.links
    ties = links[(links.bus0.eq(PUDUCHERRY) | links.bus1.eq(PUDUCHERRY)) & links.carrier.eq("AC")]
    for base, pair in ties.groupby(ties.index.str.replace(r" [→←]$", "", regex=True)):
        outward = pair[pair.bus1.eq(PUDUCHERRY)]
        if outward.empty:
            raise TwoLevelGridError(f"Tie {base} has no link towards Puducherry")
        tie = outward.iloc[0]
        own = circuits.reindex(_ids(tie.get("line_ids"))).dropna(subset=["capacity_mw"])
        if own.empty:
            raise TwoLevelGridError(f"Tie {base} has no rated circuits in the workbook")
        network.remove("Link", pair.index)
        name = base.replace(" (AC tie)", "")
        network.add("Line", name, bus0=tie.bus0, bus1=PUDUCHERRY, x=_parallel(own.x_ohm), r=_parallel(own.r_ohm),
                    b=float(own.b_siemens.fillna(0).sum()), s_nom=float(own.capacity_mw.sum()), s_max_pu=0.7,
                    length=float(tie.get("length", 0.0) or 0.0), carrier="AC", line_ids=" ".join(own.index))


def apply_equivalent(network: pypsa.Network, path: str | Path, key: str, dedicated: list[str]) -> list[dict]:
    """Give corridors and transformer branches the reactances fitted to the substation network.

    The fit (scripts/data_preparation/prepare_grid_equivalent.py) leaves the
    interstate pooling stations' transformers out, so it needs their plants
    at 400 kV (``ists_re_plants.enabled``).
    """
    if set(dedicated) != EQUIVALENT_DEDICATED:
        raise TwoLevelGridError(
            "grid.reactances: equivalent needs the pooling-station plants at 400 kV "
            f"(ists_re_plants.enabled); transformers left out here: {sorted(dedicated) or 'none'}")
    table = pd.read_csv(_resolve(path)).set_index("model_branch")
    column = f"x_{key}"
    missing = sorted(set(table.index) - set(network.lines.index))
    unfitted = sorted(set(network.lines.index[network.lines.bus0.isin(network.buses.index[
        network.buses.kind.isin([TN_KIND, UPPER_KIND, PUDUCHERRY_KIND])])]) - set(table.index))
    if missing or unfitted:
        raise TwoLevelGridError(f"Equivalent reactances do not match the grid: not in the network {missing}, "
                                f"without a fitted value {unfitted}")
    before = network.lines.loc[table.index, "x"].copy()
    network.lines.loc[table.index, "x"] = table[column]
    return [{"component": "Line", "name": name, "level": "equivalent reactance", "bus0": None, "bus1": None,
             "rating_mw": None, "circuits": None, "x_before": float(before[name]), "x_after": float(table.at[name, column])}
            for name in table.index]
