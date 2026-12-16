"""Unified daily, monthly, selected-week, annual, and rolling-year runner."""

from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Mapping

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pypsa
import xarray as xr

from highs_solver_options import (
    DEFAULT_ROLLING_TIME_LIMIT_SECONDS,
    highs_solver_options,
    require_hipo,
    reset_highs_global_scheduler,
    set_hipo,
)
from bio_power_targets import bio_power_energy_target_mwh, read_bio_power_monthly_targets
from commitment_prices import price_fixed_commitment
from small_hydro_targets import small_hydro_energy_target_mwh

from nuclear_energy_targets import (
    add_nuclear_targets,
    generator_dimension,
)
from period_energy_targets import (
    add_prorated_monthly_targets,
    drop_native_energy_targets,
    period_target_deviation_mwh,
)
from run_9ba_weekly_days_2025_26 import (
    COMPARISON_CATEGORIES,
    MODEL_DIR,
    PLOT_LABELS,
    SUMMARY_CATEGORIES,
    read_observed_annual_generation,
    read_observed_generation,
    read_niti_observed_daily_generation,
    read_oil_gas_budget,
    solve_day,
)
from run_9ba_rolling import (
    CHECKPOINT_MODEL_VERSION,
    run_annual_no_uc,
    run_rolling_year,
)
from energy_target_policy import (
    TARGET_CARRIERS,
    add_energy_caps,
    apply_energy_target_policy,
    is_default,
    policy_tag,
    target_enabled,
)
from hydro_water_values import (
    add_allocation_caps,
    add_monthly_targets,
    apply_hydro_energy_policy,
    hydro_mode,
    monthly_targets as hydro_monthly_targets,
)
from demand_adjustment import apply_demand_adjustment
from rooftop_solar import apply_rooftop_solar
from exchange_trading import add_exchange_volume_caps, apply_exchange_trading
from generator_outages import (
    add_coal_energy_floor,
    apply_outages,
    coal_own_use,
    gross_coal_for_comparison,
    write_outputs as write_outage_outputs,
)
from scenario_technologies import apply_technologies, network_fingerprint
from two_level_grid import apply_two_level_grid
from grid_outages import apply_grid_outages, open_lines_out_of_service, write_outputs as write_grid_outage_outputs
from hydro_outages import apply_hydro_outages, write_outputs as write_hydro_outage_outputs
from ists_re_plants import apply_ists_re_plants
from interstate_drawal_limit import (
    PASS_THROUGH_KEY,
    add_drawal_limit,
    apply_drawal_limit,
    tag as drawal_limit_tag,
)
from results_analysis.loaders import load_observed_capacity
from results_analysis.metrics import capacity_comparison
from run_profiling import (
    RunProfiler,
    activate,
    format_solve_breakdown,
    format_summary,
    get_profiler,
    optimize_profiled,
    report,
    start_worker_profiler,
    worker_profiler_config,
)
from transmission_assumptions import (
    TRANSMISSION_LOSSES,
    add_transmission_flow_cost,
)


DEFAULT_NETWORK = MODEL_DIR
DEFAULT_RESULTS_ROOT = MODEL_DIR.parent / "results" / "run_results"
HYDRO_OBSERVED_SOC_FILE = MODEL_DIR / "hydro_observed_soc.csv"
HYDRO_PARAMETERS_FILE = MODEL_DIR / "hydro_reservoir_parameters.csv"
# Optional input, deliberately monthly: date, pypsa_component, stored_energy_mwh.
# It is not expanded into a synthetic daily series.
HYDRO_MONTHLY_SOC_FILE = MODEL_DIR / "hydro_monthly_stored_energy.csv"
DEFAULT_SOC_BOUNDARY_TOLERANCE_PU = 0.05
UNIT_COMMITMENT_MODES = {"full", "relaxed", "none"}
# Result-folder category per unit-commitment mode: <mode label><suffix>/<run name>/.
UNIT_COMMITMENT_FOLDER_SUFFIX = {"full": "_UC", "relaxed": "_relaxed", "none": "_LP"}
RUN_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")

# Importing the full-year network from the CSV folder is needlessly repeated
# when users adjust settings and re-run the notebook in the same kernel.  Keep
# an untouched source network in memory and hand each run a deep copy, since
# every run changes constraints and time-series data.  The signature means an
# edited input file is picked up without requiring a kernel restart.
_NETWORK_CACHE: dict[Path, tuple[tuple[tuple[str, int, int], ...], pypsa.Network]] = {}
_DAY_WORKER_NETWORK: pypsa.Network | None = None
_SELECTED_WEEK_WORKER_CONTEXT: tuple | None = None


def _installed_capacity_comparison(network: pypsa.Network) -> pd.DataFrame:
    """Compare modeled nameplate capacity with the latest supplied benchmark."""
    return capacity_comparison(network, load_observed_capacity())


def _initialise_day_worker(
    base_network: pypsa.Network, profile_config: dict | None = None,
) -> None:
    """Install one annual network copy in each independent-solve process."""
    global _DAY_WORKER_NETWORK
    _DAY_WORKER_NETWORK = base_network
    start_worker_profiler(profile_config)


def _solve_day_worker(task: tuple) -> dict[str, object]:
    """Solve one independent day inside a process-pool worker."""
    if _DAY_WORKER_NETWORK is None:
        raise RuntimeError("Independent-day worker was not initialized")
    (
        date,
        solver_name,
        oil_gas_target,
        oil_gas_share,
        mip_rel_gap,
        linearized_unit_commitment,
        solver_threads,
        unit_commitment,
    ) = task
    profiler = get_profiler()
    with profiler.context(day=f"{date:%Y-%m-%d}"), profiler.phase("day"):
        _, result = solve_day(
            _DAY_WORKER_NETWORK,
            date,
            solver_name,
            oil_gas_target,
            oil_gas_share,
            mip_rel_gap=mip_rel_gap,
            linearized_unit_commitment=linearized_unit_commitment,
            solver_threads=solver_threads,
            unit_commitment=unit_commitment,
        )
    return result


def _initialise_selected_week_worker(context: tuple, profile_config: dict | None = None) -> None:
    """Install immutable selected-week inputs in each worker process."""
    global _SELECTED_WEEK_WORKER_CONTEXT
    _SELECTED_WEEK_WORKER_CONTEXT = context
    start_worker_profiler(profile_config)


def _solve_selected_week_worker(start: pd.Timestamp) -> pd.DataFrame:
    """Solve and persist one independent selected week."""
    if _SELECTED_WEEK_WORKER_CONTEXT is None:
        raise RuntimeError("Selected-week worker was not initialized")
    (
        base_network,
        observed,
        oil_gas_budget,
        biomass_annual_target_mwh,
        full_horizon_weight,
        solver_name,
        mip_rel_gap,
        solver_threads,
        unit_commitment,
        output_dir,
        warmup_days,
        lookahead_days,
        reservoir_initial_soc_fraction,
        soc_boundary_tolerance_pu,
        resume,
    ) = _SELECTED_WEEK_WORKER_CONTEXT
    modeled, _, _ = _solve_selected_weeks(
        base_network,
        pd.DatetimeIndex([start]),
        observed,
        oil_gas_budget,
        biomass_annual_target_mwh,
        full_horizon_weight,
        solver_name,
        mip_rel_gap,
        solver_threads,
        unit_commitment,
        output_dir,
        warmup_days,
        lookahead_days,
        reservoir_initial_soc_fraction,
        soc_boundary_tolerance_pu,
        resume,
        parallel_workers=1,
        write_progress_log=False,
    )
    return modeled


def _selected_week_validation(
    week_rows: list[dict[str, object]],
    warmup_days: int,
    lookahead_days: int,
    reservoir_initial_soc_fraction: float,
    wall_clock_seconds: float,
    parallel_workers: int,
) -> dict[str, object]:
    """Aggregate per-week validation records."""
    week_log = pd.DataFrame(week_rows)
    return {
        "formulation": "independent continuous selected weeks",
        "weeks_solved": int(len(week_rows)),
        "days_retained": int(7 * len(week_rows)),
        "warmup_days_per_week": warmup_days,
        "lookahead_days_per_week": lookahead_days,
        "reservoir_initial_soc_fraction": reservoir_initial_soc_fraction,
        "parallel_workers": parallel_workers,
        "all_solver_statuses_ok": bool(week_log["solver_condition"].eq("optimal").all()),
        "max_abs_gas_target_deviation_mwh": float(
            week_log["max_abs_gas_target_deviation_mwh"].max()
        ),
        "max_abs_nuclear_target_deviation_mwh": float(
            week_log["max_abs_nuclear_target_deviation_mwh"].max()
        ),
        "max_abs_bio_power_target_deviation_mwh": float(
            week_log["biomass_target_error_mwh"].abs().max()
        ),
        "max_abs_small_hydro_target_deviation_mwh": float(
            week_log["small_hydro_target_error_mwh"].abs().max()
        ),
        "max_abs_nodal_residual_mw": float(week_log["max_abs_nodal_residual_mw"].max()),
        "max_link_loading_pct": float(week_log["max_link_loading_pct"].max()),
        "total_unserved_gwh": float(week_log["total_unserved_gwh"].sum()),
        "solver_runtime_seconds_sum": float(week_log["solver_runtime_seconds"].sum()),
        "wall_clock_seconds": wall_clock_seconds,
    }


def _network_signature(network_path: Path) -> tuple[tuple[str, int, int], ...]:
    """Return a cheap content-change signature for a network file or folder."""
    if network_path.is_dir():
        files = sorted(path for path in network_path.rglob("*") if path.is_file())
        return tuple(
            (
                str(path.relative_to(network_path)),
                path.stat().st_mtime_ns,
                path.stat().st_size,
            )
            for path in files
        )
    stat = network_path.stat()
    return ((network_path.name, stat.st_mtime_ns, stat.st_size),)


def _load_base_network(network_path: Path) -> tuple[pypsa.Network, bool]:
    """Load the annual network once per unchanged input set and return a copy."""
    resolved_path = network_path.resolve()
    signature = _network_signature(resolved_path)
    cached = _NETWORK_CACHE.get(resolved_path)
    if cached is None or cached[0] != signature:
        _NETWORK_CACHE[resolved_path] = (signature, pypsa.Network(resolved_path))
        return _NETWORK_CACHE[resolved_path][1].copy(), False
    return cached[1].copy(), True


def _normalise_mode(run_mode: str) -> str:
    aliases = {
        "day": "daily",
        "daily": "daily",
        "month": "monthly",
        "monthly": "monthly",
        "peak": "peak",
        "peak_week": "peak",
        "selected_weeks": "selected_weeks",
        "weeks": "selected_weeks",
        "annual": "annual",
        "full_year": "annual",
        "rolling": "rolling",
        "rolling_year": "rolling",
    }
    mode = aliases.get(str(run_mode).strip().lower())
    if mode is None:
        raise ValueError(
            "RUN_MODE must be 'daily', 'monthly', 'peak', 'selected_weeks', "
            "'annual', or 'rolling'."
        )
    return mode


def _configure_unit_commitment(network: pypsa.Network, mode: str) -> None:
    """Choose binary commitment, its LP relaxation, or economic dispatch."""
    if mode not in UNIT_COMMITMENT_MODES:
        raise ValueError(f"UNIT_COMMITMENT must be one of {sorted(UNIT_COMMITMENT_MODES)}")
    units = network.generators.index[network.generators.committable]
    if mode == "relaxed":
        # PyPSA can add the Hua et al. tightening constraints only when both
        # transition costs are equal. Keep the original start-up assumption
        # and use it for shut-downs as well.
        network.generators.loc[units, "shut_down_cost"] = network.generators.loc[
            units, "start_up_cost"
        ]
        return
    if mode != "none":
        return
    if not len(units):
        return
    # Dispatchable units may be off without a binary status variable. Remove
    # their minimum stable output in both static and time-varying bounds.
    network.generators.loc[units, "committable"] = False
    network.generators.loc[units, "p_min_pu"] = 0.0
    if not network.generators_t.p_min_pu.empty:
        columns = network.generators_t.p_min_pu.columns.intersection(units)
        network.generators_t.p_min_pu.loc[:, columns] = 0.0


