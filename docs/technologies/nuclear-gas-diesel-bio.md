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
agree.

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
| Valuthur GTPS | 5,290 | FY2023-24 approved after true-up | TNERC true-up, Table 2-42 |
| Kuttalam GTPS | 5,470 | FY2023-24 approved after true-up | TNERC true-up, Table 2-42 |
| Thirumakottai GTPS | 6,570 | FY2023-24 approved after true-up (normative heat rate; TNPDCL filed 14,440) | TNERC true-up, Table 2-42 |
| Basin Bridge GTPS (naphtha) | 13,570 | FY2019-20 approved (pre-2024: no generation in FY2023-24) | TNERC Order 07/2022, Table 3-47 |
| PPN (Pillaiperumalnallur) | 6,410 | FY2016-17 approved (pre-2024: no purchases in FY2023-24) | TNERC Order 07/2022, Table 3-49 |

Gas plants that did not run in FY2025-26 (Basin Bridge, PPN, Thirumakottai)
get no availability with plant-level availability profiles, so their older
charges matter only in `availability_source: carrier` or `free` runs.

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
