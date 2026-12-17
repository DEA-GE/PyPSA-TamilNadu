"""Scenario workflow for the Tamil Nadu nine-balancing-area model.

Every config in config/scenarios/ is a scenario (see config/workflow.yaml).
Each runs on top of the operation scenario of config/workflow.yaml
(operation: tn_practice or cost_optimal, config/operation/), which sets how
plants and trades are dispatched; results go to <results_dir>/<operation>/:

    snakemake --cores 8                                      all scenarios
    snakemake --cores 8 --config scenarios=[baseline,battery]
    snakemake --cores 8 -n                                   show what would run
    snakemake --cores 8 --config operation=cost_optimal      on the other operation scenario

For each scenario:

0. maintenance_schedule (only with outages.planned: optimise): PyPSA chooses
   the coal units' maintenance dates once, on the base network without the
   scenario's technologies, and saves them to
   <results_dir>/<scenario>/maintenance_schedule.csv; both runs below use it;
1. capacity_expansion (only if a site has capacity_mw: optimise): chooses
   those capacities and saves them to
   <results_dir>/<scenario>/optimised_capacities.csv; with
   capacity_expansion.method: annual_lp one annual LP without unit
   commitment, with method: rolling repeated runs with the capacities fixed
   (cutting planes, scripts/rolling_sizing.py; runs in
   <results_dir>/<scenario>/sizing/), each the annual perfect-foresight LP
   (rolling.trials: annual) or the scenario's rolling operation run;
2. operation: the scenario's own run (mode, unit commitment, ...), with the
   optimised capacities fixed, writes its results and report under
   <results_dir>/<scenario>/;
3. compare: headline tables of all scenarios side by side in
   <results_dir>/comparison/;
4. effects: for every scenario other than the baseline, what its added
   technologies change against the baseline (displacement, costs, CO2,
   congestion), in <results_dir>/effects/<scenario>/effects_report.html.

The base network is model/ as built by scripts/build_9ba_model.py; rebuild it
there when its inputs change. Each run records where it wrote its results in
<results_dir>/<scenario>/<stage>.yaml.
"""

import subprocess
import sys
from pathlib import Path

import yaml

configfile: "config/workflow.yaml"

ROOT = Path(workflow.basedir)
sys.path.insert(0, str(ROOT / "scripts"))

from scenario_technologies import has_optimised_sites, load_parameters  # noqa: E402

SCENARIO_DIR = Path(config["scenario_dir"])
# Operation scenario every scenario runs on (config/operation/<name>.yaml).
OPERATION = config.get("operation") or None
RESULTS = Path(config["results_dir"]) / OPERATION if OPERATION else Path(config["results_dir"])
OPERATION_OVERRIDES = [f"run.operation={OPERATION}"] if OPERATION else []
OVERRIDES = list(config.get("overrides") or [])
EXPANSION = config.get("capacity_expansion") or {}
THREADS = int(config.get("threads_per_run", 8))
BASELINE = str(config.get("baseline_scenario", "baseline"))


def _scenario_names():
    available = sorted(
        path.stem for path in SCENARIO_DIR.glob("*.yaml") if not path.name.startswith("_")
    )
    requested = config.get("scenarios") or available
    if isinstance(requested, str):
        requested = [requested]
    missing = sorted(set(requested) - set(available))
    if missing:
        raise ValueError(f"No scenario config for {missing} in {SCENARIO_DIR}; available: {available}")
    return list(requested)


SCENARIOS = _scenario_names()
# Scenarios compared with the baseline (only when the baseline runs too).
EFFECT_SCENARIOS = [name for name in SCENARIOS if name != BASELINE] if BASELINE in SCENARIOS else []


def _scenario_file(name):
    return SCENARIO_DIR / f"{name}.yaml"


def _section(name, section):
    """One section of the scenario's config on top of the operation scenario and the defaults."""
    raw = yaml.safe_load(_scenario_file(name).read_text(encoding="utf-8")) or {}
    defaults = yaml.safe_load((ROOT / "config" / "defaults.yaml").read_text(encoding="utf-8"))
    operation = {}
    if OPERATION:
        path = ROOT / "config" / "operation" / f"{OPERATION}.yaml"
        operation = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {**defaults[section], **(operation.get(section) or {}), **(raw.get(section) or {})}


