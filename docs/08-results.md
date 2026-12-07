[Model guide](README.md) › **8 Results**

# Results

Every run ends with a results report. This chapter describes the report and
shows example results of one full-year run.

## The results report

At the end of a run, `run_model.py` calls `scripts/build_results_report.py`.
That script:

1. runs the standardized `scripts/results_analysis/` pipeline on every solved
   network the run kept (`solved_network.nc`, rolling `weekly_networks/`
   checkpoints, or one network per selected week), and writes its tables and
   figures to `analysis/` next to them;
2. writes `results_report.html` in the run folder. The report contains status
   tiles (solver status, rolling progress, unserved energy, demand, solver
   time), generation and installed capacity compared with observed values, the
   daily comparison plot, rolling solve performance from `window_log.csv`, the
   detailed analysis grouped by topic (system, monthly generation versus
   observed, coal fleet, grid, peak and stress weeks, storage, prices and
   costs, exchange trades, checks), the full `validation.json`, and the resolved run
   configuration.

The analysis is calculated with PyPSA's `n.statistics` at the electricity
buses, so the water-energy layer (reservoir stores, natural inflows, spill)
counts only where it reaches the grid through the hydro turbines. The report's
figures are drawn from these statistics, with daily means for long periods.

A rolling run is stored as one network per committed week. The analysis
stitches them into one network covering the whole run
(`scripts/results_analysis/stitching.py`): static data come from the first
week, which also holds the run's initial conditions, and every time series is
joined in time. Each week's start and initial storage are kept in
`network.meta["stitched"]` for the rolling-boundary audit; the per-week
objective values and energy-target constraints are dropped, so the stitched
network is for analysis only, not for solving. It is saved as
`stitched_network.nc` in the run folder and reused while the weekly files are
unchanged (checked by name, size and modification time), so later analyses
load one file instead of every week. To work with the whole year directly:

```python
from results_analysis import load_analysis_run

run = load_analysis_run("results/run_results/rolling_2025-04-01_2026-03-31_relaxed/rolling_relaxed")
n = run.network  # 8,760 snapshots
n.statistics.supply(bus_carrier="AC", nice_names=False)
n.statistics.supply.plot.bar(bus_carrier="AC")  # PyPSA's own plots work too
```

The loader gives the carriers the report's names and colours (in memory
only), which PyPSA's plots need.