def _validate_run_name(run_name: str) -> str:
    """Keep run names portable and confined to a single output subdirectory."""
    value = str(run_name).strip()
    if not RUN_NAME_PATTERN.fullmatch(value) or value in {".", ".."}:
        raise ValueError(
            "run_name must be 1-80 characters, start with a letter or number, "
            "and contain only letters, numbers, dots, underscores, or hyphens."
        )
    return value


def _run_output_dir(
    results_root: Path, base_label: str, unit_commitment: str, run_name: str
) -> Path:
    """Run folder ``<results_root>/<base label>_<UC|relaxed|LP>/<run name>``."""
    suffix = UNIT_COMMITMENT_FOLDER_SUFFIX[unit_commitment]
    return results_root / f"{base_label}{suffix}" / run_name


def _ensure_available(dates: pd.DatetimeIndex, available: pd.DatetimeIndex) -> None:
    missing = dates.difference(available)
    if len(missing):
        shown = ", ".join(str(item.date()) for item in missing[:5])
        raise ValueError(f"Requested date(s) are outside the model horizon: {shown}")


def _dates_for_mode(
    mode: str,
    reference_date: str,
    load: pd.Series,
) -> tuple[pd.DatetimeIndex, str]:
    available = pd.DatetimeIndex(load.index).normalize().unique().sort_values()
    if mode == "peak":
        peak_hour = pd.Timestamp(load.idxmax())
        start = peak_hour.normalize() - pd.Timedelta(days=peak_hour.weekday())
        dates = pd.date_range(start, periods=7, freq="D")
        _ensure_available(dates, available)
        return dates, f"peak_{start:%Y-%m-%d}"

    if mode in {"annual", "rolling"}:
        prefix = "annual" if mode == "annual" else "rolling"
        return available, f"{prefix}_{available[0]:%Y-%m-%d}_{available[-1]:%Y-%m-%d}"

    reference = pd.Timestamp(reference_date).normalize()
    if mode == "daily":
        dates = pd.DatetimeIndex([reference])
        label = f"daily_{reference:%Y-%m-%d}"
    else:
        start = reference.replace(day=1)
        end = start + pd.offsets.MonthEnd(0)
        dates = pd.date_range(start, end, freq="D")
        label = f"monthly_{start:%Y-%m}"
    _ensure_available(dates, available)
    return dates, label


def _selected_week_dates(
    week_starts: list[str] | tuple[str, ...] | pd.DatetimeIndex | None,
    available: pd.DatetimeIndex,
    warmup_days: int,
    lookahead_days: int,
) -> tuple[pd.DatetimeIndex, pd.DatetimeIndex]:
    """Validate independent test weeks and return starts plus retained dates."""
    if week_starts is None or len(week_starts) == 0:
        raise ValueError("WEEK_STARTS must contain at least one date in selected_weeks mode.")
    if warmup_days < 0 or lookahead_days < 0:
        raise ValueError("WARMUP_DAYS and LOOKAHEAD_DAYS must be non-negative.")

    starts = pd.DatetimeIndex(pd.to_datetime(list(week_starts))).normalize().sort_values()
    if starts.has_duplicates:
        raise ValueError("WEEK_STARTS contains duplicate dates.")
    if len(starts) > 1 and (starts.to_series().diff().dropna() < pd.Timedelta(days=7)).any():
        raise ValueError("Selected seven-day test periods must not overlap.")

    retained = pd.DatetimeIndex(
        np.concatenate([pd.date_range(start, periods=7, freq="D") for start in starts])
    ).sort_values()
    required = pd.DatetimeIndex(
        np.concatenate(
            [
                pd.date_range(
                    start - pd.Timedelta(days=warmup_days),
                    periods=warmup_days + 7 + lookahead_days,
                    freq="D",
                )
                for start in starts
            ]
        )
    ).unique().sort_values()
    _ensure_available(required, available)
    return starts, retained


def _hydro_soc_targets() -> pd.DataFrame:
    """Read observed/proxy daily SOC targets exported by the input builder."""
    if not HYDRO_OBSERVED_SOC_FILE.exists():
        return pd.DataFrame(columns=["date", "pypsa_component", "soc_mwh"])
    targets = pd.read_csv(HYDRO_OBSERVED_SOC_FILE, parse_dates=["date"])
    required = {"date", "pypsa_component", "soc_mwh"}
    missing = required - set(targets.columns)
    if missing:
        raise ValueError(f"Hydro SOC target file missing columns: {sorted(missing)}")
    return targets.set_index(["date", "pypsa_component"]).sort_index()


def _soc_at_date(targets: pd.DataFrame, date: pd.Timestamp, components: pd.Index) -> pd.Series:
    """Use the nearest available daily observation, without interpolation."""
    if targets.empty:
        return pd.Series(dtype=float)
    day = pd.Timestamp(date).normalize()
    dates = pd.DatetimeIndex(targets.index.get_level_values("date").unique())
    nearest = dates[np.argmin(np.abs(dates - day))]
    selected = targets.xs(nearest, level="date")["soc_mwh"]
    return selected.reindex(components).dropna()


def _hydro_boundary_parameters() -> pd.DataFrame:
    """Return traceable SOC-boundary metadata emitted by the input builder."""
    if not HYDRO_PARAMETERS_FILE.exists():
        return pd.DataFrame()
    parameters = pd.read_csv(HYDRO_PARAMETERS_FILE)
    required = {"pypsa_component", "soc_source", "initial_soc_method", "terminal_soc_method"}
    missing = required - set(parameters.columns)
    if missing:
        raise ValueError(f"Hydro boundary metadata missing columns: {sorted(missing)}")
    return parameters.drop_duplicates("pypsa_component", keep="last").set_index("pypsa_component")


def _monthly_boundary_targets(parameters: pd.DataFrame, boundary: pd.Timestamp) -> pd.Series:
    """Interpolate monthly stored-energy observations only at a week boundary."""
    monthly = parameters.loc[parameters["boundary_data_resolution"].eq("monthly")]
    if monthly.empty:
        return pd.Series(dtype=float)
    if HYDRO_MONTHLY_SOC_FILE.exists():
        raw = pd.read_csv(HYDRO_MONTHLY_SOC_FILE, parse_dates=["date"])
        required = {"date", "pypsa_component", "stored_energy_mwh"}
        if required - set(raw.columns):
            raise ValueError(f"{HYDRO_MONTHLY_SOC_FILE.name} must contain {sorted(required)}")
        raw["date"] = pd.to_datetime(raw["date"]).dt.normalize()
        values: dict[str, float] = {}
        for component, row in monthly.iterrows():
            series = raw.loc[raw["pypsa_component"].eq(component)].set_index("date")["stored_energy_mwh"].sort_index()
            if len(series):
                # Time interpolation is evaluated at this boundary only.
                points = series.index.union(pd.DatetimeIndex([boundary])).sort_values()
                value = series.reindex(points).interpolate(method="time").at[boundary]
                values[component] = float(np.clip(value, 0.0, float(row["e_nom_mwh"])))
        # A partially loaded file must not silently yield NaN constraints. Its
        # missing components retain the documented provisional neutral target.
        return pd.Series(values, dtype=float).reindex(monthly.index).fillna(
            monthly["e_nom_mwh"].astype(float) * 0.50
        )
    # Explicit provisional method while SRPC/TANGEDCO series are not loaded.
    return (monthly["e_nom_mwh"].astype(float) * 0.50).rename("soc_mwh")


def _add_cea_hydro_targets(
    network: pypsa.Network, snapshots: pd.DatetimeIndex, committed: pd.DatetimeIndex,
) -> None:
    """The CEA hydro station generation over the committed days, as the rolling runs impose it.

    ``weekly`` and ``monthly``: each asset's CEA month prorated to the hours
    solved (the rolling weekly targets spread the month evenly over its days in
    the same way); ``water_value``: the annual-LP allocation caps. Without them
    a selected week's turbines were limited only by the measured reservoir
    boundaries: twelve selected weeks of FY2025-26 generated 2,075 GWh of
    hydro against 1,203 GWh in the NITI daily record (the rolling run 1,239).
    """
    mode = hydro_mode(network)
    if mode in ("weekly", "monthly"):
        add_monthly_targets(network, committed, hydro_monthly_targets())
    else:
        add_allocation_caps(network, snapshots, committed)


def _carrier_energy_by_day(network: pypsa.Network) -> pd.DataFrame:
    weights = network.snapshot_weightings.generators.reindex(network.snapshots)
    weighted = network.generators_t.p.mul(weights, axis=0)
    by_carrier_hourly = weighted.T.groupby(network.generators.carrier).sum().T
    daily = by_carrier_hourly.groupby(by_carrier_hourly.index.normalize()).sum() / 1000.0

    storage_discharge = network.storage_units_t.p.clip(lower=0).mul(weights, axis=0)
    storage_hourly_by_carrier = storage_discharge.T.groupby(
        network.storage_units.carrier
    ).sum().T
    storage_daily_by_carrier = (
        storage_hourly_by_carrier.groupby(storage_hourly_by_carrier.index.normalize()).sum()
        / 1000.0
    )

    output = pd.DataFrame(index=daily.index)
    for carrier in ["coal", "oil_gas", "nuclear", "hydro", "solar", "wind", "diesel"]:
        output[carrier] = daily.get(carrier, pd.Series(0.0, index=daily.index))
    output["hydro"] = output["hydro"].add(
        storage_daily_by_carrier.get("hydro", pd.Series(0.0, index=daily.index)),
        fill_value=0.0,
    )
    output["hydro"] = output["hydro"].add(
        daily.get("hydro_run_of_river", pd.Series(0.0, index=daily.index)),
        fill_value=0.0,
    )
    hydro_links = network.links.index[network.links.carrier.eq("hydro_turbine")]
    if len(hydro_links):
        link_daily = (-network.links_t.p1[hydro_links]).mul(weights, axis=0).sum(axis=1)
        link_daily = link_daily.groupby(link_daily.index.normalize()).sum() / 1_000.0
        output["hydro"] = output["hydro"].add(link_daily, fill_value=0.0)
    output["bio_power"] = daily.get("bio_power", pd.Series(0.0, index=daily.index))
    output["small_hydro"] = daily.get("small_hydro", pd.Series(0.0, index=daily.index))
    output["other_res"] = output["bio_power"] + output["small_hydro"]
    output["market_import"] = daily.get("market_import", pd.Series(0.0, index=daily.index))
    output["unserved_energy"] = daily.get("unserved_energy", pd.Series(0.0, index=daily.index))
    output["system_plant_generation"] = output[
        ["coal", "oil_gas", "nuclear", "hydro", "solar", "wind", "diesel", "other_res"]
    ].sum(axis=1)
    output["comparable_total"] = output[
        ["coal", "oil_gas", "nuclear", "hydro", "solar", "wind"]
    ].sum(axis=1)
    # Auxiliary consumption of net (ex-bus) coal dispatch, added back when
    # comparing with observed gross generation.
    own_use = coal_own_use(network).mul(weights, axis=0)
    output["coal_own_use"] = (
        own_use.groupby(own_use.index.normalize()).sum().div(1000.0).reindex(output.index).fillna(0.0)
    )
    output.index.name = "date"
    return output