def _technologies(name):
    """The scenario's technologies section on top of the defaults."""
    return _section(name, "technologies")


def optimises(name):
    return has_optimised_sites(_technologies(name))


def _outages(name):
    """The scenario's outages section on top of the operation scenario and the defaults."""
    return _section(name, "outages")


def schedules_maintenance(name):
    """Whether the scenario's maintenance dates come from a shared PyPSA schedule."""
    outages = _outages(name)
    return bool(outages["enabled"]) and outages["planned"] == "optimise" and not outages.get("maintenance_schedule")


def _schedule(name):
    return RESULTS / name / "maintenance_schedule.csv"


def _schedule_input(wildcards):
    return [_schedule(wildcards.scenario)] if schedules_maintenance(wildcards.scenario) else []


def _schedule_override(name):
    return [f"outages.maintenance_schedule={_schedule(name).as_posix()}"] if schedules_maintenance(name) else []


def scenario_inputs(wildcards):
    """Files a scenario's runs depend on, so edits trigger a rerun."""
    technologies = _technologies(wildcards.scenario)
    files = [_scenario_file(wildcards.scenario), "config/defaults.yaml"]
    if OPERATION:
        files.append(f"config/operation/{OPERATION}.yaml")
    if technologies.get("data"):
        files.append(technologies["data"])
    profiles = (load_parameters(technologies).get("offshore_wind") or {}).get("profiles")
    if profiles and Path(profiles).exists():
        files.append(profiles)
    outages = _outages(wildcards.scenario)
    if outages["enabled"]:
        files += [outages["record"], outages["auxiliary"], outages["capability"]]
        if outages["central_availability"] == "declared":
            files += [outages["declared_capacity"], outages["declared_units"]]
    files += sorted(str(path) for path in Path("model").glob("*.csv"))
    return files


def run_model(scenario_file, overrides, summary):
    command = [sys.executable, "scripts/run_model.py", str(scenario_file), "--summary", str(summary)]
    for item in overrides:
        command += ["--set", item]
    subprocess.run(command, check=True)


rule all:
    input:
        expand(str(RESULTS / "{scenario}" / "operation.yaml"), scenario=SCENARIOS),
        RESULTS / "comparison" / "system_metrics.csv",
        expand(str(RESULTS / "effects" / "{scenario}" / "effects_report.html"), scenario=EFFECT_SCENARIOS),


rule maintenance_schedule:
    input:
        scenario_inputs,
    output:
        RESULTS / "{scenario}" / "maintenance_schedule.csv",
    threads: THREADS
    run:
        subprocess.run(
            [
                sys.executable, "scripts/schedule_maintenance.py",
                str(_scenario_file(wildcards.scenario)), str(output[0]), "--threads", str(threads),
                *[argument for item in OPERATION_OVERRIDES for argument in ("--set", item)],
            ],
            check=True,
        )


def _annual_trials():
    """method: rolling with trials: annual - each sizing run is the annual LP."""
    return (EXPANSION.get("rolling") or {}).get("trials", "operation") == "annual"


def _rolling_option(name, scenario):
    """capacity_expansion.rolling.<name>[scenario]: another scenario, or None."""
    if EXPANSION.get("method", "annual_lp") != "rolling":
        return None
    if name == "zero_run" and _annual_trials():
        return None  # the zero run is a rolling operation run, not an annual one
    return ((EXPANSION.get("rolling") or {}).get(name) or {}).get(scenario)


def _sizing_input(wildcards):
    """Runs the rolling sizing builds on: the zero-capacity run and the starting capacities."""
    files = []
    zero = _rolling_option("zero_run", wildcards.scenario)
    if zero:
        files.append(RESULTS / zero / "operation.yaml")
    start = _rolling_option("start_from", wildcards.scenario)
    if start:
        files.append(RESULTS / start / "optimised_capacities.csv")
    return files


