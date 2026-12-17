"""CEA station generation for the hydro plants: weekly, monthly or as water values.

Fifteen hydro assets (turbine groups) have their observed FY2025-26 CEA station
generation (``model/hydro_cascade_generation_targets.csv``): equalities for the
six cascades without reservoir observations, maxima for the plants whose water
comes from observed reservoir flows. ``energy_targets.hydro`` sets how that
energy is imposed:

``weekly`` (default)
    One constraint per asset and committed week: the CEA month spread evenly
    over its days, so dispatch within a month has no seasonal freedom.
``monthly``
    One constraint per asset and calendar month: the CEA month itself. The
    annual LP then decides when within each month the water is used. Shorter
    solves get the month's share of their hours (as the weekly targets).
``water_value``
    No CEA constraint. Each asset's turbines pay its water value: minus the
    dual of its monthly CEA constraint in an annual LP solved with
    ``hydro: monthly`` (``hydro_value_source``). This is how planning tools hand
    reservoir hydro from a medium-term to a short-term model (PLEXOS's
    "shadow price" decomposition, water values in SDDP-type models). With
    ``hydro_backstop: allocation`` each window is also capped at the asset's
    dispatch in that annual LP over the days it solves (committed days and the
    look-ahead day separately), as ``cap_transfer: allocation`` does for gas.

The annual LP writes ``hydro_water_values.csv`` (each CEA constraint with its
dual) and every run writes ``hydro_asset_daily_generation.csv``; the annual
file is the allocation source.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import pypsa
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "model"
CASCADE_TARGET_FILE = MODEL_DIR / "hydro_cascade_generation_targets.csv"
COMPONENT_FILE = MODEL_DIR / "hydro_capacity_validation.csv"
CEA_MONTHLY_FILE = ROOT / "data" / "model_inputs" / "cea_hydro_monthly_generation_FY2025_26.csv"

WATER_VALUE_FILE = "hydro_water_values.csv"
DAILY_GENERATION_FILE = "hydro_asset_daily_generation.csv"
MONTHLY_COMPARISON_FILE = "hydro_asset_monthly_comparison.csv"

HYDRO_MODES = ("weekly", "monthly", "water_value")
HYDRO_BACKSTOPS = ("allocation", "none")
META_KEY = "hydro_energy"
# The network's spill tie-breaker cost (INR/MWh).
SPILL_COST = 0.01
CONSTRAINT_PREFIX = "GlobalConstraint-CEAHydro"
_SYSTEMS = re.compile(r"CEA system\(s\):\s*(.+)$")
_VARIABLES = {
    "Link": "Link-p",
    "Generator": "Generator-p",
    "StorageUnit": "StorageUnit-p_dispatch",
}


def hydro_mode(network: pypsa.Network) -> str:
    """The run's ``energy_targets.hydro`` mode; networks without one use ``weekly``."""
    policy = (network.meta or {}).get("energy_targets") or {}
    return str(policy.get("hydro", "weekly"))


# --- Inputs ---------------------------------------------------------------


def weekly_targets(path: Path | None = None) -> pd.DataFrame:
    """The build's rolling-week targets, indexed by (week_start, asset_id)."""
    targets = pd.read_csv(path or CASCADE_TARGET_FILE, parse_dates=["week_start", "week_end"])
    required = {
        "week_start", "week_end", "week_days", "asset_id",
        "weekly_generation_target_mwh", "constraint_kind",
    }
    if required - set(targets):
        raise ValueError("Cascade generation target file is missing required columns")
    targets["week_start"] = targets["week_start"].dt.normalize()
    targets["week_end"] = targets["week_end"].dt.normalize()
    if targets.duplicated(["week_start", "asset_id"]).any():
        raise ValueError("Cascade generation targets contain duplicates")
    return targets.set_index(["week_start", "asset_id"]).sort_index()


