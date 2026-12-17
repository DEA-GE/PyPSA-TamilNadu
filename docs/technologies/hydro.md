[Model guide](../README.md) › Technologies › **Hydro and small hydro**

# Hydro and small hydro

Hydro is modelled with its water. Reservoirs are stores on water buses,
turbines are links that take water from one reservoir, deliver power to the
grid and pass the water to the next reservoir downstream, and observed
readings and inflows drive the stores. Small hydro follows its observed
monthly energy.

## Hydro

Conventional hydro has 2,219.2 MW: 55 turbine links (1,974.2 MW, including
the 400 MW Kadamparai pumped-storage plant), 14 run-of-river units (210 MW)
and the Suruliyar storage unit (35 MW). Most of it is in the Coimbatore area
(1,404 MW). Observed FY2025-26 generation was 5,589.67 GWh, which equals the
CEA monthly station data in every month.

### Assets and representation

`data/model_inputs/hydro_asset_registry.csv` classifies the inventory's hydro
units by `asset_id`, `match_regex`, representation, data status, `max_hours`,
MW source and notes. `data/model_inputs/hydro_fleet_reconciliation.csv`
records differences between official plant MW and reference or grouped hydro
figures, and source-only assets that must not be silently added; it prevents
double counting. The representations:

- **Water stores and links.** Mettur, Periyar and the cascades — PAP
  (Parambikulam–Aliyar, with Sholayar, Sarkarpathy and Aliyar), Kodayar,
  Kundah, Pykara/Moyar and Papanasam/Servalar — use water `Store`s on water
  buses and turbine, pump or transfer `Link`s, so that upstream discharge is
  routed downstream. Non-generating spill links release surplus water to
  downstream sinks.
- **Pumped storage.** Kadamparai has separate pump and generation links.
- **Run-of-river.** Lower Mettur and Bhavani Kattalai are generators whose
  availability follows the observed releases of the reservoir upstream.
- **Storage unit.** Suruliyar is a non-pumping `StorageUnit` (720 hours).

The diagrams show the cascades as modelled in `model/links.csv`. Reservoirs
and pondages are stores; a labelled arrow is a turbine with its electrical
rating, an unlabelled arrow a water transfer, a dotted arrow spill or an
observed release, and the thick arrow Kadamparai's pump. Reservoirs marked *measured* follow their daily readings. The
Suruliyar storage unit and the run-of-river units are not drawn.

```mermaid
flowchart LR
    subgraph PAP["Parambikulam–Aliyar and Kadamparai (Coimbatore)"]
        PB[("Parambikulam<br/>measured")] --> TH[("Thunacadavu")]
        TH -->|"Sarkarpathy 30 MW"| LA[("Lower Aliyar")]
        PB -->|"Contour and Aliyar Feeder canals"| LA
        SH[("Sholayar<br/>measured")] -->|"Sholayar I 84 MW"| LA
        KD[("Kadamparai<br/>upper")] -->|"Kadamparai 400 MW"| UA[("Upper Aliyar")]
        UA ==>|"pump 400 MW"| KD
        UA -->|"Aliyar 60 MW"| LA
        UA -.-> LA
        PB -.-> PD(["downstream"])
        SH -.-> PD
        LA -.-> PD
    end
```

```mermaid
flowchart LR
    subgraph NIL["Kundah and Pykara–Moyar (Coimbatore, the Nilgiris)"]
        UB[("Upper Bhavani")] -->|"Kundah I–V 555 MW"| KP[("Kundah pondage")]
        KP -->|"Parsons Valley 30 MW"| KDS(["downstream"])
        KP -.-> KDS
        PY[("Pykara")] -->|"Pykara 59.2 MW"| GF[("Glenmorgan<br/>forebay")]
        GF -->|"Pykara Ultimate 150 MW"| MP[("Moyar pondage")]
        MP -->|"Moyar 36 MW"| PYD(["downstream"])
        MP -.-> PYD
    end
```

