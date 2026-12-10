"""Queue of model runs for queue.smk: each run's config file and overrides.

A queue file (YAML; config/queue_example.yaml):

    log_dir: results/queue        # <name>.log and <name>.done of every run
    common:                       # every run, before its own settings
      config: config/runs/reference_annual_lp.yaml
      set: [run.mode=rolling, run.resume=true]
    runs:
      floor_year:                 # the run name (run.name)
        set: ['outages.energy_floor=["Mettur TPS"]']
      cap_year:
        extends: floor_year       # floor_year's config and settings, then its own
        set: ['outages.output_cap=["Mettur TPS"]']

A run's settings are applied in order: common (or the run it extends), then
its own ``set``; ``run.name`` is always the run's name in the queue.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

RUN_KEYS = {"config", "set", "extends"}


class QueueError(ValueError):
    """The queue file is invalid."""


def _settings(value: Any, where: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) and "=" in item for item in value):
        raise QueueError(f"{where}: set must be a list of section.key=value strings")
    return list(value)


def load_runs(queue: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Each run's config file and its overrides, in queue order."""
    runs = queue.get("runs")
    if not isinstance(runs, Mapping) or not runs:
        raise QueueError("the queue has no runs; pass a queue file with --configfile (config/queue_example.yaml)")
    common = queue.get("common") or {}
    unknown = set(common) - {"config", "set"}
    if unknown:
        raise QueueError(f"common: unknown keys {sorted(unknown)}; allowed: config, set")
    resolved: dict[str, dict[str, Any]] = {}

    def resolve(name: str, chain: tuple[str, ...] = ()) -> dict[str, Any]:
        if name in resolved:
            return resolved[name]
        if name in chain:
            raise QueueError(f"runs extend each other in a loop: {' -> '.join((*chain, name))}")
        if name not in runs:
            raise QueueError(f"run {chain[-1]} extends {name}, which is not in the queue")
        entry = runs[name] or {}
        if not isinstance(entry, Mapping):
            raise QueueError(f"run {name}: expected a mapping with config, set or extends")
        unknown = set(entry) - RUN_KEYS
        if unknown:
            raise QueueError(f"run {name}: unknown keys {sorted(unknown)}; allowed: {sorted(RUN_KEYS)}")
        if entry.get("extends"):
            parent = resolve(str(entry["extends"]), (*chain, name))
            config, settings = parent["config"], list(parent["set"])
        else:
            config, settings = common.get("config"), _settings(common.get("set"), "common")
        config = entry.get("config") or config
        if not config:
            raise QueueError(f"run {name}: no config file (set common.config or the run's config)")
        resolved[name] = {"config": str(config), "set": settings + _settings(entry.get("set"), f"run {name}")}
        return resolved[name]

    for name in runs:
        resolve(str(name))
    return {str(name): resolved[str(name)] for name in runs}


def command(python: str, script: str, name: str, run: Mapping[str, Any]) -> list[str]:
    """The run_model.py command line of one queued run."""
    arguments = [python, script, run["config"]]
    for item in [*run["set"], f"run.name={name}"]:
        arguments += ["--set", item]
    return arguments
