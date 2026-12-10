[Model guide](README.md) › **1 Overview**

# Overview

The model is an hourly PyPSA model of Tamil Nadu's power system for the fiscal
year 2025-26 (FY2025-26), with the state split into nine balancing areas. It
minimises the operating cost of meeting demand in every hour, with unit
commitment for the coal and lignite units, a linearised AC power flow between
the areas and a fixed exchange with the neighbouring states. It is built from
public data: the NITI ICED plant inventory with district allocations checked
against OpenStreetMap, the state's hourly demand, weather-based wind and solar
profiles, daily reservoir readings, the SRLDC transmission compendiums and the
Southern Regional Power Committee's energy accounts. Observed FY2025-26
generation calibrates it.

![Map of Tamil Nadu's nine balancing areas on shaded relief](figures/overview_map.png)

*The nine balancing areas. The hydro reservoirs lie mostly in the Western
Ghats along the western border, and most of the wind fleet stands where the
Palghat Gap (Coimbatore) and the Aralvaimozhi Pass (Tirunelveli) let the
monsoon wind through the mountains.*

## The model at a glance

| | |
|---|---|
| Period | FY2025-26: 8,760 hours from 1 April 2025 to 31 March 2026, Indian Standard Time ([Time](#time)) |
| Areas | Nine Tamil Nadu balancing areas, one bus each; five neighbouring buses: Andhra Pradesh, Karnataka, Kerala, Puducherry and the Western Region ([Balancing areas](02-areas-and-demand.md#balancing-areas)) |
| Demand | 131.38 TWh; peak 19,987 MW on 11 July 2025 ([Demand](02-areas-and-demand.md#demand)) |
| Installed capacity | 48,224 MW, July 2026 vintage: coal and lignite 15,033, solar 14,046, wind 12,299, nuclear 2,440, hydro 2,219, bio-power 1,028, oil and gas 845, diesel 212, small hydro 103 ([Generation fleet](03-generation-fleet.md)) |
| Unit commitment | The 49 coal and lignite units; all other plants are dispatched without commitment ([Coal and lignite](technologies/coal-and-lignite.md)) |
| Grid | 18 corridors between areas (84 GW of operating limits); 12 interstate ties (51.5 GW into Tamil Nadu); optional second voltage level per area ([Transmission grid](04-transmission-grid.md)) |
| Imports and exports | Fixed hourly schedule from the SRPC accounts, matched to the metered net import (13.72 TWh); Grid-India's import limit; optional trading at IEX prices ([Imports and exports](05-imports-and-exports.md)) |
| Calibration | Observed oil-and-gas, nuclear, bio-power and small-hydro energy by default; solar availability calibrated to observed annual generation ([Calibration](06-calibration.md)) |
| Scenarios | Operation scenarios (cost optimisation, Tamil Nadu practice), and batteries and offshore wind on top of them through a Snakemake workflow ([Scenarios](09-scenarios.md)) |

## Time

The model covers FY2025-26 at hourly resolution: 8,760 snapshots from
1 April 2025 00:00 through 31 March 2026 23:00. Demand, wind and solar
availability, hydro inflows, the interstate schedule and the observed energy
targets are all FY2025-26 series. Installed capacity is the July 2026 vintage
(see [Installed capacity](03-generation-fleet.md#installed-capacity)).

## Components

| What | PyPSA component | Number |
|---|---|---:|
| Balancing areas, neighbours | `Bus` (carrier `AC`) | 9 + 5 |
| Reservoirs and cascades | `Bus` (carrier `water_energy`) | 25 |
| Area demand | `Load` | 9 |
| Fixed interstate exchange | `Load` at the neighbour buses | 20 |
| Corridors between areas | `Line` (linearised AC power flow) | 18 |
| Interstate ties | `Link`, one per direction | 24 |
| Thermal, wind, solar, small hydro and run-of-river units | `Generator` | 334 |
| Reservoir inflows | `Generator` (carrier `water_inflow`) | 11 |
| Unserved energy, one per area | `Generator` | 9 |
| Hydro turbines, Kadamparai pump, water transfers, spill | `Link` | 55 + 1 + 4 + 10 |
| Reservoirs, pondages, downstream sinks | `Store` | 25 |
| Suruliyar reservoir | `StorageUnit` | 1 |

## From data to results

```mermaid
flowchart LR
    S["Source data<br/>data/source/"] --> P["Prepared inputs<br/>data/model_inputs/<br/>data/build_template/"]
    P --> B["Build<br/>scripts/build_9ba_model.py"]
    B --> M[("Network<br/>model/")]
    M --> R["Run<br/>scripts/run_model.py"]
    C["Run configuration<br/>config/"] --> R
    W["Scenario workflow<br/>Snakefile"] --> R
    R --> O["Run folder<br/>results/run_results/"]
    O --> A["Results report<br/>results_report.html"]
```

- **Prepare.** Scripts in `scripts/` and `scripts/data_preparation/` turn the
  source data into the prepared inputs; the [input data guide](input-data.md)
  lists them.
- **Build.** `python scripts/build_9ba_model.py` writes the network to
  `model/` in about 10 seconds. The network covers all 8,760 hours but carries
  no energy targets.
- **Run.** `python scripts/run_model.py <config>` applies the run-time options
  of the configuration to a copy of the network, imposes the observed energy
  targets over the period solved and optimises it: one day, a month, selected
  weeks, the whole year as one LP, or the year in rolling weekly windows
  ([Running the model](07-running-the-model.md)).
- **Analyse.** At the end of a run the results report summarises the solved
  networks and compares them with observed data ([Results](08-results.md)).
