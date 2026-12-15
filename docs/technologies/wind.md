[Model guide](../README.md) › Technologies › **Wind**

# Wind

Onshore wind is part of the base model; offshore wind is a scenario
technology, added off Tirunelveli.

## Onshore wind

27 generators, 12,299.49 MW, including 139.96 MW from the July 2026 overlay.
Tirunelveli (6,458 MW) and Coimbatore (3,490 MW) hold 81% of the fleet.
Observed FY2025-26 generation was 24,200.81 GWh; the model's available wind
energy is 24,711 GWh (capacity factor 0.229). Wind has no marginal cost, the
same as solar, so the optimiser chooses between curtailing wind and solar
without a technology preference.

### Profiles

The wind columns of `data/model_inputs/renewable_profiles.csv` come from the
LAVA `AggrPCWiderCUF` area profiles (aggregated power curve, ERA5 100 m wind),
through `scripts/prepare_lava_profiles.py`. LAVA labels values with the ERA5
cutout's UTC timestamps, and ERA5 100 m wind is instantaneous, so each IST
model hour takes the value at its midpoint, 5 hours earlier in UTC. The script
also writes the fiscal-year table
`data/model_inputs/Onshorewind_9BAs_AggrPCWiderCUF_FY2025-26.csv`. Until
November 2026 that table and the model's wind columns used the UTC timestamps
as if they were IST, putting wind about 5 hours early; on the average day,
Tirunelveli wind now peaks at 16:00 IST instead of 11:00.

![Maps of solar and onshore wind capacity factor by balancing area](../figures/renewable_cf_maps.png)

*Capacity factor of the available energy by area, on one scale with solar.*

| Area | MW | Capacity factor |
|---|---:|---:|
| Tirunelveli | 6,458 | 0.239 |
| Coimbatore | 3,490 | 0.261 |
| Madurai | 1,227 | 0.131 |
| Trichy | 776 | 0.204 |
| Vellore | 196 | 0.167 |
| Erode | 133 | 0.104 |
| Chennai North, Chennai South, Villupuram | 20 | 0.10–0.12 |

### Validation against metered plant output

The wind and solar plants on the interstate pooling stations at Tuticorin,
Karur and Pugalur are metered by SRPC, which keeps a deviation account per
plant. Each account gives, per 15-minute block, the declared available
capacity, the schedule and the metered injection.
`scripts/prepare_ists_re_plant_output.py` reads them from the REA archives
(final and provisional, since some accounts are weekly) into
`data/model_inputs/tn_ists_re_plant_output_FY2025_26.csv`.
`scripts/validate_re_profiles.py` compares them with the model's availability
of the area the plants are in (`results/re_profile_validation/`). The
observed capacity factor is the metered output divided by the plant's highest
available capacity.

| Group (FY2025-26) | Hours | CF observed / model | Hourly corr. | Best lag |
|---|---|---|---|---|
| Tuticorin wind, 4 plants, 0.92 GW → Thoothukudi profile | 8,760 | 0.305 / 0.239 | 0.80 | 0–1 h |
| Tuticorin wind, QCA aggregate, 1.7 GW (from 14 July) | 6,264 | 0.282 / 0.223 | 0.78 | 0 h |
| Pugalur wind, Sprng 300 MW → Karur profile (Trichy area) | 8,760 | 0.262 / 0.204 | 0.56 | 0 h |
| Tuticorin solar, NTPC Ettayapuram + GRT, 380 MW | 3,768 | 0.236 / 0.203 | 0.95 | 0 h |

- **Timing** is right for both technologies: the best lag is zero, and the
  solar diurnal centroid is within 0.15 h.
- **Level:** the plants are recent (tall turbines, high DC/AC solar), so
  their capacity factors are above the fleet's. This is not a profile error.
- **Wind seasonality is too flat in the model.** Relative to each series' own
  mean, the Thoothukudi profile is 11–25% too low in June–October and 24–69%
  too high in December–April (4 plants; the QCA aggregate: −3 to −28% and +5 to
  +38%). This is the same pattern as the comparison with NITI monthly wind.
- **Pugalur:** the Karur profile misses the winter lull. In November–January
  the plant runs at a 5–7% capacity factor and the model at 22–25%. The plant
  correlates far better with the Coimbatore profile (0.88) than with the Trichy
  or Karur profile (0.56). The Tuticorin plants also correlate slightly better
  with Coimbatore (0.85) than with their own area (0.80).
