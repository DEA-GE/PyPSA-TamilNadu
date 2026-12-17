"""Size a scenario's optimised capacities on its rolling operation model.

    python scripts/workflow/size_capacities_rolling.py <scenario.yaml> <summary.yaml> <capacities.csv> \
        --work-dir DIR [--set key=value ...] [--radius MW] [--max-iterations N] [--start CSV] [--zero-run YAML]

Runs the scenario repeatedly with the optimised sites fixed
(``technologies.fixed_capacities``) and moves the capacities by the
trust-region cutting-plane method of scripts/rolling_sizing.py. Each run is
the scenario's rolling operation, or with ``--set run.mode=annual`` the
perfect-foresight annual LP. Each run goes to <work-dir>/run_<k>/; a run
already there with the same capacities is reused, so a stopped sizing
resumes. <work-dir>/sizing_history.csv records the steps. The
capacities found are written in the ``technologies.fixed_capacities`` format;
the summary YAML records the method, the runs and the result.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import highspy  # noqa: F401  before pandas (TZ-HiGHS on Windows)
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from results_analysis.loaders import load_analysis_run  # noqa: E402
from rolling_sizing import Evaluation, SizingSite, period_operating_cost, site_values, size_capacities  # noqa: E402
from run_config import load_run_config  # noqa: E402
from scenario_technologies import (  # noqa: E402
    FIXED_CAPACITY_COLUMNS,
    TECHNOLOGY_COMPONENT,
    load_parameters,
    parse_sites,
    parse_totals,
    read_fixed_capacities,
)


def _sites(config: dict) -> tuple[list[SizingSite], list]:
    section = config["technologies"]
    parameters = load_parameters(section)
    sites = []
    for site in parse_sites(section):
        if not site.optimise:
            continue
        sites.append(
            SizingSite(
                technology=site.technology,
                site=site.name,
                component=TECHNOLOGY_COMPONENT[site.technology],
                name=site.component_name,
                bus=site.bus,
                capital_cost=float(parameters[site.technology].get("capital_cost") or 0.0),
                lower=site.min_mw,
                upper=site.max_mw,
                parameters=dict(parameters[site.technology]),
                connection_kv=site.connection_kv,
            )
        )
    totals = []
    for technology, bounds in parse_totals(section).items():
        mask = np.array([site.technology == technology for site in sites])
        if mask.any():
            totals.append((mask, float(bounds.get("min_mw", 0.0)), float(bounds.get("max_mw", np.inf))))
    return sites, totals


def _write_capacities(sites: list[SizingSite], capacity: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [{"technology": s.technology, "site": s.site, "bus": s.bus, "capacity_mw": float(c)} for s, c in zip(sites, capacity)],
        columns=FIXED_CAPACITY_COLUMNS,
    ).to_csv(path, index=False)


def _trial_mode(scenario: Path, overrides: list[str]) -> str:
    """run.mode of the sizing runs: the last run.mode override, else the scenario's."""
    for item in reversed(overrides):
        key, _, value = item.partition("=")
        if key.strip() == "run.mode":
            return value.strip()
    return str((yaml.safe_load(scenario.read_text(encoding="utf-8")).get("run") or {}).get("mode", "rolling"))


