"""Planned and forced outages of Tamil Nadu's transmission circuits and transformers.

Part of the ``outages`` config section (with ``outages.enabled: true``):

``outages.grid``
  ``none``      no transmission outages (as before);
  ``actual``    the FY2025-26 outage record
                (``data/model_inputs/tn_transmission_outages_FY2025_26.csv``,
                from ``scripts/data_preparation/prepare_transmission_outages.py``):
                planned outages when ``outages.planned`` is not ``none``, forced
                outages when ``outages.forced`` is ``actual``;
  ``optimise``  planned maintenance scheduled here for every modelled circuit
                and transformer (see ``schedule_maintenance``), plus
                the recorded forced outages when ``outages.forced`` is ``actual``.

How an outage acts on the model, hour by hour (share of the hour out):

- **Circuits:** every inter-area line is a group of workbook circuits
  (``line_ids``). An outage takes the circuit's capacity out of the group, so
  the line's ``s_max_pu`` falls by the circuit's share of the group's capacity.
  When every circuit of the group is out, the line also leaves Kirchhoff's
  voltage law for those hours (``open_lines_out_of_service``, called from the
  solves' extra_functionality); otherwise its zero flow would hold the angles
  at its two ends equal.
- **Transformers** (two-level grid only): the area's transformer branch is
  rated at its N-1 secure capacity (``grid.transformer_n_minus_1``). A unit
  out of service is taken out before the N-1 rule is applied again, so the
  secure capacity falls by more than the unit when it was the largest. With
  ``grid.transformer_forced_outage: rating``, a forced outage counts as the
  contingency itself: while it lasts, the other units of its substation may
  run to their rating (no further unit is dropped there). Planned outages
  always keep the N-1 rule. The limit never rises above the intact one.
- **Interstate ties and HVDC links are left as they are.** Their flows are
  the metered interchange, fixed hour by hour, which already contains the
  effect of their outages; derating them as well would count the outages
  twice and can make an hour infeasible (Raigarh-Pugalur carried up to
  5,258 MW in the week of 7 April 2025, above its capacity with a pole out).
  The record keeps their outages for reference.

Coverage of the record: every owner's circuits and transformers, April 2025-March
2026 (SRLDC's monthly System Operation Reports), with POWERGRID's own outage
statements for its elements in April-September 2025. ``optimise`` covers every
modelled element all year.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import pypsa
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
GRID_CHOICES = ("none", "actual", "optimise")
GRID_DEFAULTS = {
    "grid": "none",
    "grid_record": "data/model_inputs/tn_transmission_outages_FY2025_26.csv",
    "grid_norms": "data/model_inputs/transmission_maintenance_norms_FY2025_26.csv",
}
ICT_SUFFIX = " ICT 400/230+110 kV"
ICT_RATIOS = ("400/230", "400/110")
DEDICATED_KEY = "two_level_dedicated_transformers"  # two_level_grid.DEDICATED_KEY
# Optimised maintenance: shutdowns start at 09:00, as most recorded shutdowns
# do (daytime works), on the days with the lowest Tamil Nadu residual load.
SHUTDOWN_START_HOUR = 9
KVL_CONSTRAINT = "Kirchhoff-Voltage-Law"  # PyPSA's cycle constraints
KVL_SCALE = 1e5  # PyPSA scales the cycle constraints' reactances by 1e5
OPEN_LINE_VARIABLE = "Line-open-angle"


class GridOutageError(ValueError):
    """Raised when the transmission outage settings or data are invalid."""


@dataclass
class GridOutageResult:
    """What was applied: one row per outage, and a summary per model component."""

    outages: pd.DataFrame
    components: pd.DataFrame
    notes: list[str] = field(default_factory=list)


def _resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else ROOT / path


def read_record(path: str | Path) -> pd.DataFrame:
    record = pd.read_csv(_resolve(path), parse_dates=["start", "end"])
    required = {"kind", "category", "start", "end", "line_id", "bus", "ict_id", "ict_kv", "share"}
    missing = required - set(record.columns)
    if missing:
        raise GridOutageError(f"Transmission outage record lacks columns {sorted(missing)}")
    return record


def element_key(row: Any) -> str:
    if row.kind == "ict":
        return f"{row.bus}#{row.ict_kv}#{int(row.ict_id)}"
    return str(row.line_id)


def hourly_out(record: pd.DataFrame, snapshots: pd.DatetimeIndex) -> pd.DataFrame:
    """Share of each hour each element is out (0-1), columns = element keys."""
    hours = pd.DatetimeIndex(snapshots)
    frame = pd.DataFrame(0.0, index=hours, columns=sorted({element_key(row) for row in record.itertuples()}))
    step = pd.Timedelta(hours=1)
    begin = hours.to_numpy()
    for row in record.itertuples():
        start, end = pd.Timestamp(row.start), pd.Timestamp(row.end)
        if end <= start or end <= hours[0] or start >= hours[-1] + step:
            continue
        overlap = (np.minimum(begin + step, np.datetime64(end)) - np.maximum(begin, np.datetime64(start)))
        share = np.clip(overlap / step, 0.0, 1.0) * float(row.share)
        key = element_key(row)
        frame[key] = np.minimum(frame[key].to_numpy() + share, 1.0)
    return frame.loc[:, frame.gt(0).any()]


def _members(component: pd.Series) -> list[str]:
    ids = component.get("line_ids")
    return str(ids).split() if isinstance(ids, str) else []


def modelled_elements(network: pypsa.Network, circuits: pd.DataFrame, units: pd.DataFrame) -> pd.DataFrame:
    """Every circuit, transformer unit and HVDC pole the network models."""
    rows = []
    # Lines only: interstate ties and HVDC links carry the fixed metered
    # interchange, which already reflects their outages.
    for component, table in (("Line", network.lines),):
        for name, item in table.iterrows():
            for line_id in _members(item):
                if line_id not in circuits.index:
                    continue
                circuit = circuits.loc[line_id]
                if str(circuit.get("circuit")) == "Bipole":
                    poles = 4 if line_id == "L0548" else 2
                    for pole in range(1, poles + 1):
                        rows.append({"kind": "hvdc_pole", "key": line_id, "pole": pole, "share": 1.0 / poles,
                                     "component": component, "name": name, "line_id": line_id})
                else:
                    rows.append({"kind": "circuit", "key": line_id, "pole": None, "share": 1.0,
                                 "component": component, "name": name, "line_id": line_id})
    ict_lines = network.lines.index[network.lines.index.str.endswith(ICT_SUFFIX)]
    areas = {name[: -len(ICT_SUFFIX)]: name for name in ict_lines}
    # Pooling-station transformers that the two-level grid left out of the
    # area branches (their plants sit at 400 kV and run on metered output).
    left_out = list((network.meta or {}).get(DEDICATED_KEY, []))
    for unit in units[units.kv.isin(ICT_RATIOS) & units.area.isin(areas) & ~units.bus.isin(left_out)].itertuples():
        rows.append({"kind": "ict", "key": f"{unit.bus}#{unit.kv}#{int(unit.ict_id)}", "pole": None, "share": 1.0,
                     "component": "Line", "name": areas[unit.area], "bus": unit.bus, "ict_id": int(unit.ict_id),
                     "ict_kv": unit.kv})
    elements = pd.DataFrame(rows)
    # A tie's two directions share their circuits; the elements are counted once per direction.
    return elements


def residual_load(network: pypsa.Network) -> pd.Series:
    """Tamil Nadu load less wind and solar potential, hourly (MW)."""
    tn = network.buses.index[network.buses.kind.astype(str).str.startswith("TN balancing area")]
    loads = network.loads.index[network.loads.bus.isin(tn)]
    load = network.get_switchable_as_dense("Load", "p_set")[loads].sum(axis=1)
    generators = network.generators
    renewables = generators.index[generators.carrier.isin(["wind", "solar"]) & generators.bus.isin(tn)]
    potential = network.get_switchable_as_dense("Generator", "p_max_pu")[renewables].mul(
        generators.loc[renewables, "p_nom"]).sum(axis=1)
    return load - potential


def schedule_maintenance(network: pypsa.Network, elements: pd.DataFrame, norms: pd.DataFrame) -> pd.DataFrame:
    """Planned shutdowns for every modelled element, on the lightest days.

    Each element gets the recorded number of planned shutdowns per element
    and year of its kind (``transmission_maintenance_norms``), each of the
    mean recorded length and starting at 09:00. The days are the ones with the lowest
    daily peak of Tamil Nadu residual load (load less wind and solar
    potential). Two elements of the same model component (circuits of one
    corridor, transformers of one area, poles of one link) are never out on the
    same day, so each component loses at most one element at a time.
    """
    hours = network.snapshots
    peak = residual_load(network).groupby(hours.normalize()).max().sort_values()
    norms = norms.set_index("kind")
    unique = elements.drop_duplicates(subset=["kind", "key", "pole"])
    busy: dict[str, set[pd.Timestamp]] = {}
    rows = []
    for element in unique.sort_values("share", ascending=False).itertuples():
        kind = "circuit" if element.kind == "hvdc_pole" else element.kind
        if kind not in norms.index:
            continue
        length = float(norms.at[kind, "mean_outage_hours"])
        count = int(round(float(norms.at[kind, "outages_per_element_year"]) * len(peak) / 365.0))
        if count < 1 or not np.isfinite(length):
            continue
        span = int(np.ceil((SHUTDOWN_START_HOUR + length) / 24.0))  # calendar days touched
        taken = busy.setdefault(element.name, set())
        chosen = 0
        for day in peak.index:
            days = [day + pd.Timedelta(days=offset) for offset in range(span)]
            if chosen == count:
                break
            if any(d in taken or d not in peak.index for d in days):
                continue
            taken.update(days)
            chosen += 1
            start = day + pd.Timedelta(hours=SHUTDOWN_START_HOUR)
            rows.append({
                "source": "optimised", "element": element.key if element.kind != "hvdc_pole" else f"{element.key} pole {element.pole}",
                "category": "planned", "code": "", "start": start, "end": start + pd.Timedelta(hours=length),
                "reason": "scheduled on a day of low residual load", "kind": element.kind,
                "line_id": getattr(element, "line_id", None) if element.kind != "ict" else None,
                "bus": getattr(element, "bus", None) if element.kind == "ict" else None,
                "ict_id": getattr(element, "ict_id", None) if element.kind == "ict" else None,
                "ict_kv": getattr(element, "ict_kv", None) if element.kind == "ict" else None,
                "share": element.share,
            })
    return pd.DataFrame(rows)


def _secure(mva: pd.DataFrame, substations: pd.Series, mode: str, exempt=(), relief_mva=None,
            consumed: pd.DataFrame | None = None) -> pd.Series:
    """N-1 secure MVA of an area's in-service units (columns = units) per hour.

    Substations in ``exempt`` (``grid.transformer_n_minus_1_exempt``) keep all their units.
    ``consumed`` (columns = units) is the share of each hour a unit is on forced
    outage when ``grid.transformer_forced_outage`` is ``rating``: for that share
    the outage has used its substation's N-1 margin (the area's in ``area``
    mode), so no further unit is dropped there.
    """
    total = mva.sum(axis=1)
    if mode == "none":
        return total
    if mode == "area":
        waived = consumed.max(axis=1) if consumed is not None else 0.0
        return total - mva.max(axis=1) * (1.0 - waived)
    secure = pd.Series(0.0, index=mva.index)
    for substation, members in substations.groupby(substations).groups.items():
        own = mva[list(members)]
        largest = own.max(axis=1)
        dropped = (largest - largest.clip(upper=(relief_mva or {}).get(substation, 0.0)))
        if consumed is not None:
            dropped = dropped * (1.0 - consumed[list(members)].max(axis=1))
        secure += own.sum(axis=1) if substation in exempt else own.sum(axis=1) - dropped
    return secure


def apply_grid_outages(
    network: pypsa.Network, outages: Mapping[str, Any] | None, grid: Mapping[str, Any] | None,
) -> GridOutageResult | None:
    """Apply transmission outages to the network; None when ``outages.grid`` is ``none`` or outages are off."""
    from two_level_grid import DEFAULTS as GRID_SETTINGS, _n_minus_1_mode, read_circuits

    settings = {**GRID_DEFAULTS, **(outages or {})}
    if not settings.get("enabled") or settings["grid"] == "none":
        return None
    grid = {**GRID_SETTINGS, **(grid or {})}
    circuits = read_circuits(grid["circuits"])
    units = pd.read_csv(_resolve(grid["transformers"]))
    elements = modelled_elements(network, circuits, units)
    record = read_record(settings["grid_record"])
    notes = []
    parts = []
    if settings["grid"] == "actual" and settings.get("planned", "actual") != "none":
        parts.append(record[record.category.eq("planned")])
    if settings["grid"] == "optimise":
        norms = pd.read_csv(_resolve(settings["grid_norms"]))
        scheduled = schedule_maintenance(network, elements, norms)
        parts.append(scheduled)
        notes.append(f"{len(scheduled)} planned shutdowns scheduled on low residual-load days.")
    if settings.get("forced", "actual") == "actual":
        parts.append(record[record.category.eq("forced")])
    applied = pd.concat(parts, ignore_index=True) if parts else record.iloc[0:0]
    if applied.empty:
        return GridOutageResult(applied, pd.DataFrame(), notes + ["No transmission outages in the period."])
    out = hourly_out(applied, network.snapshots)

    summary = []
    # Circuits and HVDC poles: the group loses the circuit's share of its capacity.
    capacity = circuits.capacity_mw
    for (component, name), members in elements[elements.kind.isin(["circuit", "hvdc_pole"])].groupby(["component", "name"]):
        ids = members.line_id.unique()
        keys = [key for key in ids if key in out.columns]
        if not keys:
            continue
        total = float(capacity.reindex(ids).sum())
        lost = out[keys].mul(capacity.reindex(keys)).sum(axis=1) / total
        _derate(network, component, name, (1.0 - lost).clip(lower=0.0))
        summary.append({"component": component, "name": name, "elements": len(keys),
                        "hours_affected": int(lost.gt(0).sum()), "mean_derate": float(lost.mean()),
                        "max_derate": float(lost.max())})
    # Transformers: N-1 secure capacity of the units in service.
    mode = _n_minus_1_mode(grid["transformer_n_minus_1"])
    exempt = set(grid.get("transformer_n_minus_1_exempt") or [])
    power_factor = float(grid.get("transformer_power_factor", GRID_SETTINGS["transformer_power_factor"]))
    relief = {bus: mw / power_factor for bus, mw in (grid.get("transformer_sps_relief_mw") or {}).items()}
    forced_out = None
    if grid.get("transformer_forced_outage", GRID_SETTINGS["transformer_forced_outage"]) == "rating":
        forced_out = hourly_out(applied[applied.category.eq("forced")], network.snapshots)
    icts = elements[elements.kind.eq("ict")]
    for name, members in icts.groupby("name"):
        keys = members.key.tolist()
        if not any(key in out.columns for key in keys):
            continue
        rating = units.assign(key=units.bus + "#" + units.kv + "#" + units.ict_id.astype(int).astype(str)).set_index("key").mva
        mva = pd.DataFrame({key: rating[key] * (1.0 - out[key]) if key in out else rating[key] for key in keys},
                           index=network.snapshots)
        substations = members.set_index("key").bus
        nominal = float(_secure(pd.DataFrame([rating[keys].to_numpy()], columns=keys), substations, mode,
                                exempt, relief).iloc[0])
        consumed = None if forced_out is None else pd.DataFrame(
            {key: forced_out[key] if key in forced_out else 0.0 for key in keys}, index=network.snapshots)
        secure = _secure(mva, substations, mode, exempt, relief, consumed)
        factor = (secure / nominal).clip(lower=0.0, upper=1.0)
        _derate(network, "Line", name, factor)
        summary.append({"component": "Line", "name": name, "elements": int(sum(key in out for key in keys)),
                        "hours_affected": int(factor.lt(1).sum()), "mean_derate": float(1 - factor.mean()),
                        "max_derate": float(1 - factor.min())})
    components = pd.DataFrame(summary)
    used = set(elements.key) & set(out.columns)
    applied = applied.assign(applied=applied.apply(element_key, axis=1).isin(used))
    notes.append(f"{int(applied.applied.sum())} outages on {len(components)} model components "
                 f"({settings['grid']} planned, forced {settings.get('forced')}).")
    return GridOutageResult(applied, components, notes)


def _derate(network: pypsa.Network, component: str, name: str, factor: pd.Series) -> None:
    """Multiply a branch's hourly limit by ``factor``."""
    factor = factor.reindex(network.snapshots).fillna(1.0)
    if component == "Line":
        current = network.get_switchable_as_dense("Line", "s_max_pu")[name]
        network.lines_t.s_max_pu[name] = current * factor
    else:
        for attribute in ("p_max_pu", "p_min_pu"):
            current = network.get_switchable_as_dense("Link", attribute)[name]
            getattr(network.links_t, attribute)[name] = current * factor