- **Solar seasonality** is within about ±10% after normalising: the model is
  relatively low in May–July and high in October.

The declared availability of these plants is 0.9–1.0 in all months, so the
low winter output is weather, not outages.

![Monthly share of annual wind energy: model, observed and metered plants](../figures/wind_monthly.png)

*Share of the year's energy in each month: model availability of all wind
generators, observed statewide generation (NITI Dashboard) and the metered
interstate wind plants. The model's season is flatter than both observations,
with too little wind from July to September and too much from November to
February.*

### Interstate wind and solar plants on their real output (optional)

`ists_re_plants.enabled: true` (`scripts/ists_re_plants.py`, off by default)
runs 13 interstate-connected plants on their FY2025-26 output instead of the
area profiles: 2,638 MW of wind and 398 MW of solar.

- **The series** (`data/model_inputs/tn_ists_re_plant_series_FY2025_26.csv`,
  from `scripts/prepare_ists_re_plant_output.py`) takes, per plant and hour,
  the first available of:
  - the metered output from the plant's own deviation account;
  - its part of a QCA account: the QCA's metered output less its members' own
    metered output, split by schedule. QCA membership comes from matching
    schedules, R² ≥ 0.975;
  - the plant's REMC schedule, corrected by the metered / scheduled ratio of
    the same month. Schedules run too high in calm months: metered /
    scheduled is about 1 from May to September but 0.35–0.8 from October to
    April (Sprng 0.47 and Mytrah 0.55 in April). The ratio is the plant's own
    where it has metered hours that month, otherwise that of the metered
    plants of its group (same technology, Tuticorin or inland), otherwise 1.

  75% of the 6.99 TWh is metered; the REMC schedules total 7.48 TWh.
