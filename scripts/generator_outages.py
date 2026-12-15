"""Coal and nuclear unit availability: auxiliary consumption, planned maintenance and forced outages.

The ``outages`` section of a run config (see ``config/defaults.yaml``) turns
this on. For every committable coal unit, the hourly ``p_max_pu`` becomes

    base availability x capability x (1 - share of the hour the unit is out)

**Capability** (``partial_derating: demonstrated``, the default) caps each unit
at its best whole day of FY2025-26 without any recorded outage, as a share of
its rating (``data/model_inputs/coal_unit_capability_FY2025_26.csv``). It
stands in for partial deratings of running units, which the outage record
does not contain; ``none`` leaves units at their full rating.

**Base availability** (``base_availability``) replaces the model's static coal
``p_max_pu`` of 0.85, which was CEA's "85% availability" and so already
included outages:

- ``net_of_auxiliary``: 1 - auxiliary consumption, so the model dispatches net
  (ex-bus) output. Tamil Nadu demand is ex-bus, as in CEA's load-generation
  balance (net availability = gross generation minus auxiliary consumption).
- ``gross``: 1.0, gross output at the generator terminals.
- ``model``: keep the network's static ``p_max_pu``.

**Outages** come from ``data/model_inputs/coal_unit_outages_FY2025_26.csv``
(``scripts/prepare_coal_outages.py``), one row per unit and day out with the
share of the day:

- ``planned``: ``actual`` replays the FY2025-26 maintenance record;
  ``optimise`` lets PyPSA's maintenance scheduling (``maintainable``
  generators) choose when each unit takes its FY2025-26 maintenance duration;
  ``none`` imposes no maintenance.
- ``forced``: ``actual`` replays the FY2025-26 forced outages; ``sampled``
  draws them at random (fixed ``seed``) from the record's outage frequency and
  durations per unit size class; ``none`` imposes none.
- Always imposed when the section is enabled: days before commissioning,
  commercial unavailability (no fuel supply agreement, no PPA) and units out of
  service for the whole record period (e.g. Tuticorin TPS units 1-2 after the
  March 2025 fire).
- Reserve shutdowns are never imposed: whether a unit runs is the unit
  commitment's decision.

A day's outage share is placed in hours: at the start of the day when the unit
was out the day before, at the end when it is out the day after, otherwise in
the middle of the day.

**Central stations** (``central_availability: declared``, the default): the
seven central coal stations (Vallur, NTPL, NNTPS and four NLC stations) use
their declared capacity from the SRPC Regional Energy Accounts
(``data/model_inputs/central_station_declared_capacity_FY2025_26.csv``,
``scripts/prepare_declared_capacity.py``). With ``planned: actual`` and
``forced: actual`` it replaces the outage record and capability hour by hour,
split across each station's identical units (``allocate_declared``). In the
other modes each station gets one factor instead of the capability cap:
declared capacity over the capacity the outage record leaves available.
``record`` treats them like the other units.

**Resolution** (``resolution``): ``hourly`` (the default) keeps the hourly
availability; ``monthly`` or ``annual`` replace it by its mean per month or
year, for a less restricted run. A unit available on average a share of its
best hour then acts as a smaller unit: its minimum load is scaled by the same
share. Commissioning dates stay exact.

PyPSA's maintenance scheduling needs the whole year in one solve (each event
must fit inside the optimisation horizon), so ``optimise`` solves one MILP over
the year at daily resolution without unit commitment and then fixes the
schedule as hourly availability for every run mode, including rolling runs.

**Nuclear** (``nuclear``): with ``record`` (the default) Tamil Nadu's nuclear
units (Kudankulam 1-2, MAPS 1-2, sized at their rating less the largest
scheduled export) get the coal logic without the capability cap:

    base availability x (1 - share of the hour out)

- Base availability is 1 - auxiliary consumption under ``net_of_auxiliary``:
  gross capacity less the reference (net) unit power in the IAEA Power Reactor
  Information System (Kudankulam VVER-1000 1,000/932 MW, MAPS PHWR 220/205 MW:
  6.8%; ``data/model_inputs/nuclear_auxiliary_consumption.csv``).
- No security reserve is held on nuclear: IEGC 2023, Regulation 30(10)(h),
  Table 4, proviso 2, exempts nuclear stations from mandatory primary response.
- Outages come from the NITI nuclear outage record
  (``data/model_inputs/nuclear_unit_outages_FY2025_26.csv``) under the same
  ``planned``, ``forced`` and ``resolution`` settings as coal. MAPS 1, shut
  since January 2018, is out of service all year. With ``planned: none`` and
  ``forced: none`` the other units run at base availability all year.

The units run at their availability (``p_min_pu`` = ``p_max_pu``): nuclear is
must-run, and the observed daily nuclear energy target is switched off for the
run (``run_9ba_selection``). The REA export reservations keep their fixed
schedules. ``none`` leaves nuclear as in earlier runs (static availability and
the daily energy target). The SRPC declared capacity and the NITI nuclear
generation are kept for validation (``scripts/validate_nuclear_availability.py``).

**Must-run plants** (``must_run``): the units of the listed plants run at their
hourly availability (not committable, ``p_min_pu`` = ``p_max_pu``, no ramp
limits). ``must_run_share`` scales that availability per plant (0..1), for
example to the share of its entitlement Tamil Nadu actually scheduled from a
central station; listed plants without a share run at their full
availability, and shares of plants that are not must-run are ignored.
``must_run_profile`` (a CSV of ``station, month, hour, share``, written by
``scripts/prepare_central_station_energy.py``) replaces the flat share of the
central stations it covers by Tamil Nadu's observed daily curve: their minimum
output is the availability times the share of the snapshot's month and hour
(at most the availability), their maximum the full availability, so a tight
hour can use more than Tamil Nadu scheduled on average. Units map to stations
through ``declared_units``; ``must_run_share`` is ignored for them.

**Kept on bar** (``on_bar``): central stations whose units never stop while
available but follow cost above the station's technical minimum, as SRPC's
schedules show for Vallur and NTPL in FY2025-26. The station as a whole
(Tamil Nadu's units plus the other beneficiaries' observed schedule,
``on_bar_other_states``, from the SRPC Regional Energy Accounts) runs at least
``on_bar_min_load`` (0.55, the grid code's technical minimum) of its declared
capacity in every hour; Tamil Nadu's units cover what the other states leave
of that, at most their availability. A plant that is not a central station
(not in ``declared_units``) runs at least ``on_bar_min_load`` of its available
output, at most its ``output_cap``. The units are not committable and have
no ramp limits; a plant cannot be both ``must_run`` and ``on_bar``.

**Off all year** (``off_all_year``): plants that produced nothing in the record; their units
have no output and no commitment decision.

**Observed daily energy** (``daily_energy``): the listed plants produce their
observed daily energy (the same CEA station generation as the energy floor)
on a fixed hourly curve: Tamil Nadu's observed daily schedule shape of the
central stations ``daily_energy_shape_stations`` (Vallur and NTPL; month x
hour, from ``daily_energy_shape``) times the plant's available output, at
most the available output. The units are not committable, have no ramp limits
and leave no choice to the model. A plant listed here is in none of the other
lists.

**Weekly energy floor** (``energy_floor``): the listed plants must produce at
least their observed energy in each period: each Monday-to-Sunday week in
annual and selected-week solves, each window's committed days in rolling runs
(``add_coal_energy_floor``, called from the runners' extra_functionality). The
observed energy is the CEA daily generation report's station generation
(``station_generation``, gross), net of the plant's auxiliary consumption under
``net_of_auxiliary``, and at most ``ENERGY_FLOOR_AVAILABLE_SHARE`` of the
plant's available energy in the period. A shortfall variable priced at
``ENERGY_FLOOR_SHORTFALL_COST`` keeps the solve feasible when unit commitment
cannot reach the floor. The model chooses the hours.

**Observed output cap** (``output_cap``): the listed plants produce at most,
in every hour, their best observed day of the month as an average MW (the
same CEA station generation, net of auxiliary use under ``net_of_auxiliary``),
a plant-level constraint added by the same hook. It stands in for the partial
deratings, coal supply limits and outages the record misses: a plant that
never averaged more than that output on any day of the month is taken to
have been unable to. The plant still chooses which units run; the energy
floor's available energy counts the capped output.

**REA exports**: a plant that sells part of its output to other states
through a fixed ``rea_export_reservation__*`` generator (``export_mapping``,
``export_hourly``) delivers that part outside its own units, so the observed
energy of the energy floor, the output cap and the daily energy is taken net
of the plant's daily exports.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import pypsa
import xarray as xr

from grid_outages import GRID_CHOICES, GRID_DEFAULTS
from hydro_outages import HYDRO_CHOICES, HYDRO_DEFAULTS

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RECORD = "data/model_inputs/coal_unit_outages_FY2025_26.csv"
DEFAULT_AUXILIARY = "data/model_inputs/coal_auxiliary_consumption.csv"
DEFAULT_CAPABILITY = "data/model_inputs/coal_unit_capability_FY2025_26.csv"
DEFAULT_DECLARED = "data/model_inputs/central_station_declared_capacity_FY2025_26.csv"
DEFAULT_DECLARED_UNITS = "data/model_inputs/central_station_units.csv"
DEFAULT_STATION_GENERATION = "data/model_inputs/tn_coal_station_daily_generation_FY2025_26.csv"
# The other beneficiaries' hourly schedule from each central station (SRPC REA).
DEFAULT_OTHER_STATES = "data/model_inputs/central_station_other_states_schedule_FY2025_26.csv"
# Technical minimum of central stations, share of the declared capacity (grid code).
ON_BAR_MIN_LOAD = 0.55
# Plants' verified exports to other states (SRPC REA), held by the build's
# fixed rea_export_reservation__* generators.
DEFAULT_EXPORT_MAPPING = "data/model_inputs/rea_plant_export_mapping.csv"
DEFAULT_EXPORT_HOURLY = "data/model_inputs/rea_plant_export_hourly_FY2025_26.csv"
EXPORT_RESERVATION_PREFIX = "rea_export_reservation__"
# Tamil Nadu's observed schedule from the central stations (month x hour), the
# source of the daily_energy shape.
DEFAULT_SCHEDULE_SHAPE = "data/model_inputs/central_station_tn_schedule_shape_FY2025_26.csv"
DAILY_ENERGY_SHAPE_STATIONS = ("vallur", "ntpl")
ENERGY_FLOOR_META = "coal_energy_floor"
OUTPUT_CAP_META = "coal_output_cap"
# The floor is at most this share of the plant's available energy in the
# period, so that start-up and minimum up/down times leave it reachable.
ENERGY_FLOOR_AVAILABLE_SHARE = 0.95
# INR per MWh of floor shortfall (above any coal or exchange price).
ENERGY_FLOOR_SHORTFALL_COST = 30_000.0
NUCLEAR_CHOICES = ("record", "none")
NUCLEAR_DEFAULTS = {
    "nuclear": "record",
    "nuclear_record": "data/model_inputs/nuclear_unit_outages_FY2025_26.csv",
    "nuclear_auxiliary": "data/model_inputs/nuclear_auxiliary_consumption.csv",
}

BASE_CHOICES = ("net_of_auxiliary", "gross", "model")
DERATING_CHOICES = ("demonstrated", "none")
CENTRAL_CHOICES = ("declared", "record")
RESOLUTION_CHOICES = ("hourly", "monthly", "annual")
PLANNED_CHOICES = ("none", "actual", "optimise")
FORCED_CHOICES = ("none", "actual", "sampled")
SECTION_KEYS = {
    "enabled", "base_availability", "partial_derating", "central_availability", "resolution",
    "planned", "forced", "seed", "record", "auxiliary", "capability", "declared_capacity",
    "declared_units", "maintenance_schedule", "must_run", "must_run_share", "must_run_profile", "on_bar", "on_bar_min_load", "on_bar_other_states", "energy_floor", "output_cap", "station_generation",
    "off_all_year", "daily_energy", "daily_energy_shape", "daily_energy_shape_stations", "export_mapping", "export_hourly", *NUCLEAR_DEFAULTS, *GRID_DEFAULTS, *HYDRO_DEFAULTS,
}
ALWAYS_IMPOSED = ("commissioning", "commercial")
KINDS = ("planned", "forced", "commercial", "commissioning", "reserve_shutdown")
# Unit size classes for the sampled forced-outage parameters (MW, upper bounds).
SIZE_CLASSES = ((200.0, "below 200 MW"), (400.0, "200-400 MW"), (np.inf, "400 MW and above"))
# Maintenance scheduling: weight of residual load in the maintenance cost (INR
# per MW out per hour at the year's highest daily residual load), which breaks
# ties between equally cheap dates in favour of low-residual-load days.
MAINTENANCE_RESIDUAL_LOAD_WEIGHT = 100.0
MAINTENANCE_MIP_GAP = 0.001
MAINTENANCE_TIME_LIMIT_S = 900.0
HOURS_PER_DAY = 24
OUT_OF_SERVICE_SHARE = 0.99


class OutageError(ValueError):
    """Raised when the outages settings or data are invalid."""


def validate_section(section: Mapping[str, Any]) -> dict[str, Any]:
    """Check and normalise the ``outages`` config section."""
    unknown = set(section) - SECTION_KEYS
    if unknown:
        raise OutageError(f"outages: unknown keys {sorted(unknown)}")
    settings = dict(section)
    # Sections written before the nuclear keys existed take their defaults.
    for key, default in {**NUCLEAR_DEFAULTS, **GRID_DEFAULTS, **HYDRO_DEFAULTS}.items():
        if settings.get(key) is None:
            settings[key] = default
    if not isinstance(settings.get("enabled"), bool):
        raise OutageError("outages.enabled must be true or false")
    for key, choices in (
        ("base_availability", BASE_CHOICES),
        ("partial_derating", DERATING_CHOICES),
        ("central_availability", CENTRAL_CHOICES),
        ("resolution", RESOLUTION_CHOICES),
        ("planned", PLANNED_CHOICES),
        ("forced", FORCED_CHOICES),
        ("nuclear", NUCLEAR_CHOICES),
        ("grid", GRID_CHOICES),
        ("hydro", HYDRO_CHOICES),
    ):
        value = str(settings.get(key)).strip().lower()
        if value not in choices:
            raise OutageError(f"outages.{key} must be one of {list(choices)}, got {settings.get(key)!r}")
        settings[key] = value
    if settings["central_availability"] == "declared" and settings["base_availability"] == "model":
        raise OutageError(
            "outages.central_availability: declared needs base_availability net_of_auxiliary or "
            "gross; declared capacity is measured ex-bus"
        )
    seed = settings.get("seed")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise OutageError("outages.seed must be a non-negative integer")
    for key in (
        "record", "auxiliary", "capability", "declared_capacity", "declared_units",
        *[key for key in NUCLEAR_DEFAULTS if key != "nuclear"],
        *[key for key in GRID_DEFAULTS if key != "grid"],
        *[key for key in HYDRO_DEFAULTS if key != "hydro"],
    ):
        if not settings.get(key):
            raise OutageError(f"outages.{key} must name a CSV file")
        settings[key] = str(settings[key])
    must_run = settings.get("must_run") or []
    if not isinstance(must_run, (list, tuple)) or not all(isinstance(name, str) for name in must_run):
        raise OutageError("outages.must_run must be a list of plant names (plant_name in outages.auxiliary)")
    settings["must_run"] = list(must_run)
    shares = settings.get("must_run_share") or {}
    if not isinstance(shares, Mapping) or not all(
        isinstance(name, str) and isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 < value <= 1.0
        for name, value in shares.items()
    ):
        raise OutageError("outages.must_run_share must map plant names to shares in (0, 1]")
    settings["must_run_share"] = {name: float(value) for name, value in shares.items()}
    profile = settings.get("must_run_profile")
    if profile is not None and (not isinstance(profile, str) or not profile.strip()):
        raise OutageError("outages.must_run_profile must name a CSV file (station, month, hour, share) or be null")
    settings["must_run_profile"] = profile.strip() if profile else None
    on_bar = settings.get("on_bar") or []
    if not isinstance(on_bar, (list, tuple)) or not all(isinstance(name, str) for name in on_bar):
        raise OutageError("outages.on_bar must be a list of plant names (plant_name in outages.auxiliary)")
    settings["on_bar"] = list(on_bar)
    if both := sorted(set(settings["on_bar"]) & set(settings["must_run"])):
        raise OutageError(f"outages.on_bar and outages.must_run both list {both}")
    min_load = settings.get("on_bar_min_load")
    min_load = ON_BAR_MIN_LOAD if min_load is None else min_load
    if isinstance(min_load, bool) or not isinstance(min_load, (int, float)) or not 0.0 < min_load <= 1.0:
        raise OutageError("outages.on_bar_min_load must be a share of the declared capacity in (0, 1]")
    settings["on_bar_min_load"] = float(min_load)
    settings["on_bar_other_states"] = str(settings.get("on_bar_other_states") or DEFAULT_OTHER_STATES)
    energy_floor = settings.get("energy_floor") or []
    if not isinstance(energy_floor, (list, tuple)) or not all(isinstance(name, str) for name in energy_floor):
        raise OutageError("outages.energy_floor must be a list of plant names (plant_name in outages.auxiliary)")
    settings["energy_floor"] = list(energy_floor)
    output_cap = settings.get("output_cap") or []
    if not isinstance(output_cap, (list, tuple)) or not all(isinstance(name, str) for name in output_cap):
        raise OutageError("outages.output_cap must be a list of plant names (plant_name in outages.auxiliary)")
    settings["output_cap"] = list(output_cap)
    settings["station_generation"] = str(settings.get("station_generation") or DEFAULT_STATION_GENERATION)
    for key in ("off_all_year", "daily_energy"):
        names = settings.get(key) or []
        if not isinstance(names, (list, tuple)) or not all(isinstance(name, str) for name in names):
            raise OutageError(f"outages.{key} must be a list of plant names (plant_name in outages.auxiliary)")
        settings[key] = list(names)
    listed = {
        key: set(settings[key])
        for key in ("must_run", "on_bar", "energy_floor", "output_cap", "off_all_year", "daily_energy")
    }
    for key in ("off_all_year", "daily_energy"):
        for other, names in listed.items():
            if other != key and (both := sorted(listed[key] & names)):
                raise OutageError(f"outages.{key} and outages.{other} both list {both}")
    stations = settings.get("daily_energy_shape_stations")
    stations = list(DAILY_ENERGY_SHAPE_STATIONS) if stations is None else stations
    if not isinstance(stations, (list, tuple)) or not stations or not all(isinstance(s, str) for s in stations):
        raise OutageError("outages.daily_energy_shape_stations must be a list of central station codes")
    settings["daily_energy_shape_stations"] = list(stations)
    settings["daily_energy_shape"] = str(settings.get("daily_energy_shape") or DEFAULT_SCHEDULE_SHAPE)
    settings["export_mapping"] = str(settings.get("export_mapping") or DEFAULT_EXPORT_MAPPING)
    settings["export_hourly"] = str(settings.get("export_hourly") or DEFAULT_EXPORT_HOURLY)
    schedule = settings.get("maintenance_schedule")
    if schedule is not None:
        if settings["planned"] != "optimise":
            raise OutageError("outages.maintenance_schedule is used only with outages.planned: optimise")
        settings["maintenance_schedule"] = str(schedule)
    return settings


def energy_floor_spec(
    plants: list[str],
    units: pd.Index,
    auxiliary_path: str | Path,
    station_path: str | Path,
    *,
    net: bool = True,
    exports: Mapping[str, pd.Series] | None = None,
) -> dict[str, Any]:
    """Units and observed daily energy (MWh, net of auxiliary use when ``net``) of each floor plant.

    ``exports`` (plant -> daily MWh, ex-bus) is the part of the plant's output
    the REA export reservations already deliver to other states; it is taken
    off the observed energy, which the plant's own units then cover.
    """
    table = pd.read_csv(_resolve(auxiliary_path)).set_index("component")
    unknown = sorted(set(plants) - set(table.plant_name))
    if unknown:
        raise OutageError(f"outages.energy_floor: plants not in {auxiliary_path}: {unknown}")
    observed = pd.read_csv(_resolve(station_path), parse_dates=["date"])
    missing = sorted(set(plants) - set(observed.plant_name.dropna()))
    if missing:
        raise OutageError(f"outages.energy_floor: plants not in {station_path}: {missing}")
    spec: dict[str, Any] = {"plants": {}}
    for plant in plants:
        rows = table[table.plant_name.eq(plant)]
        members = [unit for unit in rows.index if unit in units]
        if not members:
            raise OutageError(f"outages.energy_floor: no unit of {plant} is in the network")
        auxiliary = (rows.auxiliary_consumption_pct * rows.capacity_mw).sum() / rows.capacity_mw.sum()
        daily = observed[observed.plant_name.eq(plant)].groupby("date").generation_mu.sum() * 1e3
        if net:
            daily = daily * (1.0 - auxiliary / 100.0)
        exported = (exports or {}).get(plant)
        if exported is not None and not exported.empty:
            # Exports are ex-bus; on a gross basis they are grossed up.
            factor = 1.0 if net else 1.0 / (1.0 - auxiliary / 100.0)
            daily = (daily - exported.reindex(daily.index).fillna(0.0) * factor).clip(lower=0.0)
        spec["plants"][plant] = {
            "units": members,
            "daily_mwh": {f"{day:%Y-%m-%d}": float(value) for day, value in daily.items()},
        }
    return spec


def add_coal_energy_floor(
    network: pypsa.Network,
    snapshots: pd.DatetimeIndex,
    periods: list[pd.DatetimeIndex] | None = None,
) -> None:
    """extra_functionality hook: observed output cap per hour and energy floor per period of the listed coal plants.

    Each ``output_cap`` plant produces at most its best observed day of the
    month (average MW) in every hour; each ``energy_floor`` plant produces at
    least its observed energy per period. ``periods`` are the snapshot sets
    with one floor each (a rolling window's committed days); by default each
    Monday-to-Sunday week of ``snapshots``.
    """
    meta = network.meta or {}
    spec, cap_spec = meta.get(ENERGY_FLOOR_META), meta.get(OUTPUT_CAP_META)
    if not spec and not cap_spec:
        return
    snapshots = pd.DatetimeIndex(snapshots)
    model = network.model
    dispatch = model["Generator-p"]
    dimension = next(d for d in dispatch.dims if d != "snapshot")
    weights = network.snapshot_weightings.generators
    p_max_pu = network.get_switchable_as_dense("Generator", "p_max_pu", snapshots)
    months = pd.Series(snapshots.strftime("%Y-%m"), index=snapshots)
    caps: dict[str, pd.Series] = {}
    for plant, entry in (cap_spec or {}).get("plants", {}).items():
        members = [unit for unit in entry["units"] if unit in network.generators.index]
        if not members:
            continue
        available = p_max_pu[members].mul(network.generators.loc[members, "p_nom"], axis=1).sum(axis=1)
        cap = months.map(pd.Series(entry["monthly_mw"], dtype=float))
        caps[plant] = cap
        binding = (cap < available - 1e-6).to_numpy()
        if not binding.any():
            continue
        hours = snapshots[binding]
        limit = xr.DataArray(cap.to_numpy()[binding], dims="snapshot", coords={"snapshot": hours})
        output = dispatch.sel({dimension: members, "snapshot": hours}).sum(dimension)
        model.add_constraints(output <= limit, name=f"CoalOutputCap-{_slug(plant)}")
    if not spec:
        return
    if periods is None:
        monday = snapshots.normalize() - pd.to_timedelta(snapshots.dayofweek, unit="D")
        periods = [snapshots[monday == week] for week in monday.unique()]
    for plant, entry in spec["plants"].items():
        members = [unit for unit in entry["units"] if unit in network.generators.index]
        daily = pd.Series(entry["daily_mwh"], dtype=float)
        daily.index = pd.to_datetime(daily.index)
        capacity = network.generators.loc[members, "p_nom"]
        for period in periods:
            period = pd.DatetimeIndex(period)
            hours = weights.reindex(period)
            day_hours = hours.groupby(period.normalize()).sum()
            observed = float((daily.reindex(day_hours.index).fillna(0.0) * day_hours / 24.0).sum())
            available_mw = p_max_pu.loc[period, members].mul(capacity, axis=1).sum(axis=1)
            if plant in caps:
                available_mw = np.minimum(available_mw, caps[plant].reindex(period).fillna(np.inf))
            available = float((available_mw * hours).sum())
            floor = min(observed, ENERGY_FLOOR_AVAILABLE_SHARE * available)
            if floor <= 0.0:
                continue
            weight = xr.DataArray(hours.to_numpy(), dims="snapshot", coords={"snapshot": period})
            name = f"CoalEnergyFloor-{_slug(plant)}-{period[0]:%Y%m%d%H}"
            shortfall = model.add_variables(lower=0.0, name=f"{name}-shortfall")
            energy = (dispatch.sel({dimension: members, "snapshot": period}) * weight).sum()
            model.add_constraints(energy + shortfall >= floor, name=name)
            model.objective = model.objective + ENERGY_FLOOR_SHORTFALL_COST * shortfall


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text.lower()).strip("_")


def _resolve(path: str | Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else ROOT / path


def read_record(path: str | Path = DEFAULT_RECORD) -> pd.DataFrame:
    """The unit outage record, one row per unit and day out."""
    record = pd.read_csv(_resolve(path), parse_dates=["date"])
    missing = {"component", "date", "kind", "outage_days"} - set(record.columns)
    if missing:
        raise OutageError(f"{path}: missing columns {sorted(missing)}")
    unknown = set(record.kind) - set(KINDS)
    if unknown:
        raise OutageError(f"{path}: unknown outage kinds {sorted(unknown)}")
    record["outage_days"] = record.outage_days.clip(lower=0.0, upper=1.0)
    return record


def read_auxiliary(path: str | Path = DEFAULT_AUXILIARY) -> pd.Series:
    """Auxiliary consumption per unit in % of gross generation."""
    table = pd.read_csv(_resolve(path))
    if table.component.duplicated().any():
        raise OutageError(f"{path}: duplicate components")
    values = table.set_index("component").auxiliary_consumption_pct.astype(float)
    if ((values < 0) | (values >= 100)).any():
        raise OutageError(f"{path}: auxiliary consumption must be within 0..100 %")
    return values


def read_capability(path: str | Path = DEFAULT_CAPABILITY) -> pd.Series:
    """Demonstrated capability per unit, as a share of its rating (0..1)."""
    table = pd.read_csv(_resolve(path))
    if table.component.duplicated().any():
        raise OutageError(f"{path}: duplicate components")
    values = table.set_index("component").capability_pu.astype(float)
    if ((values <= 0) | (values > 1)).any():
        raise OutageError(f"{path}: capability must be within 0..1")
    return values


def read_declared(
    path: str | Path = DEFAULT_DECLARED, units_path: str | Path = DEFAULT_DECLARED_UNITS
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hourly declared capacity (MW, ex-bus) per station and the station units."""
    declared = pd.read_csv(_resolve(path), index_col=0, parse_dates=True)
    units = pd.read_csv(_resolve(units_path))
    missing = set(units.station) - set(declared.columns)
    if missing:
        raise OutageError(f"{path}: no declared capacity for stations {sorted(missing)}")
    if units.component.duplicated().any():
        raise OutageError(f"{units_path}: a unit belongs to more than one station")
    if (declared < 0).any().any():
        raise OutageError(f"{path}: negative declared capacity")
    return declared, units


def on_bar_minimum(
    network: pypsa.Network,
    plants: list[str],
    units: pd.Index,
    availability: pd.DataFrame,
    settings: Mapping[str, Any],
    caps: Mapping[str, pd.Series] | None = None,
) -> tuple[pd.DataFrame, dict[str, float]]:
    """Hourly minimum (per unit of p_nom) of the units kept on bar.

    A central station as a whole (Tamil Nadu's units plus the other
    beneficiaries' observed schedule, ``on_bar_other_states``) runs at least
    ``on_bar_min_load`` of its declared capacity; Tamil Nadu's units cover
    what the other states' schedule leaves of that minimum. Any other plant
    (not in ``declared_units``) runs at least ``on_bar_min_load`` of its
    available output. The minimum is at most the availability and at most a
    plant's hourly output cap (``caps``, MW), and is spread in proportion to
    each unit's availability. Returns the minimum and, per plant, its mean
    share of the availability.
    """
    names = pd.read_csv(_resolve(settings["auxiliary"])).set_index("component").plant_name
    unknown = sorted(set(plants) - set(names))
    if unknown:
        raise OutageError(f"outages.on_bar: plants not in {settings['auxiliary']}: {unknown}")
    declared, station_units = read_declared(settings["declared_capacity"], settings["declared_units"])
    station_of = station_units.set_index("component").station
    other_states = pd.read_csv(_resolve(settings["on_bar_other_states"]), index_col=0, parse_dates=True)
    snapshots = availability.index
    minimum, shares = {}, {}
    for plant in plants:
        members = units[names.reindex(units).eq(plant).to_numpy()]
        if members.empty:
            raise OutageError(f"outages.on_bar: no unit of {plant} is in the network")
        stations = station_of.reindex(members)
        mw = availability[members].mul(network.generators.loc[members, "p_nom"].astype(float), axis=1)
        total = mw.sum(axis=1)
        if stations.isna().all():
            # The plant's own units: the technical minimum of what is available.
            need = settings["on_bar_min_load"] * total
            if caps and plant in caps:
                need = np.minimum(need, caps[plant].reindex(snapshots).fillna(np.inf))
            fraction = (need / total.where(total > 0)).clip(upper=1.0).fillna(0.0)
            for unit in members:
                minimum[unit] = availability[unit] * fraction
            shares[plant] = float((fraction * total).sum() / total.sum()) if total.sum() > 0 else 0.0
            continue
        if stations.isna().any() or stations.nunique() != 1:
            raise OutageError(
                f"outages.on_bar: {plant} is not one central station in {settings['declared_units']}"
            )
        station = str(stations.iloc[0])
        if station not in other_states:
            raise OutageError(f"{settings['on_bar_other_states']}: no schedule for station {station}")
        others = other_states[station].reindex(snapshots)
        if others.isna().any():
            raise OutageError(f"{settings['on_bar_other_states']}: {station} misses {int(others.isna().sum())} hours")
        station_mw = declared[station].reindex(snapshots)
        if station_mw.isna().any():
            raise OutageError(f"Declared capacity of {station} misses {int(station_mw.isna().sum())} hours")
        need = (settings["on_bar_min_load"] * station_mw - others).clip(lower=0.0)
        fraction = (need / total.where(total > 0)).clip(upper=1.0).fillna(0.0)
        for unit in members:
            minimum[unit] = availability[unit] * fraction
        shares[plant] = float((fraction * total).sum() / total.sum()) if total.sum() > 0 else 0.0
    return pd.DataFrame(minimum, index=snapshots), shares


def plant_exports_daily(
    network: pypsa.Network, plants: list[str], settings: Mapping[str, Any]
) -> dict[str, pd.Series]:
    """Daily energy (MWh, ex-bus) each plant exports through its REA reservations in the network.

    Only REA plants whose fixed ``rea_export_reservation__*`` generator is in
    the network count: their export is not the own units' to produce.
    """
    reserved = {
        name for name in network.generators.index if str(name).startswith(EXPORT_RESERVATION_PREFIX)
    }
    if not plants or not reserved:
        return {}
    names = pd.read_csv(_resolve(settings["auxiliary"])).set_index("component").plant_name
    mapping = pd.read_csv(_resolve(settings["export_mapping"]))
    hourly = None
    result: dict[str, pd.Series] = {}
    for plant in plants:
        components = set(names.index[names.eq(plant)])
        rea = [
            row.rea_generator_name for row in mapping.itertuples()
            if components & set(str(row.component_ids).split(";"))
            and EXPORT_RESERVATION_PREFIX + _reservation_slug(row.rea_generator_name) in reserved
        ]
        if not rea:
            continue
        if hourly is None:
            hourly = pd.read_csv(_resolve(settings["export_hourly"]), parse_dates=["snapshot"])
        rows = hourly[hourly.generator_name.isin(rea)]
        result[plant] = rows.groupby(rows.snapshot.dt.normalize()).energy_MWh.sum()
    return result


def _reservation_slug(value: object) -> str:
    """The build's slug of an REA plant name (``build_9ba_model.slugify``)."""
    import re
    import unicodedata

    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()


def daily_energy_shape(path: str | Path, stations: list[str]) -> pd.DataFrame:
    """Relative weight of each hour within the day (month x hour, mean 1 per month).

    From Tamil Nadu's observed schedule of the listed central stations: their
    combined schedule over their combined entitlement, per month and hour,
    divided by that month's mean over the day.
    """
    table = pd.read_csv(_resolve(path))
    missing = {"station", "month", "hour", "tn_schedule_mwh", "tn_entitled_mwh"} - set(table.columns)
    if missing:
        raise OutageError(f"{path}: missing columns {sorted(missing)}")
    unknown = sorted(set(stations) - set(table.station))
    if unknown:
        raise OutageError(f"outages.daily_energy_shape_stations: no schedule for {unknown} in {path}")
    rows = table[table.station.isin(stations)].groupby(["month", "hour"])[["tn_schedule_mwh", "tn_entitled_mwh"]].sum()
    share = (rows.tn_schedule_mwh / rows.tn_entitled_mwh).unstack("hour")
    if share.shape != (12, 24) or share.isna().any().any() or (share <= 0).any().any():
        raise OutageError(f"{path}: the shape needs a positive share for every month and hour")
    return share.div(share.mean(axis=1), axis=0)


def _fill_day(weights: np.ndarray, room: np.ndarray, energy: float) -> np.ndarray:
    """Hourly output: ``energy`` spread in proportion to ``weights``, at most ``room`` each hour."""
    output = np.zeros_like(room)
    if energy <= 0.0 or room.sum() <= 0.0:
        return output
    if energy >= room.sum():
        return room.copy()
    free = room > 0.0
    remaining = energy
    while remaining > 1e-9 and free.any():
        step = weights * free
        if step.sum() <= 0.0:
            step = free.astype(float)
        addition = np.minimum(remaining * step / step.sum(), room - output)
        output += addition
        remaining -= addition.sum()
        free = room - output > 1e-9
    return output


def daily_energy_dispatch(
    network: pypsa.Network,
    plants: list[str],
    units: pd.Index,
    availability: pd.DataFrame,
    spec: Mapping[str, Any],
    shape: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, tuple[float, float]]]:
    """Fixed hourly output (per unit of p_nom) of the ``daily_energy`` plants.

    Each day the plant produces its observed energy (``spec``, from
    :func:`energy_floor_spec`), spread over the hours in proportion to the
    shape of the snapshot's month times the plant's available output, and at
    most the available output; the plant's hourly output is split over its
    units in proportion to their availability. Days outside the observed
    record produce nothing. Returns the output and, per plant, the observed
    and the placed energy (MWh) over the snapshots.
    """
    snapshots = availability.index
    output, energy = {}, {}
    for plant in plants:
        entry = spec["plants"][plant]
        members = pd.Index(entry["units"])
        capacity = network.generators.loc[members, "p_nom"].astype(float)
        mw = availability[members].mul(capacity, axis=1)
        total = mw.sum(axis=1)
        daily = pd.Series(entry["daily_mwh"], dtype=float)
        daily.index = pd.to_datetime(daily.index)
        placed = pd.Series(0.0, index=snapshots)
        observed_sum = 0.0
        for day, hours in total.groupby(snapshots.normalize()):
            target = float(daily.get(day, 0.0)) * len(hours) / HOURS_PER_DAY
            observed_sum += target
            weights = shape.loc[day.month].reindex(hours.index.hour).to_numpy() * hours.to_numpy()
            placed.loc[hours.index] = _fill_day(weights, hours.to_numpy(), target)
        fraction = (placed / total.where(total > 0)).clip(upper=1.0).fillna(0.0)
        for unit in members:
            output[unit] = availability[unit] * fraction
        energy[plant] = (observed_sum, float(placed.sum()))
    return pd.DataFrame(output, index=snapshots), energy