```mermaid
flowchart LR
    subgraph SOUTH["Kodayar and Papanasam–Servalar (Tirunelveli)"]
        UK[("Upper Kodayar")] -->|"Kodayar I 60 MW"| KF[("Kodayar II<br/>forebay")]
        KF -->|"Kodayar II 40 MW"| KDD(["downstream"])
        UK -.-> KDD
        PN[("Papanasam<br/>measured")] --> SV[("Servalar")]
        SV -->|"Servalar 20 MW"| LP[("Papanasam<br/>lower pondage")]
        PN --> LP
        LP -->|"Papanasam 32 MW"| PR(["river"])
        LP -.-> PR
    end
```

```mermaid
flowchart LR
    subgraph SINGLE["Single reservoirs"]
        MT[("Mettur, Erode<br/>measured")] -->|"Mettur Dam and Tunnel 250 MW"| MD(["downstream"])
        MT -.-> MD
        PE[("Periyar, Madurai<br/>measured")] -->|"Periyar 168 MW"| PED(["downstream"])
        PE -.-> PED
    end
```

Electrical capacity and hydraulic storage are kept separate. Every turbine
link and run-of-river generator takes `p_nom` from the official Tamil Nadu
generation inventory; reservoir volume, head and efficiency never rescale that
MW value. Each water `Store` is measured in the electricity its own plant
would generate from the stored volume, so every turbine link has efficiency
1.0. Where a store represents a group reservoir, it affects only water and
storage. `model/hydro_capacity_validation.csv` lists every official capacity
record, its model component and connected store, the storage aggregation
treatment and the capacity check. Sholayar's 109 MW, Kundah's 585 MW,
Pykara's 61.2 MW and Moyar's 38 MW source-table values are flagged there as
reference or system totals only, not model capacities.

`model/hydro_reservoir_parameters.csv` gives every hydraulic component's
reservoir, MW and MWh basis, fixed head, efficiency, storage source, data
quality and stated proxy or assumption. `model/hydro_assumptions_report.csv`
isolates all entries that are not high-quality observations.

### Inflows and observed storage

`data/reservoirs/tn_reservoir_daily_FY2025_26.csv` is the model-ready daily
observation table: one `date`/`reservoir` row with storage and full capacity
in M.cft, inflow and outflow in cusecs, converted daily volumes, calibrated
live storage fractions where available, source URL, and validation and quality
fields. It covers 365 dates and 19 named reservoirs. It is produced by
`scripts/scrape_tn_reservoirs.py` from the Tamil Nadu Agriculture
department's daily pages; the script checks printed page dates and repeated
snapshots before accepting records. Pages repeated across many dates are
replaced by linear interpolation between the trusted readings around them
(`quality_flag` `interpolated_repeated_snapshot`). Three isolated storage
errors are corrected and flagged: Parambikulam on 19 February 2026 (a
misplaced comma, 1,250 for 12,500 M.cft) and Sholayar on 18 November 2025 and
7 February 2026, whose storage dipped by 270 and 500 M.cft while the reported
level fell smoothly; their storage is re-read from the level between the
readings of the day before and after (4,625 and 1,324 M.cft). These two are
the only readings of the five measured reservoirs that stray more than 2% of
capacity from the stage-storage relation. `python scripts/scrape_tn_reservoirs.py
--repair-only` applies the corrections to the existing table without
scraping. The wide daily table and the suspicious-snapshot audit are also in
`data/reservoirs/`.

Volumes use `1 cusec-day = 0.0864 M.cft` and are converted to
electricity-equivalent energy by
`MWh = 0.0771634 × volume_M.cft × head_m × efficiency`, with a configurable
first-pass efficiency of 0.90 and documented fixed heads. The build does not
allocate observed statewide hydro generation as inflow. Where an agriculture
series does not correspond directly to a plant, the model uses a labelled
connected-reservoir proxy or neutral endogenous pondage; it does not copy
absolute volume between reservoirs.

