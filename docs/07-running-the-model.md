[Model guide](README.md) › **7 Running the model**

# Running the model

Install the environment and make a first run as in the
[quick start](../README.md#quick-start). This chapter covers the run
configuration, the run modes, logging and profiling, and the other runners.

The loaded `model/` network carries no energy targets, so
`network.optimize(snapshots=network.snapshots[:24])` is feasible but is not
calibrated to observed generation. Use `scripts/run_model.py` for calibrated
runs: by default every mode applies the observed oil-and-gas and nuclear
targets for each solved day, and the bio-power and small-hydro targets over
the solved period (`scripts/period_energy_targets.py`; see
[Calibration](06-calibration.md)).

## Run configuration

Runs are configured with YAML files. `config/defaults.yaml` holds every
setting with its default and a comment. A run config in `config/runs/` is
merged on top of it, so it only lists what differs. Unknown sections or keys
are rejected before the network is loaded, so a typo fails immediately.

| Config | Run |
| --- | --- |
| `config/runs/daily_demo.yaml` | One relaxed day on one thread; use it for a first run |
| `config/runs/rolling_relaxed.yaml` | Full-year rolling run, relaxed unit commitment |
| `config/runs/rolling_full_uc.yaml` | Full-year rolling run, binary unit commitment |
| `config/runs/selected_weeks_relaxed.yaml` | Four independent seasonal test weeks |
| `config/runs/annual_lp.yaml` | All 8,760 hours as one no-unit-commitment LP |
| `config/runs/reference_annual_lp.yaml` | The reference run: annual LP with every data option on (two-level grid, TTC limit, coal, nuclear and transmission outages, metered interstate plants, `observed` exchange trading, monthly gas and bio-power caps, weekly hydro targets), solved with crossover; the default `cap_source` and `hydro_value_source` |
| `config/runs/annual_released.yaml` | Annual LP with the four energy targets released (nuclear must-run) |
| `config/runs/annual_capped_annual.yaml`, `annual_capped_monthly.yaml` | Annual LP with gas and bio-power as fuel-limited plants, annual or monthly energy caps |
| `config/runs/rolling_relaxed_cap_allocation.yaml`, `rolling_relaxed_cap_shadow_price.yaml` | Rolling year with the monthly caps passed on from `annual_capped_monthly` (run that first) |
| `config/runs/annual_hydro_weekly.yaml` | Annual LP with the weekly CEA hydro targets; writes each asset's weekly water value (the reference run writes them too) |
| `config/runs/annual_hydro_monthly.yaml` | Annual LP with monthly CEA hydro targets; writes each asset's monthly water value |
| `config/runs/rolling_relaxed_hydro_water_value.yaml` | Rolling year with hydro dispatched on the water values of `annual_hydro_weekly` (run that first) |

For a new study, copy one of these files, give `run.name` a new value, and
change the settings you need. A rolling relaxed run config looks like this:

```yaml
run:
  name: relaxed_lp
  mode: rolling
  resume: true

formulation:
  unit_commitment: relaxed

rolling:
  time_limit: Default
  max_time_limit_mip_gap: 0.10
```

Useful command-line options:

```powershell
# Check the merged settings without solving
python scripts/run_model.py config/runs/rolling_relaxed.yaml --dry-run

# Override single settings without editing the file
python scripts/run_model.py config/runs/rolling_relaxed.yaml --set run.name=relaxed_test --set rolling.max_windows=2

# Solve only; skip the results analysis and report
python scripts/run_model.py config/runs/rolling_relaxed.yaml --no-analysis

# Turn detailed logging and profiling off (or on) for this run only
python scripts/run_model.py config/runs/rolling_relaxed.yaml --no-profile

# Repeat an earlier run exactly from its saved settings
python scripts/run_model.py results/run_results/daily_2025-07-11_relaxed/daily_demo/run_config.yaml

# Also write a short YAML summary (run folder, report, status), as the Snakemake workflow does
python scripts/run_model.py config/runs/daily_demo.yaml --summary daily_demo_summary.yaml
```

`run_model.py` exits with 0 on success, with 1 if the config is invalid or the
solve fails, and with 2 if the solve succeeded but the results analysis failed.
In that last case the run outputs are kept, and you can rebuild the report
later. Unless `logging.console_log` is `false`, Python console output is also
written to `results/run_results/console_logs/<run name>_<UTC time>.log`. HiGHS
writes its solver output directly to the terminal, so it is not in that file;
with `logging.profile: true` the complete HiGHS log of every solve is kept in
the run's `profile/highs/` folder instead.

| Setting | How to set it |
| --- | --- |
| `run.mode` | Choose `daily`, `monthly`, `peak`, `selected_weeks`, `annual`, or `rolling`. The modes and their output behavior are described [below](#run-modes). |
| `run.name` | Required. Give each study a distinct output folder name. It must start with a letter or number, have at most 80 characters, and contain only letters, numbers, `.`, `_`, or `-`. Reusing a name can reuse checkpoints or overwrite outputs in that folder. |
| `run.reference_date` | Use a date in `YYYY-MM-DD` format within 1 April 2025–31 March 2026. `daily` runs that date; `monthly` runs every day in its month. It is ignored for the other modes. |
| `run.operation` | `null` (the default), `cost_optimal` or `tn_practice`: the operation scenario in `config/operation/`, which sets how coal, hydro and trading are dispatched on the shared model characteristics. A run config that sets one of its settings differently is rejected; `--set` still changes one for a run. See [Operation scenarios](09-scenarios.md#operation-scenarios). |
| `run.resume` | `true` reuses compatible completed selected-week solves or rolling checkpoints; `false` solves them again. It has no effect on daily, monthly, peak, or annual runs. Use a new `run.name` when changing study assumptions. |
| `selected_weeks.week_starts` | For `selected_weeks` only, list one or more first days of seven-day test periods as `YYYY-MM-DD` dates. Periods must not overlap; the seven days plus warm-up and look-ahead must fit inside the model year. The dates need not be Mondays. |
| `selected_weeks.warmup_days`, `selected_weeks.lookahead_days` | For `selected_weeks` only, set non-negative whole numbers of extra days before and after each retained week. They affect the solve but are excluded from reported comparisons. The rolling mode always uses its own seven-day accepted window plus one look-ahead day. |
| `selected_weeks.reservoir_initial_soc_fraction` | For `selected_weeks` only, choose a value from 0 to 1 for initial reservoir state of charge where no observed or documented proxy level is available. The default is `0.5`; test sensitivity when the fallback matters. |
| `selected_weeks.soc_boundary_tolerance_pu` | For `selected_weeks` only, the band (share of energy capacity, default `0.05`) around monthly stored-energy targets at a week's boundaries, used when `model/hydro_monthly_stored_energy.csv` is present. |
| `formulation.unit_commitment` | `full` uses binary on/off decisions; `relaxed` uses continuous on/off fractions and is faster but approximate; `none` removes commitment decisions and minimum stable output from formerly committable generators. `annual` requires `none`. Result folders are categorised by this setting: `_UC` (`full`), `_relaxed`, or `_LP` (`none`). |
| `solver.name` | Use `highs`, the solver used by the repository's run workflows. The thread and MIP settings below configure HiGHS. |
| `solver.threads` | Leave as `Default` to use the runner's defaults: 8 for `full`, `relaxed` and an `annual` LP solved with `lp_method: ipm` or `hipo`, 3 for other `none` (LP) runs. Set an integer from 1 to 8 to override the default. `full` uses HiGHS MIP parallelism; `none` uses the parallel dual simplex when more than one thread is selected. `relaxed` uses HiGHS' interior-point solver (IPX) with crossover, which is single-threaded and was about 4× faster than the parallel dual simplex on a relaxed week with the same optimum; its threads are used by the dual-simplex retry. The optional HiPO solver is multi-threaded ([HiPO](#hipo-optional)). |
| `solver.lp_method`, `solver.crossover` | `Default` keeps each mode's solvers. `hipo` switches on the optional HiPO solver in any mode ([HiPO](#hipo-optional)). For `annual` only: `Default` solves the full-year LP (about 2 million rows after presolve) with the dual simplex, `ipm` with HiGHS' interior-point method (IPX) and `simplex` with the simplex. On the battery capacity-expansion LP the IPX interior point was far slower: about 28 minutes to build its starting basis and 21 minutes per iteration, more than 10 hours projected. `crossover` (with `ipm`) runs the final crossover to a basic solution. `auto` (the default) turns it on only with `energy_targets.cap_transfer: shadow_price`, whose cap shadow prices are read from which hours a capped plant runs part-loaded; an interior-point solution without crossover leaves many plants part-loaded and its prices are only of interior-point accuracy, while its energies are close enough for `allocation` and `prorate`. A rolling run with `shadow_price` refuses a `cap_source` solved by the interior point without crossover. |
| `solver.simplex_strategy` | For `annual` and `rolling` only: an integer overriding HiGHS' `simplex_strategy`; `null` (the default) keeps the runner's choice. |
| `solver.parallel_workers` | Leave as `Default` to use 2 workers for independent daily, monthly, or selected-week solves. Set a positive integer to override it. Peak, annual, and rolling runs use one effective worker regardless of this setting. Active workers × effective solver threads cannot exceed the logical CPUs visible to Python. |
| `solver.mip_rel_gap` | Target relative optimality gap for `full` mixed-integer solves; `0.01` means 1%. It is ignored by `relaxed` and `none`. |
| `rolling.time_limit` | For `rolling` only. `Default` sets a per-attempt limit by unit commitment: 300 s for `none`, 700 s for `relaxed` (about 10× a normal coal-only relaxed week), 1,800 s for `full` (a shorter limit saves little: in the `tn_practice` year runs of December 2026, 1,200 s would have saved about 0.6–0.8 h of 7–9 h but left 8–9 of 53 weeks above a 1% gap, against 2–3 at 1,800 s). A positive number of seconds overrides it; `null` removes the limit. LP windows must still reach optimality. If a window fails, it is retried automatically: `relaxed` retries with the dual simplex; `none` and `full` retry with a different HiGHS random seed and then the serial solver. Each window's `solve_attempts` and `solve_attempt_log` record what happened. `null` disables retries, because a stalled solve never returns. It does not apply to `annual`. |
| `rolling.max_time_limit_mip_gap` | For a time-limited `rolling` run with `full` unit commitment, set the largest acceptable reported MIP gap from 0 to 1. `0.10` allows a window stopped at its time limit to be accepted only if its gap is at most 10%. This is separate from `solver.mip_rel_gap`. |
| `rolling.max_windows` | For testing only: stop a rolling run after this many windows. Leave as `null` for a full year. |
| `paths.network`, `paths.results_root` | Input network and output root. Relative paths are resolved from the repository root. |
| `logging.profile` | `true` (the default) turns on detailed run logging and profiling: the run writes the `profile/` folder described in [Run logging and profiling](#run-logging-and-profiling), including the complete HiGHS log of every solve. `false` runs without it. `--profile` / `--no-profile` on the command line override it. |
| `logging.level` | `INFO` (the default), `DEBUG`, `WARNING`, or `ERROR`. `DEBUG` adds the PyPSA and Linopy debug messages to `profile/run.log`. Used only when `logging.profile` is `true`. |
| `logging.sample_interval` | Seconds between resource samples in `profile/resources.csv`; default `1.0`. |
| `logging.console_log` | `true` (the default) copies Python console output to `results/run_results/console_logs/<run name>_<UTC time>.log`. |
| `analysis.enabled`, `analysis.compare_observed` | Build the results report after the run, and include comparisons with observed generation and capacity. Both default to `true`. |
| `energy_targets.*` | How the observed energy of oil and gas, nuclear, bio-power and small hydro is imposed: `target` (exact equalities, the default), `availability`, `must_run`, `energy_cap` or `free`, with the availability and cap settings. See [Releasing the energy targets](06-calibration.md#releasing-the-energy-targets). `energy_targets.hydro` sets how the CEA station generation of the hydro plants is imposed: `weekly` (default), `monthly` or `water_value`, with `hydro_backstop` and `hydro_value_source`. See [Water values](technologies/hydro.md#water-values-optional). |
| `marginal_costs.*` | Marginal-cost overrides (INR/MWh) for every unit of `oil_gas`, `diesel`, `bio_power`, `nuclear` or `small_hydro`, for sensitivity runs; `null` keeps the official costs. |
| `rooftop_solar.include` | `true` (the default) keeps grid-connected rooftop solar as supply, as built. `false` removes its nine area generators before the solve, because the demand series is already net of rooftop output. See [Rooftop solar](technologies/solar.md#rooftop-solar). |
| `demand.monthly_energy_gwh` | Months whose nine area demands are scaled to a target energy (`"YYYY-MM": GWh`). The default scales March 2026, a copy of January in the source, to Grid-India's 12,234 GWh; `{}` keeps the demand as built. See [Demand](02-areas-and-demand.md#demand). |
| `outages.*` | Coal unit availability; off by default (`outages.enabled: false`, static coal `p_max_pu` 0.85). When on, the hourly availability of the 49 committable coal units follows auxiliary consumption, demonstrated capability, the FY2025-26 maintenance and forced-outage record (or optimised maintenance and sampled outages) and, for the seven central stations, their declared capacity. See [Coal availability](technologies/coal-and-lignite.md#availability-maintenance-and-outages). `outages.nuclear: record` (the default when on) runs Kudankulam and MAPS must-run at 1 − auxiliary consumption less their recorded outages, instead of the daily nuclear target; see [Nuclear](technologies/nuclear-gas-diesel-bio.md#availability-and-outages). `outages.grid`: `none` (the default), `actual` (POWERGRID's recorded outages of inter-area circuits and 400/230 kV transformers, April–September 2025) or `optimise` (shutdowns scheduled on low residual-load days); see [Transmission outages](04-transmission-grid.md#transmission-outages-optional). `outages.hydro`: `none` (the default) or `actual` (each hydro station's daily capacity under outage from CEA's daily generation report); see [Hydro outages](technologies/hydro.md#outages-optional). `outages.must_run`: coal plants that run at their availability in every hour (empty by default), scaled per plant by `outages.must_run_share` (defaults: Tamil Nadu's scheduled share of its entitlement at the NLC lignite stations), or for central stations on Tamil Nadu's observed daily curve with `outages.must_run_profile` (null by default); `outages.on_bar`: central stations whose units never stop, at least the station's technical minimum (`on_bar_min_load`, 0.55 of declared capacity, less the other states' observed schedule) and on cost above it (empty by default); `outages.energy_floor`: coal plants that must produce their observed weekly energy (empty by default); `outages.output_cap`: coal plants capped in every hour at their best observed day of the month (empty by default); `outages.off_all_year`: coal plants with no output and no commitment decision (empty by default); `outages.daily_energy`: coal plants fixed at their observed daily energy on Tamil Nadu's daily schedule shape of `outages.daily_energy_shape_stations` (Vallur and NTPL; empty by default); the floor, cap and daily energy count a plant's observed energy net of its REA exports (`outages.export_mapping`, `outages.export_hourly`); see [Must-run plants](technologies/coal-and-lignite.md#availability-maintenance-and-outages). |
| `grid.*` | `grid.two_level: true` gives every Tamil Nadu area a 400 kV bus joined to its existing bus by the area's 400/230 and 400/110 kV transformers (N-1), splits corridors and ties by circuit voltage and moves 400/765 kV plants up; off by default. See [Two voltage levels](04-transmission-grid.md#two-voltage-levels-per-balancing-area-optional). |
| `interstate.*` | `interstate.drawal_limit`: `ttc` (the default) limits Tamil Nadu's drawal from the interstate grid in every hour to Grid-India's declared total transfer capability of the month, `atc` to the available transfer capability, `none` leaves only the per-tie ratings. See [Tamil Nadu import limit](05-imports-and-exports.md#tamil-nadu-import-limit-grid-india). |
| `exchange_trading.*` | `exchange_trading.enabled: true` takes Tamil Nadu's observed power-exchange trades out of the fixed interstate schedule and lets the model buy and sell at the hourly IEX price of Tamil Nadu's bid area; off by default. See [Exchange trading](05-imports-and-exports.md#exchange-trading-at-iex-prices-optional). |
| `ists_re_plants.*` | `ists_re_plants.enabled: true` runs the 13 interstate-connected wind and solar plants at Tuticorin, Karur and Pugalur on their FY2025-26 output and shrinks the area fleets by their capacity; `ists_re_plants.wind_seasonal: true` reshapes every other wind generator to the plants' monthly pattern. Both off by default. See [Interstate wind and solar plants](technologies/wind.md#interstate-wind-and-solar-plants-on-their-real-output-optional). |
| `technologies.*` | Batteries and offshore wind added for a scenario; empty by default, so runs use the model as it is. See [Scenarios](09-scenarios.md#running-investment-scenarios). |

## Queueing runs

Long runs are started in a terminal of their own, not from an editor or an
agent session, so they keep going when that session ends. Several runs are
queued with Snakemake and `queue.smk`: a queue file lists each run's config
file and overrides, and Snakemake solves up to `--cores` of them side by side.

```powershell
snakemake -s queue.smk --configfile config/queue_example.yaml --cores 3 --keep-going --rerun-incomplete --rerun-triggers mtime
snakemake -s queue.smk --configfile config/queue_example.yaml --cores 3 -n   # list what would run
```

```yaml
log_dir: results/queue          # <name>.log and <name>.done of every run
common:                         # every run, before its own settings
  config: config/runs/reference_annual_lp.yaml
  set: [run.mode=rolling, formulation.unit_commitment=full, run.resume=true]
runs:
  floor_year:                   # the run name (run.name)
    set: ['outages.energy_floor=["Mettur TPS"]']
  cap_year:
    extends: floor_year         # floor_year's config and settings, then its own
    set: ['outages.output_cap=["Mettur TPS"]']
```

Each run takes one of the `--cores` slots: a unit-commitment window uses
about one core whatever `solver.threads` says (1.1 cores on average in the
FY2025-26 full-UC year runs). Runs earlier in the file start first. A run
writes `<name>.log` to `log_dir` and, when it finishes, `<name>.done`. A run
that stops (an error, Ctrl+C, a closed terminal) has no `.done`, so the next
invocation starts it again, and with `run.resume: true` a rolling run
continues from its last finished window. Runs with a `.done` are skipped;
delete it to run one again. `--rerun-triggers mtime` keeps finished runs from
running again when the queue file changes.

### HiPO (optional)

HiPO is HiGHS' newer interior-point solver. It is off by default;
`solver.lp_method: hipo` switches it on for every solve of a run:

| Formulation | Default | `lp_method: hipo` |
| --- | --- | --- |
| `relaxed` | IPX with crossover; dual-simplex retry | HiPO with crossover; dual-simplex retry |
| `full` | MIP with HiGHS' own choices | MIP with HiPO for the root LP and analytic centre (`mip_lp_solver`, `mip_ipm_solver`); retries without HiPO |
| `none` (weeks, days) | dual simplex | HiPO with crossover; dual-simplex retry |
| `annual` | dual simplex | HiPO (crossover as `solver.crossover`) |

HiPO needs a HiGHS build that includes it, which the PyPI `highspy` in
`requirements.txt` does not ([TZ-HiGHS environment](#tz-highs-environment));
a `hipo` run stops at once without it. HiPO uses its augmented Newton
system: with HiPO's own choice (normal equations) it stalled near the optimum
on a relaxed week and fell back to IPX. Week 1 (1–8 April 2025) through
`run_model.py`, December 2026:

| Week 1 | HiGHS 1.15.1, default | TZ-HiGHS, `hipo` |
| --- | --- | --- |
| `relaxed`, solve | 71 s (IPX) | 23 s; same objective and Tamil Nadu prices |
| `full`, solve | 44 s, gap 0.19% | 68 s, gap 0.006% (TZ-HiGHS without HiPO: 55 s, gap 0.15%) |
| `none`, solve | 2.8 s (simplex) | about 5 s |

On a year of weekly LPs (tn_practice with every coal unit on or off for the
year, so no commitment decisions; 77,000 rows per week after presolve,
December 2026), HiPO solved the 53 weeks in 8.1 minutes of HiGHS time, the
parallel dual simplex in 16.7 and HiPO with its own Newton system in 19.0. IPX,
run on the first 13 weeks, took 1.5 times as long as HiPO per week. All found
the same optimum to within 0.044% per week.

The model asks HiGHS for IPX by name (`solver=ipx`). HiGHS' own `ipm`
setting starts HiPO with the normal equations in builds that include HiPO, so
until 16 December 2026 relaxed runs in a TZ-HiGHS `.venv` used that instead of
IPX (same optimum, 1.4 to 1.8 times as long).

On the annual battery capacity-expansion LP (tn_practice, 15 million rows,
3.9 million after presolve; December 2026) HiPO with the augmented system
stalled near a 1% gap after about 12 minutes and handed the LP to IPX, which
was at iteration 20 after six hours; the same LP without batteries converged
in 12 minutes. The nine battery capacities were dense columns (26,280 entries
each), so the annual LP now gives each optimised capacity a copy per week
(`scripts/capacity_periods.py`); IPX then finds no dense column. With the
copies the normal equations work (they overflowed before): one run reached a
3e-6 gap in 16 minutes, a second run of the same LP stalled at 1.4e-3 after
15 minutes (HiPO's path differs between runs); the augmented system stalled
at 4e-3. HiPO gives up after five short steps in a row and restarts with IPX,
which takes hours, so the expansion LP stops at a 1e-5 gap (about 3 million
INR of a 300 billion INR year, the annual cost of about 1 MW of battery)
when HiPO gets there. Both are annual-only
settings, `solver.hipo_system` (`Default` = augmented, `normaleq`, `choose`)
and `solver.ipm_optimality_tolerance` (`Default` = 1e-7), which
`config/workflow.yaml` sets for the capacity-expansion run. IPX from scratch
on the LP with the copies (no dense columns) was at iteration 54, still at a
0.6 gap, after 8.7 hours (the no-battery annual LPs took 115 to 163
iterations in 3.6 to 4.7 hours); the workflow therefore sizes capacities on
the rolling model by default (`capacity_expansion.method: rolling`,
[Scenarios](09-scenarios.md)).

The full-UC MIP is path-dependent, so one week's time is not a verdict; with
HiPO its schedule was 0.18% cheaper. A neighbour bus can get a different but
equally optimal price from a different solver (Puducherry, week 1). The
window logs' `lp_solver` column names the solver of every window.

### TZ-HiGHS environment

HiPO needs a HiGHS build that includes it.
[TZ-HiGHS](https://github.com/transition-zero/TZ-HiGHS) (TransitionZero;
a research prototype, not an official HiGHS release) installs as `highspy`,
so it must not share an environment with the PyPI `highspy`. Build a second
environment with the same packages as `.venv` and swap HiGHS. PyPSA depends
on `highspy`, so the first install brings the PyPI build back: remove it and
install TZ-HiGHS without dependencies.

```powershell
uv pip freeze --python .venv\Scripts\python.exe | Where-Object { $_ -notmatch '^highspy' } | Set-Content -Encoding utf8 freeze.txt
uv venv .venv-tzhighs --python 3.11
uv pip install --python .venv-tzhighs\Scripts\python.exe -r freeze.txt
uv pip uninstall --python .venv-tzhighs\Scripts\python.exe highspy
uv pip install --python .venv-tzhighs\Scripts\python.exe --no-deps tz-highspy tz-highspy-extras --find-links https://github.com/transition-zero/TZ-HiGHS/releases/expanded_assets/v1.0.0
```

Then run with that environment's Python and `lp_method: hipo`, for example
`.venv-tzhighs\Scripts\python.exe scripts/run_model.py config/runs/reference_annual_lp.yaml --set solver.lp_method=hipo --set run.name=reference_annual_lp_hipo`.
TZ-HiGHS also runs the other solvers, so it can instead replace HiGHS in
`.venv` itself (the last two commands with `.venv`); runs then use HiPO only
where `lp_method: hipo` asks for it. `requirements.txt` stays on the PyPI
build, and a later `uv pip install -r requirements.txt` into `.venv` puts it
back over TZ-HiGHS.
On Windows, HiPO crashes the Python process if pandas is imported before
`highspy`: its library then runs on pyarrow's 2020 copy of the C++ runtime.
`run_model.py` imports `highspy` first. In a notebook or another script, put
`import highspy` before every other import; otherwise a `hipo` run stops
with an error naming the runtime instead of crashing.
The release's licence notes are incomplete (a note of 9 December 2026 lists
LGPL-2.1 code from CSparse in every build), so check them before
redistributing the environment.

## Run modes

| Mode | Period solved | State between periods |
| --- | --- | --- |
| `daily` | The 24 hours of `run.reference_date` | One independent day. |
| `monthly` | Each day in the month of `run.reference_date`, solved separately | Commitment and storage state do not carry between days. |
| `peak` | The continuous Monday–Sunday week containing the annual maximum hourly demand | One 168-hour solve. |
| `selected_weeks` | Each seven-day period in `selected_weeks.week_starts`, with configured warm-up and look-ahead | Each period is independent; observed reservoir levels constrain its boundaries. |
| `annual` | All 8,760 hours in one continuous no-unit-commitment LP | No rolling boundaries or look-ahead. Daily and build-defined weekly operating targets remain constraints inside the one model. Requires `formulation.unit_commitment: none`. |
| `rolling` | All 8,760 hours in consecutive windows; seven days accepted and one day used for look-ahead | Commitment, dispatch history, and storage state carry between windows. |

Every mode applies the energy targets of the run config and writes
comparison tables, validation, and a plot. Daily and peak runs also save a
solved network in their run folder; selected weeks save one network per week,
and rolling runs save retained checkpoints. Annual and short continuous runs
save one solved network. Output goes under
`results/run_results/<mode_label>/<run_name>/`. The mode label may include a
date or period and ends with the unit-commitment category: `_UC` for `full`,
`_relaxed` for `relaxed`, and `_LP` for `none`.
`run_model.py` prints the exact path after each run. Coal and nuclear unit
outages (planned maintenance and forced outages) and, with `outages.grid`,
transmission outages apply only with `outages.enabled: true`; no mode
introduces other equipment faults.

**Rolling runs.** Each optimization covers eight days: the first seven are
accepted and exported, while the eighth supplies look-ahead and is
re-optimized in the next window. Generator dispatch and consecutive on/off
history, plus storage state of charge, are passed across weekly boundaries;
the first window starts with the coal units online
([Initial commitment state](technologies/coal-and-lignite.md#initial-commitment-state)).
With `formulation.unit_commitment: relaxed`, the runner carries fractional
status, dispatch, and recent fractional start/shut-down history across weekly
boundaries. Completed windows are checkpointed under the run folder's
`weekly_networks/` (for `config/runs/rolling_relaxed.yaml`,
`results/run_results/rolling_2025-04-01_2026-03-31_relaxed/rolling_relaxed/weekly_networks/`);
keep `run.resume: true` to continue an interrupted run. The final one-day
window has no look-ahead because it reaches the end of the available input
horizon. The full-year relaxed run takes about an hour.

`window_log.partial.csv` is updated after each completed window and
`window_log.csv` is written at the end. Each row includes wall time for model
construction and solving, process CPU seconds, average CPU cores used (CPU
seconds divided by wall seconds), and sampled peak process memory and thread
count. Peak values are sampled every 0.5 seconds, so short spikes may be
missed. The thread count covers the whole Python process and may include
library threads in addition to HiGHS threads. The same metrics are stored in
each window's checkpoint JSON. Resumed checkpoints created before these
metrics were added will have empty values for the new columns.

Annual and rolling runs also write `hydro_asset_daily_generation.csv` (daily
generation of each hydro asset with a CEA target) and
`hydro_asset_monthly_comparison.csv` (its months against CEA). An annual run
also writes `hydro_water_values.csv`: every CEA hydro constraint with its dual
and water value.

**Selected weeks.** Every date in `selected_weeks.week_starts` is the first
day of an independent seven-day test period. Each optimization also includes
`warmup_days` before the retained week and `lookahead_days` after it. Only the
seven test days enter the reported comparison. The complete solved network,
daily tables, validation, and plot for each week are written to
`week_YYYY-MM-DD/` in the run folder, for example
`results/run_results/selected_weeks_UC/<run_name>/week_2025-04-07/` for full
unit commitment; combined outputs and `selected_week_log.csv` are in the
`<run_name>/` folder. With `run.resume: true`, a completed week is reused when
its model version, solver, MIP gap, warm-up, look-ahead, and reservoir
initial-SOC settings match the current run. Reservoir state does not transfer
across gaps between selected weeks; each solve uses observed storage at its
boundaries ([Hydro](technologies/hydro.md#storage-across-solves)). A full
rolling run is still required when the study question needs endogenous
chronological carry-over rather than observed boundary conditions.

Resumed rolling windows and selected weeks are reused only if they were
solved with the same input network, checked with a content fingerprint of the
network including any scenario technologies. Checkpoints written before this
check existed are solved again once.

## Run logging and profiling

With `logging.profile: true` (the default), every run writes a `profile/`
folder inside its output directory. It records the solver logs and where
wall-clock time, CPU time, and memory go, so run-time improvements can be
targeted and measured. The runner prints a short summary at the end of the
run, and the results report includes it. To run without it:

```powershell
python scripts/run_model.py config/runs/rolling_relaxed.yaml --no-profile
```

| File | Contents |
| --- | --- |
| `run.log` | Timestamped runner, PyPSA, and Linopy messages, and one line for every phase longer than 1 s |
| `events.jsonl` | One record per phase (for example `run_rolling/window/optimize/build_model`): wall and CPU seconds, average cores, memory at the end, sampled peak memory, and the window, week, day, or solve attempt |
| `solves.jsonl`, `solves.csv` | One row per solver attempt. The time is split into PyPSA model build, custom constraints, LP-file write, HiGHS model read, HiGHS solve, remaining Linopy transfer, and solution and dual assignment. Each row also has the model size before and after presolve, the largest constraint groups, iteration counts, and MIP statistics (nodes, gap, time to the first incumbent, LP iterations by source) |
| `highs/*.log` | The complete HiGHS log of every attempt |
| `resources.csv` | Resource timeline, by default every second: process memory, CPU cores in use, threads, system CPU, available memory, and the active phase |
| `environment.json`, `run_status.json` | Package versions, hardware, Git revision, and run settings; final status, any error, totals, and peak memory |
| `summary.txt`, `summary.json` | Phase totals and shares of the run, the solve-time breakdown, and the slowest solves |

Rolling runs also add the accepted attempt's breakdown to each window's
`profile_*` columns in `window_log.csv`. A failed or interrupted run still
writes its profile. A repeated run keeps the earlier profile in
`profile_history/`. To rebuild one summary, or to compare runs side by side:

```powershell
python scripts/summarize_run_profile.py results/run_results/<label>/<run_name>
python scripts/summarize_run_profile.py <run A folder> <run B folder>
```

## Notebooks and other runners

**Peak week.** The peak-week notebooks are kept in `notebooks/`:

- `notebooks/9BA_run_peakday_2025_26.ipynb` selects the Monday–Sunday week
  containing the annual statewide demand peak, runs HiGHS unit commitment,
  validates nodal balances and corridor limits, and writes
  `results/tamil_nadu_9ba_2025_26.nc`. The exploratory mixed-integer solve uses
  a 1% relative MIP-gap tolerance; this keeps runtime proportionate after
  adding exact daily oil-and-gas energy targets, while remaining proportionate
  to the input-data uncertainty and retaining a near-optimal commitment
  schedule.
- `notebooks/analyze_peak_week.ipynb` reads that solved network through the
  shared result-analysis package and analyzes system dispatch, storage,
  commitment, balancing-area supply and demand, net imports, corridor flow and
  congestion, installed district capacity in absolute MW and as a statewide
  share, area renewable generation, and hourly ramp adequacy.

Run the peak-week notebook before the analysis notebook. Start Jupyter from
the repository root so both notebooks resolve the same paths. Neither
notebook creates equipment faults, forced outages, or contingency scenarios.
If peak mode was run with `scripts/run_model.py` instead, its run folder, for
example `results/run_results/peak_2025-07-07_UC/baseline/` when
`formulation.unit_commitment: full` and `run.name: baseline`, already has a
results report and can be passed to either analysis script.

**Rolling year.** After a rolling run is complete, its `results_report.html`
gives the standard summary. For interactive exploration, open
`notebooks/analyze_rolling_year.ipynb` and run all cells. It checks the
8,760-hour retained chronology and state handoffs, compares monthly and annual
modeled generation with the observed FY2025-26 workbook, reports full-load
hours, and shows unit commitment, storage, corridor loading and the coal
fleet's operation. The peak-week and rolling-year notebooks use the same
calculations, carrier taxonomy, plot styling, and output schema from
`scripts/results_analysis/`. Tables and figures are saved under each run's
`analysis/tables/` and `analysis/figures/` directories;
`analysis_manifest.json` records the source networks, horizon,
unit-commitment formulation, schema version, and Git commit. The same analysis
can be run without Jupyter:

```powershell
python scripts/analyze_results.py results/tamil_nadu_9ba_2025_26.nc
```

**Weekly peak days.** For a wider seasonal check, run:

```powershell
python scripts/run_9ba_weekly_days_2025_26.py
```

This selects the highest-energy-demand day from each Monday-Sunday week,
including the partial weeks at the FY boundaries, and solves all 53 days as
independent 24-hour unit-commitment problems. It compares modeled daily coal,
oil and gas, nuclear, hydro, solar, wind, and like-for-like total generation
with `data/source/TamilNadu_FY2025-2026_Electricity_Power_Generation_daily.xlsx`.
Each independent solve replaces the full-year oil-and-gas target with that
date's observed daily energy target. The workbook's Other RES series is
blank, so modeled bio-power and small hydro are reported without an
observed-error statistic. Tables and figures are written to
`results/weekly_days/`. The runner does not introduce equipment faults or
outages.

**July month.** `python scripts/run_9ba_month.py` solves all 31 days of July
2025 as independent 24-hour unit-commitment problems, covering all 744 July
hours at a 1% MIP tolerance. It enforces each day's gas, nuclear, bio-power
and small-hydro equality targets and writes validation results, daily and
monthly comparison tables, and a comparison plot under
`results/monthly/2025_07/`. A continuous 744-hour formulation was also
attempted, but its approximately 370,000 binary variables produced no feasible
integer schedule after about 112 minutes. The daily formulation does not carry
commitment or storage state between dates; each storage unit is cyclic within
its day. It is suitable for monthly generation and renewable-profile
comparison, rather than month-long chronological commitment or storage
analysis.

**Comparing runs.** `scripts/compare_energy_target_runs.py` compares solved
runs by month against observed generation, and `scripts/plot_price_comparison.py`
compares a run's Tamil Nadu price with the IEX day-ahead price.
`python scripts/make_doc_figures.py` redraws the maps and figures of the
[model guide](README.md#figures).
