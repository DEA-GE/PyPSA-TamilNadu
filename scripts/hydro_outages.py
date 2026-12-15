"""Outages of Tamil Nadu's large hydro stations.

Part of the ``outages`` config section (with ``outages.enabled: true``):

``outages.hydro``
  ``none``    every hydro unit is available all year (as before);
  ``actual``  the FY2025-26 record of CEA's daily generation report: each
              station's capacity under outage on each day
              (``data/model_inputs/tn_hydro_gas_station_outages_FY2025_26.csv``,
              from ``scripts/data_preparation/prepare_cea_hydro_gas_outages.py``).

The record gives one figure per station and day, without reason and without
a planned/forced split, so ``outages.planned`` and ``outages.forced`` do not
apply to it. Each of the station's model components (turbine links of the
reservoir stations, Kadamparai's pump link, run-of-river generators, the
Suruliyar storage unit; ``data/model_inputs/hydro_outage_station_components.csv``)
keeps the share of its rating the station had available that day:

    p_max_pu x (1 - capacity under outage / station capacity)

The report gives the state at the time of reporting, so the day's share holds
for all 24 hours; a day without a report keeps the previous day's share.
With ``outages.resolution`` monthly or annual the share is averaged per month
or year, as for coal.

The six cascades without flow observations (Kundah, Parsons Valley, Pykara,
Pykara Ultimate, Moyar, Suruliyar) are left out. Their CEA energy is an
equality target, the month's total spread evenly over its days, and a station
out for whole weeks (Suruliyar: 20 May-16 June 2025, 14 February-12 March
2026) could not meet it. Their outages are small: 7 MW on average.

The hydro energy itself does not change: the CEA weekly or monthly targets
come from the stations' actual generation, which already happened under these
outages. What changes is how much of a week's energy a station can put into
the peak hours, and how much Kadamparai can pump: its reversible units are
out together for generating and pumping. (Unit 1 has been limited to
generation by repeated runner failures, so the pump may have been even less
available than this.)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import pandas as pd
import pypsa

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "model"
HYDRO_CHOICES = ("none", "actual")
HYDRO_DEFAULTS = {
    "hydro": "none",
    "hydro_record": "data/model_inputs/tn_hydro_gas_station_outages_FY2025_26.csv",
    "hydro_components": "data/model_inputs/hydro_outage_station_components.csv",
}


class HydroOutageError(ValueError):
    """Raised when the hydro outage settings or data are invalid."""


@dataclass
class HydroOutageResult:
    """What was applied: one row per model component."""

    components: pd.DataFrame
    notes: list[str] = field(default_factory=list)


def _resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else ROOT / path


def read_record(path: str | Path) -> pd.DataFrame:
    record = pd.read_csv(_resolve(path), parse_dates=["date"])
    missing = {"date", "type", "station", "capacity_mw", "outage_mw"} - set(record.columns)
    if missing:
        raise HydroOutageError(f"{path}: missing columns {sorted(missing)}")
    return record[record.type.eq("hydro")]


def daily_available_share(record: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Share of each station's capacity available per day (days x stations).

    Days without a report keep the previous report's share (the first days
    the next one's).
    """
    record = record[record.capacity_mw > 0]
    share = 1.0 - (record.outage_mw / record.capacity_mw).clip(0.0, 1.0)
    table = record.assign(share=share).pivot_table(index="date", columns="station", values="share", aggfunc="mean")
    return table.reindex(days).ffill().bfill()


def equality_target_components(model_dir: Path = MODEL_DIR) -> set[str]:
    """Model components of the hydro assets whose CEA energy is an equality target."""
    targets_file = model_dir / "hydro_cascade_generation_targets.csv"
    components_file = model_dir / "hydro_capacity_validation.csv"
    if not targets_file.exists() or not components_file.exists():
        return set()
    targets = pd.read_csv(targets_file, usecols=["asset_id", "constraint_kind"])
    assets = set(targets.loc[targets.constraint_kind.eq("equality"), "asset_id"])
    components = pd.read_csv(components_file, usecols=["asset_id", "model_component"])
    return set(components.loc[components.asset_id.isin(assets), "model_component"].astype(str))


def apply_hydro_outages(network: pypsa.Network, settings: Mapping[str, Any]) -> HydroOutageResult | None:
    """Scale the hydro components' ``p_max_pu`` by their station's available share."""
    settings = {**HYDRO_DEFAULTS, **(settings or {})}
    if not settings.get("enabled") or settings["hydro"] == "none":
        return None
    snapshots = pd.DatetimeIndex(network.snapshots)
    record = read_record(settings["hydro_record"])
    mapping = pd.read_csv(_resolve(settings["hydro_components"]))
    unknown = set(mapping.cea_station) - set(record.station)
    if unknown:
        raise HydroOutageError(f"Stations of {settings['hydro_components']} not in the record: {sorted(unknown)}")
    excluded = mapping.component.isin(equality_target_components())
    skipped_stations = sorted(mapping.loc[excluded, "cea_station"].unique())
    mapping = mapping[~excluded]
    days = snapshots.normalize().unique()
    station_share = daily_available_share(record, days)
    hourly = station_share.reindex(snapshots.normalize())
    hourly.index = snapshots
    if settings.get("resolution", "hourly") != "hourly":
        period = snapshots.to_period("M") if settings["resolution"] == "monthly" else snapshots.to_period("Y")
        hourly = hourly.groupby(period).transform("mean")

    rows = []
    for component_type, frame, series in (
        ("Link", network.links, network.links_t),
        ("Generator", network.generators, network.generators_t),
        ("StorageUnit", network.storage_units, network.storage_units_t),
    ):
        present = mapping[mapping.component.isin(frame.index)]
        if present.empty:
            continue
        share = pd.DataFrame({c: hourly[s].to_numpy() for c, s in zip(present.component, present.cea_station)},
                             index=snapshots)
        current = network.get_switchable_as_dense(component_type, "p_max_pu").reindex(columns=share.columns)
        existing = series["p_max_pu"]
        combined = pd.concat([existing.drop(columns=share.columns, errors="ignore"), current.mul(share)], axis=1)
        combined.columns.name = existing.columns.name
        combined.index.name = existing.index.name
        series["p_max_pu"] = combined
        p_nom = frame.loc[share.columns, "p_nom"].astype(float)
        for component, station in zip(present.component, present.cea_station):
            rows.append({
                "component": component, "type": component_type, "cea_station": station,
                "p_nom_mw": p_nom[component], "mean_available_share": float(share[component].mean()),
                "days_fully_out": int((station_share[station] <= 1e-6).sum()),
                "days_partly_out": int(((station_share[station] > 1e-6) & (station_share[station] < 1 - 1e-6)).sum()),
            })
    if not rows:
        return None
    components = pd.DataFrame(rows).set_index("component")
    out_mw = (components.p_nom_mw * (1.0 - components.mean_available_share)).sum()
    notes = [
        f"Hydro outages (CEA daily record): {len(components)} components of "
        f"{components.cea_station.nunique()} stations, on average {out_mw:,.0f} of "
        f"{components.p_nom_mw.sum():,.0f} MW out."
    ]
    if skipped_stations:
        notes.append(f"Not applied to the equality-target cascades: {', '.join(skipped_stations)}.")
    return HydroOutageResult(components=components, notes=notes)


def write_outputs(result: HydroOutageResult, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    result.components.to_csv(output_dir / "hydro_unit_availability.csv")