A storage reading is the stock at the start of its model day, so model day d
runs from the reading of d to that of d + 1. The inflow and outflow published
with a reading describe the 24 hours before it: with the flows of d + 1,
storage change equals inflow minus outflow far more closely in all 19
reservoirs of the table (median daily residual for Mettur 27 against
56 M.cft, Periyar 1.2 against 12.4, Parambikulam 1.1 against 11.6). The build
therefore gives model day d the flows reported on d + 1 (the last day keeps
its own): the natural inflows of the five measured reservoirs, the Pechiparai
inflow behind the Upper Kodayar estimate, and the Mettur and Bhavanisagar
releases that set the run-of-river availability
(`flow_over_model_day` in `scripts/build_9ba_model.py`). Builds before
2 December 2026 used the flows of d itself.

`model/hydro_reservoir_inflow.csv` records the daily source-derived inflow
and `model/storage_units-inflow.csv` the hourly inflow of the Suruliyar storage
unit; inflows to water buses are `water_inflow` generators.
`model/hydro_observed_soc.csv` gives dated MWh and fractional storage targets
with source and quality.

### Storage across solves

- **Selected weeks** use the nearest observed daily storage at the start of
  each independent period and constrain the nearest observed storage at its
  end. `selected_weeks.reservoir_initial_soc_fraction` is only a fallback for
  assets without an observed or documented proxy level. Since December 2026
  each selected week (and peak week) also gets the CEA station generation of
  its seven retained days, as the rolling runs do: with `energy_targets.hydro:
  weekly` or `monthly` each asset's CEA month prorated to those days, with
  `water_value` the annual-LP allocation caps. Before, only the reservoir
  boundaries limited the turbines, and twelve selected weeks generated
  2,075 GWh of hydro against 1,203 GWh in the NITI daily record (now 1,253;
  the rolling run 1,239 on the same days), most of the excess in the evening.
- **Rolling runs** start from observed or labelled proxy storage on the first
  day and pass both `StorageUnit` and `Store` state between consecutive
  windows. The five directly observed water stores (Mettur, Periyar,
  Parambikulam, Sholayar, Papanasam) are set to their dated storage readings at
  each daily boundary, a reading being the start-of-day stock, and their
  reported inflow is admitted. A separate, costly water-balance inflow or
  outflow reconciles days on which the readings and the reported inflow
  cannot otherwise satisfy the water balance; it is reported in
  `measured_water_balance.csv`, not counted as measured natural inflow. This
  prevents an inconsistent source record from silently changing storage or
  creating unlabelled water. With the same-day flows of earlier builds it
  added 69 GWh of water and removed 7 GWh over the year (82 days). With the
  flows aligned as above, the corrected Sholayar readings and the Papanasam
  flood release, the readings imply about 9 GWh added and 1.5 GWh removed
  (estimated from the readings, not yet from a full-year run). Nearly all of
  it is Mettur: the flood of 10–12 October, whose readings were interpolated
  between repeated pages (8 GWh), and 29 July, when the inflow exceeded the
  2,750 MW of turbines and provisional release. The other stores have no storage target: their
  levels follow from the weekly CEA generation targets and their water
  balance. Proxy levels set only their opening storage on the first day (or,
  if `model/hydro_monthly_stored_energy.csv` is present, its interpolated
  value).

Reported reservoir outflow is not an equality constraint: the optimiser routes
releases through turbines when power has system value and uses spill paths for
the remaining water. The exact constraint applies to the converted `soc_mwh`
input. The build caps storage fractions at 100% of reported full capacity, so
a raw M.cft reading above that capacity is not represented exactly; the
current Sholayar source has 44 such dates, which require separate source and
capacity review.

![Reservoir storage through the year, model and observed](../figures/hydro_storage.png)

