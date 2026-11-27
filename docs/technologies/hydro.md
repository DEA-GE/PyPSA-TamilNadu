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
snapshots before accepting records. The wide daily table and the
suspicious-snapshot audit are also in `data/reservoirs/`.

Volumes use `1 cusec-day = 0.0864 M.cft` and are converted to
electricity-equivalent energy by
`MWh = 0.0771634 × volume_M.cft × head_m × efficiency`, with a configurable
first-pass efficiency of 0.90 and documented fixed heads. The build does not
allocate observed statewide hydro generation as inflow. Where an agriculture
series does not correspond directly to a plant, the model uses a labelled
connected-reservoir proxy or neutral endogenous pondage; it does not copy
absolute volume between reservoirs.

`model/hydro_reservoir_inflow.csv` records the daily source-derived inflow
and `model/storage_units-inflow.csv` the hourly inflow of the Suruliyar storage
unit; inflows to water buses are `water_inflow` generators.
`model/hydro_observed_soc.csv` gives dated MWh and fractional storage targets
with source and quality.

### Storage across solves

- **Selected weeks** use the nearest observed daily storage at the start of
  each independent period and constrain the nearest observed storage at its
  end. `selected_weeks.reservoir_initial_soc_fraction` is only a fallback for
  assets without an observed or documented proxy level.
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
  creating unlabelled water. Proxy and monthly storage targets remain soft,
  with quality-based bands and penalties, and terminal-band violations are
  recorded in `window_log.csv`. If `model/hydro_monthly_stored_energy.csv` is
  present, its values are interpolated at rolling boundaries; without it no
  monthly target is imposed.

Reported reservoir outflow is not an equality constraint: the optimiser routes
releases through turbines when power has system value and uses spill paths for
the remaining water. The exact constraint applies to the converted `soc_mwh`
input. The build caps storage fractions at 100% of reported full capacity, so
a raw M.cft reading above that capacity is not represented exactly; the
current Sholayar source has 44 such dates, which require separate source and
capacity review.

![Reservoir storage through the year, model and observed](../figures/hydro_storage.png)

*Storage of eight reservoirs in the [reference run](../08-results.md#the-reference-run).
The five measured reservoirs follow their readings. Upper Aliyar and Upper
Kodayar fill in the monsoon and stay nearly full; Upper Bhavani stays at its
starting level, because its weekly inflow is inferred from the generation
Kundah must supply.*

### Unobserved cascades calibrated to CEA generation

The six unobserved Kundah, Parsons Valley, Pykara, Pykara Ultimate, Moyar and
Suruliyar plants have an explicit *calibration* mode. Their CEA FY2025-26
annual actual generation is in
`data/model_inputs/hydro_cascade_annual_generation_FY2025_26.csv`; the build
distributes those annual totals using the observed Tamil Nadu daily hydro
profile and aggregates them into the rolling model's seven-day blocks. The
weekly targets are written to `model/hydro_cascade_generation_targets.csv`.
The rolling runner enforces one energy equality per plant and committed week,
leaving hourly and daily dispatch within the week free. It introduces only
the weekly inferred source-water allowance needed to serve those totals:
Upper Bhavani for Kundah, Pykara reservoir for Pykara, Glenmorgan forebay for
the Pykara-Ultimate residual, and Suruliyar's own reservoir inflow
(`model/hydro_cascade_inferred_inflow.csv`). These are calibration
requirements, not measured catchment inflows or plant-level weekly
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
generation, 174.31 GWh in FY2025-26, delivered uniformly within each rolling
week and recorded in `model/hydro_cascade_inferred_inflow.csv`. Pumping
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
seasonal storage target.

### Costs

Turbine links have no marginal cost; the value of water comes from the
storage constraints. The run-of-river units and the Suruliyar storage unit
keep the build template's placeholder of 300 INR/MWh. Spill costs
0.01 INR/MWh.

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