def must_run_curve(
    path: str | Path, units_path: str | Path, units: list[str], snapshots: pd.DatetimeIndex
) -> pd.DataFrame:
    """Share of availability (snapshots x units) on Tamil Nadu's daily curve, for the units it covers."""
    curve = pd.read_csv(_resolve(path))
    missing = {"station", "month", "hour", "share"} - set(curve.columns)
    if missing:
        raise OutageError(f"{path}: missing columns {sorted(missing)}")
    if curve.duplicated(["station", "month", "hour"]).any():
        raise OutageError(f"{path}: more than one share for a station, month and hour")
    if (curve.share < 0).any():
        raise OutageError(f"{path}: negative share")
    stations = pd.read_csv(_resolve(units_path)).set_index("component").station
    table = curve.set_index(["month", "hour", "station"]).share.unstack("station")
    key = pd.MultiIndex.from_arrays([snapshots.month, snapshots.hour])
    columns = {}
    for unit in units:
        station = stations.get(unit)
        if station is None or station not in table:
            continue
        values = table[station].reindex(key)
        if values.isna().any():
            raise OutageError(f"{path}: no share for {station} in some months and hours of the run")
        columns[unit] = values.to_numpy()
    return pd.DataFrame(columns, index=snapshots)


def allocate_declared(
    declared_mw: pd.Series, rating_mw: float, priority: pd.DataFrame, p_min_pu: float = 0.0
) -> pd.DataFrame:
    """Split a station's declared capacity across its identical units, each hour.

    The capacity is spread evenly over the number of units that gives the most
    usable capacity, each at or below its rating and at or above its minimum
    load (``p_min_pu`` of the rating), preferring fewer units on a tie: 942 MW
    on three 500 MW units is two units at 471 MW. ``priority`` (hours x units)
    ranks the units each hour, highest first (e.g. their availability in the
    outage record); ties keep the column order. Returns MW per unit and hour.
    """
    declared = declared_mw.reindex(priority.index).to_numpy(dtype=float)
    count = priority.shape[1]
    best_capacity = np.zeros(len(declared))
    best_units = np.zeros(len(declared), dtype=int)
    for units_on in range(1, count + 1):
        level = np.minimum(declared / units_on, rating_mw)
        usable = (declared > 0) & (level >= p_min_pu * rating_mw - 1e-9)
        capacity = np.where(usable, units_on * level, 0.0)
        better = capacity > best_capacity + 1e-9
        best_units[better] = units_on
        best_capacity[better] = capacity[better]
    level = np.divide(best_capacity, best_units, out=np.zeros_like(best_capacity), where=best_units > 0)
    rank = (-priority).rank(axis=1, method="first").to_numpy()
    allocated = np.where(rank <= best_units[:, None], level[:, None], 0.0)
    return pd.DataFrame(allocated, index=priority.index, columns=priority.columns)