rule capacity_expansion:
    input:
        files=scenario_inputs,
        schedule=_schedule_input,
        sizing=_sizing_input,
    output:
        summary=RESULTS / "{scenario}" / "capacity_expansion.yaml",
        capacities=RESULTS / "{scenario}" / "optimised_capacities.csv",
    params:
        overrides=lambda wildcards: [
            "run.name=capacity_expansion",
            *OPERATION_OVERRIDES,
            "run.mode=annual",
            "formulation.unit_commitment=none",
            f"paths.results_root={(RESULTS / wildcards.scenario).as_posix()}",
            f"analysis.enabled={'true' if EXPANSION.get('analysis') else 'false'}",
            *_schedule_override(wildcards.scenario),
            *(EXPANSION.get("overrides") or []),
        ],
        # method: rolling sizes on the operation run itself (the same overrides
        # as rule operation, plus the method's own); see scripts/rolling_sizing.py.
        rolling=lambda wildcards: [
            *OPERATION_OVERRIDES,
            *_schedule_override(wildcards.scenario),
            *OVERRIDES,
            *(["run.mode=annual", "formulation.unit_commitment=none"] if _annual_trials() else []),
            *(EXPANSION.get("rolling_overrides") or []),
        ],
    threads: THREADS
    run:
        if EXPANSION.get("method", "annual_lp") == "rolling":
            options = EXPANSION.get("rolling") or {}
            command = [
                sys.executable, "scripts/workflow/size_capacities_rolling.py",
                str(_scenario_file(wildcards.scenario)), str(output.summary), str(output.capacities),
                "--work-dir", str(RESULTS / wildcards.scenario / "sizing"),
                *[argument for item in params.rolling for argument in ("--set", item)],
            ]
            for key in ("radius", "max_iterations", "tolerance"):
                if options.get(key) is not None:
                    command += [f"--{key.replace('_', '-')}", str(options[key])]
            zero = _rolling_option("zero_run", wildcards.scenario)
            if zero:
                command += ["--zero-run", str(RESULTS / zero / "operation.yaml")]
            start = _rolling_option("start_from", wildcards.scenario)
            if start:
                command += ["--start", str(RESULTS / start / "optimised_capacities.csv")]
            subprocess.run(command, check=True)
        else:
            run_model(_scenario_file(wildcards.scenario), params.overrides, output.summary)
            subprocess.run(
                [sys.executable, "scripts/workflow/extract_capacities.py", output.summary, output.capacities],
                check=True,
            )


rule operation:
    input:
        files=scenario_inputs,
        capacities=lambda wildcards: (
            [RESULTS / wildcards.scenario / "optimised_capacities.csv"]
            if optimises(wildcards.scenario)
            else []
        ),
        schedule=_schedule_input,
    output:
        summary=RESULTS / "{scenario}" / "operation.yaml",
    params:
        overrides=lambda wildcards: [
            "run.name=operation",
            *OPERATION_OVERRIDES,
            f"paths.results_root={(RESULTS / wildcards.scenario).as_posix()}",
            *_schedule_override(wildcards.scenario),
            *OVERRIDES,
        ],
    threads: THREADS
    run:
        overrides = list(params.overrides)
        if input.capacities:
            overrides.insert(0, f"technologies.fixed_capacities={Path(input.capacities[0]).as_posix()}")
        run_model(_scenario_file(wildcards.scenario), overrides, output.summary)


rule compare:
    input:
        expand(str(RESULTS / "{scenario}" / "operation.yaml"), scenario=SCENARIOS),
    output:
        RESULTS / "comparison" / "system_metrics.csv",
    run:
        runs = [f"{name}={path}" for name, path in zip(SCENARIOS, input)]
        subprocess.run(
            [sys.executable, "scripts/workflow/compare_scenarios.py", str(RESULTS / "comparison"), *runs],
            check=True,
        )


rule effects:
    input:
        baseline=RESULTS / BASELINE / "operation.yaml",
        scenario=RESULTS / "{scenario}" / "operation.yaml",
    output:
        RESULTS / "effects" / "{scenario}" / "effects_report.html",
    wildcard_constraints:
        scenario=rf"(?!{BASELINE}$)[^/\\]+",
    run:
        subprocess.run(
            [
                sys.executable, "scripts/workflow/scenario_effects.py",
                input.baseline, input.scenario, str(Path(output[0]).parent),
                "--name", wildcards.scenario,
            ],
            check=True,
        )