- **In the network:** each plant is a generator on its pooling station's area
  bus: Tuticorin → Tirunelveli, Pugalur → Trichy, and Karur → Coimbatore as in
  the transformer inventory. It has `p_max_pu` = output / capacity and can be
  curtailed. The area's wind or solar fleet, rooftop excluded, shrinks by the
  same capacity, pro rata. `basis: scheduled` uses the REMC schedules only.
  The run writes `ists_re_plants.csv`. With the two-level grid, the plants
  of Tuticorin-II GIS and Karur PS (including Sprng Akshaya Urja, accounted
  under Pugalur but connected at Karur PS) move to the area's 400 kV bus,
  because their stations' 230 kV buses have no state line
  ([Grid](../04-transmission-grid.md#two-voltage-levels-per-balancing-area-optional)).

**Seasonal wind shape from the plants** (`ists_re_plants.wind_seasonal: true`,
off by default; works with or without `enabled`):

- **The factors:** `scripts/prepare_wind_seasonal_factors.py` turns the plants'
  output into one factor per area and month
  (`data/model_inputs/wind_seasonal_factors_FY2025_26.csv`). Each factor is
  the plants' monthly capacity factor relative to their annual mean, divided
  by the same ratio of the area profile. Every wind generator except the
  plants is multiplied by its area's factor and capped at 1, which keeps each
  area's annual energy (0.3 GWh lost to the cap).
- **Which plants:** only plants that run all year are used. The Tirunelveli
  area takes the six Tuticorin wind plants (1.77 GW); every other area takes
  JSW Renew Karur 1 and 2 and Sprng Pugalur (586 MW), the only interstate
  plants inland.
- **The factors themselves** (after the schedule correction):
  - Tirunelveli's are mild: 0.72 in February to 1.37 in October, 0.74 in
    April. The two large JSW plants have a flatter year than the four plants
    of the validation.
  - The inland areas' are strong: Madurai and Trichy 0.16–0.32 in
    November–January and 1.4–2.0 in August–October; Coimbatore 0.54–0.69 in
    November–January.

**Full-year test** with the corrected schedules: relaxed rolling runs with the
two-level grid (N-1 per substation), the Grid-India import limit and coal
maintenance on. The baseline (`year_two_level_sub_outages`) keeps the area
profiles. The test run (`year_two_level_sub_outages_plants_seasonal`) adds the
plants on their metered output and the seasonal factors. Wind in GWh per month,
with the observed figures as the sum of the NITI daily totals:

| Month | Observed | Area profiles | Plants + seasonal |
|---|---|---|---|
| Apr 2025 | 555 | 684 (1.23) | 497 (0.90) |
| May | 2,170 | 2,696 (1.24) | 2,459 (1.13) |
| Jun | 3,685 | 3,668 (1.00) | 4,219 (1.14) |
| Jul | 4,323 | 4,244 (0.98) | 4,705 (1.09) |
| Aug | 3,572 | 2,986 (0.84) | 3,438 (0.96) |
| Sep | 3,359 | 2,648 (0.79) | 3,305 (0.98) |
| Oct | 1,242 | 971 (0.78) | 1,216 (0.98) |
| Nov | 781 | 1,074 (1.37) | 843 (1.08) |
| Dec | 946 | 1,545 (1.63) | 1,230 (1.30) |
| Jan 2026 | 1,070 | 1,972 (1.84) | 1,426 (1.33) |
| Feb | 877 | 1,475 (1.68) | 1,239 (1.41) |
| Mar | 506 | 734 (1.45) | 814 (1.61) |

- **The wind error falls by 40%:** root mean square 128 → 76 GWh per week
  and 491 → 285 GWh per month. August–November are now within 10%.
- **What remains:** December–March is still 30–60% high, and June–July
  9–14% high. March gets worse because the plants' March is windier than the
  area profile's.
- **Annual wind rises** from 24.7 to 25.4 TWh (NITI annual 24.2 TWh). The
  plants' metered output is higher than the area profile gives for their
  capacity. Solar rises by 0.25 TWh for the same reason; its monthly shape does
  not change.
- **Coal falls by about 1 TWh,** to 50.5 TWh (observed 65.3 TWh gross). The
  south goes from 12.9 to 11.9 TWh and Mettur from 1.3 to 0.7 TWh; observed
  figures are 17.0 and 7.6 TWh.
- **Grid:** circuit flows change by less than 5%. Tirunelveli–Madurai peaks at
  454 MW (reported 500–600). The Villupuram transformers are at their limit
  6,132 hours a year instead of 5,976.
- **Unserved energy:** 6 GWh at Villupuram, in 51 hours on 22–28 April and
  13–16 May (baseline none). Lower April–May wind, coal maintenance and the
  Villupuram transformer limit coincide.
- **Prices against the IEX day-ahead price for Tamil Nadu** (load-weighted
  model price, capped at 10,000 INR/MWh):
  - The mean is 4,737 against 4,792 INR/MWh (IEX 3,848).
  - The correlation of daily means rises from 0.27 to 0.40.
  - The monthly shape moves towards IEX: higher in April–May and lower in
    June–September.
  - The average day still spans about 1,000 INR/MWh, against 5,600 at IEX.

<details>
<summary>Earlier five-week tests (26 November 2026, before the schedule correction)</summary>

Same five weeks, two levels with substation N-1, TTC limit, outages on
(`metered_outages_two_level_sub_plants` against
`metered_outages_two_level_sub`):

| GWh over five weeks | Observed (NITI daily) | Area profiles | Plants on their output |
|---|---|---|---|
| Wind | 1,616 | 1,849 | 1,889 |
| Solar | 1,321 | 1,825 | 1,853 |
| Coal | 6,398 | 5,060 | 4,988 |

- **Effect:** Tirunelveli wind rises by 44 GWh (+4%), most of it in the July
  week. Line flows and binding hours barely change: Tirunelveli–Madurai
  400 kV peaks at 434 against 438 MW.
- **The statewide seasonal error remains.** The plants are a fifth of the
  wind fleet, and the other 9.7 GW keep the too-flat profiles. Against the
  observed daily wind (which still includes out-of-state interstate wind),
  the model is +56% and +29% in the April weeks and +66% in February, and
  −1% in July.

With the seasonal factors (`metered_outages_two_level_sub_plants_seasonal`),
wind in GWh per week:

| Week | Observed (NITI daily) | Area profiles | Plants | Plants + seasonal |
|---|---|---|---|---|
| 7 April | 150 | 234 | 239 | 261 |
| 28 April | 152 | 196 | 204 | 195 |
| 7 July | 970 | 957 | 981 | 1,014 |
| 13 October | 115 | 83 | 90 | 106 |
| 16 February | 228 | 379 | 376 | 317 |

- The weekly error against observed fell from 81 to 69 GWh (root mean
  square), better in October and February and worse in the first April week.
- These tests used uncorrected schedules: the April factor of Tirunelveli was
  1.25, because five of the six Tuticorin plants are metered only from May or
  June and their April schedules were about twice the metered output. With
  the correction it is 0.74.
- Grid and coal barely changed: Tirunelveli–Madurai peaked at 429 against
  438 MW, and the south's coal share was 24.4% against 26.2% (observed 25.0%).

</details>

### Limitations

- The area profiles' seasonality is too flat: wind is too low in the
  south-west monsoon and too high from December to April (see the validation
  above). The plant options correct part of it and are off by default; open
  points before switching them on are the Villupuram unserved hours and the
  remaining winter overestimate.
- The interstate-connected wind and solar inside Tamil Nadu (7.48 TWh) is not
  separate in the default network: it follows the area profiles, while the
  import limit and the metered interchange use its metered output
  ([Grid](../05-imports-and-exports.md#metered-interchange-default)).

## Offshore wind (scenario)

Offshore wind is a scenario technology; the base model has none. Scenarios add
it in Tirunelveli, the southernmost balancing area and the only one
`config/technologies.yaml` allows (`allowed_buses`), as generators with an
hourly availability profile. Its capacity is an exogenous scenario choice in
whole 15 MW turbines (`optimisable: false`); `config/scenarios/offshore_wind.yaml`
uses one 68-turbine farm, 1,020 MW. It appears in the results as
`offshore_wind`.

- **Connection level:** the scenario connects the farm at 400 kV
  (`connection_kv: 400`). With the two-level grid it sits on the Tirunelveli
  400 kV bus, so it does not pass the area's 400/230 kV transformers. The
  central transmission utility's evacuation scheme for Tamil Nadu offshore
  wind lands at a 400/230 kV pooling station of its own near Avaraikulam
  (Tirunelveli district; 2 × 500 MVA, expandable to 5 GW; Ministry of Power
  order of 18 March 2025). Until 15 December 2026 the farm sat on the 230 kV
  bus.
- **Exchange sales:** the scenario lets Tamil Nadu sell the farm's available
  output on the exchange on top of its observed sales
  (`exchange_trading.export_buffer`). Without the buffer, the observed sale
  limit bound in almost all of the farm's curtailed hours. The export limits
  that Indian sources report are in
  [Imports and exports](../05-imports-and-exports.md#exchange-trading-at-iex-prices-optional).

### Capacity factors

`data/source/ts_power_150m_block2.xlsx` (sheet `wp1_ts_power`) holds one
weather year, 8 January 2020 to 6 January 2021, of hourly simulated output of
an offshore wind farm ("block 2") of IEA 15 MW reference turbines at 150 m hub
height:

| Column | Meaning |
| --- | --- |
| `Production_wp1 (GW)` | Farm output with wake effects, homogeneous layout (used) |
| `WS150_wp1`, `WD150_wp1` | Area-mean wind speed (m/s) and direction (°) at 150 m, with wakes |
| `WS150_wp0`, `WD150_wp0` | The same without wake effects |

The output levels off at 1.020 GW in 1,426 hours, the rated output of
68 turbines × 15 MW, so `scripts/prepare_offshore_wind_profile.py` divides it
by 1,020 MW to get the capacity factor. It writes
`data/model_inputs/offshore_wind_profiles.csv` (column `block2`, one value per
model hour; mean 0.56, from 0.13 in March to 0.87 in August).

The series comes from the NIWE / DTU Wind offshore wake study for Tamil Nadu
([*Wake interaction*, NIWE, 2025](https://coe-osw.org/wp-content/uploads/2025/12/Wake_interaction_NIWE_finalized.pdf)):
WRF 4.2.2 mesoscale simulations at 2 km resolution, driven by ERA5, for the
representative year 2020, with the wind farms represented by DTU's Explicit
Wake Parameterization. Block 2 is its Case 1 layout (68 IEA 15 MW turbines,
1.02 GW, 5 MW/km²), with a capacity factor of 56.2% including wakes, the
same as the profile built here. The study's development zones and WRF domains
are shown in `data/source/Fig1.png`.

- **Time zone.** Neither the workbook nor the report states one. WRF and its
  ERA5 forcing run in UTC and WRF writes instantaneous values, so the
  timestamps are taken as UTC and the values as instantaneous, like the
  ERA5-based onshore wind profiles: model hour `L` (IST) takes the value at
  `L − 5 h` UTC, the middle of the model hour.
- **Weather year.** The 2020 weather year is mapped onto FY2025-26 by
  calendar date and hour. 1–6 January come from the 2021 rows; 7 January, not
  in the source, repeats 8 January 2020; 29 February 2020 is not used.
- **Scaling.** Every MW of a site uses this farm's per-MW profile, so a larger
  or smaller capacity is assumed to have the same wake losses.

### Cost

`capital_cost` in `config/technologies.yaml` is the annualised cost per MW
per year, including fixed O&M and the full grid connection: INR 41.76 million
per MW per year (9.0 INR/kWh). Offshore wind capacity is a fixed scenario
choice, so this cost does not change any model decision; it is kept for
reporting and for comparing scenarios' total costs. It comes from the Danish
Energy Agency's *Cost estimates for the first offshore wind farms in India*
(FIMOI v2, 2022), which is based on stakeholder and investor consultation, for
Tamil Nadu zone B, 15 MW turbines, a 1 GW project and an investment decision
in 2025:

| FIMOI v2 input (2021 prices) | Value |
| --- | --- |
| Capex, including offshore and onshore substations, array and export cables | 207.5 million INR/MW |
| Fixed O&M | 4.64 million INR/MW/year |
| Technical lifetime | 27 years |
| Net capacity factor (after 10% wake, 5% electrical and 4% outage losses) | 53% |
| Financing | loans at 8%, 10% return on equity, 5% inflation |
| Basic LCOE (no GST or import duties) | 7.4 INR/kWh |

The annualised cost is the LCOE times the energy one MW delivers in a year,
in 2025 prices: 7.4 INR/kWh × 1.05⁴ (FIMOI's 5% inflation, 2021 to 2025) ×
0.53 × 8,760 h = **41.76 million INR per MW per year**, or 9.0 INR/kWh. This
keeps FIMOI's financing, construction-period and O&M assumptions. Annualising
the capex alone at an 8–10% discount rate gives only about 5.3 INR/kWh,
because it leaves those out. The same revenue-requirement basis is used for
batteries (tender tariffs). It is consistent with later Indian evidence:

- Developers estimated 9.7–9.8 INR/kWh for the first projects (45.0–45.5
  million INR/MW/year on the same basis).
- Indian offshore capex is quoted at 180–200 million INR/MW in 2025.
- The 2025 seabed-lease tender for 4 GW off Tamil Nadu drew no bids; MNRE
  plans to retender with viability-gap funding (up to 81 million INR/MW in
  the Gujarat tranche).

The model's block 2 profile has a capacity factor of 0.56, close to FIMOI's
0.53, so the cost per MWh the model sees is 8.5 INR/kWh. GST and import
duties (5% and 13% in FIMOI) are not included.

Sources:

- [Danish Energy Agency, FIMOI v2: Cost estimates for the first offshore wind farms in India (2022)](https://ens.dk/media/5021/download)
- [New Avenues: Cost economics, challenges and opportunities in the offshore wind segment](https://powerline.net.in/2025/09/15/new-avenues-cost-economics-challenges-and-opportunities-in-the-offshore-wind-segment/) (Powerline, September 2025)
- [Is viability gap funding enough to power India's offshore wind dreams?](https://www.downtoearth.org.in/renewable-energy/is-viability-gap-funding-enough-to-power-indias-offshore-wind-dreams) (Down To Earth)
- [India reconsiders 1 GW offshore wind tender after earlier auctions fail to attract bidders](https://www.downtoearth.org.in/energy/india-reconsiders-1-gw-offshore-wind-tender-after-earlier-auctions-fail-to-attract-bidders-official-tells-dte) (Down To Earth)
- [India's first offshore wind tenders fall flat and are canceled](https://maritime-executive.com/article/india-s-first-offshore-wind-tenders-fall-flat-and-are-canceled) (Maritime Executive)
