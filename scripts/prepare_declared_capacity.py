"""Hourly declared capacity of the central coal and nuclear stations in Tamil Nadu, FY2025-26.

Reads ``commercial_on_off_dc_isgs.csv`` from the twelve final SRPC Regional
Energy Account archives (``data/source/REA data``, gitignored; the members are
located with the REA pipeline's inventory,
``outputs/rea_fy2025_26/source_inventory.csv``) and writes:

``data/model_inputs/central_station_declared_capacity_FY2025_26.csv``
    Hourly mean declared capacity (MW, ex-bus) of each station: on-bar
    (units running) plus off-bar (available units shut down), averaged over
    the four 15-minute blocks of the hour.

``data/model_inputs/central_station_units.csv``
    The model coal units of each station and their rating.

``data/model_inputs/central_station_tn_entitlement_FY2025_26.csv``
    Tamil Nadu's share of each station: its entitlement
    (``commercial_ent_tamilnadu.csv``) over the station's declared capacity,
    both summed over the year. The share follows the Ministry of Power's
    allocation and is near constant through the year. The model build sizes
    the station's Tamil Nadu units at this share of their rating.

``data/model_inputs/nuclear_declared_capacity_FY2025_26.csv``
    The same hourly declared capacity for the three nuclear stations:
    Kudankulam unit 1 (``kknpp``) and unit 2 (``kknppU2``), each a station of
    its own in the accounts, and MAPS (``maps``, two units). Validation data
    only (``scripts/validate_nuclear_availability.py``): the model's nuclear
    availability comes from the outage record.

``data/model_inputs/nuclear_station_units.csv``
    The model's Tamil Nadu nuclear units of each station, their physical
    rating and the station's REA export reservation generator, for the same
    validation. Unlike the coal stations, the nuclear units are sized at their
    rating less the largest scheduled export, and the exports are a fixed
    schedule.

Declared capacity is what a central station tells the regional load dispatch
centre it can deliver ex-bus in each block, given its units' outages, partial
deratings and fuel; it is the basis of the station's capacity charge (CERC
Tariff Regulations 2024, Reg. 3(59)). The seven stations are 5,890 MW of the
model's coal fleet: NTECL Vallur, NTPL Tuticorin, NLC NNTPS, NLC TPS-II Stage I
and Stage II, NLC TPS-I Expansion and NLC TPS-II Expansion.

    python scripts/prepare_declared_capacity.py [--source-dir "data/source/REA data"] [--inventory <source_inventory.csv>]
"""

from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "data" / "source" / "REA data"
INVENTORY = ROOT / "outputs" / "rea_fy2025_26" / "source_inventory.csv"
DECLARED_OUTPUT = ROOT / "data" / "model_inputs" / "central_station_declared_capacity_FY2025_26.csv"
UNITS_OUTPUT = ROOT / "data" / "model_inputs" / "central_station_units.csv"
ENTITLEMENT_OUTPUT = ROOT / "data" / "model_inputs" / "central_station_tn_entitlement_FY2025_26.csv"
ENTITLEMENT_FILE = "commercial_ent_tamilnadu.csv"
MODEL_DIR = ROOT / "model"
DC_FILE = "commercial_on_off_dc_isgs.csv"
HOURS = pd.date_range("2025-04-01", "2026-03-31 23:00", freq="h")

# REA station code -> model components (all units of a station are identical).
STATIONS = {
    "vallur": ["vallur_tpp__unit_01", "vallur_tpp__unit_02", "vallur_tpp__unit_03"],
    "ntpl": ["tuticorin_joint_venture__unit_01", "tuticorin_joint_venture__unit_02"],
    "nntpp": ["neyveli_new_tpp_neyveli_extension__unit_01", "neyveli_new_tpp_neyveli_extension__unit_02"],
    "nlc21": ["neyveli_tps_ii__unit_01", "neyveli_tps_ii__unit_02", "neyveli_tps_ii__unit_03"],
    "nlc22": [
        "neyveli_tps_ii__unit_04", "neyveli_tps_ii__unit_05",
        "neyveli_tps_ii__unit_06", "neyveli_tps_ii__unit_07",
    ],
    "nlcexp": ["neyveli_ext_tps_i__unit_01", "neyveli_ext_tps_i__unit_02"],
    "nlc2exp": ["neyveli_ext_tps_ii__unit_01", "neyveli_ext_tps_ii__unit_02"],
}
STATION_NAMES = {
    "vallur": "NTECL Vallur", "ntpl": "NTPL Tuticorin", "nntpp": "NLC New Neyveli TPS (NNTPS)",
    "nlc21": "NLC TPS-II Stage I", "nlc22": "NLC TPS-II Stage II",
    "nlcexp": "NLC TPS-I Expansion", "nlc2exp": "NLC TPS-II Expansion",
}
NUCLEAR_DECLARED_OUTPUT = ROOT / "data" / "model_inputs" / "nuclear_declared_capacity_FY2025_26.csv"
NUCLEAR_UNITS_OUTPUT = ROOT / "data" / "model_inputs" / "nuclear_station_units.csv"
# REA station code -> model Tamil Nadu units; Kudankulam's units are separate stations.
NUCLEAR_STATIONS = {
    "kknpp": ["kudankulam_atomic_power_project__unit_01"],
    "kknppU2": ["kudankulam_atomic_power_project__unit_02"],
    "maps": ["madras_atomic_power_station__unit_01", "madras_atomic_power_station__unit_02"],
}
NUCLEAR_NAMES = {
    "kknpp": "Kudankulam unit 1", "kknppU2": "Kudankulam unit 2", "maps": "Madras Atomic Power Station",
}
# The REA export reservation (fixed schedule to other states) of each station.
NUCLEAR_EXPORTS = {
    "kknpp": "rea_export_reservation__kudankulam_nuclear_power_project_i",
    "kknppU2": "rea_export_reservation__kudankulam_nuclear_power_project_ii",
    "maps": "rea_export_reservation__madras_atomic_power_station",
}


