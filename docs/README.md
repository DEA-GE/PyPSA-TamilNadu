# Model guide

This guide describes the nine-balancing-area PyPSA model of Tamil Nadu's power
system for FY2025-26: what it represents, the data and assumptions behind each
part, how to run it and what its results look like. Each chapter stands on its
own; read them in order for the whole picture.

![Map of Tamil Nadu's nine balancing areas on shaded relief](figures/overview_map.png)

## Chapters

| | Chapter | Contents |
|---|---|---|
| 1 | [Overview](01-overview.md) | The model at a glance, its time span and components, and the workflow from data to results |
| 2 | [Balancing areas and demand](02-areas-and-demand.md) | The nine areas, the demand series and how it is split between the areas |
| 3 | [Generation fleet](03-generation-fleet.md) | Installed capacity by technology and area, the plant inventory, costs and penalties |
| | Technologies | [Coal and lignite](technologies/coal-and-lignite.md) · [Nuclear, oil and gas, diesel and bio-power](technologies/nuclear-gas-diesel-bio.md) · [Hydro and small hydro](technologies/hydro.md) · [Solar](technologies/solar.md) · [Wind](technologies/wind.md) · [Battery storage](technologies/storage.md): assets, assumptions, sources, options and limitations of each technology |
| 4 | [Transmission grid](04-transmission-grid.md) | The corridors between areas, the optional second voltage level, transmission outages and the grid tests |
| 5 | [Imports and exports](05-imports-and-exports.md) | The interstate ties, the fixed interstate schedule, Grid-India's import limit and exchange trading |
| 6 | [Calibration](06-calibration.md) | Observed generation, the energy targets and how to release them |
| 7 | [Running the model](07-running-the-model.md) | Run configuration, run modes, logging and the other runners |
| 8 | [Results](08-results.md) | The results report and example results of a full-year run |
| 9 | [Scenarios](09-scenarios.md) | Operation scenarios (cost optimisation, Tamil Nadu practice); batteries and offshore wind with the Snakemake workflow |
| 10 | [Limitations](10-limitations.md) | The main limitations, with links to each chapter's own |

Annexes:

- [Input data guide](input-data.md): every input file, its format, provenance
  and preparation script.
- [Solar availability methodology](solar-availability-methodology.md): the
  solar method in full.
- [`model/DATA_DOCUMENTATION.md`](../model/DATA_DOCUMENTATION.md): the files
  of the built network.
- [`results/README.md`](../results/README.md): where runs write their outputs.
- `data/source/*/README.md`: provenance and checks of each source dataset.

## Where to start

- **Reading results:** chapters 1, 2, 3, 8 and 10.
- **Running studies:** the [quick start](../README.md#quick-start), chapters 7
  and 9, and the chapter of each option you change.
- **Changing data or assumptions:** the technology, grid or calibration
  chapter, then the [input data guide](input-data.md).

## Conventions

Power is in MW, energy in MWh or GWh (1 MU = 1 GWh), costs in Indian
rupees (INR; 1 lakh = 100,000). Model hours are hour-beginning Indian Standard
Time (IST). *Observed* means FY2025-26 data. *The build* is
`python scripts/build_9ba_model.py`, which writes the network in `model/`. A
*run-time option* is a setting in the run configuration (`config/defaults.yaml`)
that `scripts/run_model.py` applies to a copy of that network before solving;
`model/` itself is unchanged.

## Figures

`python scripts/make_doc_figures.py` draws every figure in `docs/figures/`. Maps
and input figures come from `model/`, `data/` and the area shapes in
`data/source/TamilNadu_9BAs.gpkg`; result figures come from one full-year run,
the [reference run](08-results.md#the-reference-run). Redraw them after
rebuilding the model or replacing the reference run
(`python scripts/make_doc_figures.py --list` names them). The overview map's
shaded relief is Esri's World Shaded Relief, fetched when the map is drawn.
