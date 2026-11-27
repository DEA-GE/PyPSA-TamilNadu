"""Model transformer loading against SRLDC's recorded N-1 violations, by area and month.

    python scripts/compare_ict_n_minus_1.py <run directory> [<run directory> ...]

For a run with ``grid.two_level`` on, each Tamil Nadu area has one
transformer branch (``<area> ICT 400/230+110 kV``) usable up to its N-1 secure
rating. The model share of hours at that limit is compared with SRLDC's
quarterly record of the share of time each substation's transformers were
loaded beyond N-1 (``data/source/srldc_quarterly_reports_fy2025_26/
ict_n_minus_1_violations_fy2025_26.csv``, from
``prepare_srldc_ict_constraints.py``). For an area, the observed figure is the
highest of its substations.

The two measure different things. The model never exceeds its limit: hours at
the limit are hours in which the network wanted more transfer than N-1 allows.
The record counts the time the real loading was above N-1. Where the record
shows frequent violations, the real grid is operated beyond N-1 at that
substation, and the model's N-1 limit is stricter than practice there.

Writes ``ict_n_minus_1_comparison.csv`` into each run directory.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd
import pypsa

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "data" / "source" / "srldc_quarterly_reports_fy2025_26" / "ict_n_minus_1_violations_fy2025_26.csv"
SUFFIX = " ICT 400/230+110 kV"
AT_LIMIT = 0.999  # share of the limit counted as "at the limit"


def solved_network(run_dir: Path) -> pypsa.Network:
    for name in ("solved_network.nc", "stitched_network.nc"):
        if (run_dir / name).exists():
            return pypsa.Network(run_dir / name)
    raise FileNotFoundError(f"No solved_network.nc or stitched_network.nc in {run_dir}")


def model_at_limit(network: pypsa.Network) -> pd.DataFrame:
    """Per area and month: share of hours (%) at the N-1 limit and mean loading (% of the limit)."""
    names = network.lines.index[network.lines.index.str.endswith(SUFFIX)]
    if names.empty:
        raise ValueError("The network has no transformer branches (run without grid.two_level)")
    limit = network.get_switchable_as_dense("Line", "s_max_pu")[names] * network.lines.loc[names, "s_nom"]
    flow = network.lines_t.p0[names].abs()
    month = flow.index.to_period("M").astype(str)
    at = (flow >= limit * AT_LIMIT).groupby(month).mean() * 100
    loading = (flow / limit).groupby(month).mean() * 100
    frame = pd.concat({"model_at_limit_pct": at.stack(), "model_mean_loading_pct": loading.stack()}, axis=1)
    frame.index.names = ["month", "line"]
    frame = frame.reset_index()
    frame["area"] = frame.line.str[: -len(SUFFIX)]
    return frame.drop(columns="line")


def observed(record: pd.DataFrame) -> pd.DataFrame:
    """Per area and month: the highest share of time (%) any of its substations violated N-1."""
    tn = record[record.area.notna()]
    worst = tn.sort_values("violated_pct").groupby(["area", "month"]).last()
    return worst.rename(columns={"violated_pct": "observed_violated_pct", "bus": "worst_substation"})[
        ["observed_violated_pct", "worst_substation"]].reset_index()


def compare(network: pypsa.Network, record: pd.DataFrame) -> pd.DataFrame:
    model = model_at_limit(network)
    table = model.merge(observed(record), on=["area", "month"], how="left")
    table["observed_violated_pct"] = table.observed_violated_pct.fillna(0.0)
    return table[["area", "month", "model_at_limit_pct", "observed_violated_pct", "worst_substation",
                  "model_mean_loading_pct"]].sort_values(["area", "month"]).reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    logging.getLogger("pypsa").setLevel(logging.WARNING)
    record = pd.read_csv(RECORD)
    for run_dir in args.runs:
        table = compare(solved_network(run_dir), record)
        table.to_csv(run_dir / "ict_n_minus_1_comparison.csv", index=False)
        print(f"== {run_dir.name}")
        pivot = table.pivot_table(index="area", columns="month", values=["model_at_limit_pct", "observed_violated_pct"])
        for value, label in (("model_at_limit_pct", "model: % of hours at the N-1 limit"),
                             ("observed_violated_pct", "SRLDC: % of time N-1 violated (worst substation)")):
            print(label)
            print(pivot[value].round(0).astype(int).to_string())


if __name__ == "__main__":
    main()