def read_archive_member(source_dir: Path, virtual_path: str, cache: dict) -> bytes:
    """Read a file inside nested zip archives (``outer.zip!inner.zip!file``)."""
    parts = virtual_path.split("!")
    if parts[0] not in cache:
        cache[parts[0]] = zipfile.ZipFile(source_dir / parts[0])
    archive = cache[parts[0]]
    for depth, part in enumerate(parts[1:-1], start=1):
        key = "!".join(parts[: depth + 1])
        if key not in cache:
            cache[key] = zipfile.ZipFile(io.BytesIO(archive.read(part)))
        archive = cache[key]
    return archive.read(parts[-1])


def read_declared_capacity(
    source_dir: Path = SOURCE_DIR, inventory: Path = INVENTORY, stations: dict | None = None
) -> pd.DataFrame:
    """Hourly mean declared capacity (on-bar + off-bar, MW) per station."""
    stations = STATIONS if stations is None else stations
    listing = pd.read_csv(inventory)
    members = listing[(listing.filename == DC_FILE) & ~listing.is_provisional].sort_values("date_start")
    if len(members) != 24:
        raise ValueError(f"Expected 24 final half-month {DC_FILE} members, found {len(members)}")
    cache: dict = {}
    parts = []
    for member in members.itertuples():
        frame = pd.read_csv(io.BytesIO(read_archive_member(source_dir, member.virtual_path, cache)))
        stamp = pd.to_datetime(frame["date"]) + pd.to_timedelta(frame["time"].astype(str))
        columns = {}
        for code in stations:
            missing = [f"{code}_{k}" for k in ("on", "off") if f"{code}_{k}" not in frame]
            if missing:
                raise ValueError(f"{member.virtual_path}: missing {missing}")
            on = pd.to_numeric(frame[f"{code}_on"], errors="raise")
            off = pd.to_numeric(frame[f"{code}_off"], errors="raise")
            columns[code] = (on + off).to_numpy()
        parts.append(pd.DataFrame(columns, index=stamp).resample("h").mean())
    declared = pd.concat(parts).sort_index()
    if declared.index.duplicated().any():
        raise ValueError("Overlapping half-month files")
    declared = declared.reindex(HOURS)
    if declared.isna().any().any():
        raise ValueError(f"Hours without declared capacity: {int(declared.isna().any(axis=1).sum())}")
    declared.index.name = "snapshot"
    return declared


def read_tn_entitlement(source_dir: Path = SOURCE_DIR, inventory: Path = INVENTORY) -> pd.DataFrame:
    """Hourly mean entitlement of Tamil Nadu (MW, ex-bus) per station."""
    listing = pd.read_csv(inventory)
    members = listing[(listing.filename == ENTITLEMENT_FILE) & ~listing.is_provisional].sort_values("date_start")
    if len(members) != 24:
        raise ValueError(f"Expected 24 final half-month {ENTITLEMENT_FILE} members, found {len(members)}")
    cache: dict = {}
    parts = []
    for member in members.itertuples():
        frame = pd.read_csv(io.BytesIO(read_archive_member(source_dir, member.virtual_path, cache)))
        time = frame["time"].astype(str)
        if time.str.contains(":").all():
            stamp = pd.to_datetime(frame["date"]) + pd.to_timedelta(time)
        else:
            stamp = pd.to_datetime(frame["date"]) + pd.to_timedelta((pd.to_numeric(time) - 1) * 15, unit="min")
        missing = [code for code in STATIONS if code not in frame]
        if missing:
            raise ValueError(f"{member.virtual_path}: missing {missing}")
        values = {code: pd.to_numeric(frame[code], errors="raise").to_numpy() for code in STATIONS}
        parts.append(pd.DataFrame(values, index=pd.DatetimeIndex(stamp)).resample("h").mean())
    entitlement = pd.concat(parts).sort_index()
    if entitlement.index.duplicated().any():
        raise ValueError("Overlapping half-month files")
    entitlement = entitlement.reindex(HOURS)
    if entitlement.isna().any().any():
        raise ValueError(f"Hours without entitlement: {int(entitlement.isna().any(axis=1).sum())}")
    entitlement.index.name = "snapshot"
    return entitlement


