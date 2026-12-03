[Model guide](../README.md) › Technologies › **Nuclear, oil and gas, diesel and bio-power**

# Nuclear, oil and gas, diesel and bio-power

These four technologies are dispatched without unit commitment. By default
every run imposes the observed FY2025-26 energy of nuclear and oil and gas for
each day and of bio-power for each month, as it does for small hydro
([Small hydro](hydro.md#small-hydro)). Diesel has no observed series and runs
on its cost. [Calibration](../06-calibration.md) explains the targets and how
to release them.

![Observed monthly energy of nuclear, oil and gas, bio-power and small hydro](../figures/thermal_targets.png)

*The observed energy the runs impose, by month, with each technology's
installed capacity and capacity factor over the year. Bio-power runs at 2% of
its capacity.*

## Nuclear

Kudankulam (2 × 1,000 MW, Tirunelveli) and the Madras Atomic Power Station
(MAPS, 2 × 220 MW, Chennai South): 2,440 MW in 7 generators. Three of them are
fixed export reservations that carry other states' shares on their observed
schedules (5,491 GWh; see
[Exports from named Tamil Nadu plants](../05-imports-and-exports.md#exports-from-named-tamil-nadu-plants)).
The other units serve Tamil Nadu with the rating less the export peak
(Kudankulam 1,234 MW, MAPS 397 MW). Nuclear units have no unit commitment.

**Energy.** By default nuclear follows exact daily generation targets from the
observed daily workbook, enforced for every solved day in all run modes
(`model/nuclear_daily_energy_budget.csv`, 15,143.75 GWh in FY2025-26; see
[Calibration](../06-calibration.md#energy-targets)). The template's constant 61.2% output is
replaced by a 0–100% dispatch range to permit those targets. Hourly output and
plant allocation remain optimised; daily energy matching does not validate
their hourly schedules. Custom solve workflows must use
`scripts/nuclear_energy_targets.py` to apply the daily targets for their
selected dates. The NITI plant data are 101 GWh higher in April 2025 and
417 GWh higher in May 2025 than the daily workbook; the other ten months
agree. With the outages on (`outages.nuclear: record`), the
daily target is replaced by the units' hourly availability; see
[Availability and outages](#availability-and-outages).

**Released runs.** With `energy_targets.nuclear: must_run`, each plant's
availability is scaled to its observed monthly energy and it produces exactly
that energy (nuclear is must-run under the grid code). With plant-level
availability, outages fall on the right plant (MAPS is unavailable in
September and October 2025). In June, July, February and March the NITI
Dashboard reports Kudankulam above its 2,000 MW nameplate (by 0.8–2.4%,
likely gross generation), so 144.5 GWh (1% of nuclear) cannot be made
available.

**Costs.** Nuclear has only single-part tariffs, without a separate fuel or
energy charge, so its cost matters for total system cost and comparisons
only:

| Station | INR/MWh | Basis | Source |
|---|---:|---|---|
| Kudankulam (incl. export reservations) | 4,690 | FY2025-26 single-part tariff | JERC 24 Sep 2025, Table 5-14 |
| MAPS (incl. export reservation) | 2,730 | FY2025-26 single-part tariff | JERC 24 Sep 2025, Table 5-14 |

Source: JERC, Electricity Department of Puducherry tariff order of
24 September 2025 (Petition 139/2025), see [Coal](coal-and-lignite.md#marginal-costs).

### Availability and outages

With `outages.enabled: true`, `outages.nuclear: record` (the default) gives
Tamil Nadu's nuclear units an hourly availability, as the coal units get
(see [Coal](coal-and-lignite.md#availability-maintenance-and-outages)). `none` keeps the daily
energy target.

**The availability** is the coal logic without the capability cap:

    base availability x (1 - share of the hour out)

- **Base availability** is 1 - auxiliary consumption (with
  `base_availability: net_of_auxiliary`). No CEA or NPCIL unit figure was
  found, and CERC's norms do not cover nuclear stations. The figure is the
  gross capacity less the reference (net) unit power in the IAEA Power Reactor
  Information System ([PRIS, India](https://pris.iaea.org/PRIS/CountryStatistics/CountryDetails.aspx?current=IN);
  the World Nuclear Association reactor database gives the same):
  - Kudankulam 1-2 (VVER-1000): 1,000 MW gross, 932 MW net, 6.8%;
  - MAPS 1-2 (PHWR): 220 MW gross, 205 MW net, 6.8%. The units are rated
    220 MW again since the EMCCR refurbishment.
  - The values are in `data/model_inputs/nuclear_auxiliary_consumption.csv`.
- **No security reserve.** The IEGC 2023 exempts nuclear stations from
  mandatory primary response: "Nuclear generating stations ... shall be exempt
  from mandatory primary response. They may provide the primary response to
  the extent possible, considering the safety and security of machines and
  humans" ([CERC IEGC 2023](https://www.cercind.gov.in/Regulations/180-Regulations.pdf),
  Regulation 30(10)(h), Table 4, proviso 2).
- **No capability cap.** The best whole day without outage, the coal
  module's demonstrated capability, is above the rating for every unit
  (Kudankulam 1.03, MAPS 2 1.02), so it would not derate them anyway.
- **Outages** come from the NITI nuclear outage record
  (`data/model_inputs/nuclear_unit_outages_FY2025_26.csv`, built by
  `scripts/prepare_coal_outages.py` from the two NITI nuclear exports in
  `data/source/NITI dashboard/unit outages Tamil Nadu/`). The `planned`,
  `forced` and `resolution` settings apply as for coal; with `planned: none`
  and `forced: none` nuclear runs at base availability all year. FY2025-26:
  - Kudankulam 1: 61 days of maintenance (August-October), 3 days of reserve
    shutdown (never imposed).
  - Kudankulam 2: 79 days of maintenance (November-January).
  - MAPS 2: 78 days of maintenance (September-November), 14 days forced.
  - MAPS 1: out all year. It has been shut since January 2018, so it is out
    of service whatever the settings.
  - A few days carry two rows (maintenance and a forced outage); their
    shares are added and the day keeps the kind of the larger one.
- **Exports.** The units are sized at their rating less the largest export
  scheduled to other states, and the REA export reservations keep their
  observed hourly schedules. Each hour, Tamil Nadu's units are scaled down so
  that they and the export schedule stay within the station's net output
  (rating x base availability x (1 - share out)). This binds at MAPS, where
  one unit runs and the export comes from it alone, and at Kudankulam when
  the export schedule is above its rating share.

**Nuclear runs at its availability.** The units' minimum output is set equal
to their availability (nuclear is must-run), and the observed daily nuclear
energy target is switched off for the run (`energy_targets.nuclear` becomes
`free`, logged). Without this the daily target could clash with an hourly
availability. Kudankulam's cost (4,690 INR/MWh) is above much of the coal, so
without the must-run the model would back it down.

**Validation.** The SRPC declared capacity of the three stations
(`data/model_inputs/nuclear_declared_capacity_FY2025_26.csv`, ex-bus, from
`scripts/prepare_declared_capacity.py`) and the NITI nuclear generation are
kept for validation only (`scripts/validate_nuclear_availability.py`). With
planned and forced outages actual:

| Month | Kudankulam 1, model / declared | Kudankulam 2 | MAPS | Generation, model gross (GWh) | NITI monthly (GWh) |
|---|---|---|---|---|---|
| Apr 2025 | 0.97 | 0.99 | 1.14 | 1,590 | 1,609 |
| May | 0.97 | 0.97 | 1.12 | 1,652 | 1,688 |
| Jun | 0.97 | 0.98 | 1.17 | 1,554 | 1,578 |
| Jul | 1.00 | 0.97 | 1.11 | 1,651 | 1,667 |
| Aug | out | 0.97 | 1.12 | 939 | 931 |
| Sep | out | 0.97 | out | 718 | 732 |
| Oct | 1.00 | 0.99 | out | 1,302 | 1,289 |
| Nov | 0.97 | out | 1.21 | 752 | 765 |
| Dec | 0.97 | out | 1.19 | 908 | 918 |
| Jan 2026 | 0.98 | 1.02 | 1.19 | 1,312 | 1,312 |
| Feb | 0.97 | 0.97 | 1.18 | 1,492 | 1,519 |
| Mar | 0.97 | 0.98 | 1.18 | 1,652 | 1,676 |

- **The year:** 14,465 GWh net against 14,544 GWh declared (-0.5%), and
  15,520 GWh gross against 15,684 GWh of NITI monthly generation (-1.0%). The
  NITI daily series behind the energy target sums to 15,144 GWh.
- **Kudankulam** is 2-3% below its declared capacity: it declares 955-965 MW
  ex-bus, above the 932 MW net of PRIS.
- **MAPS** is 11-21% above its declared capacity: it declares 172-184 MW
  ex-bus for its one running unit, against 205 MW net. Either its auxiliary
  consumption is higher than PRIS's 6.8% or the unit runs derated. MAPS is
  1.3 TWh of the year, so this is about 0.2 TWh.
- **Without planned and forced outages** the units would make 16,811 GWh net
  (18,038 GWh gross), 15% more than observed.
- **NITI's daily unit generation swaps MAPS 1 and 2 in late April and May
  2025.** It shows MAPS 1 generating for 21 days while MAPS 2 is at zero.
  The outage record and the declared capacity both have MAPS 2 running and
  MAPS 1 out.

**Five-week test** (relaxed selected weeks, coal outages on): nuclear and coal
in GWh per week, model net, observed gross (NITI daily):

| Week | Nuclear target (before) | Record, outages actual | Record, no planned/forced | Observed |
|---|---|---|---|---|
| 7 April | 380 | 348 | 348 | 380 |
| 28 April | 209 | 348 | 348 | 209 |
| 7 July | 379 | 348 | 348 | 325 |
| 13 October | 342 | 313 | 344 | 342 |
| 16 February | 380 | 348 | 348 | 380 |

- **A full week of all three running units** is 348 GWh net (373 GWh
  gross). The observed 209 GWh in the week of 28 April is the known gap in
  the NITI daily nuclear series in April-June; the outage record, the
  declared capacity (957 MW per Kudankulam unit) and NITI's monthly figures
  all have the units running then.
- **Coal** (gross) is 5,441 GWh against 5,437 GWh with the nuclear target
  (observed 6,398 GWh). There is no unserved energy in any of the runs.
- **The interstate headroom** left by the fixed flows under the Grid-India
  limit falls from 3,772 MW to 2,497 MW, because the must-run nuclear output
  counts as fixed drawal.

Each run with nuclear outages also writes `nuclear_unit_availability.csv`
(per unit: auxiliary consumption, base availability, hours out by kind, mean
availability and available energy).

**Full-year test** (full unit commitment, two-level grid with N-1 per
substation, Grid-India limit, coal maintenance, interstate plants on metered
output with the seasonal wind factors), nuclear `record` against the nuclear
target:

| | Nuclear target | Nuclear `record` |
|---|---|---|
| Nuclear (net) | 15,144 GWh | 14,465 GWh (15,520 gross equivalent; NITI 15,684) |
| Coal | 50,507 GWh | 51,405 GWh |
| Unserved energy (all at Villupuram) | 5.5 GWh, 35 h | 7.5 GWh, 46 h |
| Coal start-ups | 1,024 | 1,240 |
| Villupuram transformers at the limit | 5,919 h | 6,249 h |
| Tamil Nadu price, load-weighted mean (IEX 3,849) | 4,827 INR/MWh | 4,824 INR/MWh |
| Price span of the average day (IEX 5,612) | 1,141 INR/MWh | 1,656 INR/MWh |
| Hours at the 10,000 INR/MWh cap | 209 | 105 |

- **Monthly nuclear** follows the outage record: 1,539 GWh in May against
  1,271 GWh with the target (NITI daily 507 GWh, the known gap in the daily
  series), and 5–9% below the target from August to March, which the target
  took from NITI's gross figures.
- **Coal makes up the net-basis difference** (+0.9 TWh) and starts more
  often: nuclear is now must-run at its availability instead of following a
  daily energy, so coal does more of the balancing.

## Oil and gas

Five gas stations, 844.58 MW in 14 generators: Basin Bridge GTPS (120 MW,
naphtha, Chennai North), Valuthur GTPS (186.2 MW, Madurai), and Kuttalam GTPS
(100 MW), Pillaiperumalnallur PPN (330.5 MW) and Thirumakottai GTPS
(107.88 MW) in Trichy. Observed FY2025-26 generation was 1,244.73 GWh.

**Representation.** Oil and gas units are dispatched without commitment
decisions (`restrict_unit_commitment` in `scripts/build_9ba_model.py`):
minimum stable output, start-up and shut-down costs and minimum up and down
times are removed, so each unit can dispatch anywhere between zero and its
available capacity (`p_max_pu` 0.9). They are small, fast units whose output
is pinned by the observed energy, and their cycling cost is a small fraction
of fuel cost (Indian Technology Catalogue 2022). Releasing commitment for oil
and gas, diesel and bio-power removes about two-thirds of the unit-commitment
variables and constraints.

**Energy.** By default oil and gas follow exact daily targets: the observed
daily workbook reports 1,241.45 GWh for FY2025-26, and
`model/oil_gas_daily_energy_budget.csv` records all 365 daily values, each
day's share of the annual total and its MWh target. Every run mode applies one
equality per solved day across all `oil_gas` generators, so a full-year solve
reproduces the annual total exactly; the source reconciliation is in
`model/oil_gas_energy_budget_summary.csv`. With released targets and
plant-level availability, each plant gets its share of the NITI Dashboard
monthly plant generation. In FY2025-26 only Kuttalam (100 MW, 20–84% of
capacity by month) and Valuthur (186 MW, 24–50%) ran; Basin Bridge, PPN and
Thirumakottai (558 MW) are unavailable. `energy_cap` treats gas as a
fuel-limited plant with 90% availability and its observed energy as a cap,
as CEA's planning studies do ([Calibration](../06-calibration.md#releasing-the-energy-targets)).

**Costs.** Official per-station energy charges from
`data/model_inputs/plant_operating_costs.csv`. Rows are matched to components
of their carrier by `component_regex` in file order, the first match wins, and
every component must match; the build (`apply_plant_operating_costs`) writes
the applied values to `model/plant_operating_cost_audit.csv`. The same file
holds the nuclear, bio-power and diesel costs. The values are not fitted to
observed generation; a mismatch between released runs and observations is a
finding about missing constraints (for example must-run or contract
obligations), not a reason to change the costs.

| Station | INR/MWh | Basis | Source |
|---|---:|---|---|
| Valuthur GTPS | 5,730 | FY2023-24 approved after true-up (5,290) × 1.083 | TNERC true-up, Table 2-42; PPAC gas price |
| Kuttalam GTPS | 5,920 | FY2023-24 approved after true-up (5,470) × 1.083 | TNERC true-up, Table 2-42; PPAC gas price |
| Thirumakottai GTPS | 7,120 | FY2023-24 approved after true-up (6,570; normative heat rate, TNPDCL filed 14,440) × 1.083 | TNERC true-up, Table 2-42; PPAC gas price |
| Basin Bridge GTPS (naphtha) | 13,570 | FY2019-20 approved (pre-2024: no generation in FY2023-24) | TNERC Order 07/2022, Table 3-47 |
| PPN (Pillaiperumalnallur) | 6,410 | FY2016-17 approved (pre-2024: no purchases in FY2023-24) | TNERC Order 07/2022, Table 3-49 |

The energy charge of a gas station is its fuel cost, and the three
gas-fired stations burn APM gas (domestic gas from ONGC's nomination fields,
supplied by GAIL). TNERC's latest approved charges are for FY2023-24, when
the APM price was at its US$6.50/MMBtu ceiling all year (INR 538/MMBtu at
82.78 INR/US$). In FY2025-26 the ceiling was US$6.75 and the monthly price
US$6.21–6.75, on average US$6.60, or INR 583/MMBtu at 88.37 INR/US$: 8.3%
more (`data/source/ppac_domestic_gas_price/`). The FY2023-24 charges are
scaled by that ratio. NITI ICED's power purchase analysis gives much lower
"variable costs" for these stations (INR 1.74–1.88/kWh). They are TNERC's
2022 multi-year projections for FY2024-25 (Order No. 07 of 2022, Table 4-47:
Valuthur 1.83, Kuttalam 1.88, Thirumakottai 1.74), made with the gas prices
of FY2020-21 (INR 8.5–9.4/SCM, Table 4-45), when the APM price was
US$1.79–2.39/MMBtu, so they are not used.

**Cost build-up.** TNERC's energy charge is the normative heat rate times the
landed gas price, per kWh sent out:

| | Valuthur | Kuttalam |
|---|---:|---:|
| GCV of the gas (kcal/SCM, TNERC 2022, Table 4-44) | 9,719 | 10,417 |
| Normative heat rate (kcal/kWh) and auxiliary consumption (TNERC 2022, Tables 4-41, 4-42) | 1,850; 6% | 1,850; 6% |
| APM gas, FY2025-26 (INR/MMBtu) | 583 | 583 |
| GAIL pipeline tariff (INR/MMBtu; PNGRB, from 1 August 2022) | 9.63 (Ramnad sub-network) | 43.82 (Narimanam–Kuthalam) |
| Landed gas price implied by the FY2023-24 true-up, × 1.083 (INR/SCM) | 28.3 | 31.4 |
| Energy charge at the normative heat rate (INR/kWh) | 5.73 | 5.92 |
| Gas burnt per kWh generated, FY2025-26 (SCM/kWh, CEA monthly gas reports) | 0.264 | 0.205 |
| Heat rate at that consumption (kcal/kWh) | 2,564 | 2,135 |
| Fuel cost at the actual heat rate (INR/kWh sent out) | 7.9 | 6.8 |

The landed price is the FY2023-24 charge divided by the normative gas burn
(1,850 / GCV / 0.94 SCM/kWh), so it includes the pipeline tariff, GAIL's
marketing margin (INR 200 per 1,000 SCM on APM gas) and state VAT. The
stations burn more gas than the norm because they run part-loaded on short
supply (`data/source/cea_gas_supply_fy2025_26/`): Valuthur received 51% of its
0.89 MMSCMD allocation and Kuttalam 84% of 0.45 over the seven reported
months; Thirumakottai and Pillaiperumalnallur received no gas. TNPGCL bears
the difference (TNERC allows the normative heat rate), so the model's energy
charges are what TNPDCL pays; the fuel the state actually burns costs 20–40%
more per kWh.

Gas plants that did not run in FY2025-26 (Basin Bridge, PPN, Thirumakottai)
get no availability with plant-level availability profiles, so their older
charges matter only in `availability_source: carrier` or `free` runs.

**How the gas stations are operated.** The Tamil Nadu Electricity Grid Code,
2026 dispatches every station except hydro, nuclear and renewable ones in
merit order of variable cost, gas included; it sets no must-run status for
gas. In practice the stations are limited by gas supply: the 2026-27 Energy
Policy Note describes Valuthur and Kuttalam as "constrained by gas supply"
and one Valuthur unit was put on standby from 20 January 2026 to reduce
generation cost. A Climate Policy Initiative case study (2020) reports that
the fleet runs largely as baseload because of the take-or-pay terms of its
gas contracts: each plant pays for the agreed gas volume whether or not it is
used. The Comptroller and Auditor General found that Kuttalam and Valuthur
Phase II paid INR 38.83 crore of minimum guaranteed off-take charges to GAIL
for gas not drawn during forced outages (Report No. 5 of 2017). Gas paid for regardless costs nothing at the margin, so the energy
charge above does not explain the observed output. With `energy_cap` the
cap is a maximum and gas runs only when the price exceeds its energy charge:
in the five-week test with a weekly cap it produced a quarter of its
observed energy. The daily target (`energy_targets.oil_gas: target`)
reproduces the observed output instead.

Sources: Tamil Nadu Electricity Grid Code, 2026 (Gazette, 11 March 2026),
https://www.stationeryprinting.tn.gov.in/gazette/2026/10_VI_2_2026.pdf;
Climate Policy Initiative, *Electricity market reform: Tamil Nadu case
study* (December 2020),
https://www.climatepolicyinitiative.org/wp-content/uploads/2020/12/Electricity-market-reform-Tamil-Nadu-case-study-December-2020.pdf;
Energy Policy Note 2026-27 (secondary summary),
https://essaaracademy.in/docs/policy-notes-2026/TN_Energy_Policy_Note_2026-27_Highlighted.pdf;
PPAC domestic gas price notifications, https://ppac.gov.in/natural-gas/gas-price;
TNERC, Order No. 07 of 2022,
https://jmkresearch.com/wp-content/uploads/2022/09/tnerc-tariff-order-FY-2023.pdf;
PNGRB, tariff order for the Narimanam–Kuthalam and Ramnad sub-networks of
GAIL's Cauvery basin network (29 July 2022),
https://www.pngrb.gov.in/pdf/orders/NKMRMD_TO_29072022.pdf; CEA monthly gas
supply reports, https://npp.gov.in/public-reports/cea/monthly/fuel/;
CAG, Report No. 5 of 2017 (Public Sector Undertakings, Government of Tamil
Nadu), https://cag.gov.in/uploads/download_audit_report/2017/Report_No_5_of_2017_-_Public_Sector_Undertakings_Government_of_Tamil_Nadu.pdf.

Sources:

- TNERC, *Approval of True Up of TNPDCL (formerly TANGEDCO) for FY 2023-24*,
  30 April 2025 (M.P. No. 18 of 2025), see [Coal](coal-and-lignite.md#marginal-costs).
- TNERC, Order No. 07 of 2022 (tariff order, 9 September 2022).
  https://jmkresearch.com/wp-content/uploads/2022/09/tnerc-tariff-order-FY-2023.pdf

## Diesel

The July 2026 overlay adds 211.70 MW of diesel as fourteen units: seven at
Samayanallur in the Madurai area (106.0 MW) and seven at Samalpatti in the
Vellore area (105.7 MW), with a separate `diesel` carrier. Like oil and gas,
the units have no commitment and a `p_max_pu` of 0.9.

Diesel has no energy target, so it runs whenever its cost is below the price.
Its marginal cost is a placeholder of 6,025 INR/MWh, the build template's
former oil-and-gas value (`data/model_inputs/plant_operating_costs.csv`).
TNERC's last recorded purchase is Samayanallur at 4,100 INR/MWh in
FY2016-17; TNPDCL bought nothing from either plant in FY2023-24, and the
secondary-oil prices of INR 75,600–77,600/kL in CERC's 2026 orders 647/GT/2025
and 111/GT/2026 imply more than INR 6,025/MWh at any realistic engine heat
rate. The placeholder is kept.

Sources: https://www.cercind.gov.in/2026/Orders/647-GT-2025.pdf,
https://www.cercind.gov.in/2026/Orders/111-GT-2026.pdf

## Bio-power

81 generators, 1,027.55 MW: bagasse co-generation at sugar mills (36
components, 729 MW) and other bio-power (biomass, non-bagasse co-generation,
waste-to-energy and biogas; 45 components, 299 MW). The 27.57 MW off-grid
waste-to-energy category is excluded. One generator is the export reservation
of EID Parry, Pugalur (8 MW, 5 GWh). Bio-power units have no commitment and a
`p_max_pu` of 0.6, the template value.

**Energy.** The Tamil Nadu Outlook FY2025-26 monthly bio-power generation is
kept in `data/model_inputs/tamil_nadu_bio_power_monthly_generation_FY2025_26.csv`
and totals 194.01 GWh, equal to the NITI Dashboard. Each monthly total is
spread uniformly over the hours of its month. Rolling and selected-week solves
impose one exact energy equality on all `bio_power` generators for each
accepted week; daily, monthly (independent-day) and peak-week solves impose
one equality over the solved period. A week wholly inside one month receives
seven days of that month's total; a week crossing a month boundary receives
the corresponding daily share from both months. Hourly and daily dispatch
within the period remain optimisation decisions. Bio-power is observed only as
a state total, so released targets always scale it per carrier.
`energy_cap` treats it as fuel-limited with 60% availability
([Calibration](../06-calibration.md#releasing-the-energy-targets)).

**Operation.** The Tamil Nadu Electricity Grid Code, 2026 takes renewable
generating stations, which it defines as any station "based on a renewable
source of energy", out of merit order: they "shall be requisitioned first".
Bio-power therefore produces what its fuel allows, and bagasse plants export
their surplus while the sugar mill crushes. `energy_targets.bio_power:
must_run` with `availability_period: monthly` represents this: each month's
observed energy, spread evenly over its hours, whatever the price.

**Costs** (`data/model_inputs/plant_operating_costs.csv`):

| Station(s) | INR/MWh | Basis | Source |
|---|---:|---|---|
| Bagasse co-generation (sugar mills, 36 components, 729 MW) | 4,380 | FY2025-26 normative variable cost, Tamil Nadu | CERC 06/SM/2025, p.29 |
| Other bio-power (45 components, 299 MW) | 6,100 | FY2025-26 normative variable cost, biomass Rankine (water-cooled, travelling grate), Tamil Nadu | CERC 06/SM/2025, pp.27–28 |

Bagasse co-generation is identified by name (`sugar`, `eid_parry`, and the
aggregate "biomass/bagasse based co-gen" components);
`synergy_sakthi_renewable_energy` is treated as biomass. The TNERC FY2023-24
true-up records biomass purchases at 5,200 INR/MWh (2.4 MU only) and
co-generation only as all-in costs.

Source: CERC, *Determination of generic levellised generation tariff for RE
projects for FY2025-26*, 9 July 2025 (Petition 06/SM/2025).
https://www.cercind.gov.in/2025/orders/6-SM-2025.pdf
