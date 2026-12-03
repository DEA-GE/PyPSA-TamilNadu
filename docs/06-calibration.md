[Model guide](README.md) › **6 Calibration**

# Calibration to observed generation

## Observed data

| Data | Use |
|---|---|
| `data/model_inputs/niti_dashboard_annual_generation_FY2025_26.csv`: NITI Dashboard annual generation by carrier (132,210.74 GWh in total) | Annual `generation_comparison` tables of full-year runs and analyses |
| `data/source/TamilNadu_FY2025-2026_Electricity_Power_Generation_daily.xlsx`: daily generation in MU by carrier (sheet `Electricity_Power_Generation_`) | Daily oil-and-gas and nuclear targets; daily, monthly and partial-period comparisons |
| `data/model_inputs/niti_iced_tamil_nadu_monthly_generation.csv`: NITI Dashboard (ICED) monthly generation by plant, matched to model units in `niti_iced_plant_mapping.csv` | Plant-level availability of released runs; plant comparisons |
| Tamil Nadu Outlook FY2025-26 monthly bio-power and small-hydro generation | Month-prorated targets |
| `data/model_inputs/cea_hydro_monthly_generation_FY2025_26.csv`: CEA monthly station generation | Hydro calibration (unobserved cascades, Kadamparai, Upper Aliyar) |
| `data/source/Capacity_Metatable_Data_Sept26.xlsx`: Tamil Nadu installed capacity (latest dated row set, 2026-27) | `installed_capacity_comparison` tables |