def tn_entitlement_shares(entitlement: pd.DataFrame, declared: pd.DataFrame) -> pd.DataFrame:
    """Tamil Nadu's annual share of each station's declared capacity."""
    table = pd.DataFrame({
        "station": list(STATIONS),
        "station_name": [STATION_NAMES[code] for code in STATIONS],
        "tn_entitlement_gwh": [float(entitlement[code].sum()) / 1_000.0 for code in STATIONS],
        "declared_gwh": [float(declared[code].sum()) / 1_000.0 for code in STATIONS],
    })
    table["tn_share"] = table.tn_entitlement_gwh / table.declared_gwh
    if not table.tn_share.between(0.0, 1.0).all():
        raise ValueError(f"Tamil Nadu entitlement share outside 0..1: {table.set_index('station').tn_share.to_dict()}")
    return table


def station_units(
    model_dir: Path = MODEL_DIR, stations: dict | None = None, names: dict | None = None,
    exports: dict | None = None,
) -> pd.DataFrame:
    """Model units of each station with their physical rating (and export reservation)."""
    stations = STATIONS if stations is None else stations
    names = STATION_NAMES if names is None else names
    metadata = pd.read_csv(model_dir / "component_metadata.csv").set_index("component_id")
    rows = []
    for code, components in stations.items():
        missing = [c for c in components if c not in metadata.index]
        if exports is not None and exports[code] not in metadata.index:
            missing.append(exports[code])
        if missing:
            raise ValueError(f"Station {code}: units missing from the model: {missing}")
        for component in components:
            row = {
                "station": code,
                "station_name": names[code],
                "component": component,
                "unit_rating_mw": float(metadata.loc[component, "capacity_mw"]),
            }
            if exports is not None:
                row["export_reservation"] = exports[code]
            rows.append(row)
    table = pd.DataFrame(rows)
    sizes = table.groupby("station").unit_rating_mw.nunique()
    if (sizes > 1).any():
        raise ValueError(f"Stations with units of different ratings: {list(sizes.index[sizes > 1])}")
    return table


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source-dir", type=Path, default=SOURCE_DIR)
    parser.add_argument("--inventory", type=Path, default=INVENTORY, help="REA source inventory CSV")
    args = parser.parse_args(argv)
    declared = read_declared_capacity(args.source_dir, args.inventory)
    units = station_units()
    rating = units.groupby("station").unit_rating_mw.sum()
    above = declared.gt(rating[declared.columns]).sum()
    if above.any():
        raise ValueError(f"Declared capacity above the station rating in hours: {above[above > 0].to_dict()}")
    DECLARED_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    declared.to_csv(DECLARED_OUTPUT, float_format="%.2f")
    units.to_csv(UNITS_OUTPUT, index=False)
    shares = tn_entitlement_shares(read_tn_entitlement(args.source_dir, args.inventory), declared)
    shares.to_csv(ENTITLEMENT_OUTPUT, index=False, float_format="%.4f")
    summary = pd.DataFrame({"rating_mw": rating, "mean_declared_mw": declared.mean().round(0)})
    summary["mean_share"] = (summary.mean_declared_mw / summary.rating_mw).round(3)
    summary["tn_share"] = shares.set_index("station").tn_share.round(3)
    print(
        f"Wrote {DECLARED_OUTPUT.relative_to(ROOT)} ({len(declared)} hours), {UNITS_OUTPUT.relative_to(ROOT)} "
        f"and {ENTITLEMENT_OUTPUT.relative_to(ROOT)}"
    )
    print(summary.to_string())

    nuclear = read_declared_capacity(args.source_dir, args.inventory, NUCLEAR_STATIONS)
    nuclear_units = station_units(stations=NUCLEAR_STATIONS, names=NUCLEAR_NAMES, exports=NUCLEAR_EXPORTS)
    nuclear_rating = nuclear_units.groupby("station").unit_rating_mw.sum()
    above = nuclear.gt(nuclear_rating[nuclear.columns]).sum()
    if above.any():
        raise ValueError(f"Nuclear declared capacity above the station rating in hours: {above[above > 0].to_dict()}")
    nuclear.to_csv(NUCLEAR_DECLARED_OUTPUT, float_format="%.2f")
    nuclear_units.to_csv(NUCLEAR_UNITS_OUTPUT, index=False)
    summary = pd.DataFrame({
        "rating_mw": nuclear_rating, "mean_declared_mw": nuclear.mean().round(0),
        "declared_gwh": (nuclear.sum() / 1_000.0).round(0), "hours_at_zero": (nuclear <= 0).sum(),
    })
    print(f"Wrote {NUCLEAR_DECLARED_OUTPUT.relative_to(ROOT)} and {NUCLEAR_UNITS_OUTPUT.relative_to(ROOT)}")
    print(summary.to_string())


if __name__ == "__main__":
    main()
