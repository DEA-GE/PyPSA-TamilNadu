"""Monthly energy of the central coal stations in Tamil Nadu by use, FY2025-26, from the SRPC Regional Energy Accounts.

Reads the final half-month members of the twelve REA archives (``data/source/REA
data``, gitignored; located with the REA pipeline's inventory,
``outputs/rea_fy2025_26/source_inventory.csv``, as in
``scripts/prepare_declared_capacity.py``) and writes

``data/model_inputs/central_station_rea_energy_FY2025_26.csv``
    One row per month, station and measure, energy in GWh (ex-bus):

    - ``declared``: declared capacity (``commercial_sch_isgs.csv``, ``<code>_dc``);
    - ``schedule``: the station's total schedule (``<code>_sch``);
    - ``actual``: metered ex-bus output (``commercial_actual.csv``,
      ``<code>_act``; these columns are MWh per 15-minute block, not MW: their
      annual sum matches the schedule within 1.5%);
    - ``mine_supply``: metered supply to the NLC lignite mines, MWh per block:
      for Neyveli TPS II (station ``nlc2``, Stage I and II together) the
      ``mines_act`` column of ``commercial_actual.csv`` (all year; it equals
      the sum of the two stages' columns in the mines file to 1e-6), for
      NNTPS the ``nntppmines_act`` column of
      ``commercial_actual_nlcmines.csv``, which the accounts carry from July
      2025 only (no rows for April to June);
    - ``schedule_<beneficiary>``: the station's schedule to each beneficiary
      (the station column of ``commercial_sch_<beneficiary>.csv``), for the
      beneficiaries with any energy.

The file is the basis of two model inputs: the auxiliary consumption of the
NLC lignite stations in ``scripts/prepare_coal_outages.py`` (CEA gross
generation less ex-bus output and mine supply) and the must-run shares in
``outages.must_run_share`` (Tamil Nadu's schedule over its entitlement, both
printed by this script).

    python scripts/prepare_central_station_energy.py [--source-dir "data/source/REA data"] [--inventory <source_inventory.csv>]
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path

import pandas as pd

from prepare_declared_capacity import INVENTORY, SOURCE_DIR, STATIONS, read_archive_member

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "model_inputs" / "central_station_rea_energy_FY2025_26.csv"
ENTITLEMENT = ROOT / "data" / "model_inputs" / "central_station_tn_entitlement_FY2025_26.csv"
BENEFICIARIES = (
    "andhrapradesh", "bihar", "goa", "hvdc", "jk", "karnataka", "kerala", "ndmc", "orrissa", "pondichery",
    "pughvdc", "punjab", "rajasthan", "tamilnadu", "telangana", "trshvdc", "uttarakhand", "uttarpradesh",
)
# Files that must cover every half-month; the other beneficiaries' files and
# the mines file are missing in some (Bihar's in two, the mines file in six).
COMPLETE_FILES = {"commercial_sch_isgs.csv", "commercial_actual.csv", "commercial_sch_tamilnadu.csv"}
BLOCK_HOURS = 0.25


def _columns(filename: str) -> tuple[dict[str, tuple[str, str]], float]:
    """Source column -> (station, measure) of a REA file, and the factor from a block value to MWh."""
    if filename == "commercial_sch_isgs.csv":
        columns = {f"{code}_{kind}": (code, measure) for code in STATIONS
                   for kind, measure in (("dc", "declared"), ("sch", "schedule"))}
        return columns, BLOCK_HOURS
    if filename == "commercial_actual.csv":
        return {**{f"{code}_act": (code, "actual") for code in STATIONS}, "mines_act": ("nlc2", "mine_supply")}, 1.0
    if filename == "commercial_actual_nlcmines.csv":
        return {"nntppmines_act": ("nntpp", "mine_supply")}, 1.0
    beneficiary = filename[len("commercial_sch_"):-len(".csv")]
    return {code: (code, f"schedule_{beneficiary}") for code in STATIONS}, BLOCK_HOURS


def read_station_energy(source_dir: Path = SOURCE_DIR, inventory: Path = INVENTORY) -> pd.DataFrame:
    """Monthly energy (GWh) per station and measure."""
    files = ["commercial_sch_isgs.csv", "commercial_actual.csv", "commercial_actual_nlcmines.csv",
             *[f"commercial_sch_{name}.csv" for name in BENEFICIARIES]]
    listing = pd.read_csv(inventory)
    cache: dict = {}
    parts = []
    for filename in files:
        # Some archives hold a whole-month copy next to the half-month files;
        # rows are de-duplicated by their 15-minute block.
        members = listing[(listing.filename == filename) & ~listing.is_provisional].sort_values("date_start")
        if filename in COMPLETE_FILES and members.date_start.nunique() != 24:
            raise ValueError(f"Expected 24 final half-month {filename} members, found {members.date_start.nunique()}")
        columns, factor = _columns(filename)
        frames = []
        for member in members.itertuples():
            frame = pd.read_csv(io.BytesIO(read_archive_member(source_dir, member.virtual_path, cache)))
            frame.columns = [str(column).strip() for column in frame.columns]
            missing = [column for column in columns if column not in frame]
            if missing:
                raise ValueError(f"{member.virtual_path}: missing {missing}")
            frames.append(frame[["date", "time", *columns]])
        frame = pd.concat(frames).drop_duplicates(["date", "time"])
        month = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m")
        values = frame[list(columns)].apply(pd.to_numeric, errors="raise") * factor
        values.columns = pd.MultiIndex.from_tuples(columns.values(), names=["station", "measure"])
        parts.append(values.groupby(month.to_numpy()).sum().stack(["station", "measure"], future_stack=True))
    energy = pd.concat(parts).groupby(level=[0, 1, 2]).sum() / 1_000.0
    energy.index.names = ["month", "station", "measure"]
    energy = energy.rename("gwh").reset_index()
    used = energy.groupby(["station", "measure"]).gwh.transform(lambda values: values.abs().sum()) > 0
    energy = energy[used | ~energy.measure.str.startswith("schedule_")]
    if energy.month.nunique() != 12:
        raise ValueError(f"Expected 12 months, found {sorted(energy.month.unique())}")
    return energy.sort_values(["station", "measure", "month"]).reset_index(drop=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source-dir", type=Path, default=SOURCE_DIR)
    parser.add_argument("--inventory", type=Path, default=INVENTORY, help="REA source inventory CSV")
    args = parser.parse_args(argv)
    energy = read_station_energy(args.source_dir, args.inventory)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    energy.to_csv(OUTPUT, index=False, float_format="%.4f")
    year = energy.pivot_table(index="station", columns="measure", values="gwh", aggfunc="sum").fillna(0.0)
    entitlement = pd.read_csv(ENTITLEMENT).set_index("station").tn_entitlement_gwh
    year["tn_schedule_over_entitlement"] = year.schedule_tamilnadu / entitlement.reindex(year.index)
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(energy)} rows). FY2025-26, GWh:")
    print(year.round(3).T.to_string())


if __name__ == "__main__":
    main()