def _solve_independent_days(
    base_network: pypsa.Network,
    dates: pd.DatetimeIndex,
    observed: pd.DataFrame,
    oil_gas_budget: pd.DataFrame,
    solver_name: str,
    mip_rel_gap: float,
    solver_threads: int,
    unit_commitment: str,
    parallel_workers: int,
) -> tuple[pd.DataFrame, dict, pypsa.Network | None]:
    rows: list[dict] = []
    conditions: list[str] = []
    last_network: pypsa.Network | None = None
    started = time.perf_counter()

    tasks = [
        (
            date,
            solver_name,
            float(oil_gas_budget.at[date, "daily_energy_target_mwh"]),
            float(oil_gas_budget.at[date, "annual_share"]),
            mip_rel_gap if unit_commitment == "full" else None,
            unit_commitment == "relaxed",
            solver_threads,
            unit_commitment,
        )
        for date in dates
    ]
    effective_workers = min(parallel_workers, len(tasks))
    logical_cpus = os.cpu_count() or 1
    if effective_workers * solver_threads > logical_cpus:
        raise ValueError(
            f"active workers * solver_threads must not exceed the {logical_cpus} "
            "logical CPUs visible to Python"
        )
    profiler = get_profiler()
    if effective_workers > 1:
        report(
            f"Solving {len(tasks)} independent days with {effective_workers} "
            f"processes x {solver_threads} HiGHS thread(s) ..."
        )
        with profiler.phase("process_pool", workers=effective_workers), ProcessPoolExecutor(
            max_workers=effective_workers,
            mp_context=get_context("spawn"),
            initializer=_initialise_day_worker,
            initargs=(base_network, worker_profiler_config(profiler)),
        ) as executor:
            rows.extend(executor.map(_solve_day_worker, tasks))
    else:
        for position, task in enumerate(tasks, start=1):
            date = task[0]
            report(f"Solving {date.date()} ({position}/{len(dates)}) ...")
            with profiler.context(day=f"{date:%Y-%m-%d}"), profiler.phase("day"):
                last_network, result = solve_day(
                    base_network,
                    date,
                    solver_name,
                    task[2],
                    task[3],
                    mip_rel_gap=task[4],
                    linearized_unit_commitment=task[5],
                    solver_threads=solver_threads,
                    unit_commitment=unit_commitment,
                )
            if profiler.last_solve:
                report(f"Day {date.date()}: {format_solve_breakdown(profiler.last_solve)}")
            rows.append(result)
    conditions.extend(str(result["termination_condition"]) for result in rows)

    modeled = pd.DataFrame(rows).set_index("date")
    modeled.index = pd.to_datetime(modeled.index)
    validation = {
        "formulation": "independent 24-hour unit-commitment solves",
        "days_solved": int(len(dates)),
        "all_solver_statuses_ok": bool(all(item == "optimal" for item in conditions)),
        "max_abs_gas_target_deviation_mwh": float(modeled["oil_gas_target_deviation_mwh"].abs().max()),
        "max_abs_nuclear_target_deviation_mwh": float(modeled["nuclear_target_deviation_mwh"].abs().max()),
        "max_abs_bio_power_target_deviation_mwh": float(modeled["bio_power_target_deviation_mwh"].abs().max()),
        "max_abs_small_hydro_target_deviation_mwh": float(modeled["small_hydro_target_deviation_mwh"].abs().max()),
        "max_abs_nodal_residual_mw": float(modeled["max_nodal_residual_mw"].max()),
        "max_link_loading_pct": float(modeled["max_corridor_loading_pct"].max()),
        "total_unserved_gwh": float(modeled["unserved_energy"].sum()),
        "solver_runtime_seconds_sum": float(modeled["runtime_seconds"].sum()),
        "wall_clock_seconds": float(time.perf_counter() - started),
        "parallel_workers": effective_workers,
        "solver_threads_per_worker": solver_threads,
    }
    return modeled, validation, last_network if len(dates) == 1 else None


def _solve_peak_week(
    base_network: pypsa.Network,
    dates: pd.DatetimeIndex,
    observed: pd.DataFrame,
    oil_gas_budget: pd.DataFrame,
    solver_name: str,
    mip_rel_gap: float,
    solver_threads: int,
    unit_commitment: str,
) -> tuple[pd.DataFrame, dict, pypsa.Network]:
    snapshots = base_network.snapshots[base_network.snapshots.normalize().isin(dates)]
    profiler = get_profiler()
    with profiler.phase("copy_network"):
        network = base_network.copy(snapshots=snapshots)
    gas_units = network.generators.index[network.generators.carrier == "oil_gas"]
    gas_targets = oil_gas_budget["daily_energy_target_mwh"].reindex(dates)
    drop_native_energy_targets(network)
    period_targets: dict[str, float] = {}

    committable = network.generators.index[network.generators.committable]
    if len(committable):
        initial_off = network.generators.loc[committable, "down_time_before"].fillna(0.0) > 0.0
        network.generators.loc[committable[initial_off], "p_init"] = np.nan

    def extra_functionality(active_network: pypsa.Network, active_snapshots: pd.DatetimeIndex) -> None:
        add_nuclear_targets(active_network, active_snapshots)
        add_energy_caps(active_network, active_snapshots)
        period_targets.update(
            add_prorated_monthly_targets(active_network, active_snapshots, f"peak-{dates[0]:%Y%m%d}")
        )
        dispatch = active_network.model["Generator-p"]
        generator_dim = generator_dimension(dispatch)
        for date, target in gas_targets.items():
            if not target_enabled(active_network, "oil_gas"):
                break
            day_snapshots = active_snapshots[active_snapshots.normalize() == date]
            if not len(day_snapshots):
                continue
            active_network.model.add_constraints(
                dispatch.sel(
                    {generator_dim: gas_units, "snapshot": day_snapshots}
                ).sum() == float(target),
                name=f"daily_oil_gas_energy_{date:%Y_%m_%d}",
            )
        _add_cea_hydro_targets(active_network, active_snapshots, active_snapshots)
        add_transmission_flow_cost(active_network, active_snapshots)
        add_drawal_limit(active_network, active_snapshots)
        open_lines_out_of_service(active_network, active_snapshots)
        add_coal_energy_floor(active_network, active_snapshots)
        add_exchange_volume_caps(active_network, active_snapshots)

    report(f"Solving peak week {dates[0].date()} to {dates[-1].date()} ...")
    started = time.perf_counter()
    reset_highs_global_scheduler()
    status, condition = optimize_profiled(
        network,
        solver_name=solver_name,
        solver_options=highs_solver_options(
            unit_commitment, mip_rel_gap, solver_threads
        ),
        extra_functionality=extra_functionality,
        tag=f"peak_{dates[0]:%Y%m%d}",
        transmission_losses=TRANSMISSION_LOSSES,
        include_objective_constant=False,
        linearized_unit_commitment=unit_commitment == "relaxed",
    )
    if status != "ok":
        raise RuntimeError(f"Peak-week solve failed: status={status}, condition={condition}")
    if profiler.last_solve:
        report(f"Peak week: {format_solve_breakdown(profiler.last_solve)}")
    if unit_commitment == "full":
        with profiler.phase("commitment_prices"):
            price_summary = price_fixed_commitment(network, solver_name=solver_name, threads=solver_threads)
        report(f"Peak week: prices with the commitment fixed ({price_summary['price_lp_attempts']}).")
    runtime = time.perf_counter() - started

    modeled = _carrier_energy_by_day(network)
    gas_deviation = modeled["oil_gas"].reindex(dates).mul(1000.0).sub(gas_targets)
    nuclear_deviation = modeled["nuclear"].reindex(dates).sub(observed["nuclear"].reindex(dates)).mul(1000.0)
    period_deviation = period_target_deviation_mwh(network, network.snapshots, period_targets)
    residual = network.buses_t.p.sum(axis=1).abs().max()
    if len(network.links):
        loading = network.links_t.p0.abs().div(network.links.p_nom).max().max() * 100.0
    else:
        loading = 0.0
    validation = {
        "formulation": "continuous 168-hour unit-commitment solve",
        "days_solved": int(len(dates)),
        "solver_status": str(status),
        "solver_condition": str(condition),
        "max_abs_gas_target_deviation_mwh": float(gas_deviation.abs().max()),
        "max_abs_nuclear_target_deviation_mwh": float(nuclear_deviation.abs().max()),
        "bio_power_target_mwh": period_targets["bio_power"],
        "max_abs_bio_power_target_deviation_mwh": abs(period_deviation["bio_power"]),
        "small_hydro_target_mwh": period_targets["small_hydro"],
        "max_abs_small_hydro_target_deviation_mwh": abs(period_deviation["small_hydro"]),
        "max_abs_nodal_residual_mw": float(residual),
        "max_link_loading_pct": float(loading),
        "total_unserved_gwh": float(modeled["unserved_energy"].sum()),
        "wall_clock_seconds": float(runtime),
    }
    return modeled, validation, network