| Output | Definition |
| --- | --- |
| Generation by carrier | `supply` from generators, storage discharge and the grid side of hydro turbines |
| Installed capacity | `installed_capacity`; turbines at their grid-side rating. The comparison's `total` and model shares exclude the unserved-energy slack generators |
| Balancing areas | Each bus's `energy_balance` split into generation, storage, net imports (Lines and AC/DC Links, with losses) and demand; the residual is zero |
| Corridors | `transmission` on every Line and AC/DC Link. An interconnector's two one-way links (`… →` and `… ←`) are one corridor; loading is the flow relative to the operating limit in the flow's direction (`s_nom * s_max_pu`, or that direction's `p_nom * p_max_pu`), so 100% means the limit binds |
| Grid utilisation (figures) | A map of the corridors coloured by mean loading and sized by limit, drawn with PyPSA's `n.plot.map` (one connection per link pair, with hours at the limit); histograms of each corridor's hourly loading, split by flow direction, for the AC lines between balancing areas and for the interconnectors |
| Wind and solar curtailment | `curtailment` and `supply` of the variable renewables: available, generated and curtailed energy and the curtailed share, by month and carrier and over the run; the figure adds the curtailed share by month and hour of day |
| Net-load duration and adequacy | Hours sorted by net load (demand net of the scheduled imports, minus wind and solar), against firm available capacity: every other generator's dispatch plus its `curtailment` (so after outages), with hydro at its full grid-side rating. Tables in 1% groups of hours with the mean and smallest margin; the figure shows what covered net load, over all hours and the 200 highest one by one |
| Price setters | In each hour and Tamil Nadu area, the flexible unit (part-loaded, or partly committed under relaxed commitment) whose marginal cost is nearest the price at its own bus, among buses within 3% of the area's price (losses, not congestion). Within 0.2% is an exact match, up to 10% the gap is start-up and commitment cost; hydro turbines and pumps count at their reservoir's water value. Other hours are scarcity (unserved-energy price), zero-price surplus, or set by an inter-temporal or energy constraint. Shares are weighted by demand, by month, hour of day and over the run; empty without prices |
| CO2 | Generation by carrier times the indicative factors in `config/emission_factors.yaml` (coal gross of auxiliary consumption), plus net imports into the Tamil Nadu areas at the grid factor; by month, with the intensity of generation and of Tamil Nadu's demand |
| Coal fleet | Per unit: dispatch from `supply`, available capacity as dispatch plus `curtailment` (so after outages and derating), online capacity as available capacity times `status`, minimum stable output as `status * p_min_pu * p_nom`. Per station: capacity factor, availability, online share, loading when online, share of online hours at minimum, start-ups, and with prices its market value and margin over marginal cost; also by month. The fixed `rea_export_reservation__*` generators (other states' shares of central stations) are reported apart from the units the model dispatches |
| Coal fleet (figures) | Daily dispatch against minimum, online, available and installed capacity, with daily start-ups; dispatch by hour of day and day as a share of available capacity; each station's capacity-hours split into generated, online but unused, available but offline, and unavailable, in merit order; unit loading when online and hourly ramps of the coal fleet against net load |
| Outages | Coal and nuclear units: capacity out each hour as `p_nom * (static p_max_pu - hourly p_max_pu)`, the static value being the unit's base availability (`scripts/generator_outages.py`), so it counts maintenance, forced and commercial outages, units out of service and declared-capacity reductions; per unit, by month and as a daily figure. Grid branches: limit lost as `s_nom * (static s_max_pu - hourly s_max_pu)` (`scripts/grid_outages.py`), per branch, by month and as a daily heatmap. The report's Outages section adds the runner's files: GWh of capacity out by cause and technology, and the transmission outages applied |
| Peak and stress weeks | Criteria pick one hour each: peak demand, peak and minimum net load (demand minus wind and solar), least spare thermal capacity (thermal `curtailment`: available but not dispatched), most unserved energy in a day, highest system price. The week from three days before each hour is analysed, and weeks that overlap by four days or more are merged. Tables give each week's system indicators and the supply in each criterion's hour; one figure per week shows hourly supply, the coal fleet, spare thermal capacity and price. Runs shorter than 14 days get the hours only |
| Storage | Per StorageUnit and finite Store (reservoir), and per asset class: discharge and charge from `supply` and `withdrawal`, inflow and spill, equivalent full cycles, discharge capacity factor, levels (start, end, minimum, mean, maximum, as % of energy capacity) and hours full or empty; over the run and by month |
| Operating costs | `opex` by carrier and cost type (marginal, start-up, shut-down, …) in million INR; `transmission` is the interstate-link charge. Model penalties are listed last and totalled separately from operating cost: unserved energy, `water_balance_adjustment` (the slack that makes reservoirs match measured storage) and the spill tie-break |
| Marginal prices | `prices` per bus: time- and load-weighted means, percentiles, and hours at the unserved-energy price |
| Market values | Revenue from supplied energy (`revenue`, output direction) divided by supplied energy, and its ratio to the load-weighted average price; slack generators are left out |
| Exchange trades | Runs with [exchange trading](05-imports-and-exports.md#exchange-trading-at-iex-prices-optional) only, against Tamil Nadu's observed trades (`data/model_inputs/tn_exchange_trades_FY2025_26.csv`, SRPC REA, all exchange markets). Direction: in hours when the observed net trade is above 100 MW either way, whether the model's net trade has the same sign. Limits: hours when the model buys or sells up to the bounds of its exchange steps (the observed volumes under `limit: observed`). Capacity left to sell: unused output of Tamil Nadu's own coal and diesel units, as online headroom and units available but off, whose marginal cost is below the exchange price less the access charge; gas, bio-power, nuclear and hydro are left out as energy-limited, and start-up costs are ignored. Over the run, by hour of day and by month, with an hourly table; skipped when the observed trades are not the ones the run took out of its fixed schedule |
| System supply and demand (figure) | `energy_balance` summed over buses: supply stacked by carrier, with demand as a line; the gap between them is storage charging, pumping and transmission losses. Daily means for periods over a month |

Marginal prices come from the solver's duals. Relaxed and LP runs have them
directly; with relaxed commitment they reflect the continuous on/off
approximation.

Binary unit commitment (`full`) is a MIP, which has no duals. After each
accepted MIP solve, the runners (rolling windows, selected weeks, the peak week
and single days) solve the dispatch again as an LP, with every on/off,
start-up and shut-down decision fixed at its MIP value
(`scripts/commitment_prices.py`). The prices are that LP's duals, and its
dispatch replaces the MIP's: same commitment, at most the same cost.

- Each hour's price is the cost of one more MWh from the units that are online
  and not at a limit.
- Start-up costs are already fixed, so they never set the price.
- A unit held at minimum stable output does not set it either. When the online
  units sit at their minimum, the price falls to whatever is still flexible
  (curtailment, storage, the transmission flow cost), and can be negative.

A rolling window whose fixed-commitment LP fails (dual simplex, then interior
point) keeps the MIP dispatch, has no prices and is logged with a warning. Full
unit-commitment checkpoints without prices (made before this) are solved again
on resume. Full unit-commitment runs made before prices were added have empty
price tables, market values and price figures, and the system metrics mark the
average price as not available.

Monthly runs keep no solved networks, so their report covers the runner's own
outputs only. To rebuild a report for any existing run folder, for example
after an interrupted rolling run:

```powershell
python scripts/build_results_report.py results/run_results/rolling_2025-04-01_2026-03-31_relaxed/rolling_relaxed
```

Add `--runner-outputs-only` to skip loading the solved networks (fast), or
`--no-observed` to leave out observed-data comparisons.

## The reference run

The result figures in this guide come from one full-year run,
`reference_annual_lp` (`config/runs/reference_annual_lp.yaml`):

| Setting | Value |
|---|---|
| Mode | Annual: all 8,760 hours as one LP, without unit commitment ([Run modes](07-running-the-model.md#run-modes)) |
| Solver | HiGHS interior point with crossover, so the solution is basic and its shadow prices (energy caps, water values) can be used |
| Grid | Two voltage levels, transformer N-1 per substation ([Two voltage levels](04-transmission-grid.md#two-voltage-levels-per-balancing-area-optional)) |
| Import limit | Grid-India's TTC ([Tamil Nadu import limit](05-imports-and-exports.md#tamil-nadu-import-limit-grid-india)) |
| Outages | Coal and nuclear from the FY2025-26 records, transmission from POWERGRID's and SRLDC's records ([Coal](technologies/coal-and-lignite.md#availability-maintenance-and-outages), [Nuclear](technologies/nuclear-gas-diesel-bio.md#availability-and-outages), [Transmission](04-transmission-grid.md#transmission-outages-optional)) |
| Interstate RE plants | Metered output, with the seasonal wind factors ([Imports and exports](05-imports-and-exports.md)) |
| Exchange | Trading at IEX prices within the observed volumes, `exchange_trading.limit: observed` ([Exchange trading](05-imports-and-exports.md#exchange-trading-at-iex-prices-optional)) |
| Energy | Oil/gas and bio-power under monthly energy caps, small hydro on its availability, hydro on the weekly CEA targets ([Calibration](06-calibration.md#releasing-the-energy-targets)) |
| Solved | 3 December 2026, in 5 h 16 min (HiGHS 5 h 13 min: 163 interior-point iterations, crossover and a simplex clean-up) |

It is the default `cap_source` and `hydro_value_source` of shorter runs: its
monthly caps pass the gas and bio-power energy on to rolling windows with any
`cap_transfer`, and its weekly hydro constraints give each hydro asset a
weekly water value (`hydro_water_values.csv`). To repeat it and redraw the
figures:

```powershell
python scripts/run_model.py config/runs/reference_annual_lp.yaml
python scripts/make_doc_figures.py
```

The run has no unserved energy. Its operating cost is 244.7 billion INR
(2,152 INR per MWh of demand), plus 10.9 billion INR of penalty for the
10.9 GWh of balancing water at the measured reservoirs
([Storage across solves](technologies/hydro.md#storage-across-solves)). The
demand-weighted average price is 4,202 INR/MWh. Tamil Nadu buys 3.9 TWh and
sells 1.3 TWh on the exchange, against 5.3 and 7.2 TWh observed. Generation
against observed is in [Calibration](06-calibration.md#observed-data).

The previous reference run, `year_two_level_sub_outages` (rolling year,
relaxed unit commitment, coal outages only, fixed interstate exchange,
projection demand shares; solved 26 November 2026), had an operating cost of
285.8 billion INR and an average price of 4,855 INR/MWh.

### Flows between areas

![Map of annual net flows between areas and over the interstate ties](figures/flow_map.png)

*Net annual energy over each corridor and over each neighbour's ties. Power
flows north: from Tirunelveli's wind, solar, coal and nuclear to Madurai
(23.4 TWh) and on to Trichy (15.5 TWh), and from the Western Region over the
HVDC link into Coimbatore (19.6 TWh) and on to Erode (12.2 TWh) and
Vellore.*

### Hourly dispatch

![Hourly supply by technology in a dry-season week and a monsoon week](figures/dispatch_weeks.png)

*Supply in the nine areas in a dry-season week and a southwest-monsoon week.
In April imports and coal carry the evening and the night after solar sets; in
July wind runs day and night and the state exports at midday.*

### Circuit loading

![Loading duration curves of the six most loaded circuits](figures/corridor_loading.png)

*The six most loaded circuits. At 99% of their limit or more: the Villupuram
transformers in 3,377 hours, Madurai–Trichy 230 kV in 2,767 and
Coimbatore–Erode 230 kV in 135. No 400 kV corridor reaches its limit.*

### Prices

![Tamil Nadu price duration curve and average day, model against IEX](figures/prices.png)

*The model's Tamil Nadu price against the IEX day-ahead price of Tamil Nadu's
bid area. The model averages 4,202 INR/MWh against 3,848 at IEX (hourly
correlation 0.47), and its average day is much flatter: IEX falls to about
1,600 INR/MWh at midday and rises to about 7,200 in the evening, while the
model stays between 3,300 and 4,700. [Exchange trading](05-imports-and-exports.md#exchange-trading-at-iex-prices-optional)
is on, but only within the observed volumes, so the model can buy at midday
and sell in the evening no more than Tamil Nadu did.*