*Storage of eight reservoirs in the [reference run](../08-results.md#the-reference-run).
The five measured reservoirs follow their readings. With perfect foresight
over the year, the annual LP empties Upper Aliyar and Upper Kodayar in April
and May, keeps them low through the southwest monsoon and refills them from
October to full in March: neither has a storage target, and their storage
at the end of the year has no value. Upper Bhavani stays at its starting
level, because its inflow is inferred from the generation Kundah must
supply.*

### Unobserved cascades calibrated to CEA generation

The six unobserved Kundah, Parsons Valley, Pykara, Pykara Ultimate, Moyar and
Suruliyar plants have an explicit *calibration* mode. Their CEA FY2025-26
annual actual generation is in
`data/model_inputs/hydro_cascade_annual_generation_FY2025_26.csv`; the build
distributes those annual totals using the observed Tamil Nadu daily hydro
profile and aggregates them into the rolling model's seven-day blocks. The
weekly targets are written to `model/hydro_cascade_generation_targets.csv`.
The rolling runner enforces one energy equality per plant and committed week,
leaving hourly and daily dispatch within the week free (or, optionally, one per
month or none, see [Water values](#water-values-optional)). It introduces only
the weekly inferred source-water allowance needed to serve those totals:
Upper Bhavani for Kundah, Pykara reservoir for Pykara, Glenmorgan forebay for
the Pykara-Ultimate residual, and Suruliyar's own reservoir inflow
(`model/hydro_cascade_inferred_inflow.csv`, weekly totals). The water
arrives at each day's CEA month rate (the month's energy spread evenly over
its days), so a month's inflow equals its CEA energy. Until December 2026 it
arrived uniformly within each rolling week; with monthly targets
(`energy_targets.hydro: monthly`) a week crossing a month end then received
water at a blend of the two months' rates while each month's generation was
fixed, which made the first such window (29 April 2025) infeasible. These are
calibration requirements, not measured catchment inflows or plant-level weekly
observations.

The Kundah/Parsons Valley and Pykara/Moyar cascades discharge into
effectively unbounded terminal river sinks. Their intermediate pondages have
explicit non-generating bypass releases, so documented downstream generation
below upstream generation does not fill an artificial bottleneck.

### Kadamparai pumped storage and Upper Aliyar

Kadamparai's upper store holds an assumed six hours of full output
(2,400 MWh). The pump takes up to 400 MW of electricity, stores 0.81 MWh of
later generation per MWh pumped (0.90 pump × 0.90 turbine), and withdraws the
same water volume from Upper Aliyar, so pumping loses electricity but not
water. Kadamparai's dam is on the Kadamparai river, so it also has natural
inflow, which is not observed. Its estimate (`kadamparai_calibration_inflow`)
is CEA's FY2025-26 Kadamparai generation (258 GWh) minus the generation the
model itself produces from pumped water
(`KADAMPARAI_MODELED_PUMPED_GENERATION_GWH` in the build script, 50.2 GWh,
calibrated on a full-year rolling run without unit commitment), spread over
the year in proportion to CEA's monthly Kadamparai generation. Modelled annual
Kadamparai generation therefore approximates the CEA total. Recalibrate the
constant if pumping behaviour changes, for example with unit commitment
enabled.

Upper Aliyar is a dam on the Aliyar headwaters, upstream of the Aliyar
reservoir, and the lower reservoir of the Kadamparai pumped-storage plant. The
60 MW Aliyar power house uses the fall between Upper and Lower Aliyar
([PAP project description](https://parambikulam.in/?p=214)); Parambikulam
water reaches only the lower Aliyar dam, through the Contour and Aliyar Feeder
canals ([IAMWARM Aliyar sub-basin plan](https://iamwarm.gov.in/iamwarm/old/dpr-pdf/Aliyar.pdf)).
Upper Aliyar has no flow or storage observation, so its natural inflow
(`upper_aliyar_calibration_inflow`) is estimated from Aliyar's CEA monthly
generation, 174.31 GWh in FY2025-26, delivered at each day's CEA month rate
and recorded in `model/hydro_cascade_inferred_inflow.csv`. Pumping
returns the water it takes, so this is the least inflow consistent with the
observed generation; unobserved spill is not included. The inflow is
mandatory, and a spill link (`upper_aliyar_spill`, sized to the combined peak
of the Upper Aliyar and Kadamparai inflows, since Kadamparai discharges into
Upper Aliyar) releases surplus water to Lower Aliyar. Without this inflow,
Upper Aliyar held only its assumed starting water and ran dry by July, which
stopped Kadamparai from pumping for the rest of the year. Upper Aliyar's
initial storage follows Parambikulam as a soft proxy, never an exact
observation.

### Kodayar

Upper Kodayar has no measured storage series. Its store starts 50% full and
has a daily water balance: Pechiparai daily inflow scaled by the published
Upper Kodayar to Pechiparai full-reservoir capacity ratio,
98.66/150.22 = 0.6568, less Kodayar-I turbine withdrawal and explicit
non-generating spill to the Kodayar downstream sink. Both capacities are stated
in the Government of India Expert Appraisal Committee's
[Kodayar project minutes](https://environmentclearance.nic.in/writereaddata/Form-1A/Minutes/2103202340054026Final_MOM_43rd_EAC_River_07_03_23.pdf),
and the store uses the published 98.66 MCM volume. Spill has a small
tie-breaker cost to prevent gratuitous water dumping and is used when needed
to respect the published FRL capacity; no other upper-reservoir release path
is represented. `model/upper_kodayar_inflow_estimate.csv` records the
Pechiparai daily inflow and its scale factor, and rolling runs audit the daily
upper balance in `upper_kodayar_balance.csv`. The Pechiparai flow is a
labelled estimate, not a measured Upper Kodayar inflow or storage.

Kodayar-I water use is converted with TANGEDCO's
[16.5 cubic feet per kWh](https://tenders.bhel.com/sites/default/files/TCCSCT2159-2024-07-29-04%3A00%3A36.pdf),
equivalent to 60.606 MWh per M.cft. Kodayar-II retains a provisional 100 m
stage head (6.94 MWh per M.cft), so the Kodayar-II forebay is measured in
Kodayar-II MWh: Kodayar-I discharge enters it at 0.1146 MWh per Upper Kodayar
MWh, which preserves the water volume. The Kodayar-II turbine therefore has
`p_nom` 40 MW and efficiency 1.0, and the weekly CEA Kodayar target counts its
electrical output rather than its water use. Kodayar-II discharges to an
effectively unbounded terminal sink, so downstream storage cannot restrict
either turbine's generation.

### Papanasam–Servalar

The Agriculture storage series applies only to `Papanasam_reservoir`. A
lossless, configurable tunnel (20 MW water-equivalent, provisional) connects
it to the separate `Servalar_reservoir`. The official 20 MW Servalar turbine
and a direct Papanasam release both feed `Papanasam_lower_pondage`. The
official 32 MW Papanasam powerhouse then discharges to the downstream-river
sink, not to Servalar. The lower pondage is weekly water-neutral and has no
seasonal storage target. A non-generating flood release
(`papanasam_flood_release`, 200 MW water-equivalent, provisional) takes
surplus water from the reservoir straight to the downstream river: the
largest reported outflow, about 312 MW water-equivalent on the day before the
reading of 25 November 2025, exceeds the 120 MW of tunnel and direct
release.

### Water values (optional)

By default (`energy_targets.hydro: weekly`) the fifteen assets with CEA
station data get one energy constraint per committed week: the CEA month
spread evenly over its days, as an equality for the six unobserved cascades
and as a maximum for the plants fed by observed reservoirs. Turbines are free,
so within the week the optimiser places hydro in the dearest hours, and the
look-ahead day, which has no target, uses water as if it had no value: in a
relaxed April test hydro rose from about 300 MW to about 1,150 MW in the
look-ahead day.

`energy_targets.hydro: water_value` replaces the weekly targets with water
values taken from an annual LP, in two steps, as PLEXOS's "shadow price"
decomposition and SDDP-type models hand reservoir hydro from a medium-term to
a short-term model, and as `cap_transfer` does for gas and bio-power:

1. **Annual LP with weekly or monthly targets.** `config/runs/annual_hydro_weekly.yaml`
   (`hydro: weekly`, the recommended source) keeps the rolling run's weekly
   CEA constraints, so each asset gets one water value per rolling week.
   `config/runs/annual_hydro_monthly.yaml` (`hydro: monthly`) gives each
   asset one constraint per calendar month instead: its
   CEA station generation for that month
   (`data/model_inputs/cea_hydro_monthly_generation_FY2025_26.csv`, summed over
   the CEA systems the build assigned to the asset), with the same equality or
   maximum. The LP chooses when within each week or month the water is used.
   The dual of each constraint is the system cost saved by one more MWh of
   that asset's energy in that period; its negative is the water value, written to
   `hydro_water_values.csv` with the target, the generation and whether the
   constraint binds. Each asset's daily generation goes to
   `hydro_asset_daily_generation.csv`.
2. **Rolling run with water values** (`config/runs/rolling_relaxed_hydro_water_value.yaml`,
   `hydro: water_value`, `hydro_value_source` pointing at the annual run).
   There is no CEA constraint. Every turbine, run-of-river unit and the
   Suruliyar storage unit of an asset pays the asset's water value for the
   week or month as marginal cost (`hydro_water_value_costs.csv`), in the committed
   and the look-ahead days alike, so a window uses water only in hours whose
   price exceeds what the annual LP found the water worth. With
   `hydro_backstop: allocation` (the default) each window is also capped at
   the asset's dispatch in the annual LP over the days it solves, the
   committed days and the look-ahead day separately and split by month, as
   `cap_transfer: allocation` caps gas; `none` leaves only the water value.

Water values from the annual LP are used as they are, except that a negative
value of an equality target (the target forcing more generation than the
system wants) becomes 0: in `water_value` mode the asset's inflow may spill
(below), so its water is worth at least nothing. Such negative values also
depend on the solver: Suruliyar, whose storage the equality leaves no
freedom, got -26,788 INR/MWh in April from the reference LP (interior point
with crossover) and -1.4 to -2.9 million INR/MWh in every month from the
cost_optimal annual LP (HiPO, December 2026); the latter, as a turbine cost,
also distorted the rolling objective. `hydro_water_value_costs.csv` lists both
the annual LP's value and the one applied. The six unobserved cascades receive exactly the inflow their CEA energy needs,
as fixed inflows, and Upper Bhavani, Pykara and the Glenmorgan forebay have no
spill path, so a window that generated less than the inflow would eventually
fill them and become infeasible. In `water_value` mode these inflows may
therefore be refused (spilled) once their store is full: they get `p_min_pu`
0 and a reward of 0.01 INR/MWh, so they are taken whenever there is room.
Suruliyar's native spill gets the same 0.01 INR/MWh cost, so that water a
window does not use is kept rather than spilled.

Limits of the method:

- The water values come from a no-unit-commitment LP with perfect foresight.
  Rolling prices differ, above all under unit commitment, and the
  bio-power shadow-price transfer overshot its cap 3.6 times for that reason
  ([Releasing the energy targets](../06-calibration.md#releasing-the-energy-targets)); the
  allocation backstop limits overshoot, not undershoot.
- With the backstop, a window that generates less than its allocation cannot
  make it up later in the month; unused water stays in the store.
- A store has no value of its own at the end of a window: only the turbines'
  water value is transferred, not the annual LP's storage duals. The five
  measured reservoirs are fixed at their observed level every day, so their
  daily water is set by the data either way; Kadamparai and the stores
  without a CEA target keep free turbines.
- The water value is part of the objective, so the operating cost reported by
  a `water_value` run includes it.
- `cap_source`-style consistency is not checked: after changing the network,
  rerun the annual LP under a new name and point `hydro_value_source` at it.

### Outages (optional)

With `outages.hydro: actual` (and `outages.enabled: true`) each hydro station
keeps, day by day, the share of its capacity that was not under outage in
FY2025-26. The record is CEA's Daily Generation Report, Sub-Report 2, which
gives every station's capacity under outage each day
(`data/source/cea_dgr_fy2025_26/`,
`scripts/data_preparation/prepare_cea_hydro_gas_outages.py`). The share scales
the `p_max_pu` of the station's turbine links, run-of-river units, the
Suruliyar storage unit and Kadamparai's pump
(`data/model_inputs/hydro_outage_station_components.csv`; Kundah I–V are
reported separately and mapped to their units by size). The report gives no
reason and no planned/forced split, so `outages.planned` and `outages.forced`
do not apply. The default is `none`.

The six cascades without flow observations (Kundah, Parsons Valley, Pykara,
Pykara Ultimate, Moyar, Suruliyar) are left out. Their CEA energy is an
equality target spread evenly over each month's days, and Suruliyar, out for
whole weeks (20 May–16 June 2025, 14 February–12 March 2026), could not meet
it: the annual LP was infeasible. Their outages average 7 MW.

On average 473 of 2,178 MW of hydro was out. Most of it is three stations:

| Station | Capacity (MW) | Mean out (MW) | Days with an outage |
|---|---|---|---|
| Kadamparai | 400 | 295 | 365 (300 MW out from May 2025) |
| Mettur Tunnel | 200 | 97 | 252 |
| Kodayar I | 60 | 60 | 365 (no generation all year) |

Kadamparai's units are reversible, so the outages also take its pumping
capacity: 100 of 400 MW from May. The SRLDC reports give the causes (unit 2 a
runner problem from April to October, unit 1 a rotor earth fault from June,
unit 4 out twice), and unit 1 has been limited to generation by repeated
runner failures, so the pump may have had even less capacity.

The hydro energy targets stay as they are: the CEA generation they come from
already happened under these outages. The outages change how much of a
week's energy a station can put into the peak hours. In a five-week test
(full unit commitment, `observed` exchange trading) the average evening price
(18–22 h) rose from 5,048 to 5,276 INR/MWh and the midday price (10–14 h)
fell from 2,930 to 2,768, against 6,913 and 1,743 at IEX; the hourly
correlation with IEX rose from 0.63 to 0.68. Without the outage, the model
pumped 106 GWh at Kadamparai at midday in those five weeks and generated
from it in the evening.

Both operation scenarios ([Scenarios](../09-scenarios.md#operation-scenarios))
use `outages.hydro: actual` since December 2026. Over the first 14 weeks of
two full-UC year runs with the `tn_practice` coal settings (1 April–7 July
2025), the outages lowered the average available hydro capacity from 1,974 to
1,455 MW and Kadamparai's pumping from 253 to 91 GWh. Net exchange sales at
midday (10–14 h) rose from 237 to 383 MW (observed 1,334), the mean hourly
error of the exchange flows fell from 585 to 554 MW and the evening price
(18–24 h) rose from 6,190 to 6,540 INR/MWh (IEX 7,579). Unserved energy rose
from 9.6 to 28.6 GWh, mostly in the evenings of 21–27 April 2025 at Erode and
Villupuram, where exchange purchases were held to the observed volumes.

The record also has Tamil Nadu's gas stations
(`type` gas), which the model does not use: with the energy targets or caps
from the observed generation of each plant, idle plants already have no
availability.

### Costs

Turbine links have no marginal cost; the value of water comes from the
storage constraints. The run-of-river units and the Suruliyar storage unit
keep the build template's placeholder of 300 INR/MWh. Spill costs
0.01 INR/MWh. With `energy_targets.hydro: water_value` each asset's water
value is added to these costs ([Water values](#water-values-optional)).

## Small hydro

38 generators, 103.05 MW. Its twelve Tamil Nadu Outlook monthly values are in
`data/model_inputs/tamil_nadu_small_hydro_monthly_generation_FY2025_26.csv`
and total 307.56 GWh, equal to the NITI Dashboard. Every run mode imposes a
month-prorated equality across all `small_hydro` generators over the same
periods as bio-power ([Bio-power](nuclear-gas-diesel-bio.md#bio-power)). Because the template's
availability profile cannot supply the observed energy, small hydro is
dispatchable between zero and nameplate; the energy over each period is fixed
while its hourly and daily timing is optimised. Small hydro has no marginal
cost (`marginal_costs.small_hydro` overrides it for sensitivity runs) and is
observed only as a state total, so released targets scale it per carrier.
