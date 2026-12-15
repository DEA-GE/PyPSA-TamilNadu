# Tamil Nadu nine-balancing-area model

An hourly PyPSA model of Tamil Nadu's power system for FY2025-26, with nine
balancing areas, unit commitment for the coal fleet, a linearised AC grid
between the areas and a fixed exchange with the neighbouring states. It is the
repository's only supported model. The ready-to-load network is `model/`:

```python
import pypsa

network = pypsa.Network("model")
```

![Map of Tamil Nadu's nine balancing areas on shaded relief](docs/figures/overview_map.png)

## Model guide

The [model guide](docs/README.md) describes the model, its data and
assumptions, how to run it and what its results look like:

1. [Overview](docs/01-overview.md): the model at a glance and the workflow
2. [Balancing areas and demand](docs/02-areas-and-demand.md)
3. [Generation fleet](docs/03-generation-fleet.md), with one chapter per
   technology: [coal and lignite](docs/technologies/coal-and-lignite.md),
   [nuclear, oil and gas, diesel and bio-power](docs/technologies/nuclear-gas-diesel-bio.md),
   [hydro and small hydro](docs/technologies/hydro.md),
   [solar](docs/technologies/solar.md), [wind](docs/technologies/wind.md),
   [battery storage](docs/technologies/storage.md)
4. [Transmission grid](docs/04-transmission-grid.md)
5. [Imports and exports](docs/05-imports-and-exports.md)
6. [Calibration](docs/06-calibration.md)
7. [Running the model](docs/07-running-the-model.md)
8. [Results](docs/08-results.md)
9. [Scenarios](docs/09-scenarios.md)
10. [Limitations](docs/10-limitations.md)

Annexes: the [input data guide](docs/input-data.md), the
[solar availability methodology](docs/solar-availability-methodology.md),
[`model/DATA_DOCUMENTATION.md`](model/DATA_DOCUMENTATION.md) (the files of the
built network), [`results/README.md`](results/README.md) (run outputs) and
`data/source/*/README.md` (provenance of each source dataset).

## Quick start

Run these commands from the repository root. The example uses PowerShell; on
macOS or Linux, activate the virtual environment with `source .venv/bin/activate`.
If `python` is not on your path, use the Python executable from your environment.

1. With Python 3.11 or newer, create an environment and install the packages
   used to build, solve, and analyze the model:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

2. Use the checked-in `model/` network, or rebuild it after changing inputs
   (about 10 seconds):

   ```powershell
   python scripts/build_9ba_model.py
   ```

   The interstate exchange matches Tamil Nadu's metered net import by default
   (`--interchange transactions` uses the REA transactions only); see
   [Metered interchange](docs/05-imports-and-exports.md#metered-interchange-default).

3. For a first solve, run the one-day example config. It solves 11 July 2025,
   the day of the annual demand peak, with relaxed unit commitment on one
   thread and finishes in under a minute:

   ```powershell
   python scripts/run_model.py config/runs/daily_demo.yaml
   ```

4. When the solve finishes, the runner builds a results report and prints its
   location. With the settings above, the run folder is
   `results/run_results/daily_2025-07-11_relaxed/daily_demo/`. Open
   `results_report.html` there. It is a single self-contained file, with
   figures embedded, that you can share. The folder also holds
   `validation.json`, the CSV comparisons, `solved_network.nc`, the
   standardized `analysis/` tables and figures, the `profile/` folder, and
   `run_config.yaml`, which records the exact settings used.

[Running the model](docs/07-running-the-model.md) covers the run configuration,
the run modes and the other runners.

## Repository layout

| Path | Purpose |
|---|---|
| `model/` | Ready-to-load 8,760-hour PyPSA CSV network |
| `data/model_inputs/` | Spatial mappings, grid capacities, hydro registries, demand allocation, renewable profiles, costs and other prepared inputs |
| `data/build_template/` | Build-stage statewide time series and component tables; not a supported standalone model |
| `data/source/` | Source workbooks and supporting datasets |
| `data/reservoirs/` | Validated reservoir observations used by the hydro model |
| `scripts/` | Build, run, validation, analysis, and data-collection utilities |
| `config/` | YAML run configurations: `defaults.yaml`, one file per run in `runs/`, one file per operation scenario in `operation/` and per investment scenario in `scenarios/`, technology parameters in `technologies.yaml`, CO2 factors in `emission_factors.yaml`, and the Snakemake settings in `workflow.yaml` |
| `Snakefile` | Scenario workflow: capacity expansion, operational run and comparison for every scenario |
| `queue.smk` | Run queue: the runs of a queue file, several side by side, started in a terminal ([Queueing runs](docs/07-running-the-model.md#queueing-runs)) |
| `docs/` | Model guide: chapters, technology chapters, annexes and figures (`scripts/make_doc_figures.py`) |
| `notebooks/` | Interactive analysis workflows |
| `outputs/` | Reconstructed SRPC REA schedules and other prepared audit outputs |
| `results/` | Local generated outputs; ignored by Git except for its README |
| `tests/` | Automated tests (`python -m pytest`) |

## Generated files and Git

Generated files under `results/` are reproducible output and ignored by Git:
solved NetCDF networks, rolling checkpoints, CSV summaries, validation
JSON, plots, solver logs, and infeasibility files. Notebook cell outputs are
also cleared before commit. Keep durable, shareable study outputs in a release
or an external data archive rather than force-adding them to the repository.
`results/README.md` is the tracked exception.