def monthly_targets(weekly_path: Path | None = None, cea_path: Path | None = None) -> pd.DataFrame:
    """CEA station-month generation per asset, indexed by (month, asset_id).

    Assets, their constraint kinds and their CEA systems come from the build's
    weekly target file (the ``notes`` column names the systems), so the
    monthly targets always cover the same assets as the weekly ones. Each
    asset's months must add up to its weekly targets.
    """
    weekly = pd.read_csv(weekly_path or CASCADE_TARGET_FILE)
    cea = pd.read_csv(cea_path or CEA_MONTHLY_FILE, parse_dates=["report_month"])
    if {"report_month", "hydro_system", "monthly_generation_gwh"} - set(cea):
        raise ValueError("CEA monthly hydro generation file is missing required columns")
    rows = []
    for asset, frame in weekly.groupby("asset_id", sort=True):
        kinds = frame.constraint_kind.unique()
        if len(kinds) != 1:
            raise ValueError(f"CEA targets of {asset} mix constraint kinds: {list(kinds)}")
        match = _SYSTEMS.search(str(frame.notes.iloc[0]))
        if not match:
            raise ValueError(f"CEA targets of {asset} do not name their CEA systems")
        systems = [system.strip() for system in match.group(1).split(";") if system.strip()]
        monthly = (
            cea.loc[cea.hydro_system.isin(systems)]
            .groupby("report_month").monthly_generation_gwh.sum().mul(1_000.0)
        )
        weekly_total = float(frame.weekly_generation_target_mwh.sum())
        if monthly.empty or not np.isclose(monthly.sum(), weekly_total, rtol=1e-6, atol=1.0):
            raise ValueError(
                f"CEA monthly generation of {asset} ({monthly.sum():,.1f} MWh) does not match "
                f"its weekly targets ({weekly_total:,.1f} MWh)"
            )
        for month, energy in monthly.items():
            rows.append({
                "month": pd.Period(month, "M"),
                "asset_id": asset,
                "target_mwh": float(energy),
                "constraint_kind": str(kinds[0]),
            })
    return pd.DataFrame(rows).set_index(["month", "asset_id"]).sort_index()


def asset_components(
    network: pypsa.Network, assets: pd.Index | list[str], path: Path | None = None,
) -> dict[str, tuple[str, list[str]]]:
    """Component type ("Link", "Generator" or "StorageUnit") and names per asset.

    Only turbines and run-of-river units count: Kadamparai's pump is not
    generation.
    """
    audit = pd.read_csv(path or COMPONENT_FILE)
    if {"asset_id", "model_component", "model_component_type"} - set(audit):
        raise ValueError("Hydro component audit is missing target-mapping columns")
    generating = audit.loc[
        audit.model_component_type.str.contains("turbine|run-of-river", case=False, regex=True)
    ]
    frames = {"Link": network.links, "Generator": network.generators, "StorageUnit": network.storage_units}
    components: dict[str, tuple[str, list[str]]] = {}
    for asset in assets:
        rows = generating.loc[generating.asset_id.eq(asset)]
        if rows.empty:
            raise ValueError(f"No model components found for CEA target {asset}")
        kinds = {str(kind).split(" ")[0] for kind in rows.model_component_type}
        if len(kinds) != 1 or not kinds <= set(frames):
            raise ValueError(f"Unsupported or mixed component types for {asset}: {sorted(kinds)}")
        kind = kinds.pop()
        names = rows.model_component.astype(str).tolist()
        missing = sorted(set(names) - set(frames[kind].index))
        if missing:
            raise ValueError(f"CEA asset {asset} names {kind}s missing from the network: {missing[:3]}")
        components[str(asset)] = (kind, names)
    return components


# --- Constraints ----------------------------------------------------------


def _hour_weights(network: pypsa.Network, hours: pd.DatetimeIndex) -> xr.DataArray:
    return xr.DataArray(
        network.snapshot_weightings.generators.reindex(hours).astype(float).to_numpy(),
        dims="snapshot", coords={"snapshot": hours},
    )


def asset_energy(network: pypsa.Network, kind: str, names: list[str], hours: pd.DatetimeIndex):
    """Linopy expression: the asset's weighted generation over ``hours`` (MWh)."""
    variable = network.model[_VARIABLES[kind]]
    dimension = next(dim for dim in variable.dims if dim != "snapshot")
    return (variable.sel({dimension: names, "snapshot": hours}) * _hour_weights(network, hours)).sum()


def _add_target(
    network: pypsa.Network, expression, kind: str, target: float, name: str,
) -> None:
    if kind == "equality":
        network.model.add_constraints(expression == target, name=name)
    elif kind == "maximum":
        network.model.add_constraints(expression <= target, name=name)
    else:
        raise ValueError(f"Unknown CEA hydro target kind for {name}: {kind}")