def _solve_selected_weeks(
    base_network: pypsa.Network,
    starts: pd.DatetimeIndex,
    observed: pd.DataFrame,
    oil_gas_budget: pd.DataFrame,
    biomass_annual_target_mwh: float,
    full_horizon_weight: float,
    solver_name: str,
    mip_rel_gap: float,
    solver_threads: int,
    unit_commitment: str,
    output_dir: Path,
    warmup_days: int,
    lookahead_days: int,
    reservoir_initial_soc_fraction: float,
    soc_boundary_tolerance_pu: float,
    resume: bool,
    parallel_workers: int = 1,
    write_progress_log: bool = True,
) -> tuple[pd.DataFrame, dict, None]:
    """Solve independent continuous weeks with warm-up and look-ahead days."""
    if not 0.0 <= reservoir_initial_soc_fraction <= 1.0:
        raise ValueError("RESERVOIR_INITIAL_SOC_FRACTION must be between zero and one.")
    if not 0.0 <= soc_boundary_tolerance_pu <= 1.0:
        raise ValueError("SOC_BOUNDARY_TOLERANCE_PU must be between zero and one.")
    if biomass_annual_target_mwh <= 0.0 or full_horizon_weight <= 0.0:
        raise ValueError("Selected-week biomass target requires a positive annual target and horizon weight.")

    small_hydro_units = base_network.generators.index[
        base_network.generators.carrier.eq("small_hydro")
    ]
    if not len(small_hydro_units):
        raise ValueError("Selected-week small-hydro targets require small_hydro generators.")
    if target_enabled(base_network, "small_hydro"):
        # The weekly energy equality, not the hourly profile, sets small-hydro output.
        base_network.generators_t.p_max_pu.loc[:, small_hydro_units] = 1.0

    modeled_parts: list[pd.DataFrame] = []
    week_rows: list[dict[str, object]] = []
    observed_soc = _hydro_soc_targets()
    boundary_parameters = _hydro_boundary_parameters()
    observed_daily_components = boundary_parameters.index[
        boundary_parameters["terminal_soc_method"].eq("observed_daily_target")
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    run_started = time.perf_counter()

    effective_workers = min(parallel_workers, len(starts))
    logical_cpus = os.cpu_count() or 1
    if effective_workers * solver_threads > logical_cpus:
        raise ValueError(
            f"active workers * solver_threads must not exceed the {logical_cpus} "
            "logical CPUs visible to Python"
        )
    profiler = get_profiler()
    if effective_workers > 1:
        report(
            f"Solving {len(starts)} independent weeks with {effective_workers} "
            f"processes x {solver_threads} HiGHS thread(s) ..."
        )
        context = (
            base_network,
            observed,
            oil_gas_budget,
            biomass_annual_target_mwh,
            full_horizon_weight,
            solver_name,
            mip_rel_gap,
            solver_threads,
            unit_commitment,
            output_dir,
            warmup_days,
            lookahead_days,
            reservoir_initial_soc_fraction,
            soc_boundary_tolerance_pu,
            resume,
        )
        with profiler.phase("process_pool", workers=effective_workers), ProcessPoolExecutor(
            max_workers=effective_workers,
            mp_context=get_context("spawn"),
            initializer=_initialise_selected_week_worker,
            initargs=(context, worker_profiler_config(profiler)),
        ) as executor:
            modeled_parts.extend(executor.map(_solve_selected_week_worker, starts))
        for start in starts:
            validation_file = output_dir / f"week_{start:%Y-%m-%d}" / "validation.json"
            week_rows.append(json.loads(validation_file.read_text(encoding="utf-8")))
        pd.DataFrame(week_rows).to_csv(output_dir / "selected_week_log.csv", index=False)
        validation = _selected_week_validation(
            week_rows,
            warmup_days,
            lookahead_days,
            reservoir_initial_soc_fraction,
            time.perf_counter() - run_started,
            effective_workers,
        )
        return pd.concat(modeled_parts).sort_index(), validation, None

    for position, start in enumerate(starts, start=1):
        retained_dates = pd.date_range(start, periods=7, freq="D")
        retained_base_snapshots = base_network.snapshots[
            base_network.snapshots.normalize().isin(retained_dates)
        ]
        expected_biomass_target_mwh = bio_power_energy_target_mwh(
            retained_base_snapshots,
            base_network.snapshot_weightings.generators,
        )
        expected_small_hydro_target_mwh = small_hydro_energy_target_mwh(
            retained_base_snapshots,
            base_network.snapshot_weightings.generators,
        )
        week_dir = output_dir / f"week_{start:%Y-%m-%d}"
        week_dir.mkdir(parents=True, exist_ok=True)
        modeled_file = week_dir / "modeled_daily_generation.csv"
        validation_file = week_dir / "validation.json"
        network_file = week_dir / "solved_network.nc"
        if resume and modeled_file.exists() and validation_file.exists() and network_file.exists():
            saved_validation = json.loads(validation_file.read_text(encoding="utf-8"))
            compatible = (
                saved_validation.get("model_version") == CHECKPOINT_MODEL_VERSION
                and saved_validation.get("pypsa_version") == pypsa.__version__
                and saved_validation.get("input_fingerprint")
                == (base_network.meta or {}).get("input_fingerprint")
                and saved_validation.get("warmup_days") == warmup_days
                and saved_validation.get("lookahead_days") == lookahead_days
                and saved_validation.get("solver_name") == solver_name
                and saved_validation.get("unit_commitment") == unit_commitment
                and (
                    unit_commitment != "full"
                    or np.isclose(saved_validation.get("mip_rel_gap", np.nan), mip_rel_gap)
                )
                and np.isclose(
                    saved_validation.get("reservoir_initial_soc_fraction", np.nan),
                    reservoir_initial_soc_fraction,
                )
                and np.isclose(
                    saved_validation.get("soc_boundary_tolerance_pu", np.nan),
                    soc_boundary_tolerance_pu,
                )
                and np.isclose(
                    saved_validation.get("biomass_target_mwh", np.nan),
                    expected_biomass_target_mwh,
                )
                and np.isclose(
                    saved_validation.get("small_hydro_target_mwh", np.nan),
                    expected_small_hydro_target_mwh,
                )
            )
            if compatible:
                report(
                    f"Loading completed selected week {position}/{len(starts)}: "
                    f"{start.date()}"
                )
                modeled = pd.read_csv(modeled_file, index_col="date", parse_dates=True)
                modeled = modeled.reindex(retained_dates)
                modeled_parts.append(modeled)
                week_rows.append(saved_validation)
                if write_progress_log:
                    pd.DataFrame(week_rows).to_csv(
                        output_dir / "selected_week_log.csv", index=False
                    )
                continue
            report(f"Re-solving stale selected week {position}/{len(starts)}: {start.date()}")

        active_dates = pd.date_range(
            start - pd.Timedelta(days=warmup_days),
            periods=warmup_days + 7 + lookahead_days,
            freq="D",
        )
        snapshots = base_network.snapshots[
            base_network.snapshots.normalize().isin(active_dates)
        ]
        expected_hours = 24 * len(active_dates)
        if len(snapshots) != expected_hours:
            raise ValueError(
                f"Expected {expected_hours} active snapshots for week {start.date()}, "
                f"found {len(snapshots)}."
            )

        with profiler.context(week=f"{start:%Y-%m-%d}"), profiler.phase("week"):
            with profiler.phase("copy_network"):
                network = base_network.copy(snapshots=snapshots)
            # Energy targets are added below for the exact days they cover:
            # bio-power and small hydro over the retained week only, oil/gas and
            # nuclear for every solved day.
            drop_native_energy_targets(network)
            reservoir_units = network.storage_units.index[
                network.storage_units.carrier.eq("hydro")
                & network.storage_units.p_min_pu.ge(0.0)
            ]
            if len(reservoir_units):
                network.storage_units.loc[reservoir_units, "cyclic_state_of_charge"] = False
                network.storage_units.loc[reservoir_units, "state_of_charge_initial"] = (
                    reservoir_initial_soc_fraction
                    * network.storage_units.loc[reservoir_units, "p_nom"]
                    * network.storage_units.loc[reservoir_units, "max_hours"]
                )
                # The selected-week observations are retained-week start/end
                # boundaries. Do not add a third observed boundary at the warm-up
                # day: discontinuities in the source series can otherwise require
                # physically impossible filling before the retained week starts.
                observed_initial = pd.Series(dtype=float)
                observed_terminal = _soc_at_date(
                    observed_soc,
                    retained_dates[-1],
                    reservoir_units.intersection(observed_daily_components),
                )
            else:
                observed_terminal = pd.Series(dtype=float)
            observed_store_initial = pd.Series(dtype=float)
            observed_store_terminal = _soc_at_date(
                observed_soc,
                retained_dates[-1],
                network.stores.index.intersection(observed_daily_components),
            )
            observed_week_start = _soc_at_date(
                observed_soc,
                retained_dates[0],
                reservoir_units.intersection(observed_daily_components),
            )
            observed_store_week_start = _soc_at_date(
                observed_soc,
                retained_dates[0],
                network.stores.index.intersection(observed_daily_components),
            )
            # Independent selected weeks initialize observed reservoirs from the
            # retained-week start observation. The warm-up may optimize operations
            # around that level, while the explicit start constraint below still
            # enforces the exact observed boundary at the first retained snapshot.
            if len(observed_week_start):
                network.storage_units.loc[
                    observed_week_start.index, "state_of_charge_initial"
                ] = observed_week_start
            if len(observed_store_week_start):
                network.stores.loc[observed_store_week_start.index, "e_initial"] = (
                    observed_store_week_start
                )
            monthly_initial = _monthly_boundary_targets(boundary_parameters, retained_dates[0])
            monthly_terminal = _monthly_boundary_targets(boundary_parameters, retained_dates[-1])
            # Intermediate pondage and explicitly assumption-based reservoirs do
            # not have a seasonal target.  Keep their retained-week water balance
            # neutral instead of allowing the selected-week solve to draw down an
            # arbitrary initial store.  The metadata identifies both StorageUnits
            # and hydraulic Stores with the same boundary convention.
            water_neutral_components = boundary_parameters.index[
                boundary_parameters["weekly_balance_method"].eq("end_equals_start")
            ]
            pondage_units = reservoir_units.intersection(water_neutral_components)
            pondage_stores = network.stores.index.intersection(water_neutral_components)
            # A terminal tailwater Store has incoming turbine discharge but no
            # outgoing hydraulic path.  Pinning its retained-week end level to its
            # start level would force every upstream turbine to zero dispatch.  In
            # particular, that contradicts a declining observed reservoir target
            # at Papanasam, whose turbines discharge into Servalar_pondage.  Apply
            # water neutrality only to genuine intermediate/closed pondages; a
            # terminal routing sink must be free to absorb the week's net release.
            link_bus0 = network.links.get("bus0", pd.Series(dtype=object))
            outflow_buses = pd.Index(link_bus0.dropna().astype(str).unique())
            stores_with_outflow = network.stores.index[
                network.stores["bus"].astype(str).isin(outflow_buses)
            ]
            pondage_stores = pondage_stores.intersection(stores_with_outflow)
            committable = network.generators.index[network.generators.committable]
            if len(committable):
                initially_down = (
                    network.generators.loc[committable, "down_time_before"].fillna(0.0) > 0.0
                )
                network.generators.loc[committable[initially_down], "p_init"] = np.nan

            gas_targets = oil_gas_budget["daily_energy_target_mwh"].reindex(active_dates)
            if gas_targets.isna().any():
                raise ValueError(f"Missing oil/gas targets for week starting {start.date()}.")

            gas_units = network.generators.index[network.generators.carrier.eq("oil_gas")]
            biomass_units = network.generators.index[
                network.generators.carrier.eq("bio_power")
            ]
            if not len(biomass_units):
                raise ValueError("Biomass target is configured but no bio_power units exist.")
            retained_snapshots = network.snapshots[
                network.snapshots.normalize().isin(retained_dates)
            ]
            biomass_target_mwh = bio_power_energy_target_mwh(
                retained_snapshots,
                network.snapshot_weightings.generators,
            )
            small_hydro_target_mwh = small_hydro_energy_target_mwh(
                retained_snapshots,
                network.snapshot_weightings.generators,
            )

            def extra_functionality(
                active_network: pypsa.Network,
                active_snapshots: pd.DatetimeIndex,
            ) -> None:
                add_nuclear_targets(active_network, active_snapshots)
                add_energy_caps(active_network, active_snapshots)
                terminal_snapshot = active_snapshots[
                    active_snapshots.normalize() == retained_dates[-1]
                ][-1]
                start_snapshot = active_snapshots[
                    active_snapshots.normalize() == retained_dates[0]
                ][0]
                dispatch = active_network.model["Generator-p"]
                generator_dim = generator_dimension(dispatch)
                biomass_weights = xr.DataArray(
                    active_network.snapshot_weightings.generators.reindex(retained_snapshots),
                    dims=["snapshot"],
                    coords={"snapshot": retained_snapshots},
                )
                biomass_dispatch = dispatch.sel(
                    {generator_dim: biomass_units, "snapshot": retained_snapshots}
                )
                if target_enabled(active_network, "bio_power"):
                    active_network.model.add_constraints(
                        (biomass_dispatch * biomass_weights).sum() == biomass_target_mwh,
                        name=f"SelectedWeekBiomassEnergyTarget-{retained_dates[0]:%Y%m%d}",
                    )
                small_hydro_dispatch = dispatch.sel(
                    {generator_dim: small_hydro_units, "snapshot": retained_snapshots}
                )
                if target_enabled(active_network, "small_hydro"):
                    active_network.model.add_constraints(
                        (small_hydro_dispatch * biomass_weights).sum()
                        == small_hydro_target_mwh,
                        name=f"SelectedWeekSmallHydroEnergyTarget-{retained_dates[0]:%Y%m%d}",
                    )
                for date, target in gas_targets.items():
                    if not target_enabled(active_network, "oil_gas"):
                        break
                    day_snapshots = active_snapshots[active_snapshots.normalize() == date]
                    expression = dispatch.sel(
                        {generator_dim: gas_units, "snapshot": day_snapshots}
                    ).sum()
                    active_network.model.add_constraints(
                        expression == float(target),
                        name=f"SelectedWeekOilGasDailyTarget-{date:%Y%m%d}",
                    )
                if len(observed_terminal):
                    soc = active_network.model["StorageUnit-state_of_charge"]
                    storage_dim = next(dim for dim in soc.dims if dim != "snapshot")
                    target = xr.DataArray(
                        observed_terminal.to_numpy(),
                        dims=[storage_dim],
                        coords={storage_dim: observed_terminal.index},
                    )
                    active_network.model.add_constraints(
                        soc.sel({storage_dim: observed_terminal.index, "snapshot": terminal_snapshot}) == target,
                        name=f"ObservedHydroTerminalSOC-{retained_dates[-1]:%Y%m%d}",
                    )
                if len(observed_store_terminal):
                    store_e = active_network.model["Store-e"]
                    store_dim = next(dim for dim in store_e.dims if dim != "snapshot")
                    target = xr.DataArray(
                        observed_store_terminal.to_numpy(), dims=[store_dim],
                        coords={store_dim: observed_store_terminal.index},
                    )
                    active_network.model.add_constraints(
                        store_e.sel({store_dim: observed_store_terminal.index, "snapshot": terminal_snapshot}) == target,
                        name=f"ObservedHydroStoreTerminalSOC-{retained_dates[-1]:%Y%m%d}",
                    )
                if len(observed_week_start):
                    soc = active_network.model["StorageUnit-state_of_charge"]
                    storage_dim = next(dim for dim in soc.dims if dim != "snapshot")
                    target = xr.DataArray(observed_week_start.to_numpy(), dims=[storage_dim], coords={storage_dim: observed_week_start.index})
                    active_network.model.add_constraints(soc.sel({storage_dim: observed_week_start.index, "snapshot": start_snapshot}) == target, name=f"ObservedHydroWeekStartSOC-{retained_dates[0]:%Y%m%d}")
                if len(observed_store_week_start):
                    store_e = active_network.model["Store-e"]
                    store_dim = next(dim for dim in store_e.dims if dim != "snapshot")
                    target = xr.DataArray(observed_store_week_start.to_numpy(), dims=[store_dim], coords={store_dim: observed_store_week_start.index})
                    active_network.model.add_constraints(store_e.sel({store_dim: observed_store_week_start.index, "snapshot": start_snapshot}) == target, name=f"ObservedHydroStoreWeekStartSOC-{retained_dates[0]:%Y%m%d}")
                if len(pondage_units):
                    soc = active_network.model["StorageUnit-state_of_charge"]
                    storage_dim = next(dim for dim in soc.dims if dim != "snapshot")
                    terminal_soc = soc.sel(
                        {storage_dim: pondage_units, "snapshot": terminal_snapshot}
                    )
                    start_soc = soc.sel(
                        {storage_dim: pondage_units, "snapshot": start_snapshot}
                    ).assign_coords(snapshot=terminal_snapshot)
                    active_network.model.add_constraints(
                        terminal_soc == start_soc,
                        name=f"WeeklyWaterNeutralStorageUnits-{retained_dates[0]:%Y%m%d}",
                    )
                if len(pondage_stores):
                    store_e = active_network.model["Store-e"]
                    store_dim = next(dim for dim in store_e.dims if dim != "snapshot")
                    terminal_e = store_e.sel(
                        {store_dim: pondage_stores, "snapshot": terminal_snapshot}
                    )
                    start_e = store_e.sel(
                        {store_dim: pondage_stores, "snapshot": start_snapshot}
                    ).assign_coords(snapshot=terminal_snapshot)
                    active_network.model.add_constraints(
                        terminal_e == start_e,
                        name=f"WeeklyWaterNeutralStores-{retained_dates[0]:%Y%m%d}",
                    )
                # Monthly data are interpolated at the two boundaries only. The
                # tolerance is in per-unit e_nom, not an invented hourly profile.
                monthly_units = reservoir_units.intersection(monthly_initial.index)
                if len(monthly_units):
                    soc = active_network.model["StorageUnit-state_of_charge"]
                    storage_dim = next(dim for dim in soc.dims if dim != "snapshot")
                    tolerance = xr.DataArray(
                        soc_boundary_tolerance_pu
                        * active_network.storage_units.loc[monthly_units, "p_nom"].to_numpy()
                        * active_network.storage_units.loc[monthly_units, "max_hours"].to_numpy(),
                        dims=[storage_dim], coords={storage_dim: monthly_units},
                    )
                    for label, snapshot, targets in [("Initial", start_snapshot, monthly_initial), ("Terminal", terminal_snapshot, monthly_terminal)]:
                        target = xr.DataArray(targets.reindex(monthly_units).to_numpy(), dims=[storage_dim], coords={storage_dim: monthly_units})
                        expression = soc.sel({storage_dim: monthly_units, "snapshot": snapshot})
                        active_network.model.add_constraints(expression >= target - tolerance, name=f"MonthlyHydro{label}Lower-{retained_dates[0]:%Y%m%d}")
                        active_network.model.add_constraints(expression <= target + tolerance, name=f"MonthlyHydro{label}Upper-{retained_dates[0]:%Y%m%d}")
                monthly_stores = network.stores.index.intersection(monthly_initial.index)
                if len(monthly_stores):
                    store_e = active_network.model["Store-e"]
                    store_dim = next(dim for dim in store_e.dims if dim != "snapshot")
                    tolerance = xr.DataArray(soc_boundary_tolerance_pu * active_network.stores.loc[monthly_stores, "e_nom"].to_numpy(), dims=[store_dim], coords={store_dim: monthly_stores})
                    for label, snapshot, targets in [("Initial", start_snapshot, monthly_initial), ("Terminal", terminal_snapshot, monthly_terminal)]:
                        target = xr.DataArray(targets.reindex(monthly_stores).to_numpy(), dims=[store_dim], coords={store_dim: monthly_stores})
                        expression = store_e.sel({store_dim: monthly_stores, "snapshot": snapshot})
                        active_network.model.add_constraints(expression >= target - tolerance, name=f"MonthlyHydroStore{label}Lower-{retained_dates[0]:%Y%m%d}")
                        active_network.model.add_constraints(expression <= target + tolerance, name=f"MonthlyHydroStore{label}Upper-{retained_dates[0]:%Y%m%d}")
                _add_cea_hydro_targets(active_network, active_snapshots, retained_snapshots)
                add_transmission_flow_cost(active_network, active_snapshots)
                add_drawal_limit(active_network, active_snapshots)
                open_lines_out_of_service(active_network, active_snapshots)
                add_coal_energy_floor(active_network, active_snapshots)
                add_exchange_volume_caps(active_network, active_snapshots)

            report(
                f"Solving selected week {position}/{len(starts)}: {start.date()} to "
                f"{retained_dates[-1].date()} ({warmup_days} warm-up + 7 retained + "
                f"{lookahead_days} look-ahead days)"
            )
            started = time.perf_counter()
            reset_highs_global_scheduler()
            status, condition = optimize_profiled(
                network,
                solver_name=solver_name,
                solver_options=highs_solver_options(
                    unit_commitment, mip_rel_gap, solver_threads
                ),
                extra_functionality=extra_functionality,
                tag=f"week_{start:%Y%m%d}",
                transmission_losses=TRANSMISSION_LOSSES,
                include_objective_constant=False,
                linearized_unit_commitment=unit_commitment == "relaxed",
            )
            if status != "ok" or condition != "optimal":
                raise RuntimeError(
                    f"Selected week {start.date()} failed: status={status}, "
                    f"condition={condition}."
                )
            solve_profile = profiler.last_solve or {}
            if solve_profile:
                report(f"Selected week {start.date()}: {format_solve_breakdown(solve_profile)}")
            if unit_commitment == "full":
                with profiler.phase("commitment_prices"):
                    price_summary = price_fixed_commitment(
                        network, solver_name=solver_name, threads=solver_threads
                    )
                report(
                    f"Selected week {start.date()}: prices with the commitment fixed "
                    f"({price_summary['price_lp_attempts']})."
                )
            runtime = time.perf_counter() - started

            modeled = _carrier_energy_by_day(network).reindex(retained_dates)
            modeled_parts.append(modeled)
            terminal_snapshot = network.snapshots[
                network.snapshots.normalize() == retained_dates[-1]
            ][-1]
            start_snapshot = network.snapshots[
                network.snapshots.normalize() == retained_dates[0]
            ][0]
            residual = float(network.buses_t.p.sum(axis=1).abs().max())
            loading = (
                float(network.links_t.p0.abs().div(network.links.p_nom, axis=1).max().max() * 100)
                if len(network.links)
                else 0.0
            )
            gas_deviation = (
                modeled["oil_gas"].mul(1_000.0)
                - gas_targets.reindex(retained_dates)
            ).abs().max()
            nuclear_deviation = (
                modeled["nuclear"].sub(observed["nuclear"].reindex(retained_dates)).mul(1_000.0)
            ).abs().max()
            biomass_generation_mwh = float(
                network.generators_t.p.loc[retained_snapshots, biomass_units]
                .mul(network.snapshot_weightings.generators.reindex(retained_snapshots), axis=0)
                .sum()
                .sum()
            )
            small_hydro_generation_mwh = float(
                network.generators_t.p.loc[retained_snapshots, small_hydro_units]
                .mul(network.snapshot_weightings.generators.reindex(retained_snapshots), axis=0)
                .sum()
                .sum()
            )
            pap_store = "Papanasam_reservoir"
            serv_store = "Servalar_reservoir"
            lower_store = "Papanasam_lower_pondage"
            pap_links = network.links.index[
                network.links.index.str.startswith("papanasam_turbine__")
            ]
            serv_links = network.links.index[
                network.links.index.str.startswith("servalar_turbine__")
            ]
            pap_start_soc = float(network.stores_t.e.at[start_snapshot, pap_store])
            pap_end_soc = float(network.stores_t.e.at[terminal_snapshot, pap_store])
            pap_start_target = float(observed_store_week_start.at[pap_store])
            pap_end_target = float(observed_store_terminal.at[pap_store])
            serv_neutral_error = float(
                network.stores_t.e.at[terminal_snapshot, serv_store]
                - network.stores_t.e.at[start_snapshot, serv_store]
            )
            lower_neutral_error = float(
                network.stores_t.e.at[terminal_snapshot, lower_store]
                - network.stores_t.e.at[start_snapshot, lower_store]
            )
            pap_generation_mwh = float(
                -network.links_t.p1.loc[retained_snapshots, pap_links].sum().sum()
            )
            serv_generation_mwh = float(
                -network.links_t.p1.loc[retained_snapshots, serv_links].sum().sum()
            )
            cascade_buses = [
                "water_papanasam_reservoir",
                "water_servalar_reservoir",
                "water_papanasam_lower_pondage",
                "water_papanasam_downstream_river",
            ]
            cascade_residual = float(
                network.buses_t.p.loc[retained_snapshots, cascade_buses].abs().max().max()
            )
            week_validation = {
                "model_version": CHECKPOINT_MODEL_VERSION,
                "pypsa_version": pypsa.__version__,
                "input_fingerprint": (base_network.meta or {}).get("input_fingerprint"),
                "formulation": "continuous selected week with warm-up and look-ahead",
                "solver_status": str(status),
                "solver_condition": str(condition),
                "week_start": str(start.date()),
                "week_end": str(retained_dates[-1].date()),
                "warmup_days": warmup_days,
                "lookahead_days": lookahead_days,
                "biomass_target_mwh": biomass_target_mwh,
                "biomass_generation_mwh": biomass_generation_mwh,
                "biomass_target_error_mwh": biomass_generation_mwh - biomass_target_mwh,
                "small_hydro_target_mwh": small_hydro_target_mwh,
                "small_hydro_generation_mwh": small_hydro_generation_mwh,
                "small_hydro_target_error_mwh": (
                    small_hydro_generation_mwh - small_hydro_target_mwh
                ),
                "solver_name": solver_name,
                "solver_threads": solver_threads,
                "unit_commitment": unit_commitment,
                "mip_rel_gap": mip_rel_gap if unit_commitment == "full" else None,
                "reservoir_initial_soc_fraction": reservoir_initial_soc_fraction,
                "soc_boundary_tolerance_pu": soc_boundary_tolerance_pu,
                "observed_hydro_initial_soc_components": int(len(observed_initial)),
                "observed_hydro_terminal_soc_components": int(len(observed_terminal)),
                "observed_hydro_store_initial_soc_components": int(len(observed_store_initial)),
                "observed_hydro_store_terminal_soc_components": int(len(observed_store_terminal)),
                "observed_hydro_week_start_soc_components": int(len(observed_week_start)),
                "observed_hydro_store_week_start_soc_components": int(len(observed_store_week_start)),
                "monthly_interpolated_boundary_components": int(len(monthly_initial)),
                "weekly_water_neutral_storage_units": int(len(pondage_units)),
                "weekly_water_neutral_stores": int(len(pondage_stores)),
                "papanasam_observed_start_soc_mwh": pap_start_soc,
                "papanasam_observed_end_soc_mwh": pap_end_soc,
                "papanasam_observed_soc_change_mwh": pap_end_soc - pap_start_soc,
                "max_abs_papanasam_observed_soc_error_mwh": max(
                    abs(pap_start_soc - pap_start_target),
                    abs(pap_end_soc - pap_end_target),
                ),
                "servalar_generation_mwh": serv_generation_mwh,
                "papanasam_generation_mwh": pap_generation_mwh,
                "servalar_reservoir_weekly_neutral_error_mwh": serv_neutral_error,
                "papanasam_lower_pondage_weekly_neutral_error_mwh": lower_neutral_error,
                "max_abs_papanasam_cascade_nodal_residual_mw": cascade_residual,
                "max_abs_gas_target_deviation_mwh": float(gas_deviation),
                "max_abs_nuclear_target_deviation_mwh": float(nuclear_deviation),
                "max_abs_nodal_residual_mw": residual,
                "max_link_loading_pct": loading,
                "total_unserved_gwh": float(modeled["unserved_energy"].sum()),
                "solver_runtime_seconds": runtime,
                "profile_build_model_seconds": solve_profile.get("build_model_s"),
                "profile_extra_functionality_seconds": solve_profile.get("extra_functionality_s"),
                "profile_lp_write_seconds": solve_profile.get("lp_write_s"),
                "profile_highs_run_seconds": solve_profile.get("highs_run_s"),
                "profile_model_rows": solve_profile.get("log_original_rows"),
                "profile_presolved_rows": solve_profile.get("log_presolved_rows"),
            }
            _write_outputs(
                "selected_week",
                retained_dates,
                modeled,
                observed,
                read_observed_annual_generation(),
                week_validation,
                week_dir,
                network,
            )

        week_rows.append(week_validation)
        if write_progress_log:
            pd.DataFrame(week_rows).to_csv(output_dir / "selected_week_log.csv", index=False)

    validation = _selected_week_validation(
        week_rows,
        warmup_days,
        lookahead_days,
        reservoir_initial_soc_fraction,
        time.perf_counter() - run_started,
        1,
    )
    return pd.concat(modeled_parts).sort_index(), validation, None


def _write_outputs(
    mode: str,
    dates: pd.DatetimeIndex,
    modeled: pd.DataFrame,
    observed: pd.DataFrame,
    observed_annual: pd.DataFrame,
    validation: dict,
    output_dir: Path,
    solved_network: pypsa.Network | None,
) -> tuple[pd.DataFrame, pd.DataFrame, Path, Path | None]:
    profiler = get_profiler()
    output_dir.mkdir(parents=True, exist_ok=True)
    with profiler.phase("write_comparison_tables"):
        modeled_period = modeled.reindex(dates)
        observed_period = observed.reindex(dates)
        modeled_period.index.name = "date"
        observed_period.index.name = "date"
        modeled_period.to_csv(output_dir / "modeled_daily_generation.csv")
        observed_period.to_csv(output_dir / "observed_daily_generation.csv")
        # Observed generation is gross: compare coal including the auxiliary
        # consumption of net coal dispatch (zero without the outage module).
        modeled_period = gross_coal_for_comparison(modeled_period)

        annual_start = pd.Timestamp(observed_annual["period_start"].iloc[0]).normalize()
        annual_end = pd.Timestamp(observed_annual["period_end"].iloc[0]).normalize()
        uses_annual_benchmark = dates.equals(pd.date_range(annual_start, annual_end, freq="D"))

        comparison_rows = []
        for carrier in COMPARISON_CATEGORIES:
            modeled_values = modeled_period[carrier]
            observed_values = observed_period[carrier]
            difference = modeled_values - observed_values
            pct = difference.div(observed_values.replace(0.0, np.nan)) * 100.0
            for date in dates:
                comparison_rows.append(
                    {
                        "date": date,
                        "carrier": carrier,
                        "modeled_gwh": modeled_values.loc[date],
                        "observed_gwh": observed_values.loc[date],
                        "difference_gwh": difference.loc[date],
                        "difference_pct": pct.loc[date],
                    }
                )
        summary_rows = []
        for carrier in SUMMARY_CATEGORIES:
            modeled_total = float(modeled_period[carrier].sum())
            if uses_annual_benchmark and carrier == "comparable_total":
                # The NITI Dashboard Total includes the separately reported small
                # hydro and bio-power rows. Daily source totals omit those rows,
                # so retain the daily six-technology total everywhere else.
                modeled_total = float(
                    modeled_period[
                        [
                            "coal",
                            "oil_gas",
                            "nuclear",
                            "hydro",
                            "solar",
                            "wind",
                            "small_hydro",
                            "bio_power",
                        ]
                    ].sum().sum()
                )
            if uses_annual_benchmark and carrier in observed_annual.index:
                observed_total = float(observed_annual.at[carrier, "generation_gwh"])
                observed_source = str(observed_annual.at[carrier, "source"])
                observed_period_label = f"{annual_start.date()} to {annual_end.date()}"
            elif carrier in observed_period and observed_period[carrier].notna().any():
                observed_total = float(observed_period[carrier].sum())
                observed_source = "daily historical generation"
                observed_period_label = f"{dates[0].date()} to {dates[-1].date()}"
            else:
                observed_total = np.nan
                observed_source = "not available"
                observed_period_label = ""
            summary_rows.append(
                {
                    "carrier": carrier,
                    "modeled_gwh": modeled_total,
                    "observed_gwh": observed_total,
                    "observed_source": observed_source,
                    "observed_period": observed_period_label,
                    "difference_gwh": modeled_total - observed_total,
                    "difference_pct": (
                        100.0 * (modeled_total - observed_total) / observed_total
                        if pd.notna(observed_total) and observed_total
                        else np.nan
                    ),
                }
            )
        comparison = pd.DataFrame(comparison_rows)
        summary = pd.DataFrame(summary_rows).set_index("carrier")
        comparison.to_csv(output_dir / "daily_generation_comparison.csv", index=False)
        summary.to_csv(output_dir / "generation_comparison_summary.csv")

        validation.update(
            {
                "run_mode": mode,
                "start_date": str(dates[0].date()),
                "end_date": str(dates[-1].date()),
            }
        )
        (output_dir / "validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")

    with profiler.phase("write_plot"):
        plot_path = output_dir / "daily_generation_comparison.png"
        n_plots = len(COMPARISON_CATEGORIES)
        n_cols = 3
        n_rows = int(np.ceil(n_plots / n_cols))
        fig, axes = plt.subplots(n_rows, n_cols, figsize=(18, 5 * n_rows), sharex=True)
        axes = np.asarray(axes).reshape(-1)
        if mode == "selected_weeks":
            gap_positions = np.flatnonzero(dates.to_series().diff().gt(pd.Timedelta(days=1)))
            plot_blocks = np.split(dates, gap_positions)
        else:
            plot_blocks = [dates]
        for axis, carrier in zip(axes, COMPARISON_CATEGORIES):
            for block_number, block in enumerate(plot_blocks):
                axis.plot(
                    block,
                    observed_period.loc[block, carrier],
                    label="Observed" if block_number == 0 else None,
                    linewidth=2.0,
                )
                axis.plot(
                    block,
                    modeled_period.loc[block, carrier],
                    label="Model" if block_number == 0 else None,
                    linewidth=1.7,
                )
            axis.set_title(PLOT_LABELS.get(carrier, carrier.replace("_", " ").title()))
            axis.set_ylabel("GWh/day")
            axis.grid(alpha=0.25)
        for axis in axes[len(COMPARISON_CATEGORIES) :]:
            axis.set_visible(False)
        axes[0].legend()
        fig.suptitle(f"9-BA {mode} dispatch: model versus observed", fontsize=15)
        fig.autofmt_xdate()
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        fig.savefig(plot_path, dpi=170, bbox_inches="tight")
        plt.close(fig)

    network_path = None
    if solved_network is not None:
        network_path = output_dir / "solved_network.nc"
        with profiler.phase("export_solved_network"):
            solved_network.export_to_netcdf(network_path)
    return summary, comparison, plot_path, network_path


def run_selection(
    run_mode: str = "daily",
    reference_date: str = "2025-07-11",
    *,
    week_starts: list[str] | tuple[str, ...] | pd.DatetimeIndex | None = None,
    warmup_days: int = 1,
    lookahead_days: int = 1,
    reservoir_initial_soc_fraction: float = 0.0,
    soc_boundary_tolerance_pu: float = DEFAULT_SOC_BOUNDARY_TOLERANCE_PU,
    solver_name: str = "highs",
    mip_rel_gap: float = 0.01,
    solver_threads: int | str | None = "Default",
    simplex_strategy: int | None = None,
    parallel_workers: int | str = "Default",
    unit_commitment: str = "full",
    run_name: str = "baseline",
    rolling_time_limit: float | str | None = "Default",
    rolling_max_time_limit_mip_gap: float = 0.05,
    network_path: str | Path = DEFAULT_NETWORK,
    results_root: str | Path = DEFAULT_RESULTS_ROOT,
    resume: bool = True,
    max_windows: int | None = None,
    profile: bool = True,
    profile_log_level: str = "INFO",
    profile_sample_interval: float = 1.0,
    technologies: Mapping[str, Any] | None = None,
    grid: Mapping[str, Any] | None = None,
    interstate: Mapping[str, Any] | None = None,
    ists_re_plants: Mapping[str, Any] | None = None,
    lp_method: str = "Default",
    crossover: bool = True,
    hipo_system: str | None = None,
    ipm_optimality_tolerance: float | None = None,
    energy_targets: Mapping[str, Any] | None = None,
    marginal_costs: Mapping[str, Any] | None = None,
    rooftop_solar: Mapping[str, Any] | None = None,
    outages: Mapping[str, Any] | None = None,
    exchange_trading: Mapping[str, Any] | None = None,
    demand: Mapping[str, Any] | None = None,
) -> dict:
    """Run the 9-BA unit-commitment model for the selected horizon.

    ``peak`` means the continuous seven-day period containing the annual maximum
    hourly demand. ``selected_weeks`` solves user-supplied seven-day periods
    independently with configurable warm-up and look-ahead. Monthly runs use
    independent daily solves. ``annual`` solves the full year as one no-UC LP.
    ``rolling`` solves the full year in seven-day steps.

    With ``profile=True`` (the default) the run writes a ``profile/`` folder
    next to its results: a timestamped ``run.log``, per-phase timings and
    resource use, one record per solver attempt with the build/write/solve
    breakdown and HiGHS statistics, the HiGHS logs, a resource timeline and a
    summary (see ``run_profiling``). ``profile_log_level="DEBUG"`` adds the
    libraries' debug messages to ``run.log``; ``profile_sample_interval`` sets
    the resource sampling period in seconds.
    """
    settings = {
        key: value for key, value in locals().items()
        if key not in {"profile", "profile_log_level", "profile_sample_interval"}
    }
    profiler = (
        RunProfiler(
            run_label=f"{run_mode}/{unit_commitment}/{run_name}",
            settings=settings,
            sample_interval=profile_sample_interval,
            log_level=profile_log_level,
        )
        if profile
        else get_profiler()
    )
    with activate(profiler):
        try:
            result = _run_selection(**settings)
        except BaseException as error:
            status = "interrupted" if isinstance(error, KeyboardInterrupt) else "failed"
            profiler.close(status=status, error=error)
            if profiler.profile_dir is not None:
                print(f"Run {status}. Profile and logs: {profiler.profile_dir}", flush=True)
            raise
        summary = profiler.close(status="completed")
    result["profile_dir"] = profiler.profile_dir
    if summary:
        print("\nRun profile (" + str(profiler.profile_dir) + "):", flush=True)
        print(format_summary(summary, top_phases=15), flush=True)
    return result


def _run_selection(
    run_mode: str = "daily",
    reference_date: str = "2025-07-11",
    *,
    week_starts: list[str] | tuple[str, ...] | pd.DatetimeIndex | None = None,
    warmup_days: int = 1,
    lookahead_days: int = 1,
    reservoir_initial_soc_fraction: float = 0.0,
    soc_boundary_tolerance_pu: float = DEFAULT_SOC_BOUNDARY_TOLERANCE_PU,
    solver_name: str = "highs",
    mip_rel_gap: float = 0.01,
    solver_threads: int | str | None = "Default",
    simplex_strategy: int | None = None,
    parallel_workers: int | str = "Default",
    unit_commitment: str = "full",
    run_name: str = "baseline",
    rolling_time_limit: float | str | None = "Default",
    rolling_max_time_limit_mip_gap: float = 0.05,
    network_path: str | Path = DEFAULT_NETWORK,
    results_root: str | Path = DEFAULT_RESULTS_ROOT,
    resume: bool = True,
    max_windows: int | None = None,
    technologies: Mapping[str, Any] | None = None,
    grid: Mapping[str, Any] | None = None,
    interstate: Mapping[str, Any] | None = None,
    ists_re_plants: Mapping[str, Any] | None = None,
    lp_method: str = "Default",
    crossover: bool = True,
    hipo_system: str | None = None,
    ipm_optimality_tolerance: float | None = None,
    energy_targets: Mapping[str, Any] | None = None,
    marginal_costs: Mapping[str, Any] | None = None,
    rooftop_solar: Mapping[str, Any] | None = None,
    outages: Mapping[str, Any] | None = None,
    exchange_trading: Mapping[str, Any] | None = None,
    demand: Mapping[str, Any] | None = None,
) -> dict:
    """Implementation of :func:`run_selection`; profiling is handled there.

    ``peak`` means the continuous seven-day period containing the annual maximum
    hourly demand. ``selected_weeks`` solves user-supplied seven-day periods
    independently with configurable warm-up and look-ahead. Monthly runs use
    independent daily solves. ``annual`` solves the full year as one no-UC LP.
    ``rolling`` solves the full year in seven-day steps.
    """
    mode = _normalise_mode(run_mode)
    unit_commitment = str(unit_commitment).strip().lower()
    if unit_commitment not in UNIT_COMMITMENT_MODES:
        raise ValueError(f"UNIT_COMMITMENT must be one of {sorted(UNIT_COMMITMENT_MODES)}")
    if mode == "annual" and unit_commitment != "none":
        raise ValueError("RUN_MODE = 'annual' requires UNIT_COMMITMENT = 'none'.")
    if isinstance(solver_threads, str):
        if solver_threads.strip().casefold() != "default":
            raise ValueError("solver_threads must be 'Default' or an integer from 1 to 8")
        solver_threads = None
    lp_method = str(lp_method).strip().lower()
    if lp_method not in {"default", "ipm", "hipo", "simplex"}:
        raise ValueError("lp_method must be 'Default', 'ipm', 'hipo' or 'simplex'")
    if lp_method in {"ipm", "simplex"} and mode != "annual":
        raise ValueError("lp_method 'ipm' and 'simplex' apply to the annual mode only")
    if lp_method == "hipo" and simplex_strategy is not None:
        raise ValueError("lp_method 'hipo' and a simplex_strategy override exclude each other")
    # HiPO is optional: lp_method 'hipo' switches it on for every solve of the
    # run (all LPs, and the root LP of a MIP), in this process and in the
    # processes it starts. Set on every run, so a notebook's earlier choice
    # does not carry over.
    set_hipo(lp_method == "hipo")
    if lp_method == "hipo":
        require_hipo()
    # The annual LP defaults to the dual simplex: on the battery
    # capacity-expansion LP, HiGHS' interior point (IPX) needed about 28 min to
    # build its starting basis and 21 min per iteration.
    annual_lp_solver = "simplex" if lp_method == "default" else lp_method
    if solver_threads is None:
        # No-UC simplex solves scale poorly beyond 3 threads; an annual
        # interior-point solve (IPX or HiPO) uses 8.
        solver_threads = (
            8 if unit_commitment in {"full", "relaxed"}
            or (mode == "annual" and annual_lp_solver in {"ipm", "hipo"}) else 3
        )
    if isinstance(parallel_workers, str):
        if parallel_workers.strip().casefold() != "default":
            raise ValueError("parallel_workers must be 'Default' or a positive integer")
        parallel_workers = 2
    if isinstance(rolling_time_limit, str):
        if rolling_time_limit.strip().casefold() != "default":
            raise ValueError("rolling_time_limit must be 'Default', a positive number of seconds, or None")
        rolling_time_limit = DEFAULT_ROLLING_TIME_LIMIT_SECONDS[unit_commitment]
    if mode == "rolling" and rolling_time_limit is None:
        report(
            "ROLLING_TIME_LIMIT is None: windows run without a time limit, so a "
            "stalled solve cannot be retried automatically."
        )
    # Validate early, before loading the relatively large annual network.
    highs_solver_options(unit_commitment, mip_rel_gap, solver_threads, simplex_strategy)
    if simplex_strategy is not None and mode not in {"annual", "rolling"}:
        raise ValueError("simplex_strategy override is supported for annual and rolling runs only")
    if (
        isinstance(parallel_workers, bool)
        or not isinstance(parallel_workers, int)
        or parallel_workers < 1
    ):
        raise ValueError("parallel_workers must be a positive integer")
    run_name = _validate_run_name(run_name)
    network_path = Path(network_path)
    results_root = Path(results_root)
    profiler = get_profiler()
    report(f"Loading {network_path} ...")
    load_started = time.perf_counter()
    with profiler.phase("load_network") as load_phase:
        base_network, from_cache = _load_base_network(network_path)
        _configure_unit_commitment(base_network, unit_commitment)
        load_phase.update(
            from_cache=from_cache,
            snapshots=int(len(base_network.snapshots)),
            generators=int(len(base_network.generators)),
            committable_generators=int(base_network.generators.committable.sum()),
            links=int(len(base_network.links)),
            storage_units=int(len(base_network.storage_units)),
            stores=int(len(base_network.stores)),
            buses=int(len(base_network.buses)),
        )
    load_source = "cached copy" if from_cache else "disk"
    report(
        f"Loaded network from {load_source} in {time.perf_counter() - load_started:.2f} s "
        f"({len(base_network.generators)} generators, "
        f"{int(base_network.generators.committable.sum())} committable, "
        f"{len(base_network.links)} links, {len(base_network.stores)} stores)."
    )
    with profiler.phase("apply_demand_adjustment"):
        scaled_months = apply_demand_adjustment(base_network, demand)
    for month, row in scaled_months.iterrows():
        report(
            f"Demand of {month} scaled from {row.built_gwh:,.0f} to {row.target_gwh:,.0f} GWh "
            f"(factor {row.factor:.4f}; shape within the month as built)."
        )
    with profiler.phase("apply_technologies"):
        added_technologies = apply_technologies(base_network, technologies)
    if not added_technologies.empty:
        report(
            "Added scenario technologies: "
            + ", ".join(
                f"{row.component} ({'optimised' if row.optimise else f'{row.capacity_mw:,.0f} MW'})"
                for row in added_technologies.itertuples()
            )
        )
        if added_technologies.optimise.any() and mode in {"rolling", "monthly", "selected_weeks"}:
            raise ValueError(
                f"Optimised capacities cannot be sized in mode '{mode}', which solves "
                "periods separately; use mode 'annual' for the capacity expansion."
            )
    with profiler.phase("apply_rooftop_solar"):
        removed_rooftop = apply_rooftop_solar(base_network, rooftop_solar)
    if not removed_rooftop.empty:
        report(
            f"Rooftop solar left out: removed {len(removed_rooftop)} generators "
            f"({removed_rooftop.sum():,.1f} MW rated); the demand is net of rooftop output."
        )
    # The interstate plants come before the two-level grid, which moves the
    # plants of the interstate pooling stations to the 400 kV buses.
    with profiler.phase("apply_ists_re_plants"):
        plant_report = apply_ists_re_plants(base_network, ists_re_plants)
    seasonal_report = plant_report.attrs.get("wind_seasonal")
    if seasonal_report is not None:
        report(
            "Wind reshaped to the interstate plants' monthly pattern: potential "
            f"{seasonal_report.potential_before_gwh.sum():,.0f} -> {seasonal_report.potential_after_gwh.sum():,.0f} GWh "
            f"({seasonal_report.capped_gwh.sum():,.1f} GWh capped at availability 1)"
        )
    if not plant_report.empty:
        report(
            f"Interstate wind and solar plants on their real output: {len(plant_report)} plants, "
            + ", ".join(f"{technology} {mw:,.0f} MW" for technology, mw
                        in plant_report.groupby("technology").capacity_mw.sum().items())
            + " taken out of the area fleets"
        )
    with profiler.phase("apply_two_level_grid"):
        grid_report = apply_two_level_grid(base_network, grid)
    if not grid_report.empty:
        counts = grid_report.groupby(["component", "level"]).size()
        report(
            "Two-level grid: "
            + ", ".join(f"{count} {component} ({level})" for (component, level), count in counts.items())
        )
    with profiler.phase("apply_outages"):
        outage_result = apply_outages(
            base_network, outages, solver_name=solver_name, threads=solver_threads
        )
    if outage_result is not None:
        summary = outage_result.units
        report(
            f"Coal unit outages ({outages['planned']} maintenance, {outages['forced']} forced "
            f"outages, {outages['base_availability']} base): mean available "
            f"{(summary.mean_availability * summary.p_nom_mw).sum():,.0f} of "
            f"{summary.p_nom_mw.sum():,.0f} MW. " + " ".join(outage_result.notes)
        )
        if outage_result.nuclear_units is not None:
            # Nuclear now runs at its hourly availability (must-run); the
            # observed daily energy would clash with it.
            previous = (energy_targets or {}).get("nuclear", "target")
            energy_targets = {**(energy_targets or {}), "nuclear": "free"}
            report(
                f"Nuclear outages ({outages.get('nuclear', 'record')}): nuclear runs at its hourly availability; "
                f"energy_targets.nuclear {previous} -> free for this run."
            )
    with profiler.phase("apply_grid_outages"):
        grid_outage_result = apply_grid_outages(base_network, outages, grid)
    if grid_outage_result is not None:
        report("Transmission outages: " + " ".join(grid_outage_result.notes))
    with profiler.phase("apply_hydro_outages"):
        hydro_outage_result = apply_hydro_outages(base_network, outages)
    if hydro_outage_result is not None:
        report(" ".join(hydro_outage_result.notes))
    with profiler.phase("apply_exchange_trading"):
        trading_result = apply_exchange_trading(base_network, exchange_trading)
    if trading_result is not None:
        steps = trading_result.steps
        report(
            "Exchange trading on an IEX market bus via "
            + ", ".join(trading_result.gateways.bus)
            + f": {int((steps.direction == 'import').sum())} import and "
            f"{int((steps.direction == 'export').sum())} export steps, "
            + " ".join(trading_result.notes)
        )
    requested_hydro = str((energy_targets or {}).get("hydro", "weekly")).strip().lower()
    if requested_hydro != "weekly" and mode not in ("annual", "rolling"):
        raise ValueError(
            f"energy_targets.hydro: {requested_hydro} applies to the annual and rolling modes only, "
            f"not {mode}"
        )
    with profiler.phase("apply_energy_target_policy"):
        (
            energy_target_policy, cost_overrides, availability_report, cost_report,
        ) = apply_energy_target_policy(
            base_network,
            # The annual LP solves whole cap periods: caps apply exactly and
            # it is the source of any allocation, so no transfer is needed.
            # Likewise it solves the monthly CEA hydro targets that are the
            # source of water values.
            {
                **(energy_targets or {}),
                "cap_transfer": "prorate",
                **({"hydro": "monthly"} if requested_hydro == "water_value" else {}),
            } if mode == "annual" else energy_targets,
            marginal_costs,
        )
        hydro_report = apply_hydro_energy_policy(base_network, energy_target_policy)
    if energy_target_policy["hydro"] != "weekly":
        message = f"CEA hydro station generation: {energy_target_policy['hydro']}"
        if not hydro_report.empty:
            values = hydro_report.water_value_inr_per_mwh
            message += (
                f" from {energy_target_policy['hydro_value_source']} "
                f"(water values {values.min():,.0f} to {values.max():,.0f} INR/MWh, "
                f"backstop {energy_target_policy['hydro_backstop']}; spillable inflows: "
                + ", ".join(base_network.meta["hydro_energy"].get("spillable_inflows", []) or ["none"])
                + ")"
            )
        report(message + ".")
    released = [
        f"{carrier}: {energy_target_policy[carrier]}"
        for carrier in TARGET_CARRIERS if energy_target_policy[carrier] != "target"
    ]
    if released:
        report(
            "Released energy targets (" + ", ".join(released) + "; availability period "
            f"{energy_target_policy['availability_period']})."
        )
    if cost_overrides:
        report(
            "Marginal-cost overrides (INR/MWh): "
            + ", ".join(f"{carrier} {cost:,.0f}" for carrier, cost in cost_overrides.items())
        )
    shortfall = availability_report.get("shortfall_mwh")
    if shortfall is not None and float(shortfall.sum()) > 1.0:
        report(
            "Availability profiles cannot reach the observed energy in "
            f"{int((shortfall > 1.0).sum())} period(s); total shortfall "
            f"{float(shortfall.sum()) / 1_000.0:,.1f} GWh (see energy_target_availability.csv)."
        )
    with profiler.phase("apply_drawal_limit"):
        drawal_report = apply_drawal_limit(base_network, interstate)
    if not drawal_report.empty:
        report(
            f"Tamil Nadu drawal limit ({str((interstate or {}).get('drawal_limit', 'ttc')).upper()}): "
            f"{drawal_report.limit_mw.min():,.0f}-{drawal_report.limit_mw.max():,.0f} MW; "
            f"fixed interstate schedule leaves at least {drawal_report.headroom_mw.min():,.0f} MW "
            "for the interstate-connected stations"
        )
    if (base_network.meta or {}).get(PASS_THROUGH_KEY) == "blocked":
        report(
            "Neighbour pass-through blocked: each neighbour sends into Tamil Nadu at most its net "
            "scheduled supply plus the exchange purchases delivered to it."
        )
    if (base_network.meta or {}).get(PASS_THROUGH_KEY) == "charged":
        report(
            "Neighbour pass-through charged: power a neighbour sends into Tamil Nadu beyond its net scheduled "
            f"supply and exchange purchases costs {base_network.meta.get('interstate_pass_through_charge', 0):,.0f} INR/MWh."
        )
    # Lets resumable modes reject checkpoints solved with a different network.
    # The energy-target policy is not visible in the network data when targets
    # are only released, so a non-default policy extends the fingerprint.
    fingerprint = network_fingerprint(base_network)
    if not is_default(energy_target_policy, cost_overrides):
        fingerprint += "+policy-" + policy_tag(energy_target_policy, cost_overrides)
    if drawal_limit_tag(base_network):
        fingerprint += "+" + drawal_limit_tag(base_network)
    base_network.meta = {
        **(base_network.meta or {}),
        "input_fingerprint": fingerprint,
    }
    biomass_annual_target_mwh = float(read_bio_power_monthly_targets().sum())
    full_horizon_weight = float(base_network.snapshot_weightings.generators.sum())

    # Every mode adds its energy targets for the exact period it solves; an
    # older model build may still carry annual GlobalConstraints.
    drop_native_energy_targets(base_network)
    total_load = base_network.loads_t.p_set.sum(axis=1)
    available = pd.DatetimeIndex(total_load.index).normalize().unique().sort_values()
    if mode == "selected_weeks":
        selected_starts, dates = _selected_week_dates(
            week_starts, available, warmup_days, lookahead_days
        )
        label = "selected_weeks"
    else:
        selected_starts = pd.DatetimeIndex([])
        dates, label = _dates_for_mode(mode, reference_date, total_load)

    with profiler.phase("read_observed_inputs"):
        observed = read_observed_generation()
        comparison_observed = read_niti_observed_daily_generation()
        observed_annual = read_observed_annual_generation()
        oil_gas_budget = read_oil_gas_budget(observed)
    missing_observed = dates.difference(observed.index)
    if len(missing_observed):
        raise ValueError(f"Observed generation is missing {len(missing_observed)} requested day(s).")

    output_dir = _run_output_dir(results_root, label, unit_commitment, run_name)
    output_dir.mkdir(parents=True, exist_ok=True)
    profile_dir = profiler.attach(output_dir)
    if profile_dir is not None:
        report(f"Profiling this run: {profile_dir}")
    profiler.log(
        f"mode={mode} unit_commitment={unit_commitment} solver_threads={solver_threads} "
        f"parallel_workers={parallel_workers} rolling_time_limit={rolling_time_limit} "
        f"mip_rel_gap={mip_rel_gap} dates={dates[0].date()}..{dates[-1].date()} ({len(dates)} days)"
    )
    with profiler.phase("capacity_comparison"):
        capacity_comparison = _installed_capacity_comparison(base_network)
        capacity_comparison.to_csv(output_dir / "installed_capacity_comparison.csv")
    if not availability_report.empty:
        availability_report.to_csv(output_dir / "energy_target_availability.csv", index=False)
    if not cost_report.empty:
        cost_report.to_csv(output_dir / "marginal_cost_overrides.csv", index=False)
    if not hydro_report.empty:
        hydro_report.to_csv(output_dir / "hydro_water_value_costs.csv", index=False)
    if not added_technologies.empty:
        added_technologies.to_csv(output_dir / "scenario_technologies.csv", index=False)
    if not grid_report.empty:
        grid_report.to_csv(output_dir / "two_level_grid.csv", index=False)
    if not drawal_report.empty:
        drawal_report.to_csv(output_dir / "drawal_limit.csv", index_label="snapshot")
    if not plant_report.empty:
        plant_report.to_csv(output_dir / "ists_re_plants.csv", index=False)
    if seasonal_report is not None:
        seasonal_report.to_csv(output_dir / "wind_seasonal.csv", index=False)
    if outage_result is not None:
        write_outage_outputs(outage_result, output_dir)
    if grid_outage_result is not None:
        write_grid_outage_outputs(grid_outage_result, output_dir)
    if hydro_outage_result is not None:
        write_hydro_outage_outputs(hydro_outage_result, output_dir)
    solve_phase = profiler.phase(f"run_{mode}", unit_commitment=unit_commitment)
    with solve_phase:
        modeled, validation, solved_network = _solve_mode(
            mode, base_network, observed, oil_gas_budget, dates, selected_starts,
            biomass_annual_target_mwh, full_horizon_weight, output_dir,
            solver_name=solver_name, mip_rel_gap=mip_rel_gap,
            solver_threads=solver_threads, simplex_strategy=simplex_strategy,
            parallel_workers=parallel_workers, unit_commitment=unit_commitment,
            rolling_time_limit=rolling_time_limit,
            rolling_max_time_limit_mip_gap=rolling_max_time_limit_mip_gap,
            warmup_days=warmup_days, lookahead_days=lookahead_days,
            reservoir_initial_soc_fraction=reservoir_initial_soc_fraction,
            soc_boundary_tolerance_pu=soc_boundary_tolerance_pu,
            resume=resume, max_windows=max_windows,
            annual_lp_solver=annual_lp_solver, crossover=crossover,
            hipo_system=hipo_system, ipm_optimality_tolerance=ipm_optimality_tolerance,
        )

    validation["unit_commitment"] = unit_commitment
    validation["energy_targets"] = dict(energy_target_policy)
    validation["marginal_cost_overrides_inr_per_mwh"] = dict(cost_overrides)
    validation["rooftop_solar_removed_mw"] = float(removed_rooftop.sum())
    validation["demand_scaled_months"] = {month: float(row.factor) for month, row in scaled_months.iterrows()}
    validation["run_name"] = run_name
    validation["solver_threads"] = solver_threads
    validation["simplex_strategy"] = simplex_strategy
    validation.setdefault("parallel_workers", 1)

    with profiler.phase("write_outputs"):
        summary, comparison, plot_path, solved_network_path = _write_outputs(
            mode,
            dates,
            modeled,
            comparison_observed,
            observed_annual,
            validation,
            output_dir,
            solved_network,
        )
    report(f"Finished. Results: {output_dir}")
    return {
        "mode": mode,
        "dates": dates,
        "output_dir": output_dir,
        "run_name": run_name,
        "summary": summary,
        "capacity_comparison": capacity_comparison,
        "comparison": comparison,
        "validation": validation,
        "plot_path": plot_path,
        "network_path": solved_network_path,
        "week_dirs": (
            [output_dir / f"week_{start:%Y-%m-%d}" for start in selected_starts]
            if mode == "selected_weeks"
            else []
        ),
    }


def _solve_mode(
    mode: str,
    base_network: pypsa.Network,
    observed: pd.DataFrame,
    oil_gas_budget: pd.DataFrame,
    dates: pd.DatetimeIndex,
    selected_starts: pd.DatetimeIndex,
    biomass_annual_target_mwh: float,
    full_horizon_weight: float,
    output_dir: Path,
    *,
    solver_name: str,
    mip_rel_gap: float,
    solver_threads: int,
    simplex_strategy: int | None,
    parallel_workers: int,
    unit_commitment: str,
    rolling_time_limit: float | None,
    rolling_max_time_limit_mip_gap: float,
    warmup_days: int,
    lookahead_days: int,
    reservoir_initial_soc_fraction: float,
    soc_boundary_tolerance_pu: float,
    resume: bool,
    max_windows: int | None,
    annual_lp_solver: str = "simplex",
    crossover: bool = True,
    hipo_system: str | None = None,
    ipm_optimality_tolerance: float | None = None,
) -> tuple[pd.DataFrame, dict, pypsa.Network | None]:
    """Dispatch to the solver workflow of one run mode."""
    if mode == "annual":
        modeled, validation, solved_network = run_annual_no_uc(
            base_network,
            observed,
            oil_gas_budget,
            solver_name=solver_name,
            solver_threads=solver_threads,
            simplex_strategy=simplex_strategy,
            lp_solver=annual_lp_solver,
            crossover=crossover,
            output_dir=output_dir,
            hipo_system=hipo_system,
            ipm_optimality_tolerance=ipm_optimality_tolerance,
        )
    elif mode == "rolling":
        modeled, validation, solved_network = run_rolling_year(
            base_network,
            observed,
            oil_gas_budget,
            solver_name=solver_name,
            mip_rel_gap=mip_rel_gap,
            time_limit=rolling_time_limit,
            max_time_limit_mip_gap=rolling_max_time_limit_mip_gap,
            solver_threads=solver_threads,
            simplex_strategy=simplex_strategy,
            unit_commitment=unit_commitment,
            output_dir=output_dir,
            resume=resume,
            max_windows=max_windows,
        )
    elif mode == "selected_weeks":
        modeled, validation, solved_network = _solve_selected_weeks(
            base_network,
            selected_starts,
            observed,
            oil_gas_budget,
            biomass_annual_target_mwh,
            full_horizon_weight,
            solver_name,
            mip_rel_gap,
            solver_threads,
            unit_commitment,
            output_dir,
            warmup_days,
            lookahead_days,
            reservoir_initial_soc_fraction,
            soc_boundary_tolerance_pu,
            resume,
            parallel_workers,
        )
    elif mode == "peak":
        modeled, validation, solved_network = _solve_peak_week(
            base_network, dates, observed, oil_gas_budget, solver_name, mip_rel_gap,
            solver_threads,
            unit_commitment,
        )
    else:
        modeled, validation, solved_network = _solve_independent_days(
            base_network, dates, observed, oil_gas_budget, solver_name, mip_rel_gap,
            solver_threads,
            unit_commitment,
            parallel_workers,
        )
    return modeled, validation, solved_network


if __name__ == "__main__":
    run_selection()