def open_lines_out_of_service(network: pypsa.Network, snapshots: pd.DatetimeIndex) -> None:
    """extra_functionality hook: a line with every circuit out leaves Kirchhoff's voltage law.

    An outage of all of a line's circuits sets its limit to zero. PyPSA keeps
    the line in its cycle constraints, so the zero flow also holds the voltage
    angles at the line's two ends equal: a stiff tie that carries nothing, not
    an open line. In every hour a line is at zero, a free variable stands in
    for its flow in each cycle it belongs to (the angle difference across the
    open line, in the line's own reactance units), which takes the line out of
    the cycle constraints for that hour. Lines with some circuits left keep
    their reactance and lose only capacity.
    """
    model = network.model
    if "Line-s" not in model.variables or KVL_CONSTRAINT not in model.constraints:
        return
    snapshots = pd.DatetimeIndex(snapshots, name="snapshot")
    out = network.get_switchable_as_dense("Line", "s_max_pu").reindex(snapshots).le(0.0)
    if not out.to_numpy().any():
        return
    cycles = network.cycle_matrix(apply_weights=True)
    if cycles.empty or "Line" not in cycles.index.unique("type"):
        return
    weights = cycles.loc["Line"]
    lines = pd.Index([line for line in out.columns[out.any()] if line in weights.index
                      and weights.loc[line].ne(0).any()], name="name")
    if not len(lines):
        return
    constraint = model.constraints[KVL_CONSTRAINT]
    if constraint.rhs.sizes.get("cycle") != weights.shape[1]:
        raise GridOutageError("The cycle basis differs from the one in PyPSA's voltage-law constraints")
    # Free in the hours the line is out, fixed at zero otherwise (no masked
    # slots, so every cycle keeps all its terms).
    bound = xr.DataArray(np.where(out[lines].to_numpy(), np.inf, 0.0), dims=["snapshot", "name"],
                         coords={"snapshot": snapshots, "name": lines})
    angle = model.add_variables(lower=-bound, upper=bound, name=OPEN_LINE_VARIABLE)
    signs = xr.DataArray(weights.loc[lines].to_numpy(), dims=["name", "cycle"],
                         coords={"name": lines, "cycle": weights.columns})
    lhs = constraint.lhs + (angle * signs).sum("name") * KVL_SCALE
    rhs = constraint.rhs
    model.remove_constraints(KVL_CONSTRAINT)
    model.add_constraints(lhs == rhs, name=KVL_CONSTRAINT, mask=rhs.notnull())


def write_outputs(result: GridOutageResult, output_dir: Path) -> None:
    result.outages.to_csv(output_dir / "transmission_outages.csv", index=False)
    result.components.to_csv(output_dir / "transmission_outage_derates.csv", index=False)