def add_weekly_targets(
    network: pypsa.Network, snapshots: pd.DatetimeIndex, targets: pd.DataFrame,
) -> list[dict[str, Any]]:
    """One CEA energy constraint per asset over ``snapshots`` (one target week).

    Returns a row per constraint (name, asset, period, kind and target) for
    :func:`water_value_table`.
    """
    week_start = snapshots[0].normalize()
    assets = targets.index.get_level_values("asset_id").unique()
    weekly = targets.reindex(pd.MultiIndex.from_product([[week_start], assets]))
    if weekly.weekly_generation_target_mwh.isna().any():
        raise ValueError(f"Missing CEA hydro target for week {week_start.date()}")
    if weekly.week_days.nunique() != 1:
        raise ValueError(f"Inconsistent CEA target week length for {week_start.date()}")
    if snapshots.normalize().nunique() != int(weekly.week_days.iloc[0]):
        raise ValueError(f"CEA target week length mismatch for {week_start.date()}")
    components = asset_components(network, assets)
    rows = []
    for asset in assets:
        row = weekly.loc[(week_start, asset)]
        kind, names = components[asset]
        name = f"{CONSTRAINT_PREFIX}-{asset}-{week_start:%Y%m%d}"
        target = float(row.weekly_generation_target_mwh)
        _add_target(network, asset_energy(network, kind, names, snapshots), row.constraint_kind, target, name)
        rows.append({
            "constraint": name, "asset_id": asset, "period": "week",
            "period_start": snapshots[0], "period_end": snapshots[-1] + pd.Timedelta(hours=1),
            "constraint_kind": row.constraint_kind, "target_mwh": target,
        })
    return rows


def add_monthly_targets(
    network: pypsa.Network, hours: pd.DatetimeIndex, targets: pd.DataFrame,
) -> list[dict[str, Any]]:
    """One CEA energy constraint per asset and calendar month within ``hours``.

    Each month's target is its CEA energy times the share of the month's hours
    solved, so a solve covering whole months gets them exactly.
    """
    hours = pd.DatetimeIndex(hours)
    months = hours.to_period("M")
    assets = targets.index.get_level_values("asset_id").unique()
    components = asset_components(network, assets)
    weights = network.snapshot_weightings.generators.reindex(hours).astype(float)
    rows = []
    for month in months.unique():
        selected = hours[months == month]
        share = float(weights.loc[selected].sum()) / float(month.days_in_month * 24)
        for asset in assets:
            if (month, asset) not in targets.index:
                raise ValueError(f"Missing CEA monthly hydro target for {asset} in {month}")
            row = targets.loc[(month, asset)]
            kind, names = components[asset]
            name = f"{CONSTRAINT_PREFIX}Month-{asset}-{month.strftime('%Y%m')}"
            target = float(row.target_mwh) * share
            _add_target(network, asset_energy(network, kind, names, selected), row.constraint_kind, target, name)
            rows.append({
                "constraint": name, "asset_id": asset, "period": "month",
                "period_start": selected[0], "period_end": selected[-1] + pd.Timedelta(hours=1),
                "constraint_kind": row.constraint_kind, "target_mwh": target,
            })
    return rows


# --- Results --------------------------------------------------------------


def _component_output(network: pypsa.Network, kind: str, names: list[str]) -> pd.Series:
    """Hourly generation (MW) of an asset's components in a solved network."""
    if kind == "Link":
        frame = network.links_t.p0
    elif kind == "Generator":
        frame = network.generators_t.p
    else:
        frame = network.storage_units_t.p_dispatch
    return frame.reindex(columns=names, fill_value=0.0).sum(axis=1)


def daily_generation(network: pypsa.Network, assets: list[str] | pd.Index) -> pd.DataFrame:
    """Daily generation (MWh) of each CEA asset in a solved network (long format)."""
    weights = network.snapshot_weightings.generators.reindex(network.snapshots).astype(float)
    frames = []
    for asset, (kind, names) in asset_components(network, assets).items():
        energy = _component_output(network, kind, names).mul(weights)
        daily = energy.groupby(energy.index.normalize()).sum()
        frames.append(pd.DataFrame({
            "date": daily.index, "asset_id": asset, "generation_mwh": daily.to_numpy(),
        }))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        columns=["date", "asset_id", "generation_mwh"]
    )


def monthly_comparison(daily: pd.DataFrame, targets: pd.DataFrame) -> pd.DataFrame:
    """Modelled against CEA energy per asset and month, over the months solved."""
    if daily.empty:
        return pd.DataFrame()
    modelled = (
        daily.assign(month=pd.DatetimeIndex(daily.date).to_period("M"))
        .groupby(["month", "asset_id"]).generation_mwh.sum()
    )
    table = targets.join(modelled.rename("model_mwh"), how="inner").reset_index()
    table["difference_mwh"] = table.model_mwh - table.target_mwh
    table["month"] = table.month.astype(str)
    return table.rename(columns={"target_mwh": "cea_mwh"})


