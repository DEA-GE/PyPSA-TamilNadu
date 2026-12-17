[Model guide](README.md) › **9 Scenarios**

# Scenarios: operation, batteries and offshore wind

The model has two kinds of scenario, which are not mixed:

- **Operation scenarios** set how plants and trades are dispatched: on cost
  as far as the data allow, or as Tamil Nadu ran them in FY2025-26.
- **Investment scenarios** add technologies on top of an operation scenario:
  batteries in the four areas of Tamil Nadu's battery tenders and offshore
  wind off Tirunelveli. Their
  assumptions are in [Battery storage](technologies/storage.md) and
  [Offshore wind](technologies/wind.md#offshore-wind-scenario).

## Operation scenarios

An operation scenario is a file in `config/operation/`, selected with
`run.operation` in a run config or on the command line:

```powershell
python scripts/run_model.py config/runs/rolling_relaxed.yaml --set run.operation=tn_practice
python scripts/run_model.py config/runs/rolling_full_uc.yaml --set run.operation=cost_optimal
```

| Setting | `cost_optimal` | `tn_practice` |
| --- | --- | --- |
| NLC lignite stations | Unit commitment on cost | Must-run at Tamil Nadu's scheduled share of their availability (90–96%) |
| Central coal stations (Vallur, NTPL) | Unit commitment on cost | Never stop while available: at least the station's technical minimum (55% of declared capacity, less the other states' observed schedule), cost decides the rest (`outages.on_bar`) |
| State and private coal plants (8) | Unit commitment on cost | Never stop while available: at least 55% of their available output (`outages.on_bar`), at least their observed energy each week, at most their best observed day of the month in every hour |
| Coal plants idle in FY2025-26 (TCP, Tulsyan NEC, Tuticorin (P)) | Unit commitment on cost (their outage record leaves them at or near zero availability) | Off all year (`outages.off_all_year`) |
| Gas and biomass | On cost, within their observed monthly fuel (`energy_targets: energy_cap`, as in CEA's planning studies) | Observed energy: gas every day, biomass every month (`target`) |
| Large hydro | Weekly water values of the reference annual LP (`energy_targets.hydro: water_value`) | Each station's observed CEA energy every week (`weekly`) |
| Exchange trading | At the IEX price: each week at most the observed weekly purchases and sales (`volume_cap: weekly`), each hour at most the week's busiest observed hour (`limit: weekly_max`) | Each hour at most the observed purchases and sales (`limit: observed`) |
| Evening bilateral imports | Bought at the CERC peak contract price (`bilateral: dispatchable`) | Observed schedule (`bilateral: fixed`) |

Both scenarios share the model characteristics: the two-level grid with
substation N-1, Grid-India's import limit (TTC), the pass-through charge,
the interstate wind and solar plants on their real output, coal, nuclear and
large hydro outages and POWERGRID's transmission outages, nuclear at its availability,
small hydro at its observed availability, and exchange trading at IEX
prices. `tests/test_operation_scenarios.py` checks that the two files differ
only in the settings in the table.

`tn_practice` reproduces FY2025-26 operation. Its coal settings come from the
December 2026 tests: of the variants tested over 12 weeks, they came closest to
the observed exchange flows (see
[Coal and lignite](technologies/coal-and-lignite.md#availability-maintenance-and-outages)).
No coal unit in `tn_practice` has an on/off decision, so every week is an LP:
run it with `rolling_relaxed.yaml`. HiGHS solves the year in about 8 minutes
with HiPO and about 12 with IPX; with building the weeks and writing the
report the run takes 30–40 minutes. `rolling_full_uc.yaml` gives the same LP but solves
each week twice, a MIP pass and a price LP. `cost_optimal` shows what the same
system would do if every plant and trade followed cost; it keeps unit
commitment for coal, so run it with `rolling_full_uc.yaml`.

The scenario's settings are applied after `config/defaults.yaml` and before
the run config. A run config that sets one of them to another value is
rejected, so a run cannot mix the two scenarios by accident; `--set` still
changes a setting for one run. The run's saved `run_config.yaml` names the
scenario in its header and contains all its settings, so it repeats the run
exactly. `run.operation: null` (the default) applies neither scenario, so the
run configs in `config/runs/` keep their own settings.

## Running investment scenarios

Scenarios add technologies to the model and are run with
[Snakemake](https://snakemake.readthedocs.io/). Each scenario is one config file
in `config/scenarios/`; add a scenario by adding a file there.

| File | Scenario |
| --- | --- |
| `baseline.yaml` | The model on the operation scenario, without added technologies |
| `battery.yaml` | Baseline plus 2-hour lithium-ion batteries, capacity optimised in Tirunelveli, Trichy, Madurai and Coimbatore (the TNGECL tender areas), at least the tendered power in each and at most 2.5 GW in all (Tamil Nadu BESS Policy 2026) |
| `offshore_wind.yaml` | Baseline plus offshore wind (IEA 15 MW turbines) in Tirunelveli |
| `battery_offshore_wind.yaml` | Baseline plus both |

A scenario config is a run config (any section of `config/defaults.yaml`)
plus a `technologies` section. All four run on the operation scenario set in
`config/workflow.yaml` (`operation: tn_practice` by default) and use the run
settings of `config/runs/rolling_relaxed.yaml`, so their results compare like
for like.
The offshore-wind capacity settings are examples to replace with the
project data. Each site's capacity is either fixed or optimised:

```yaml
technologies:
  battery:                       # site name -> settings; bus defaults to the site name
    Chennai North:
      capacity_mw: 500           # installed capacity, MW
    Tirunelveli:
      capacity_mw: optimise      # chosen by the model
      min_mw: 0                  # optional bounds
      max_mw: 2000
  offshore_wind:
    block2:
      bus: Tirunelveli           # the only balancing area offshore wind can connect to
      connection_kv: 400         # optional: 320 kV or more -> the area's 400 kV bus (two-level grid)
      profile: block2            # column of the profile file; defaults to the site name
      capacity_mw: 1020          # fixed scenario choice, whole 15 MW turbines (68 here)
  totals:                        # optional: total optimised MW per technology
    battery: {max_mw: 1500}      # min_mw = max_mw sets an exact target, placed optimally
  parameters:                    # optional: this scenario's changes to config/technologies.yaml
    battery: {max_hours: 2}
```

Technology parameters are in `config/technologies.yaml`: battery duration
(`max_hours`), charging and discharging efficiencies, standing loss, costs,
and for offshore wind the turbine, the balancing areas it may connect to
(`allowed_buses`) and the profile file (hourly availability per MW for every
model hour, in Indian Standard Time, one column per profile). Values still to
be provided are `null`; a run that adds a technology with a required value
missing stops before solving and names the missing values. `capital_cost` is
the annualised cost per MW per year in INR and is required only to optimise a
capacity. Offshore wind capacity is an exogenous scenario choice
(`optimisable: false`): each scenario sets it in whole 15 MW turbines, and
`optimise` is rejected. Battery capacity is optimised by the model. The
assumptions behind the parameters (2-hour LFP batteries at INR 2.3 lakh per MW
per month; offshore wind at INR 41.8 million per MW per year and its
capacity factors) are in the technology chapters:
[Battery storage](technologies/storage.md) and
[Offshore wind](technologies/wind.md#offshore-wind-scenario).

Run the scenarios:

```powershell
snakemake --cores 8                                       # every scenario
snakemake --cores 8 --config scenarios=[baseline,battery] # a selection
snakemake --cores 8 -n                                    # list what would run
snakemake --cores 8 --config operation=cost_optimal       # on the cost-optimisation scenario
snakemake --cores 8 --config 'overrides=["rolling.max_windows=2"]'   # quick test
```

For each scenario the workflow:

0. **Maintenance schedule** (only with `outages.planned: optimise`): PyPSA
   chooses the coal units' maintenance dates once, on the base network without
   the scenario's technologies, and saves them to
   `results/scenarios/<operation>/<scenario>/maintenance_schedule.csv`; both runs below use
   it, so scenarios with the same outage settings share the same dates.
1. **Capacity expansion** (only if a site is `optimise`): chooses the
   capacities and saves them to
   `results/scenarios/<operation>/<scenario>/optimised_capacities.csv`.
   `capacity_expansion.method` in `config/workflow.yaml` sets how:
   - `rolling` (the default): repeated runs of the scenario's own operation
     (the rolling year) with the capacities fixed, moved by a trust-region
     cutting-plane method (`scripts/rolling_sizing.py`) until each built site
     earns its annualised cost and no unbuilt site would. Each run gives, for
     every month, the operating cost and the value of one more MW at each
     site: a built battery's revenue per MW at the price of its bus (by LP
     duality the rent on its capacity), or for one not built what a marginal
     1 MW battery would earn there. A master LP over these cuts proposes the
     next capacities within a box around the best point so far; the sizing
     stops when the predicted saving is below 1e-5 of the total cost (about
     3 million INR a year). The baseline's operation run is the first point
     (zero capacity, `rolling.zero_run`), and battery_offshore_wind starts
     from the battery scenario's capacities (`rolling.start_from`). The runs
     and `sizing_history.csv` are in
     `results/scenarios/<operation>/<scenario>/sizing/`. A tn_practice year
     takes about 13 minutes with HiPO, and a sizing typically 5 to 15 runs.
     The capacities are sized on the model that operates them (weekly
     windows with a look-ahead day), not on a year of perfect foresight.
     With `rolling.trials: annual` each run is instead the annual LP with
     the capacities fixed (perfect foresight; no zero run, since the
     baseline is a rolling run). In December 2026 that LP did not solve
     either: with the tn_practice batteries fixed at the tendered 875 MW,
     HiPO stalled at a gap of 4e-4 after 20 minutes and handed the LP to
     IPX, which was at a gap of 2e-4 after a further 2 hours. The year
     without batteries solves with HiPO in 12 minutes. The sizing reuses a
     finished run in `sizing/run_<k>/` that has the same capacities, so a
     stopped sizing resumes.
   - `annual_lp`: solves the full year as one LP without unit commitment
     (`run.mode: annual`), with the optimised capacities as decision
     variables. Each optimised capacity gets one copy per week for its
     hourly limits (`scripts/capacity_periods.py`; copy at most the capacity,
     0.01 INR per MW and week): one variable in all 26,280 hourly battery
     limits is a dense column that stalls interior-point solvers. With
     `solver.lp_method=hipo`, `config/workflow.yaml` also sets HiPO's normal
     equations and a 1e-5 gap for this LP. For the tn_practice battery
     scenario neither HiPO (which stalls and hands the LP to IPX) nor IPX
     solved it within 9 hours in December 2026
     ([HiPO](07-running-the-model.md#hipo-optional)).
2. **Operation**: runs the scenario's own settings (here the rolling year with
   relaxed unit commitment) with those capacities fixed
   (`technologies.fixed_capacities`). Results and the report are in
   `results/scenarios/<operation>/<scenario>/<mode label>/operation/`.
3. **Comparison**: writes headline tables of all scenarios side by side to
   `results/scenarios/<operation>/comparison/`: system metrics, generation and capacity by
   carrier, operating costs, and the capacities each scenario added.
4. **Effects**: for every scenario other than the baseline (when the baseline
   runs too), quantifies what its added technologies change, in
   `results/scenarios/<operation>/effects/<scenario>/effects_report.html` with the tables as
   CSV. For offshore wind: available, generated and curtailed energy, capacity
   factor, market value and capture ratio; what each MWh of offshore wind
   replaces (by carrier, in net imports into Tamil Nadu, and in onshore
   curtailment); the operating-cost saving against the offshore annualised
   cost, net benefit and break-even cost; avoided CO2 and abatement cost; and
   the loading of the corridors at the offshore connection. CO2 uses the
   indicative factors in `config/emission_factors.yaml` (the model's carriers
   carry none). For batteries: power and energy capacity, charged and
   discharged energy, losses and cycles; the prices at which they charge and
   discharge and the arbitrage revenue, per balancing area too; what each MWh
   discharged changes; the operating-cost saving against the annualised cost,
   net benefit and break-even cost; avoided CO2; the change in system price,
   peak prices and the daily price spread; and an average day of charging,
   discharging and prices. When a scenario adds both, a combined table sets
   the joint savings against the joint cost, and each technology section
   reports the joint change, which cannot be split between them. Run it for
   any two runs with
   `python scripts/workflow/scenario_effects.py <baseline summary> <scenario summary> <output folder>`.

Each run records where it wrote its results in
`results/scenarios/<operation>/<scenario>/<capacity_expansion|operation>.yaml`. Snakemake
reruns a scenario when its config, the operation scenario's file, `config/defaults.yaml`,
`config/technologies.yaml`, the profile file, the outage inputs (when
`outages.enabled`) or the `model/` network changes.
Workflow settings, including extra run settings for every scenario, are in
`config/workflow.yaml`.

A scenario config also runs without Snakemake. A scenario with only fixed
capacities runs directly; one with optimised sites needs the capacity
expansion first:

```powershell
python scripts/run_model.py config/scenarios/battery.yaml --set run.mode=annual --set formulation.unit_commitment=none --set run.name=battery_capacity --summary capacity.yaml
python scripts/workflow/extract_capacities.py capacity.yaml battery_capacities.csv
python scripts/run_model.py config/scenarios/battery.yaml --set technologies.fixed_capacities=battery_capacities.csv
```

or, sized on the rolling model as the workflow does (the `--set` values are
the operation scenario and any workflow overrides):

```powershell
python scripts/workflow/size_capacities_rolling.py config/scenarios/battery.yaml sizing.yaml battery_capacities.csv --work-dir sizing --set run.operation=tn_practice --set solver.lp_method=hipo
python scripts/run_model.py config/scenarios/battery.yaml --set run.operation=tn_practice --set solver.lp_method=hipo --set technologies.fixed_capacities=battery_capacities.csv
```