def _run_mode(summary: Path) -> str:
    """run.mode recorded in a run summary's output folder."""
    output = Path(yaml.safe_load(summary.read_text(encoding="utf-8"))["output_dir"])
    return str(yaml.safe_load((output / "run_config.yaml").read_text(encoding="utf-8"))["run"]["mode"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenario", type=Path)
    parser.add_argument("summary", type=Path)
    parser.add_argument("capacities", type=Path)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--radius", type=float, default=500.0, help="initial trust-region half-width, MW")
    parser.add_argument("--max-iterations", type=int, default=15, help="most rolling runs, the first included")
    parser.add_argument("--tolerance", type=float, default=1e-5, help="stop when the predicted saving is below this share of the total cost")
    parser.add_argument("--start", type=Path, help="capacities to start from (fixed_capacities format); default zero")
    parser.add_argument("--zero-run", type=Path, help="run summary of the same scenario without the optimised sites "
                        "(e.g. the baseline operation): the first point, at zero capacity, instead of a new run")
    args = parser.parse_args(argv)

    # Optimised sites are valid only in annual mode; the mode is set here only
    # to read them. Every run below has them fixed, in the scenario's own mode.
    config = load_run_config(args.scenario, [*args.overrides, "run.mode=annual", "formulation.unit_commitment=none"])
    sites, totals = _sites(config)
    if not sites:
        raise ValueError(f"{args.scenario} has no optimised sites")
    start = None
    if args.start:
        fixed = read_fixed_capacities(args.start)
        start = np.array([fixed.get((s.technology, s.site), 0.0) for s in sites])
    mode = _trial_mode(args.scenario, args.overrides)
    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    def load(summary: Path, capacity: np.ndarray) -> Evaluation:
        output = Path(yaml.safe_load(summary.read_text(encoding="utf-8"))["output_dir"])
        network = load_analysis_run(output).network  # the weekly checkpoints stitched (and saved)
        return Evaluation(np.asarray(capacity, dtype=float), period_operating_cost(network),
                          site_values(network, sites).reindex(columns=[s.name for s in sites]))

    def evaluate(capacity: np.ndarray, iteration: int) -> Evaluation:
        run_dir = work / f"run_{iteration:02d}"
        fixed = run_dir / "fixed_capacities.csv"
        summary = run_dir / "run.yaml"
        previous = fixed.read_text(encoding="utf-8") if fixed.exists() and summary.exists() else None
        _write_capacities(sites, capacity, fixed)
        if previous is not None and previous == fixed.read_text(encoding="utf-8"):
            print(f"[sizing] run {iteration}: reusing {summary}", flush=True)
            return load(summary, capacity)
        summary.unlink(missing_ok=True)
        command = [sys.executable, str(ROOT / "scripts" / "run_model.py"), str(args.scenario), "--summary", str(summary)]
        for item in [*args.overrides, f"technologies.fixed_capacities={fixed.as_posix()}",
                     f"paths.results_root={run_dir.as_posix()}", f"run.name=sizing_{iteration:02d}",
                     "analysis.enabled=false"]:
            command += ["--set", item]
        print(f"[sizing] run {iteration}: " + ", ".join(f"{s.site} {c:,.0f}" for s, c in zip(sites, capacity)), flush=True)
        subprocess.run(command, check=True, cwd=ROOT)
        return load(summary, capacity)

    first = None
    if args.zero_run and (start is None or not np.any(start)):
        zero_mode = _run_mode(args.zero_run)
        if zero_mode != mode:
            raise ValueError(f"the zero run {args.zero_run} is a {zero_mode} run, the sizing runs are {mode}")
        print(f"[sizing] run 0: zero capacity, from {args.zero_run}", flush=True)
        first = load(args.zero_run, np.zeros(len(sites)))
    result = size_capacities(
        evaluate, sites, start=start, first=first, radius=args.radius, max_iterations=args.max_iterations,
        tolerance=args.tolerance, totals=totals, report=lambda text: print(f"[sizing] {text}", flush=True),
    )
    result.history.to_csv(work / "sizing_history.csv", index=False)
    _write_capacities(sites, result.capacity, args.capacities)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(
        yaml.safe_dump(
            {
                "status": "completed",
                "method": f"cutting planes on {mode} runs (scripts/rolling_sizing.py)",
                "converged": bool(result.converged),
                "reason": result.reason,
                "runs": len(result.evaluations) - (first is not None),
                "zero_run": str(args.zero_run) if first is not None else None,
                "total_cost": float(result.total_cost),
                "minutes": round((time.perf_counter() - started) / 60.0, 1),
                "capacities_mw": {s.site: float(c) for s, c in zip(sites, result.capacity)},
                "output_dir": str(work),
                "history": str(work / "sizing_history.csv"),
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