def water_value_table(network: pypsa.Network, rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Each CEA constraint of a solved LP with its dual and water value.

    The dual is the change of the objective per MWh of target (negative when
    more hydro energy would lower the cost); the water value is its negative,
    in INR/MWh: what one more MWh of the asset's CEA energy is worth to the
    system. Equalities can have negative water values (the target forces more
    generation than the system wants).
    """
    if not rows:
        return pd.DataFrame()
    assets = sorted({row["asset_id"] for row in rows})
    components = asset_components(network, assets)
    weights = network.snapshot_weightings.generators.reindex(network.snapshots).astype(float)
    output = {asset: _component_output(network, *components[asset]).mul(weights) for asset in assets}
    records = []
    for row in rows:
        dual = float(network.model.constraints[row["constraint"]].dual)
        start, end = pd.Timestamp(row["period_start"]), pd.Timestamp(row["period_end"])
        energy = output[row["asset_id"]]
        generation = float(energy[(energy.index >= start) & (energy.index < end)].sum())
        records.append({
            **row,
            "generation_mwh": generation,
            "dual": dual,
            "water_value_inr_per_mwh": -dual if dual != 0.0 else 0.0,
            "binding": abs(generation - row["target_mwh"]) <= max(1.0, 1e-5 * abs(row["target_mwh"])),
        })
    return pd.DataFrame(records)


def write_outputs(
    output_dir: Path, *, daily: pd.DataFrame, water_values: pd.DataFrame | None = None,
    suffix: str = "",
) -> None:
    """Write the asset daily generation, its monthly comparison and any water values."""
    output_dir.mkdir(parents=True, exist_ok=True)
    daily.to_csv(output_dir / DAILY_GENERATION_FILE.replace(".csv", f"{suffix}.csv"), index=False)
    comparison = monthly_comparison(daily, monthly_targets())
    comparison.to_csv(output_dir / MONTHLY_COMPARISON_FILE.replace(".csv", f"{suffix}.csv"), index=False)
    if water_values is not None and not water_values.empty:
        water_values.to_csv(output_dir / WATER_VALUE_FILE, index=False)


# --- Water values in shorter solves --------------------------------------


def _source_dir(policy: Mapping[str, Any]) -> Path:
    source = str(policy.get("hydro_value_source") or "").strip()
    if not source:
        raise ValueError(
            "energy_targets.hydro: water_value needs energy_targets.hydro_value_source "
            "(the results folder of an annual run with hydro: weekly or monthly)"
        )
    path = Path(source)
    return path if path.is_absolute() else ROOT / path


def _period_values(rows: pd.DataFrame, snapshots: pd.DatetimeIndex) -> pd.Series:
    """Hourly water value from per-period rows (``period_start`` inclusive,
    ``period_end`` exclusive); NaN where no period covers a snapshot."""
    starts = pd.DatetimeIndex(rows.period_start)
    if starts.duplicated().any():
        raise ValueError("More than one water value per period")
    position = starts.searchsorted(snapshots, side="right") - 1
    values = rows.water_value_inr_per_mwh.to_numpy(dtype=float)
    ends = pd.DatetimeIndex(rows.period_end)
    hourly = pd.Series(float("nan"), index=snapshots)
    valid = position >= 0
    inside = valid.copy()
    inside[valid] = snapshots[valid] < ends[position[valid]]
    hourly[inside] = values[position[inside]]
    return hourly


def _add_cost(network: pypsa.Network, kind: str, adders: pd.DataFrame) -> None:
    """Add time-varying ``adders`` (snapshots x components) to the marginal cost."""
    static_frame = {"Link": network.links, "Generator": network.generators,
                    "StorageUnit": network.storage_units}[kind]
    dynamic_frame = {"Link": network.links_t, "Generator": network.generators_t,
                     "StorageUnit": network.storage_units_t}[kind]
    dynamic = dynamic_frame.marginal_cost
    names = adders.columns
    base = pd.DataFrame(
        np.tile(static_frame.loc[names, "marginal_cost"].astype(float).to_numpy(), (len(adders), 1)),
        index=adders.index, columns=names,
    )
    present = dynamic.columns.intersection(names)
    if len(present):
        base[present] = dynamic.reindex(adders.index)[present].astype(float)
    dynamic_frame.marginal_cost = pd.concat(
        [dynamic.drop(columns=present), base + adders], axis=1
    )


def spillable_inflows(
    network: pypsa.Network, components: Mapping[str, tuple[str, list[str]]], equality_assets: list[str],
) -> list[str]:
    """Let the mandatory inflows of equality-target assets spill (in place).

    The six unobserved cascades receive exactly the water their CEA targets
    need, as fixed inflows (``p_min_pu`` = ``p_max_pu``), and some of their
    stores (Upper Bhavani, Pykara, Glenmorgan forebay) have no spill path.
    Without the equality a window may generate less than the inflow; once
    such a store is full the fixed inflow would make the solve infeasible.
    These inflows get ``p_min_pu`` 0 and a reward of SPILL_COST per MWh, so
    water is taken whenever the store has room and refused (spilled) only when
    it is full. Storage units (Suruliyar) spill natively; their spill gets the
    same tie-breaker cost, so that water a window does not use is kept rather
    than spilled. Returns the components changed.
    """
    buses = {
        network.links.at[name, "bus0"]
        for asset in equality_assets
        for kind, names in [components[asset]] if kind == "Link"
        for name in names
    }
    inflows = network.generators.index[
        network.generators.carrier.eq("water_inflow") & network.generators.bus.isin(buses)
    ]
    p_min = network.generators_t.p_min_pu
    mandatory = [
        name for name in inflows
        if (name in p_min.columns and p_min[name].gt(0).any())
        or float(network.generators.at[name, "p_min_pu"]) > 0
    ]
    if mandatory:
        network.generators_t.p_min_pu = p_min.drop(columns=p_min.columns.intersection(mandatory))
        network.generators.loc[mandatory, "p_min_pu"] = 0.0
        network.generators.loc[mandatory, "marginal_cost"] = -SPILL_COST
    storage = [
        name for asset in equality_assets
        for kind, names in [components[asset]] if kind == "StorageUnit"
        for name in names
    ]
    if storage:
        network.storage_units.loc[storage, "spill_cost"] = (
            network.storage_units.loc[storage, "spill_cost"].astype(float).clip(lower=SPILL_COST)
        )
    return mandatory + storage


def apply_hydro_energy_policy(network: pypsa.Network, policy: Mapping[str, Any]) -> pd.DataFrame:
    """Prepare ``network`` for the hydro mode (in place) and report what was applied.

    ``weekly`` and ``monthly`` only record the mode: their constraints are
    added per solve. ``water_value`` reads the annual LP's water values and
    daily dispatch from ``hydro_value_source``, adds each asset's monthly water
    value to its turbines' marginal cost, lets the fixed inflows of the
    equality assets spill (:func:`spillable_inflows`) and stores the daily
    allocation for :func:`add_allocation_caps`.
    """
    mode = str(policy.get("hydro", "weekly"))
    backstop = str(policy.get("hydro_backstop", "allocation"))
    meta: dict[str, Any] = {"mode": mode}
    if mode != "water_value":
        network.meta = {**(network.meta or {}), META_KEY: meta}
        return pd.DataFrame()

    source = _source_dir(policy)
    value_file, daily_file = source / WATER_VALUE_FILE, source / DAILY_GENERATION_FILE
    for path in (value_file, daily_file):
        if not path.exists():
            raise ValueError(
                f"hydro_value_source has no {path.name}: {source}. Run the annual LP with "
                "energy_targets.hydro: weekly or monthly first (python scripts/run_model.py "
                "config/runs/annual_hydro_weekly.yaml)."
            )
    values = pd.read_csv(value_file, parse_dates=["period_start", "period_end"])
    periods = set(values.period)
    if len(periods) != 1 or not periods <= {"week", "month"}:
        raise ValueError(
            f"{value_file} must hold weekly or monthly water values (hydro: weekly or monthly), "
            f"not {sorted(periods)}"
        )
    meta["value_period"] = periods.pop()
    targets = monthly_targets()
    assets = targets.index.get_level_values("asset_id").unique()
    missing = sorted(set(assets) - set(values.asset_id))
    if missing:
        raise ValueError(f"{value_file} has no water values for {missing}")
    components = asset_components(network, assets)
    snapshots = pd.DatetimeIndex(network.snapshots)
    equality_assets = [
        asset for asset in assets
        if targets.xs(asset, level="asset_id").constraint_kind.eq("equality").all()
    ]
    report_rows = []
    for asset in assets:
        kind, names = components[asset]
        own = values.loc[values.asset_id.eq(asset)].sort_values("period_start")
        # An equality asset's inflow may spill here (spillable_inflows), so its
        # water is worth at least nothing. A negative annual-LP value only
        # measures the equality that forced the generation there, and is not
        # unique when the asset's storage leaves no freedom (Suruliyar: -26,788
        # INR/MWh at a crossover vertex, -2.9 million from HiPO without one).
        floor = 0.0 if asset in equality_assets else -np.inf
        applied = own.water_value_inr_per_mwh.clip(lower=floor)
        hourly = _period_values(own.assign(water_value_inr_per_mwh=applied), snapshots)
        if hourly.isna().any():
            raise ValueError(
                f"{value_file} has no water value for {asset} at {hourly.index[hourly.isna()][0]}"
            )
        _add_cost(network, kind, pd.DataFrame({name: hourly for name in names}))
        for row, value in zip(own.itertuples(), applied):
            report_rows.append({
                "asset_id": asset, "period": row.period, "period_start": row.period_start,
                "constraint_kind": row.constraint_kind,
                "cea_mwh": row.target_mwh, "annual_lp_generation_mwh": row.generation_mwh,
                "binding_in_annual_lp": bool(row.binding),
                "annual_lp_water_value_inr_per_mwh": row.water_value_inr_per_mwh,
                "water_value_inr_per_mwh": value,
                "components": len(names),
            })
    meta["spillable_inflows"] = spillable_inflows(network, components, equality_assets)
    meta["backstop"] = backstop
    meta["components"] = {asset: [kind, list(names)] for asset, (kind, names) in components.items()}
    if backstop == "allocation":
        daily = pd.read_csv(daily_file, parse_dates=["date"])
        allocation: dict[str, dict[str, float]] = {}
        for asset in assets:
            own = daily.loc[daily.asset_id.eq(asset)]
            if own.empty:
                raise ValueError(f"{daily_file} has no daily generation for {asset}")
            allocation[asset] = {
                f"{date:%Y-%m-%d}": max(float(energy), 0.0)
                for date, energy in zip(own.date, own.generation_mwh)
            }
        meta["allocation"] = allocation
    network.meta = {**(network.meta or {}), META_KEY: meta}
    return pd.DataFrame(report_rows)


def add_allocation_caps(
    network: pypsa.Network,
    snapshots: pd.DatetimeIndex,
    committed: pd.DatetimeIndex | None = None,
) -> int:
    """Cap each asset at its annual-LP dispatch over the days solved.

    The committed days and the look-ahead day get separate caps, split by
    calendar month, so committed days cannot use the look-ahead day's energy
    (which the next window allocates again) nor shift energy across a month.
    A partly solved day gets its share of hours. Returns the constraints added.
    """
    meta = (network.meta or {}).get(META_KEY) or {}
    if meta.get("mode") != "water_value" or meta.get("backstop") != "allocation":
        return 0
    snapshots = pd.DatetimeIndex(snapshots)
    weights = network.snapshot_weightings.generators.reindex(snapshots).astype(float)
    if committed is None:
        segments = [("", snapshots)]
    else:
        kept = snapshots.intersection(pd.DatetimeIndex(committed))
        segments = [("", kept), ("-lookahead", snapshots.difference(kept))]
    stamp = f"{snapshots[0]:%Y%m%d%H}"
    added = 0
    for asset, (kind, names) in meta["components"].items():
        allocation = meta["allocation"][asset]
        for suffix, segment in segments:
            if not len(segment):
                continue
            months = segment.to_period("M")
            for month in months.unique():
                hours = segment[months == month]
                limit = 0.0
                for day in hours.normalize().unique():
                    in_day = hours[hours.normalize() == day]
                    key = f"{day:%Y-%m-%d}"
                    if key not in allocation:
                        raise ValueError(f"No annual-LP hydro allocation for {asset} on {key}")
                    limit += allocation[key] * float(weights.loc[in_day].sum()) / 24.0
                network.model.add_constraints(
                    asset_energy(network, kind, list(names), hours) <= limit,
                    name=f"GlobalConstraint-HydroAllocation-{asset}-{stamp}{suffix}-{month.strftime('%Y%m')}",
                )
                added += 1
    return added