FY2025-26 annual generation (NITI Dashboard, GWh): coal 65,299.01, wind
24,200.81, solar 19,690.99, nuclear 15,683.96, hydro 5,589.67, oil and gas
1,244.73, small hydro 307.56, bio-power 194.01. The NITI totals have no daily
chronology, so monthly and partial-period comparisons use the daily
workbook, which is observed generation, not an availability profile. Its
Other RES series is blank. Its solar series sums to 15,264 GWh against
19,691 GWh in the monthly series used for calibration
([methodology, §6](solar-availability-methodology.md#6-limitations-and-open-questions)).

![Annual generation by technology, model against observed](figures/generation_vs_observed.png)

*Annual generation of the [reference run](08-results.md#the-reference-run)
against observed. Small hydro matches its availability. Oil and gas (−95%) and
bio-power (−23%) stay below their monthly energy caps, which are maxima: at
their costs the LP uses them only in the dearest hours. Nuclear is 7.8% low
(net of auxiliary consumption, against NITI's gross figure;
[Nuclear](technologies/nuclear-gas-diesel-bio.md#availability-and-outages)),
coal 20.8% and hydro 7.4%; wind is 4.9% and solar 1.1% high.*

![Monthly generation of coal, hydro, solar and wind, model against observed](figures/generation_monthly.png)

*The four technologies without energy targets, by month.*

## Energy targets

By default the run scripts impose the observed energy of four carriers over
the exact period solved (`scripts/period_energy_targets.py`). The targets are
not stored as PyPSA `GlobalConstraint`s, because a single fixed constant
cannot follow the solved period; the loaded `model/` network therefore has no
energy targets, and `network.optimize(...)` on it is feasible but not
calibrated.

| Carrier | Constraint | Source | FY2025-26 |
|---|---|---|---:|
| Oil and gas | one equality per solved day | daily workbook | 1,241.45 GWh |
| Nuclear | one equality per solved day | daily workbook | 15,143.75 GWh |
| Bio-power | one month-prorated equality per week or period | Tamil Nadu Outlook | 194.01 GWh |
| Small hydro | one month-prorated equality per week or period | Tamil Nadu Outlook | 307.56 GWh |

Rolling and selected-week runs apply the bio-power and small-hydro equality
per accepted week; daily, monthly and peak-week runs over the solved period.
Gas and nuclear comparison errors are therefore calibrated by design: exact
target matching is an imposed condition. The unobserved hydro cascades have
their own weekly targets ([Hydro](technologies/hydro.md#unobserved-cascades-calibrated-to-cea-generation)).

## Releasing the energy targets

The `energy_targets` section of a run config replaces the equalities per
carrier (`oil_gas`, `nuclear`, `bio_power`, `small_hydro`;
`scripts/energy_target_policy.py`):

- `target`: the observed-energy equalities above (default).
- `availability`: no equality. Each dispatchable unit's `p_max_pu` is scaled,
  per `availability_period` (`monthly` or `daily`), so that the carrier's
  available energy equals the observed energy; existing outages and
  commissioning dates (zero availability) are kept and no unit exceeds 1.0.
  Cost optimisation then decides how much of that energy is used, so the
  carrier follows the observed seasonal pattern only if its marginal cost
  places it in the merit order.
- `must_run`: as `availability`, with minimum output equal to the scaled
  availability, so the carrier produces exactly its available energy whatever
  its cost (nuclear is must-run under the grid code).
- `energy_cap` (`oil_gas` and `bio_power` only): no equality. Units get a
  flat availability (`oil_gas_cap_availability`, default 0.9;
  `bio_power_cap_availability`, default 0.6) and their energy over each
  `cap_period` (`annual` FY2025-26, `monthly`, or `weekly`: Monday to Sunday,
  the sum of the observed days) is capped at the observed
  energy: per ICED plant for oil and gas (plants that did not generate get a
  zero cap), for the whole carrier for bio-power. This is how CEA's planning
  studies treat fuel-limited gas and biomass (NEP 2022-32 §5.6.11: gas fuel
  "limited as per the actual gas based generation during 2021-22"; Optimal
  Generation Mix 2029-30 §7.7: biomass annual PLF of 25–30%; availability 90%
  and 60% in the NEP and the 2026 Tamil Nadu resource-adequacy report). Caps
  are exact in the annual mode; shorter solves get them through `cap_transfer`
  (below).
- `free`: no equality and the network's own availability.

**Plant-level availability.** With `availability_source: plant` (the
default), oil and gas and nuclear are scaled plant by plant. Each plant
receives the carrier's observed energy in the period (the daily budgets above)
times its share of the carrier's monthly generation in the NITI Dashboard
(ICED) plant data (`data/model_inputs/niti_iced_tamil_nadu_monthly_generation.csv`,
built by `scripts/data_preparation/prepare_niti_iced_monthly_generation.py`;
plants are matched to model units in
`data/model_inputs/niti_iced_plant_mapping.csv`). Plants that did not generate
get no availability (see [Oil and gas](technologies/nuclear-gas-diesel-bio.md#oil-and-gas) and
[Nuclear](technologies/nuclear-gas-diesel-bio.md#nuclear) for the plants affected). Bio-power and small hydro are
observed only as state totals and are always scaled per carrier;
`availability_source: carrier` scales oil and gas and nuclear the same way.
With carrier-level scaling the monthly availability reaches the observed
energy in every month for all four carriers; with plant-level scaling only the
Kudankulam months above nameplate fall short.

Units on a fixed schedule (`p_min_pu` equal to `p_max_pu`: the export
reservations, 5,491 GWh of nuclear and 5 GWh of bio-power) are never rescaled;
their energy is subtracted from the observed total (per plant) first. Minimum
outputs above the new availability are lowered to it.

Released runs use the official station costs of each technology chapter; they
are not fitted to observed generation. Where a released run departs from
observations, that is evidence for a missing constraint, assessed separately.
`config/runs/annual_released.yaml` releases all four carriers, with nuclear
must-run:

```yaml
energy_targets: {oil_gas: availability, nuclear: must_run,
                 bio_power: availability, small_hydro: availability}
```

**Caps in shorter solves.** A rolling window cannot see the rest of the year,
so `cap_transfer` sets how a cap reaches solves shorter than its period (the
annual mode solves whole periods and always enforces caps exactly):

- `allocation` (the default) is two-stage: an annual LP with the same caps
  (`cap_source`, by default the [reference run](08-results.md#the-reference-run)
  `config/runs/reference_annual_lp.yaml`, which must be run first) allocates
  the fuel over the year, and each plant's daily dispatch in it becomes its
  cap, summed over the days a window solves. Committed days and the look-ahead
  day get separate caps, grouped per month. `cap_source` is not checked for
  matching settings: after changing the network or the outages, rerun the
  annual LP under a new name and point `cap_source` at it.
- `prorate` gives each solve the cap times its share of the period's hours.
- `shadow_price` is experimental: it recovers each cap's shadow price from the
  annual LP (price minus marginal cost in hours the plant runs part-loaded,
  or the midpoint of the bounds from hours it is off or at full output), adds
  it to the plant's marginal cost and drops the cap (zero caps stay). The
  annual LP must then give a basic solution: when it is solved with
  `solver.lp_method: ipm`, run it with `energy_targets.cap_transfer:
  shadow_price` so that `solver.crossover: auto` turns crossover on (or set
  `crossover: true`); a source solved without crossover is refused.

Caps whose solved hours span several months are written sparsely: one
auxiliary energy variable per month, defined over that month's hours, and one
row capping their sum. `config/runs/annual_capped_annual.yaml` and
`annual_capped_monthly.yaml` compare annual and monthly caps. The
monthly-cap annual LP solved in 169 minutes; the annual-cap one did not
finish: after about 2.3 h HiGHS stopped the presolved LP short of optimality
and restarted a single-core dual simplex on the full LP, which was stopped
after 3.8 h. Each annual cap was then one very dense row (bio-power: about
80 units × 8,760 hours), the likely cause; the annual-cap annual LP has not
been rerun with the sparse caps.

In the relaxed rolling year (`config/runs/rolling_relaxed_cap_allocation.yaml`
and `rolling_relaxed_cap_shadow_price.yaml`, 63–67 min each), allocation kept
bio-power at 190 GWh against its 189 GWh cap and gas at 180 GWh, matching the
annual LP. The shadow-price transfer produced 679 GWh of bio-power: its cost
plus a small scarcity adder sits close to typical prices, so the different
prices of rolling relaxed unit commitment swing it, and a month whose cap did
not bind in the annual LP (January) gets no adder at all. It needs further
development (for example keeping a prorated cap as a backstop) before use.

**Outputs.** Each run writes `energy_target_availability.csv` (observed,
scheduled and available energy per carrier and period, and any shortfall) and
`marginal_cost_overrides.csv`; the resolved policy is in `validation.json`. A
non-default policy changes the checkpoint fingerprint, so rolling runs do not
resume from checkpoints solved with other targets.
`scripts/compare_energy_target_runs.py NAME=RUN_DIR ... --output DIR` compares
solved runs by month: energy by carrier against observed generation, oil and
gas and nuclear energy by plant against the ICED plant data, the
load-weighted Tamil Nadu price, and operating cost by carrier.

## Marginal-cost overrides

The `marginal_costs` section overrides the marginal cost of every unit of
`oil_gas`, `diesel`, `bio_power`, `nuclear` or `small_hydro` (INR/MWh) for
sensitivity runs; `null` keeps the official costs.