def smooth_availability(
    availability: pd.DataFrame, commissioned: pd.DataFrame, resolution: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Mean availability per month or year, and the factor that scales minimum load.

    Means are taken over the hours each unit is commissioned and multiplied
    back by the commissioned share, so commissioning dates stay exact. A unit
    available on average a share ``phi`` of its best hour is treated as a
    smaller unit: its minimum load is scaled by the same ``phi / best``.
    Returns the smoothed availability and that scaling factor.
    """
    index = pd.DatetimeIndex(availability.index)
    period = index.to_period("M") if resolution == "monthly" else pd.Index(np.zeros(len(index), dtype=int))
    weight = commissioned.reindex_like(availability).fillna(1.0)
    operating = availability.div(weight.where(weight > 0))
    numerator = (operating.fillna(0.0) * weight).groupby(period).transform("sum")
    denominator = weight.groupby(period).transform("sum")
    mean = numerator.div(denominator.where(denominator > 0)).fillna(0.0)
    mean.index = availability.index
    best = availability.max()
    scale = mean.div(best.where(best > 0), axis=1).fillna(0.0).clip(upper=1.0)
    return mean * weight, scale


def out_of_service_units(record: pd.DataFrame, days: pd.DatetimeIndex | None = None) -> list[str]:
    """Units out all day (other than reserve shutdown) on nearly every day.

    ``days`` defaults to the record period. A unit out on at least
    ``OUT_OF_SERVICE_SHARE`` of the days is out of service; the margin covers
    days missing from the source data (e.g. 2 June 2025 for Tuticorin (P) TPP).
    """
    if days is None:
        days = pd.date_range(record.date.min(), record.date.max(), freq="D")
    days = pd.DatetimeIndex(days).normalize().unique()
    out = record[
        (record.kind != "reserve_shutdown") & (record.outage_days >= 0.999) & record.date.isin(days)
    ]
    full = out.groupby("component").date.nunique()
    return sorted(full.index[full >= OUT_OF_SERVICE_SHARE * len(days)])


def hourly_outage(rows: pd.DataFrame, snapshots: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """Share of each hour each unit is out, per outage kind.

    ``rows`` holds daily outage shares (``component``, ``date``, ``kind``,
    ``outage_days``). A partial day is placed at the start of the day when the
    unit was out the day before, at the end when it is out the day after,
    otherwise in the middle. Returns one snapshots x units frame per kind.
    """
    snapshots = pd.DatetimeIndex(snapshots)
    if rows.empty:
        return {}
    rows = rows[["component", "date", "kind", "outage_days"]].copy()
    rows["date"] = pd.to_datetime(rows.date).dt.normalize()
    out_days = set(zip(rows.component, rows.date))
    one_day = pd.Timedelta(days=1)
    before = np.array([(c, d - one_day) in out_days for c, d in zip(rows.component, rows.date)])
    after = np.array([(c, d + one_day) in out_days for c, d in zip(rows.component, rows.date)])
    share = rows.outage_days.to_numpy(dtype=float)
    length = HOURS_PER_DAY * share
    start = np.where(
        share >= 1.0, 0.0,
        np.where(before, 0.0, np.where(after, HOURS_PER_DAY - length, (HOURS_PER_DAY - length) / 2.0)),
    )
    hours = np.arange(HOURS_PER_DAY, dtype=float)
    overlap = np.clip(
        np.minimum((start + length)[:, None], hours[None, :] + 1.0) - np.maximum(start[:, None], hours[None, :]),
        0.0, 1.0,
    )
    long = pd.DataFrame(overlap, columns=range(HOURS_PER_DAY))
    long["component"] = rows.component.to_numpy()
    long["date"] = rows.date.to_numpy()
    long["kind"] = rows.kind.to_numpy()
    long = long.melt(id_vars=["component", "date", "kind"], var_name="hour", value_name="share")
    long = long[long.share > 0]
    long["snapshot"] = long.date + pd.to_timedelta(long.hour.astype(int), unit="h")
    result = {}
    for kind, part in long.groupby("kind"):
        frame = part.pivot_table(index="snapshot", columns="component", values="share", aggfunc="sum")
        result[kind] = frame.reindex(snapshots).fillna(0.0).clip(upper=1.0)
    return result


def _spells(dates: pd.Series, shares: pd.Series) -> list[float]:
    """Durations in hours of runs of consecutive outage days."""
    order = np.argsort(dates.to_numpy())
    days = pd.DatetimeIndex(dates.to_numpy()[order]).normalize()
    hours = shares.to_numpy(dtype=float)[order] * HOURS_PER_DAY
    # Compare as Timedeltas: the datetime resolution may be s, us or ns.
    breaks = np.r_[True, (days[1:] - days[:-1]) != pd.Timedelta(days=1)]
    groups = np.cumsum(breaks)
    return [float(hours[groups == g].sum()) for g in np.unique(groups)]


def size_class(capacity_mw: float) -> str:
    return next(label for bound, label in SIZE_CLASSES if capacity_mw < bound)


def forced_outage_parameters(
    record: pd.DataFrame, capacity_mw: pd.Series, exclude: list[str] | tuple[str, ...] = ()
) -> pd.DataFrame:
    """Forced-outage rate, frequency and duration per unit size class.

    Exposure is the unit's hours in the record period minus its planned,
    commercial and pre-commissioning hours. Units in ``exclude`` (out of
    service all period) are left out. Returns one row per class with the
    observed outage durations in hours (``durations_h``) for resampling.
    """
    days = pd.date_range(record.date.min(), record.date.max(), freq="D")
    period_h = len(days) * HOURS_PER_DAY
    units = capacity_mw.index.difference(list(exclude))
    rows = []
    for label in [label for _, label in SIZE_CLASSES]:
        members = [u for u in units if size_class(float(capacity_mw[u])) == label]
        if not members:
            continue
        part = record[record.component.isin(members)]
        blocked_h = part[part.kind.isin(["planned", *ALWAYS_IMPOSED])].outage_days.sum() * HOURS_PER_DAY
        forced = part[part.kind == "forced"]
        durations = []
        for _, unit_rows in forced.groupby("component"):
            durations.extend(_spells(unit_rows.date, unit_rows.outage_days))
        exposure_h = len(members) * period_h - blocked_h
        forced_h = float(sum(durations))
        rows.append(
            {
                "size_class": label,
                "units": len(members),
                "exposure_h": exposure_h,
                "forced_h": forced_h,
                "outages": len(durations),
                "forced_outage_rate": forced_h / exposure_h if exposure_h > 0 else 0.0,
                "mean_duration_h": forced_h / len(durations) if durations else 0.0,
                "mean_time_between_h": (exposure_h - forced_h) / len(durations) if durations else np.inf,
                "durations_h": durations,
            }
        )
    return pd.DataFrame(rows).set_index("size_class")


def _unit_rng(seed: int, component: str) -> np.random.Generator:
    """Per-unit random stream: the same unit gets the same draws in every scenario."""
    return np.random.default_rng([int(seed), zlib.crc32(component.encode("utf-8"))])


def sample_forced_outages(
    parameters: pd.DataFrame,
    capacity_mw: pd.Series,
    snapshots: pd.DatetimeIndex,
    seed: int,
) -> pd.DataFrame:
    """Random forced outages: share of each hour each unit is out.

    Each unit alternates between available spells, exponentially distributed
    with the class's mean time between outages, and outages whose durations
    are resampled from the class's observed outage durations. The first state
    is drawn from the class's forced-outage rate.
    """
    snapshots = pd.DatetimeIndex(snapshots)
    horizon = float(len(snapshots))
    out = pd.DataFrame(0.0, index=snapshots, columns=capacity_mw.index)
    hours = np.arange(len(snapshots), dtype=float)
    for unit, capacity in capacity_mw.items():
        label = size_class(float(capacity))
        if label not in parameters.index:
            continue
        p = parameters.loc[label]
        durations = np.asarray(p.durations_h, dtype=float)
        if not len(durations) or not np.isfinite(p.mean_time_between_h):
            continue
        rng = _unit_rng(seed, str(unit))
        share = np.zeros(len(snapshots))
        t = 0.0
        if rng.random() < p.forced_outage_rate:
            # Out at the start: the remaining part of an outage in progress.
            t = float(rng.choice(durations)) * (1.0 - rng.random())
            share += np.clip(np.minimum(t, hours + 1.0) - hours, 0.0, 1.0)
        while t < horizon:
            t += float(rng.exponential(p.mean_time_between_h))
            if t >= horizon:
                break
            end = t + float(rng.choice(durations))
            share += np.clip(np.minimum(end, hours + 1.0) - np.maximum(t, hours), 0.0, 1.0)
            t = end
        out[unit] = np.clip(share, 0.0, 1.0)
    return out


@dataclass
class OutageResult:
    """What ``apply_outages`` imposed, for the run folder."""

    units: pd.DataFrame
    forced_parameters: pd.DataFrame | None = None
    maintenance_schedule: pd.DataFrame | None = None
    notes: list[str] = field(default_factory=list)
    # Nuclear units, when outages.nuclear is not none (the energy target is then off).
    nuclear_units: pd.DataFrame | None = None
    nuclear_forced_parameters: pd.DataFrame | None = None


def _daily_network(network: pypsa.Network) -> pypsa.Network:
    """Copy of an hourly network at daily resolution, without unit commitment."""
    daily = network.copy()
    day = pd.DatetimeIndex(daily.snapshots).normalize()
    series = {}
    for component in daily.components:
        if component.static.empty:
            continue
        for attribute, frame in component.dynamic.items():
            if isinstance(frame, pd.DataFrame) and not frame.empty and len(frame) == len(daily.snapshots):
                series[(component.name, attribute)] = frame.groupby(day).mean()
    days = pd.DatetimeIndex(sorted(day.unique()))
    daily.set_snapshots(days)
    daily.snapshot_weightings.loc[:, :] = float(HOURS_PER_DAY)
    for (name, attribute), frame in series.items():
        frame.index.name = "snapshot"
        daily.c[name].dynamic[attribute] = frame.reindex(days)
    generators = daily.generators
    generators["committable"] = False
    generators["p_min_pu"] = 0.0
    for column in ("ramp_limit_up", "ramp_limit_down", "ramp_limit_start_up", "ramp_limit_shut_down"):
        generators[column] = np.nan
    if not daily.generators_t.p_min_pu.empty:
        daily.generators_t.p_min_pu = daily.generators_t.p_min_pu.clip(upper=0.0)
    if len(daily.global_constraints):
        daily.remove("GlobalConstraint", daily.global_constraints.index)
    return daily


def schedule_maintenance(
    network: pypsa.Network,
    duration_days: pd.Series,
    *,
    solver_name: str = "highs",
    threads: int | None = None,
) -> pd.DataFrame:
    """Choose maintenance dates with PyPSA's maintenance scheduling.

    ``network`` is the hourly network with the units' availability already
    set (without planned maintenance). Each unit in ``duration_days`` takes one
    maintenance event of that many whole days in a year-long MILP at daily
    resolution without unit commitment. Among dates of similar cost, the
    objective prefers days of low residual load (demand minus wind and solar).
    Returns one row per unit and maintenance day in the outage-record format.
    """
    duration_days = duration_days[duration_days >= 1].round()
    units = duration_days.index.intersection(network.generators.index)
    if units.empty:
        return pd.DataFrame(columns=["component", "date", "kind", "reason", "outage_days"])
    daily = _daily_network(network)
    daily.generators.loc[units, "maintainable"] = True
    daily.generators.loc[units, "maintenance_duration"] = duration_days[units] * HOURS_PER_DAY
    daily.generators.loc[units, "maintenance_events"] = 1
    daily.generators.loc[units, "maintenance_pu"] = 1.0

    load = daily.loads_t.p_set.sum(axis=1) if not daily.loads_t.p_set.empty else pd.Series(0.0, index=daily.snapshots)
    variable = daily.generators.index[daily.generators.carrier.isin(["solar", "wind", "offshore_wind"])]
    renewable = (
        daily.get_switchable_as_dense("Generator", "p_max_pu")[variable] * daily.generators.p_nom[variable]
    ).sum(axis=1)
    residual = (load - renewable).clip(lower=0.0)
    residual_pu = residual / residual.max() if residual.max() > 0 else residual
    nominal = daily.generators.p_nom[units]

    def tie_break(n: pypsa.Network, snapshots: pd.Index) -> None:
        maintenance = n.model["Generator-maintenance"]
        names = pd.Index(maintenance.coords["name"].values)
        cost = np.outer(residual_pu.reindex(snapshots).to_numpy(), nominal[names].to_numpy())
        weight = xr.DataArray(
            cost * MAINTENANCE_RESIDUAL_LOAD_WEIGHT * HOURS_PER_DAY,
            coords={"snapshot": pd.Index(snapshots), "name": names},
            dims=("snapshot", "name"),
        )
        n.model.add_objective(n.model.objective.expression + (weight * maintenance).sum(), overwrite=True)

    options = {"mip_rel_gap": MAINTENANCE_MIP_GAP, "time_limit": MAINTENANCE_TIME_LIMIT_S, "output_flag": False}
    if threads:
        options["threads"] = int(threads)
    status, condition = daily.optimize(solver_name=solver_name, solver_options=options, extra_functionality=tie_break)
    if status != "ok":
        raise OutageError(f"Maintenance scheduling failed: {status} ({condition})")
    schedule = daily.generators_t["maintenance"][units].round().clip(0.0, 1.0)
    schedule.index = pd.DatetimeIndex(schedule.index, name="date")
    schedule.columns = pd.Index(schedule.columns, name="component")
    rows = schedule.reset_index().melt(id_vars="date", var_name="component", value_name="outage_days")
    rows = rows[rows.outage_days > 0]
    rows["kind"] = "planned"
    rows["reason"] = "Maintenance scheduled by PyPSA (maintainable generators)"
    return rows[["component", "date", "kind", "reason", "outage_days"]].reset_index(drop=True)


def apply_outages(
    network: pypsa.Network,
    section: Mapping[str, Any] | None,
    *,
    solver_name: str = "highs",
    threads: int | None = None,
) -> OutageResult | None:
    """Set the hourly ``p_max_pu`` of the coal units from the ``outages`` settings.

    Returns ``None`` when the section is missing or disabled; the network is
    then unchanged.
    """
    if not section or not section.get("enabled"):
        return None
    settings = validate_section(section)
    auxiliary = read_auxiliary(settings["auxiliary"])
    record = read_record(settings["record"])
    units = auxiliary.index.intersection(network.generators.index)
    if units.empty:
        raise OutageError("outages: none of the units in the auxiliary table is in the network")
    snapshots = pd.DatetimeIndex(network.snapshots)
    record = record[record.component.isin(units)]
    period = record[(record.date >= snapshots[0].normalize()) & (record.date <= snapshots[-1].normalize())]
    out_of_service = out_of_service_units(period, snapshots.normalize()) if not period.empty else []
    notes = []

    imposed = [*ALWAYS_IMPOSED]
    if settings["planned"] == "actual":
        imposed.append("planned")
    if settings["forced"] == "actual":
        imposed.append("forced")
    rows = period[period.kind.isin(imposed) & ~period.component.isin(out_of_service)]
    shares = hourly_outage(rows, snapshots)
    if out_of_service:
        shares["out_of_service"] = pd.DataFrame(1.0, index=snapshots, columns=out_of_service)

    if settings["base_availability"] == "net_of_auxiliary":
        base_full = 1.0 - auxiliary[units] / 100.0
    elif settings["base_availability"] == "gross":
        base_full = pd.Series(1.0, index=units)
    else:
        base_full = network.generators.loc[units, "p_max_pu"].astype(float)
    capability = pd.Series(1.0, index=units)
    if settings["partial_derating"] == "demonstrated":
        capability = read_capability(settings["capability"]).reindex(units).fillna(1.0)
    source = pd.Series("outage record", index=units)

    # Central stations: declared capacity (ex-bus MW per station). In the
    # backcast (actual maintenance and forced outages) it replaces the record
    # hour by hour; otherwise one factor per station, declared capacity over
    # the capacity the record leaves available, replaces the capability cap.
    declared = stations = None
    declared_hourly = False
    if settings["central_availability"] == "declared":
        declared, stations = read_declared(settings["declared_capacity"], settings["declared_units"])
        stations = stations[stations.component.isin(units)]
        declared_hourly = settings["planned"] == "actual" and settings["forced"] == "actual"
        # Declared capacity is ex-bus; on a gross basis it is divided by (1 - aux).
        if settings["base_availability"] == "gross":
            to_base = 1.0 / (1.0 - auxiliary / 100.0)
        else:
            to_base = pd.Series(1.0, index=auxiliary.index)
        if not declared_hourly and not stations.empty:
            actual = hourly_outage(period[period.kind != "reserve_shutdown"], snapshots)
            actual_out = _combine(actual, list(actual), snapshots, units)
            for station, members in stations.groupby("station"):
                members = members.set_index("component")
                net = 1.0 - auxiliary[members.index] / 100.0
                available = ((1.0 - actual_out[members.index]) * net * members.unit_rating_mw).sum(axis=1)
                station_mw = declared[station].reindex(snapshots)
                hours = station_mw.notna() & (available > 0)
                factor = station_mw[hours].mean() / available[hours].mean() if hours.any() else 1.0
                capability[members.index] = factor
        source[stations.component] = "declared capacity, " + ("hourly" if declared_hourly else "station factor")
    base = (base_full * capability).clip(upper=1.0)

    # Size classes use the physical unit rating, not the Tamil Nadu share.
    physical = network.generators.loc[units, "p_nom"].astype(float)
    if "capacity_mw" in record.columns and not record.empty:
        physical = record.groupby("component").capacity_mw.first().reindex(units).fillna(physical)
    forced_parameters = None
    if settings["forced"] == "sampled":
        forced_parameters = forced_outage_parameters(record, physical, exclude=out_of_service)
        sampled_units = physical.index.difference(out_of_service)
        drawn = sample_forced_outages(forced_parameters, physical[sampled_units], snapshots, settings["seed"])
        # Draws only count where the unit is not already out for another reason;
        # the rates were estimated on that exposure.
        blocked = _combine(shares, [*imposed, "out_of_service"], snapshots, sampled_units)
        shares["forced"] = drawn.mul(1.0 - blocked)

    schedule = None
    if settings["planned"] == "optimise":
        if settings.get("maintenance_schedule"):
            schedule = read_record(settings["maintenance_schedule"])
            schedule = schedule[schedule.component.isin(units)]
        else:
            # The schedule sees only what is known in advance: no forced outages.
            unavailable = _combine(shares, [*ALWAYS_IMPOSED, "out_of_service"], snapshots, units)
            scheduling = network.copy()
            _set_availability(scheduling, units, base, (1.0 - unavailable).mul(base, axis=1))
            durations = record[record.kind == "planned"].groupby("component").outage_days.sum()
            durations = np.ceil(durations.reindex(units).fillna(0.0).drop(out_of_service, errors="ignore"))
            schedule = schedule_maintenance(scheduling, durations, solver_name=solver_name, threads=threads)
            notes.append(f"Maintenance scheduled by PyPSA for {int((durations >= 1).sum())} units.")
        in_period = (schedule.date >= snapshots[0].normalize()) & (schedule.date <= snapshots[-1].normalize())
        planned_shares = hourly_outage(schedule[in_period].assign(kind="planned"), snapshots).get("planned")
        if planned_shares is not None:
            shares["planned"] = planned_shares

    total = _combine(shares, list(shares), snapshots, units)
    availability = (1.0 - total).mul(base, axis=1)

    if declared_hourly and not stations.empty:
        committable_units = network.generators.loc[units, "committable"].astype(bool)
        for station, members in stations.groupby("station"):
            components = list(members.component)
            station_mw = declared[station].reindex(snapshots)
            if station_mw.isna().any():
                raise OutageError(f"Declared capacity of {station} misses {int(station_mw.isna().sum())} hours")
            rating = float(members.unit_rating_mw.iloc[0])
            p_min = network.generators.loc[components, "p_min_pu"].astype(float).max()
            if not committable_units[components].any():
                p_min = 0.0
            mw = allocate_declared(station_mw, rating, 1.0 - total[components], p_min)
            availability[components] = (mw / rating).mul(to_base[components], axis=1).clip(upper=1.0)

    p_min_scale = None
    if settings["resolution"] != "hourly":
        commissioned = 1.0 - _combine(shares, ["commissioning"], snapshots, units)
        availability, p_min_scale = smooth_availability(availability, commissioned, settings["resolution"])
        notes.append(f"Availability averaged per {'month' if settings['resolution'] == 'monthly' else 'year'}.")
    availability, exporting = _less_hourly_exports(network, availability)
    if exporting:
        notes.append(f"Availability less the hourly REA export: {', '.join(exporting)}.")
    _set_availability(network, units, base, availability, p_min_scale)
    if settings["must_run"]:
        plants = pd.read_csv(_resolve(settings["auxiliary"])).set_index("component").plant_name
        unknown = sorted(set(settings["must_run"]) - set(plants))
        if unknown:
            raise OutageError(f"outages.must_run: plants not in {settings['auxiliary']}: {unknown}")
        flat = units[plants.reindex(units).isin(settings["must_run"]).to_numpy()]
        # Units on Tamil Nadu's observed daily curve (must_run_profile) keep
        # their full availability as the maximum; the curve sets the minimum.
        curve = pd.DataFrame(index=availability.index)
        if settings["must_run_profile"]:
            curve = must_run_curve(
                settings["must_run_profile"], settings["declared_units"], list(flat), availability.index
            )
        shaped = flat[flat.isin(curve.columns)]
        scaled_units = flat[~flat.isin(curve.columns)]
        share = plants.reindex(scaled_units).map(settings["must_run_share"]).fillna(1.0)
        if (share < 1.0).any():
            # Only this share of the availability is Tamil Nadu's to run; the
            # rest is neither dispatched nor available.
            availability[scaled_units] = availability[scaled_units].mul(share, axis=1)
            _set_series(
                network, "p_max_pu",
                availability.reindex(index=network.snapshots, columns=scaled_units, fill_value=0.0),
            )
        # Must-run units produce their available output in every hour: no
        # commitment decision, minimum output equal to the availability, and
        # no ramp limits (an outage would otherwise need a faster ramp than
        # allowed and make the hour infeasible).
        network.generators.loc[flat, "committable"] = False
        for attribute in ("ramp_limit_up", "ramp_limit_down"):
            if attribute in network.generators:
                network.generators.loc[flat, attribute] = np.nan
        network.generators.loc[flat, "p_min_pu"] = network.generators.loc[flat, "p_max_pu"]
        minimum = availability[flat].copy()
        minimum[shaped] = (availability[shaped] * curve[shaped]).clip(upper=availability[shaped])
        _set_series(network, "p_min_pu", minimum.reindex(index=network.snapshots, columns=flat, fill_value=0.0))
        scaled = {
            plant: value for plant, value in settings["must_run_share"].items()
            if plant in set(plants.reindex(scaled_units))
        }
        notes.append(f"Must-run at availability: {len(flat)} units of {', '.join(settings['must_run'])} "
                     f"({network.generators.loc[flat, 'p_nom'].sum():,.0f} MW)"
                     + (f"; share of availability: {', '.join(f'{k} {v:.3f}' for k, v in scaled.items())}." if scaled else "."))
        if len(shaped):
            mean = (minimum[shaped].sum() / availability[shaped].sum().where(lambda x: x > 0)).groupby(
                plants.reindex(shaped).to_numpy()
            ).mean()
            notes.append(
                f"Must-run on Tamil Nadu's observed daily curve ({settings['must_run_profile']}): "
                + ", ".join(f"{plant} {value:.3f} of availability on average" for plant, value in mean.items())
                + "; up to the full availability."
            )
    net = settings["base_availability"] == "net_of_auxiliary"
    exports = plant_exports_daily(
        network, sorted({*settings["energy_floor"], *settings["output_cap"], *settings["daily_energy"]}), settings
    )
    cap = None
    if settings["output_cap"]:
        cap = energy_floor_spec(
            settings["output_cap"], units, settings["auxiliary"], settings["station_generation"],
            net=net, exports=exports,
        )
        for entry in cap["plants"].values():
            daily = pd.Series(entry.pop("daily_mwh"), dtype=float)
            best = daily.groupby(pd.to_datetime(daily.index).strftime("%Y-%m")).max() / HOURS_PER_DAY
            entry["monthly_mw"] = {month: float(value) for month, value in best.items()}
    if settings["off_all_year"]:
        plants = pd.read_csv(_resolve(settings["auxiliary"])).set_index("component").plant_name
        unknown = sorted(set(settings["off_all_year"]) - set(plants))
        if unknown:
            raise OutageError(f"outages.off_all_year: plants not in {settings['auxiliary']}: {unknown}")
        off = units[plants.reindex(units).isin(settings["off_all_year"]).to_numpy()]
        # Plants that produced nothing in the record: no output, no commitment.
        network.generators.loc[off, "committable"] = False
        network.generators.loc[off, ["p_min_pu", "p_max_pu"]] = 0.0
        availability[off] = 0.0
        zero = pd.DataFrame(0.0, index=network.snapshots, columns=off)
        _set_series(network, "p_max_pu", zero)
        _set_series(network, "p_min_pu", zero)
        notes.append(f"Off all year: {len(off)} units of {', '.join(settings['off_all_year'])}.")
    if settings["on_bar"]:
        months = pd.Series(availability.index.strftime("%Y-%m"), index=availability.index)
        caps = {
            plant: months.map(pd.Series(entry["monthly_mw"], dtype=float))
            for plant, entry in (cap or {}).get("plants", {}).items()
        }
        minimum, shares = on_bar_minimum(network, settings["on_bar"], units, availability, settings, caps)
        kept = minimum.columns
        # Kept on bar: always committed while available, at least the
        # technical minimum, the rest on cost up to the availability; no ramp
        # limits (an outage would otherwise need a faster ramp than allowed).
        network.generators.loc[kept, "committable"] = False
        for attribute in ("ramp_limit_up", "ramp_limit_down"):
            if attribute in network.generators:
                network.generators.loc[kept, attribute] = np.nan
        network.generators.loc[kept, "p_min_pu"] = 0.0
        _set_series(network, "p_min_pu", minimum.reindex(index=network.snapshots, fill_value=0.0))
        notes.append(
            f"Kept on bar at {settings['on_bar_min_load']:.0%} of the declared capacity (central stations, "
            "less the other states' schedule) or of the available output (other plants): "
            + ", ".join(f"{plant} {value:.3f} of availability on average" for plant, value in shares.items())
            + "; above that on cost."
        )
    if settings["daily_energy"]:
        spec = energy_floor_spec(
            settings["daily_energy"], units, settings["auxiliary"], settings["station_generation"],
            net=net, exports=exports,
        )
        shape = daily_energy_shape(settings["daily_energy_shape"], settings["daily_energy_shape_stations"])
        fixed, energy = daily_energy_dispatch(network, settings["daily_energy"], units, availability, spec, shape)
        members = fixed.columns
        # Observed daily energy on the observed daily shape: fixed output, no
        # commitment decision and no ramp limits.
        network.generators.loc[members, "committable"] = False
        for attribute in ("ramp_limit_up", "ramp_limit_down"):
            if attribute in network.generators:
                network.generators.loc[members, attribute] = np.nan
        network.generators.loc[members, ["p_min_pu", "p_max_pu"]] = 0.0
        series = fixed.reindex(index=network.snapshots, fill_value=0.0)
        _set_series(network, "p_max_pu", series)
        _set_series(network, "p_min_pu", series)
        notes.append(
            "Observed daily energy (CEA daily generation report"
            + (", less REA exports" if any(plant in exports for plant in settings["daily_energy"]) else "")
            + f") on Tamil Nadu's daily schedule shape of {', '.join(settings['daily_energy_shape_stations'])}: "
            + ", ".join(
                f"{plant} {placed / 1e3:,.0f} of {observed / 1e3:,.0f} GWh"
                for plant, (observed, placed) in energy.items()
            )
            + " (the rest exceeds the available output)."
        )
    if settings["energy_floor"]:
        floor = energy_floor_spec(
            settings["energy_floor"], units, settings["auxiliary"], settings["station_generation"],
            net=net, exports=exports,
        )
        network.meta = {**(network.meta or {}), ENERGY_FLOOR_META: floor}
        notes.append(
            "Weekly energy floor at observed (CEA daily generation report) output"
            + (f", less REA exports for {', '.join(sorted(set(exports) & set(settings['energy_floor'])))}"
               if set(exports) & set(settings["energy_floor"]) else "")
            + ": " + ", ".join(f"{plant} ({len(entry['units'])} units)" for plant, entry in floor["plants"].items()) + "."
        )
    if cap is not None:
        network.meta = {**(network.meta or {}), OUTPUT_CAP_META: cap}
        notes.append(
            "Hourly output cap at the best observed day of each month (CEA daily generation report): "
            + ", ".join(
                f"{plant} {min(entry['monthly_mw'].values()):,.0f}-{max(entry['monthly_mw'].values()):,.0f} MW"
                for plant, entry in cap["plants"].items()
            ) + "."
        )
    if settings["base_availability"] == "net_of_auxiliary":
        # Coal dispatch is ex-bus; comparisons with observed (gross)
        # generation add this auxiliary consumption back (coal_own_use).
        if AUXILIARY_ATTRIBUTE not in network.generators:
            network.generators[AUXILIARY_ATTRIBUTE] = 0.0
        share = coal_auxiliary_by_generator(network, auxiliary)
        network.generators.loc[share.index, AUXILIARY_ATTRIBUTE] = share.to_numpy()

    # Units out at the first hour start the horizon offline instead of being
    # shut down (and paying the shut-down cost) in it.
    committable = network.generators.loc[units, "committable"].astype(bool)
    initial_off = units[committable.to_numpy() & (availability.iloc[0] <= 1e-9).to_numpy()]
    if len(initial_off):
        network.generators.loc[initial_off, "up_time_before"] = 0
        network.generators.loc[initial_off, "down_time_before"] = 168
        notes.append(f"{len(initial_off)} unit(s) out in the first hour start the horizon offline.")

    summary = pd.DataFrame(index=units)
    summary.index.name = "component"
    summary["p_nom_mw"] = network.generators.loc[units, "p_nom"]
    summary["availability_source"] = source
    summary["auxiliary_consumption_pct"] = auxiliary[units]
    summary["capability_pu"] = capability
    summary["base_availability"] = base
    for kind in ("planned", "forced", "commercial", "commissioning", "out_of_service"):
        frame = shares.get(kind)
        summary[f"{kind}_hours"] = frame.reindex(columns=units, fill_value=0.0).sum() if frame is not None else 0.0
    summary["mean_availability"] = availability.mean()
    result = OutageResult(units=summary, forced_parameters=forced_parameters, maintenance_schedule=schedule, notes=notes)
    if settings["nuclear"] != "none":
        nuclear = apply_nuclear_outages(
            network, settings, schedule=schedule, solver_name=solver_name, threads=threads
        )
        if nuclear is not None:
            result.nuclear_units = nuclear.units
            result.nuclear_forced_parameters = nuclear.forced_parameters
            result.notes.extend(nuclear.notes)
            if nuclear.maintenance_schedule is not None:
                parts = [frame for frame in (schedule, nuclear.maintenance_schedule) if frame is not None]
                result.maintenance_schedule = pd.concat(parts, ignore_index=True)
    return result


def apply_nuclear_outages(
    network: pypsa.Network,
    settings: Mapping[str, Any],
    *,
    schedule: pd.DataFrame | None = None,
    solver_name: str = "highs",
    threads: int | None = None,
) -> OutageResult | None:
    """Set the hourly availability of the nuclear units and make them run at it.

    ``settings`` is a validated ``outages`` section with ``nuclear: record``.
    Availability is base availability x (1 - share of the hour out), with the
    outage record governed by ``planned`` and ``forced`` as for coal; there is
    no capability derating and no security reserve (see the module
    docstring). ``schedule`` is a maintenance schedule already chosen (coal, or
    given in the settings): its rows for nuclear units are used with
    ``planned: optimise``; without any, the nuclear maintenance is scheduled
    here, after coal. Returns ``None`` when the network has no nuclear unit of
    the auxiliary table.
    """
    snapshots = pd.DatetimeIndex(network.snapshots)
    auxiliary = read_auxiliary(settings["nuclear_auxiliary"])
    units = auxiliary.index.intersection(network.generators.index)
    if units.empty:
        return None
    notes: list[str] = []
    record = read_record(settings["nuclear_record"])
    record = record[record.component.isin(units)]
    period = record[(record.date >= snapshots[0].normalize()) & (record.date <= snapshots[-1].normalize())]
    out_of_service = out_of_service_units(period, snapshots.normalize()) if not period.empty else []
    p_nom = network.generators.loc[units, "p_nom"].astype(float)

    imposed = [*ALWAYS_IMPOSED]
    if settings["planned"] == "actual":
        imposed.append("planned")
    if settings["forced"] == "actual":
        imposed.append("forced")
    rows = period[period.kind.isin(imposed) & ~period.component.isin(out_of_service)]
    shares = hourly_outage(rows, snapshots)
    if out_of_service:
        shares["out_of_service"] = pd.DataFrame(1.0, index=snapshots, columns=out_of_service)
    if settings["base_availability"] == "net_of_auxiliary":
        base = 1.0 - auxiliary[units] / 100.0
    elif settings["base_availability"] == "gross":
        base = pd.Series(1.0, index=units)
    else:
        base = network.generators.loc[units, "p_max_pu"].astype(float)

    physical = p_nom.copy()
    if "capacity_mw" in record.columns and not record.empty:
        physical = record.groupby("component").capacity_mw.first().reindex(units).fillna(physical)
    forced_parameters = None
    if settings["forced"] == "sampled":
        forced_parameters = forced_outage_parameters(record, physical, exclude=out_of_service)
        sampled_units = physical.index.difference(out_of_service)
        drawn = sample_forced_outages(forced_parameters, physical[sampled_units], snapshots, settings["seed"])
        blocked = _combine(shares, [*imposed, "out_of_service"], snapshots, sampled_units)
        shares["forced"] = drawn.mul(1.0 - blocked)
    nuclear_schedule = None
    if settings["planned"] == "optimise":
        given = None if schedule is None else schedule[schedule.component.isin(units)]
        if given is not None and not given.empty:
            nuclear_schedule = given
        else:
            unavailable = _combine(shares, [*ALWAYS_IMPOSED, "out_of_service"], snapshots, units)
            scheduling = network.copy()
            _set_availability(scheduling, units, base, (1.0 - unavailable).mul(base, axis=1))
            durations = record[record.kind == "planned"].groupby("component").outage_days.sum()
            durations = np.ceil(durations.reindex(units).fillna(0.0).drop(out_of_service, errors="ignore"))
            nuclear_schedule = schedule_maintenance(scheduling, durations, solver_name=solver_name, threads=threads)
            notes.append(f"Nuclear maintenance scheduled by PyPSA for {int((durations >= 1).sum())} units.")
        in_period = (nuclear_schedule.date >= snapshots[0].normalize()) & (
            nuclear_schedule.date <= snapshots[-1].normalize()
        )
        planned_shares = hourly_outage(nuclear_schedule[in_period].assign(kind="planned"), snapshots).get("planned")
        if planned_shares is not None:
            shares["planned"] = planned_shares

    total = _combine(shares, list(shares), snapshots, units)
    availability = (1.0 - total).mul(base, axis=1)
    availability, capped = _cap_at_station_less_exports(network, availability, total, base, physical)
    if capped:
        notes.append(f"Nuclear units capped at station output less the export schedule: {', '.join(capped)}.")
    if settings["resolution"] != "hourly":
        commissioned = 1.0 - _combine(shares, ["commissioning"], snapshots, units)
        availability, _ = smooth_availability(availability, commissioned, settings["resolution"])
    # Must-run at the availability: minimum output equals the hourly limit.
    _set_availability(network, units, base, availability)
    _set_series(network, "p_min_pu", availability.reindex(index=network.snapshots, columns=units, fill_value=0.0))

    summary = pd.DataFrame(index=units)
    summary.index.name = "component"
    summary["p_nom_mw"] = p_nom
    summary["auxiliary_consumption_pct"] = auxiliary[units]
    summary["base_availability"] = base
    for kind in ("planned", "forced", "out_of_service"):
        frame = shares.get(kind)
        summary[f"{kind}_hours"] = frame.reindex(columns=units, fill_value=0.0).sum() if frame is not None else 0.0
    weights = network.snapshot_weightings.generators.reindex(snapshots).fillna(1.0)
    summary["mean_availability"] = availability.mean()
    summary["available_gwh"] = availability.mul(p_nom, axis=1).mul(weights, axis=0).sum() / 1_000.0
    notes.append(
        f"Nuclear: {summary.available_gwh.sum():,.0f} GWh available to Tamil Nadu's units, "
        "run as must-run; the nuclear energy target is off."
    )
    return OutageResult(
        units=summary, forced_parameters=forced_parameters, maintenance_schedule=nuclear_schedule, notes=notes
    )


EXPORT_AUDIT = ROOT / "model" / "rea_plant_export_reservation_audit.csv"


def _cap_at_station_less_exports(
    network: pypsa.Network,
    availability: pd.DataFrame,
    out_share: pd.DataFrame,
    base: pd.Series,
    physical_mw: pd.Series,
    audit_path: Path = EXPORT_AUDIT,
) -> tuple[pd.DataFrame, list[str]]:
    """Keep Tamil Nadu's units plus the fixed export schedule within the station's output.

    A station with an REA export reservation is split into Tamil Nadu units
    (rating less the largest export, shared over all units) and the export
    schedule. When units are out, the export schedule can take more than its
    share of what runs: MAPS runs one of its two units, and the export comes
    from that unit alone. Each hour, Tamil Nadu's units are scaled down so
    that they and the export schedule do not exceed the station's available
    net output (physical rating x base availability x (1 - share out)).
    Returns the availability and the reservations that bound in some hour.
    """
    if not Path(audit_path).exists():
        return availability, []
    audit = pd.read_csv(audit_path)
    availability = availability.copy()
    p_nom = network.generators.p_nom
    capped = []
    for row in audit.itertuples():
        members = [c for c in str(row.component_ids).split(";") if c in availability.columns]
        if not members or row.reservation_generator not in network.generators.index:
            continue
        station_mw = (1.0 - out_share[members]).mul(base[members] * physical_mw[members], axis=1).sum(axis=1)
        export_mw = (
            network.get_switchable_as_dense("Generator", "p_max_pu")[row.reservation_generator]
            * float(p_nom[row.reservation_generator])
        )
        limit = (station_mw - export_mw).clip(lower=0.0)
        tamil_nadu_mw = availability[members].mul(p_nom[members], axis=1).sum(axis=1)
        scale = (limit / tamil_nadu_mw.where(tamil_nadu_mw > 0)).clip(upper=1.0).fillna(1.0)
        if (scale < 1.0 - 1e-9).any():
            capped.append(str(row.reservation_generator))
        availability[members] = availability[members].mul(scale, axis=0)
    return availability, capped


# The build's sizing of coal plants other than central stations that export
# through REA reservations (build_9ba_model.OWN_PLANT_SIZING).
OWN_PLANT_SIZING = "rating less the hourly export"


def _less_hourly_exports(
    network: pypsa.Network, availability: pd.DataFrame, audit_path: Path = EXPORT_AUDIT
) -> tuple[pd.DataFrame, list[str]]:
    """Take each own coal plant's hourly REA export off its units' availability.

    The build gives such a plant (OPG, Tulsyan) its full rating and a fixed
    export reservation; in every hour Tamil Nadu's units get what the
    plant's available output leaves after that hour's export, shared in
    proportion to the units' availability. Returns the availability and the
    REA plants taken off.
    """
    if not Path(audit_path).exists():
        return availability, []
    audit = pd.read_csv(audit_path)
    if "tn_capacity_sizing" not in audit:
        return availability, []
    rows = audit[audit.tn_capacity_sizing.eq(OWN_PLANT_SIZING)]
    rows = rows[rows.reservation_generator.isin(network.generators.index)]
    if rows.empty:
        return availability, []
    p_nom = network.generators.p_nom.astype(float)
    exports = network.get_switchable_as_dense(
        "Generator", "p_max_pu", inds=pd.Index(rows.reservation_generator)
    ).reindex(availability.index).mul(p_nom[rows.reservation_generator])
    availability = availability.copy()
    taken = []
    for row in rows.itertuples():
        members = [c for c in str(row.component_ids).split(";") if c in availability.columns]
        if not members:
            continue
        own_mw = availability[members].mul(p_nom[members], axis=1).sum(axis=1)
        left = (own_mw - exports[row.reservation_generator]).clip(lower=0.0)
        scale = (left / own_mw.where(own_mw > 0)).fillna(0.0)
        availability[members] = availability[members].mul(scale, axis=0)
        taken.append(str(row.rea_generator_name))
    return availability, taken


COST_AUDIT = ROOT / "model" / "coal_operating_cost_audit.csv"
AUXILIARY_ATTRIBUTE = "auxiliary_consumption"


def coal_auxiliary_by_generator(
    network: pypsa.Network, auxiliary: pd.Series, audit_path: Path = COST_AUDIT
) -> pd.Series:
    """Auxiliary consumption (share of gross output) of every coal generator.

    Committable units take their own value. Other coal generators (the REA
    export reservations) take the capacity-weighted mean of the units of their
    station (``model/coal_operating_cost_audit.csv``), or of the whole fleet
    when the station is unknown.
    """
    coal = network.generators.index[network.generators.carrier.eq("coal")]
    share = (auxiliary / 100.0).reindex(coal)
    rating = network.generators.p_nom
    known = share.dropna()
    fleet = float((known * rating[known.index]).sum() / rating[known.index].sum()) if len(known) else 0.0
    station = pd.Series(dtype=str)
    if Path(audit_path).exists():
        station = pd.read_csv(audit_path).set_index("name")["station"]
    for generator in share.index[share.isna()]:
        members = station.index[station.eq(station.get(generator))].intersection(known.index)
        if generator in station.index and len(members):
            share[generator] = float((known[members] * rating[members]).sum() / rating[members].sum())
        else:
            share[generator] = fleet
    return share


def coal_own_use(network: pypsa.Network) -> pd.Series:
    """Hourly auxiliary consumption (MW) on top of the coal generators' net output.

    Zero unless the outage module set ``auxiliary_consumption`` (base
    availability net of auxiliary consumption): the model then dispatches net
    (ex-bus) coal output, while observed generation is gross.
    """
    dispatch = network.generators_t.p
    if AUXILIARY_ATTRIBUTE not in network.generators or dispatch.empty:
        return pd.Series(0.0, index=network.snapshots)
    share = network.generators[AUXILIARY_ATTRIBUTE].fillna(0.0)
    share = share[(share > 0) & share.index.isin(dispatch.columns)]
    return dispatch[share.index].mul(share / (1.0 - share), axis=1).sum(axis=1)


def gross_coal_for_comparison(daily: pd.DataFrame) -> pd.DataFrame:
    """Daily generation with coal (and totals) on the gross basis of observed data."""
    if "coal_own_use" not in daily:
        return daily
    result = daily.copy()
    own_use = result["coal_own_use"].fillna(0.0)
    for column in ("coal", "comparable_total", "system_plant_generation"):
        if column in result:
            result[column] = result[column] + own_use
    return result


def _combine(
    shares: Mapping[str, pd.DataFrame], kinds: list[str], snapshots: pd.DatetimeIndex, units: pd.Index
) -> pd.DataFrame:
    """Share of each hour each unit is out for the given kinds, at most 1."""
    total = pd.DataFrame(0.0, index=snapshots, columns=units)
    for kind in kinds:
        if kind in shares:
            total = total.add(shares[kind].reindex(index=snapshots, columns=units, fill_value=0.0), fill_value=0.0)
    return total.clip(upper=1.0)


def _set_availability(
    network: pypsa.Network,
    units: pd.Index,
    base: pd.Series,
    availability: pd.DataFrame,
    p_min_scale: pd.DataFrame | None = None,
) -> None:
    """Static p_max_pu = base; hourly p_max_pu = availability.

    With ``p_min_scale`` the units' minimum load is scaled by it hour by hour
    (smoothed availability treats a partly available unit as a smaller one).
    """
    network.generators.loc[units, "p_max_pu"] = base[units].to_numpy()
    _set_series(network, "p_max_pu", availability.reindex(index=network.snapshots, columns=units, fill_value=0.0))
    if p_min_scale is not None:
        p_min = network.generators.loc[units, "p_min_pu"].astype(float)
        scaled = p_min[p_min > 0].index
        if len(scaled):
            frame = p_min_scale.reindex(index=network.snapshots, columns=scaled).mul(p_min[scaled], axis=1)
            _set_series(network, "p_min_pu", frame)


def _set_series(network: pypsa.Network, attribute: str, frame: pd.DataFrame) -> None:
    """Replace the given units' columns of a generator time series."""
    existing = network.generators_t[attribute]
    combined = pd.concat([existing.drop(columns=frame.columns, errors="ignore"), frame], axis=1)
    combined.columns.name = existing.columns.name
    combined.index.name = existing.index.name
    network.generators_t[attribute] = combined


def write_outputs(result: OutageResult, output_dir: Path) -> None:
    """Save what was imposed next to the run's results."""
    output_dir.mkdir(parents=True, exist_ok=True)
    result.units.to_csv(output_dir / "coal_unit_availability.csv")
    if result.forced_parameters is not None:
        result.forced_parameters.drop(columns="durations_h").to_csv(output_dir / "forced_outage_parameters.csv")
    if result.nuclear_units is not None:
        result.nuclear_units.to_csv(output_dir / "nuclear_unit_availability.csv")
    if result.nuclear_forced_parameters is not None:
        result.nuclear_forced_parameters.drop(columns="durations_h").to_csv(
            output_dir / "nuclear_forced_outage_parameters.csv"
        )
    if result.maintenance_schedule is not None:
        schedule = result.maintenance_schedule.copy()
        schedule["date"] = pd.to_datetime(schedule.date).dt.strftime("%Y-%m-%d")
        schedule.to_csv(output_dir / "maintenance_schedule.csv", index=False)
