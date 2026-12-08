[Model guide](README.md) › **4 Transmission grid**

# Transmission grid

The nine areas are joined by 18 corridors, each one AC line with linearised
power flow, and the state by 12 interstate ties to the five neighbour buses
([Imports and exports](05-imports-and-exports.md)). An optional second voltage
level per area adds the 400/230 kV transformers, which limit Tamil Nadu's grid
in practice.

![Map of the balancing areas, the corridors between them and the interstate ties](figures/network_map.png)

*The grid of the base model: corridors in blue, interstate ties in orange,
line width the operating limit.*

## Corridors between areas

`data/model_inputs/TN_9BA_with_interconnectors_pypsa_FY2025-26.xlsx`, the
authoritative grid workbook, is read with PyPSA's `Network.import_from_excel()`;
its `README` sheet documents the method. The `circuits` sheet lists every
circuit that crosses an area or state boundary, from the SRLDC *Compendium of
SR Transmission Elements* (31 May 2023) and the new lines and re-arrangements
in the Southern Region annual compendiums to 2025-26; substations are placed
with OpenStreetMap and assigned to areas by polygon. A circuit's rating is the
lower of its thermal and its 30° angular-stability limit. Each corridor's
rating is the sum of its circuits' ratings, and its reactance and resistance
are those of the circuits in parallel, in ohm at 400 kV. The operating limit
is 70% of the rating (`s_max_pu = 0.7`).
`model/transmission_capacity_metadata.csv` keeps the ratings, circuits and
provenance. To replace only the grid in a built model, run
`python scripts/import_grid_from_excel.py`.

| Corridor | Circuits | Length (km) | Rating (MW) | Operating limit (MW) |
|---|---|---:|---:|---:|
| Madurai–Tirunelveli | 400 kV ×8; 230 kV ×15 | 114 | 17,462 | 12,223 |
| Vellore–Villupuram | 765 kV ×2; 400 kV ×2; 230 kV ×2 | 161 | 14,070 | 9,849 |
| Madurai–Trichy | 400 kV ×7; 230 kV ×5 | 111 | 11,432 | 8,002 |
| Erode–Vellore | 400 kV ×6; 230 kV ×4 | 89 | 11,266 | 7,886 |
| Trichy–Villupuram | 400 kV ×7; 230 kV ×4 | 147 | 9,612 | 6,728 |
| Chennai North–Villupuram | 765 kV ×2 | 273 | 8,416 | 5,891 |
| Chennai North–Chennai South | 400 kV ×6; 230 kV ×9 | 60 | 8,282 | 5,797 |
| Coimbatore–Vellore | 400 kV ×6 | 258 | 8,204 | 5,743 |
| Coimbatore–Erode | 400 kV ×4; 230 kV ×8 | 84 | 6,224 | 4,357 |
| Chennai South–Villupuram | 400 kV ×2; 230 kV ×7 | 124 | 5,247 | 3,673 |
| Coimbatore–Trichy | 400 kV ×2 | 37 | 4,088 | 2,862 |
| Coimbatore–Madurai | 400 kV ×3; 230 kV ×1 | 141 | 3,339 | 2,337 |
| Chennai North–Vellore | 400 kV ×2; 230 kV ×2 | 90 | 2,594 | 1,816 |
| Chennai South–Vellore | 400 kV ×2; 230 kV ×2 | 83 | 2,584 | 1,809 |
| Erode–Villupuram | 400 kV ×2; 230 kV ×1 | 148 | 2,290 | 1,603 |
| Coimbatore–Tirunelveli | 400 kV ×2 | 265 | 1,962 | 1,373 |
| Tirunelveli–Vellore | 400 kV ×2 | 369 | 1,700 | 1,190 |
| Erode–Trichy | 230 kV ×5 | 48 | 1,300 | 910 |
| **Total** | 132 circuits | | **120,072** | **84,050** |

- **Losses.** Active-power losses on the lines are approximated from the
  imported resistance with two linear tangent segments during optimisation;
  they should be validated against TNERC's 3.81% TANTRANSCO energy-balance
  assumption (TNERC's 2022 TANGEDCO energy balance carries it through
  FY2025-26).
- **Flow cost.** Line flow carries a 1 INR/MWh numerical routing tie-breaker
  (`scripts/transmission_assumptions.py`). It is not a regulated tariff:
  repeating the system-level access charge on every line of a multi-line path
  would charge it several times.
- **Reactive power** is not modelled.
- **Completeness.** 400 kV and above is complete to March 2026; 230 kV lines
  are as of May 2023, because later 230 kV additions are not itemised in any
  SRLDC source. Transformers are not part of the workbook (see
  [two voltage levels](#two-voltage-levels-per-balancing-area-optional)).

**Rating check** against the CEA Manual on Transmission Planning Criteria
(2023; planning default 45 °C ambient, 75 °C conductor, 10% margin):

- the workbook's circuit ratings correspond to 45 °C / 85 °C (twin Moose
  1,068 MW against 808 MW at 45/75);
- after `s_max_pu = 0.7` they are within ±3% of the CEA 45/75 rating less the
  10% margin;
- the 120 GW sum of corridor ratings is therefore consistent circuit by
  circuit. No transfer capability between zones inside Tamil Nadu is
  published.

## Two voltage levels per balancing area (optional)

With one bus per area, power arriving on a 400 kV line reaches the area's load
without passing a transformer. Each corridor's rating is also the sum of all
its circuits, as if flow split in proportion to rating. In reality the
400/230 kV inter-connecting transformers (ICTs) limit Tamil Nadu's grid; they
are the constraints Grid-India names for the import limit.

![Map of the two-level grid with the transformer limits](figures/two_level_map.png)

*The two-level grid of the [reference run](08-results.md#the-reference-run).
In each area the 400 kV bus and the 230 kV bus are joined by the area's
transformers; the label gives their N-1 limit. Villupuram's 0.7 GW is the
tightest.*

`grid.two_level: true` (`scripts/two_level_grid.py`, off by default) rebuilds
the Tamil Nadu grid at run time:

- **Buses:** each area keeps its bus for 230 kV and below, and gets a
  `<area> 400kV` bus.
- **Lines and ties:** corridors and interstate ties are split by circuit
  voltage, using the circuits in the grid workbook. The ratings and the
  parallel reactance are preserved.
- **Transformers:** one branch per area joins the two buses. Its capacity is
  the area's 400/230 and 400/110 kV ICTs on 31 March 2026
  (`data/source/srldc_transmission_elements`). It is rated at power factor
  0.95, with 12.5% reactance on the unit rating, and usable up to its N-1
  secure part. `grid.transformer_n_minus_1: substation` (the default) drops
  the largest unit of every substation, because each substation must survive
  the loss of its own largest transformer. That gives 26.3 GVA for Tamil Nadu
  instead of 35.7 GVA with `area` (only the area's largest unit dropped).
  Every one of the 37 substations has at least two units.
- **Plants:** units connected at 400/765 kV (12.8 GW,
  `tn_plant_connection_levels.csv`) move to the upper bus.
- **Interstate pooling stations:** with `ists_re_plants.enabled`, the
  interstate wind and solar plants of Tuticorin-II GIS (TTGS; 2,165 MW) and
  Karur PS (570 MW) also move to the upper bus. Their 230 kV collection
  buses have no state line: in the element compendium and the annual
  compendiums since, every 230 kV line at these two stations goes to a wind
  or solar plant. Their output reaches the grid only through the stations'
  own 400/230 kV transformers (TTGS 5×500 MVA, Karur PS 2×500 MVA), which
  therefore leave the area's transformer branch. Tirunelveli's N-1 limit
  falls from 5.5 to 3.6 GW, Coimbatore's from 4.6 to 4.1 GW. The stations'
  own limit is not modelled: the Tuticorin plants' output was above TTGS's
  N-1 capacity (1.9 GW) in 3 hours of the year. Without `ists_re_plants` the
  plants are part of the area fleets at the lower bus, and the transformers
  stay in the branch. All other wind and solar plants connect at 230 kV or
  below, including the large ones at state 400 kV substations (Adani's 648 MW
  at Kamuthi, for example), whose 230 kV buses also carry state lines
  ([README](../data/source/srldc_transmission_elements/README.md#connection-levels-of-wind-and-solar-plants)).
- **Puducherry** (`grid.puducherry`): `ac` (the default since 7 December
  2026) makes Puducherry part of the AC grid. It gets a 400 kV and a 230 kV
  bus, its Pondy 400/230 kV transformers (2×315 + 500 MVA, N-1 limit 598 MW)
  as a branch, and its four circuits to Tamil Nadu as lines: NNTPP–Pondy and
  S V Chathram–Pondy at 400 kV, NLC TS-II–Karaikal and NLC TS-II–Villianur at
  230 kV. `link` keeps it a neighbour bus joined by controllable ties.
  Puducherry has no load or schedule in the model, so either way it only
  carries power through. As links the model can route that power at will: in
  the reference annual LP it sent about 500 MW through Puducherry into
  Villupuram's 230 kV bus, around the Villupuram transformers, for most of
  NNTPP's transformer outage in August 2025. As lines, Puducherry takes its
  share by impedance.

ICT capacity on 31 March 2026 (MVA), from the SRLDC element compendium of
2023 and the annual compendiums since
([README of the inventory](../data/source/srldc_transmission_elements/README.md)):

| Area | 400/230 kV | 400/110 kV | 765/400 kV |
|---|---:|---:|---:|
| Chennai North | 3,835 | 1,600 | 3,000 |
| Chennai South | 3,835 | 1,000 | – |
| Coimbatore | 6,095 | 1,000 | – |
| Erode | 1,760 | 600 | – |
| Madurai | 2,890 | 1,200 | – |
| Tirunelveli | 7,150 | 1,400 | 3,000 |
| Trichy | 3,075 | 200 | – |
| Vellore | 2,705 | 400 | 3,000 |
| Villupuram | 1,500 | – | 3,000 |
| **Tamil Nadu** | **32,845** | **7,400** | **12,000** |

**Import capability** (`scripts/grid_import_capability.py`, at Tamil Nadu's
demand peak; unlimited sources at the neighbours; Tamil Nadu plants
expensive):

| Import | Single level | Two levels, area N-1 | Two levels, substation N-1 | Grid-India FY2025-26 |
|---|---|---|---|---|
| Drawal, all neighbours | about 54 GW (tie ratings) | 21.6 GW | 20.7 GW | TTC 14.6 GW |
| Border import from S1 (Andhra Pradesh, Karnataka) | at least 16 GW (up to 31 GW) | 13.6 GW | 11.3 GW | S1→(S2&S3) TTC 11.3 GW |

Drawal is the border import plus Tamil Nadu's share of the interstate-grid
stations inside the state, which is what Grid-India's TTC covers. The
capability is read at the highest load scale with no unserved energy. Beyond
it, the optimiser cuts imports to reduce unserved energy, so the test's import
falls. The two-level grid binds first at area transformers, 230 kV corridors
and 230 kV ties. With N-1 per substation, the S1 import matches Grid-India's
corridor TTC. The total stays above the TTC because the ties to Kerala and the
230 kV ties bind before the transformers, and because each area's 230 kV
network is still one bus. For example, the load behind Kalivandapattu can use
any of Chennai South's four substations. `interstate.drawal_limit` imposes the
declared total.

**Transformer loading against SRLDC's record.** SRLDC's quarterly reports
(section "ICT constraints") give, for each substation whose transformers
were loaded beyond N-1, the share of the time in each month that N-1 was
violated (`data/source/srldc_quarterly_reports_fy2025_26`, from
`scripts/data_preparation/prepare_srldc_ict_constraints.py`).
`scripts/compare_ict_n_minus_1.py <run>` sets these against the model's share
of hours at each area's N-1 limit. For the full-year unit-commitment run of
26 November 2026 (`B_nuclear_grid_full_uc`):

| % of time | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Jan | Feb | Mar |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| NNTPS ICTs, N-1 violated (SRLDC) | 77 | 35 | 31 | 50 | 4 | 18 | 6 | 12 | 14 | 16 | 29 | 52 |
| NLC TS-II ICTs, N-1 violated (SRLDC) | 43 | 41 | 4 | 37 | 21 | 2 | 4 | 1 | 0 | 0 | 4 | 2 |
| Villupuram transformers at the N-1 limit (model) | 99 | 86 | 77 | 93 | 79 | 79 | 61 | 65 | 46 | 44 | 69 | 35 |

- **Villupuram** (NNTPS and NLC TS-II, 1,500 MVA) is the only area where the
  model reaches the limit. The real grid runs both substations beyond N-1
  for long periods, so the model's demand on these transformers is real. But
  where the real grid loads them above the N-1 limit, the model cannot. It
  then has to redispatch or shed load, the likely source of its unserved
  energy at Villupuram (not yet tested with a run).
- **Elsewhere** SRLDC records violations at Udumalpet (Coimbatore, up to 12%
  in February–March), Salem (Erode, 23% in May), Kalivandapattu (Chennai
  South, 13% in July), Arasur, Pugalur and a few 1% months. The model loads
  these areas' transformers to 15–76% of their limit on average and never
  reaches it: each area pools several substations, so one substation's
  overload is spread over the area.

**The Madurai–Trichy 230 kV corridor against SRLDC's record.** The same
quarterly reports list the "heavily loaded" 230 kV lines of each area, with a
monthly loading-duration plot and the share of time above the line's N-1
limit. Of the corridor's five circuits, only Karaikudi (PG)–Pudukkottai
(270 MW, `L0301`) is listed, in the first three quarters, under the peak
demand scenario. Alagarkovil–Mandipatti, Karaikudi (TN)–Karambayam D/C and
Pugalur (TN)–Renganathapuram never appear. The model's corridor (all five
circuits, 917 MW) in the annual LP of 3 December 2026
(`annual_gas_cap_annual`; the rolling full-UC run is within a few points):

| % of time | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Jan | Feb | Mar |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Karaikudi–Pudukkottai above its 210 MW N-1 limit (SRLDC) | 0 | 1 | 3 | 4 | 3 | 1 | 1 | 0 | 0 | – | – | – |
| Corridor at its limit, all hours (model) | 26 | 36 | 52 | 70 | 40 | 33 | 20 | 13 | 23 | 26 | 31 | 26 |
| Corridor at its limit, 10–14 h (model) | 93 | 94 | 97 | 100 | 99 | 97 | 70 | 53 | 88 | 90 | 98 | 79 |

A dash means the line is not listed that quarter. The real line's monthly
median loading is about 80–160 MW (40–75% of its N-1 limit), in the same
direction as the model's flow (Madurai to Trichy). So the corridor is a real
stress point, but the model holds it at its limit far more often, above all
in the solar hours. In the linear power flow the 230 kV corridor takes a
share of the Madurai-to-Trichy flow out of proportion to its capacity: at
12:00 on 8 July it carried 909 MW, at its limit, while the parallel 400 kV
line carried 1,186 of 7,085 MW.

**Where the wind and solar plants connect does not explain it.** The
element compendium and the annual compendiums since place every Tamil Nadu
wind and solar plant at 230 kV or below, except the interstate plants of the
Tuticorin-II GIS and Karur pooling stations, which now move to 400 kV (see
the bullet on interstate pooling stations above). The 5-week full-UC test
(`wtl_observed_weeks` against `wtl_observed_pools_weeks`, hourly trade
limit) barely moves the corridor:

| Madurai–Trichy 230 kV | Plants at 230 kV | Pooling-station plants at 400 kV |
|---|---|---|
| Hours at the limit | 32% | 31% |
| 10–14 h at the limit | 85% | 84% |
| Median flow | 639 MW | 616 MW |
| July week, hours at the limit | 68% | 62% |

Prices, coal and gas change by less than 1%, and curtailment stays below
1 GWh. The test adds 0.3 GWh of unserved energy at 19:00 on 13 April
(Villupuram and Trichy), where one coal unit fewer is committed, within the
1% MIP gap.

**The area buses explain it.** Each area's 230 kV network is a single bus, so
the five 230 kV circuits start and end at the same point as the area's
transformers. The substation-level network of the next section shows what
this does. For a transfer from Madurai's 230 kV substations to Trichy's, the
real grid also sends about 35–40% over the 230 kV circuits, as the model
does. But for a transfer from Tirunelveli to Chennai South it sends 11% over
them, where the model sends 19%. With the hourly flows between the model's
buses in the 5-week test, the five circuits carry a median of 336 MW in the
substation network against 615 MW in the model. Karaikudi (PG)–Pudukkottai
then carries a median of 101 MW and at most 146 MW, never above its 210 MW
N-1 limit, in line with SRLDC's 80–160 MW.

`grid.transformer_n_minus_1_exempt` (default empty) lists substations whose
units all count, for substations operated beyond N-1. `[NNTPP, NLC STG2]`
raises Villupuram's limit from 750 to 1,500 MVA. The record shows the real
loading above 750 MVA a large part of the time but does not give how far
above, so the full rating is an upper bound.

`grid.transformer_sps_relief_mw` (default `NLC STG2: 95`) lets a substation
with a special protection scheme carry its N-1 secure capacity plus the load
the scheme sheds when one of its transformers trips. At NLC TS-II the scheme
sheds about 95 MW when one ICT trips while the other is above 250 MVA (since
2022; SRPC, 226th OCC meeting, where SRPC asks for about 200 MW). Villupuram's
limit rises from 712 to 808 MW. The 5-week test (full UC, hourly trade limit,
Puducherry in the AC grid, PyPSA-Eur reactances; `ge_pud_pypsaeur_weeks`,
`ge_sps_weeks`, `ge_charge1000_weeks`, `ge_sps_charge1000_weeks`):

| | No relief | Relief | No relief, pass-through charged | Relief, pass-through charged |
|---|---|---|---|---|
| Villupuram transformers at the limit | 64% of hours | 39% | 62% | 37% |
| Unserved energy, Villupuram | 1.3 GWh | 0.4 GWh | 4.9 GWh | 0.6 GWh |
| Power from neighbours beyond their schedule | 919 GWh | 406 GWh | 630 GWh | 275 GWh |
| Load-weighted price (IEX 4,178) | 4,517 | 4,259 | 4,678 | 4,375 |
| Hourly correlation with IEX / MAE | 0.68 / 1,449 | 0.65 / 1,481 | 0.72 / 1,433 | 0.68 / 1,462 |
| Gas | 29 GWh | 24 GWh | 48 GWh | 30 GWh |

The charge is 1,000 INR/MWh ([Imports and exports](05-imports-and-exports.md)).
With the relief the model runs the Villupuram transformers above 712 MW in
70–71% of the April week's hours (SRLDC: NNTPS 77%, NLC TS-II 43% of April),
82–86% of the late April–May week (May: 35%, 41%), 90% of the July week (50%,
37%), 17–18% of the October week (6%, 4%) and 29–30% of the February week
(29%, 4%).

## Reactances of the corridors

`grid.reactances` sets the reactances of the two-level grid's corridors.
Ratings stay as they are.

- `pypsa_eur` (the default since 7 December 2026): as PyPSA-Eur's clustering
  aggregates lines (`pypsa.clustering.spatial.aggregatelines`). Each circuit
  keeps its reactance per kilometre but is stretched to the straight-line
  distance between the two area buses times `grid.line_length_factor` (1.25,
  PyPSA-Eur's value); the corridor takes the parallel combination. Resistance
  is scaled the same way; transformer branches keep their units' reactance.
- `circuits`: the parallel reactance of each corridor's own circuits, at
  their own lengths.
- `equivalent`: reactances fitted to the substation-level network (below),
  for the transformer branches too. It is a fit to one network state rather
  than a method, and with Puducherry in the AC grid it sheds 62 GWh at
  Villupuram in the 5-week test, so it is kept for comparison only.

**Why stretch the circuits.** A corridor's circuits join substations near
the area boundary, but in the model they join the two area buses, where the
area's load and generation sit. A short circuit's own length leaves out the
way from its ends to the rest of each area, so short circuits draw too much
of the flow. The Madurai–Trichy 230 kV circuits are 49–105 km long and its
400 kV circuits 98–160 km; the area buses are 128 km apart (160 km with the
factor). Stretched, the 230 kV corridor's reactance rises ×2.2 (17.4 to
38.7 Ω) and the 400 kV corridor's ×1.2 (5.3 to 6.5 Ω). The largest changes
are on corridors of short circuits between distant area buses:
Coimbatore–Trichy ×7.0 (two 37 km circuits, area buses 207 km apart),
Erode–Trichy ×4.7, Chennai South–Vellore 230 kV ×3.9. The 400 kV corridors
from Chennai into Villupuram fall to ×0.7.

**5-week test** (full UC, hourly trade limit; `wtl_observed_pools_weeks`,
`ge_pud_weeks`, `ge_pud_equivalent_weeks`, `ge_pud_pypsaeur_weeks`):

| Measure | Puducherry `link`, `circuits` | `ac`, `circuits` | `ac`, `equivalent` | `ac`, `pypsa_eur` |
|---|---|---|---|---|
| Madurai–Trichy 230 kV at its limit, all hours / 10–14 h | 31% / 84% | 33% / 85% | 0% / 0% | 3.2% / 11% |
| ... July week (SRLDC Karaikudi–Pudukkottai above N-1: 4%) | 62% | 65% | 0% | 12% |
| ... median flow | 616 MW | 683 MW | 411 MW | 407 MW |
| Villupuram transformers at their limit | 64% | 46% | 89% | 64% |
| Unserved energy, Villupuram | 0.3 GWh | 0.4 GWh | 62 GWh | 1.3 GWh |
| Load-weighted price (IEX 4,178) | 4,303 | 4,337 | 5,436 | 4,517 |
| Hourly correlation with IEX / MAE | 0.65 / 1,514 | 0.67 / 1,451 | 0.67 / 1,796 | 0.68 / 1,449 |
| Power in and out through the same neighbour | 557 GWh | 1,000 GWh | 1,177 GWh | 964 GWh |
| Gas | 26 GWh | 27 GWh | 92 GWh | 29 GWh |

With Puducherry in the AC grid, the power the model moved through Puducherry
moves to Andhra Pradesh and Karnataka; the pass-through charge
([Imports and exports](05-imports-and-exports.md)) reduces it.

### The substation network and the fitted equivalent

The `equivalent` option and the checks above rest on a substation-level
model of Tamil Nadu's grid. It needs the pooling-station plants at 400 kV
(`ists_re_plants.enabled`).

**The substation network**
(`scripts/data_preparation/prepare_tn_substation_network.py`,
`data/model_inputs/tn_substation_branches_FY2025_26.csv`):

- **Lines:** every 400/765 and 230 kV line in Tamil Nadu from SRLDC's element
  compendium (May 2023), with the new lines and LILOs of the annual
  compendiums to March 2026. Lines between areas are the grid workbook's
  circuits. Impedances come from conductor and length, as in the workbook.
- **Transformers:** the units of the transformer inventory. The pooling
  stations' transformers are left out, as in the model.
- **Areas:** each substation is placed by the lines inside its area, the
  transformer inventory and the workbook's circuits; 3 need a hint.
- **Size:** 254 buses (197 at 230 kV, 52 at 400 kV, 5 at 765 kV), 492
  circuits and 128 transformer units, 13–35 buses at 230 kV per area. With
  Puducherry (Pondy 400/230 kV, Bahour, Karaikal, Thondamanatham, Villianur)
  it has 260 buses, 501 circuits and 131 units. Source notes and gaps (230 kV
  lines built after May 2023, 400 kV yards without a listed line) are in the
  [README](../data/source/srldc_transmission_elements/README.md#substation-network).

**The fit** (`scripts/data_preparation/prepare_grid_equivalent.py`,
`data/model_inputs/tn_grid_equivalent_FY2025_26.csv`) computes, for a
transfer from each of the model's 18 buses, how the flow splits over each
model branch in the substation network (PTDFs), and finds the branch
reactances whose PTDFs in the model come closest. A transfer from a model
bus is spread over its substations by a shift key, because the substations'
loads are not known (`grid.equivalent_key`):

- `load`: by the OpenStreetMap 110 kV substations nearest to each 230 kV
  substation;
- `generation`: by the OpenStreetMap wind turbines and solar plants nearest
  to each 230 kV substation, scaled to the area's wind and solar capacity,
  and at 400 kV by the plants connected there;
- `mixed` (the default): the mean of the two; `uniform`: equal shares.

Share of a transfer on the Madurai–Trichy 230 kV corridor:

| Transfer | Model now | Substation network (range over the keys) | Fitted model (`mixed`) |
|---|---|---|---|
| Madurai 230 kV → Trichy 230 kV | 37% | 34–40% | 35% |
| Madurai 230 kV → Chennai South 230 kV | 25% | 21–23% | 22% |
| Tirunelveli 230 kV → Chennai South 230 kV | 19% | 11% | 13% |
| Madurai 400 kV → Trichy 400 kV | 12% | 10% | 7% |

The biggest changes in reactance (`mixed`) are on Tirunelveli's transformers
(×2.6) and the Madurai–Tirunelveli 230 kV corridor (×2.6), which carry less,
and on Villupuram's transformers (×0.48), which carry more. The
Madurai–Trichy 230 kV corridor's reactance changes by ×1.19. With the hourly
flows of the 5-week test, the fitted model puts a median of 394 MW on the
corridor, against 336 MW in the substation network and 615 MW now.

**5-week full-UC test of the first fit**, before Puducherry was in the AC
grid (hourly trade limit, the same settings as above;
`wtl_observed_pools_weeks`, `ge_equivalent_weeks`,
`ge_equivalent_exempt_weeks`):

| Measure | Circuits | Equivalent | Equivalent, Villupuram beyond N-1 |
|---|---|---|---|
| Madurai–Trichy 230 kV at its limit, all hours / 10–14 h | 31% / 84% | 0.8% / 1.1% | 0.8% / 3.4% |
| ... July week (SRLDC Karaikudi–Pudukkottai above N-1: 4%) | 62% | 4% | 4% |
| Madurai–Trichy 230 kV median flow | 616 MW | 396 MW | 418 MW |
| Villupuram transformers above their N-1 limit (712 MW) | 21–78% by week | 72–100% | 96–100% |
| Unserved energy | 0.3 GWh (Villupuram, Trichy) | 2.6 GWh (Villupuram) | 0.3 GWh (Erode) |
| Load-weighted price (IEX 4,178) | 4,303 | 4,621 | 4,344 |
| Hourly price correlation with IEX / MAE | 0.65 / 1,514 | 0.69 / 1,468 | 0.69 / 1,463 |
| Flow through neighbours' buses | 557 GWh | 931 GWh | 351 GWh |
| Coal / gas | 4,934 / 26 GWh | 4,854 / 38 GWh | 4,896 / 27 GWh |

- **The corridor now matches SRLDC.** With the fitted reactances the
  corridor binds in the July week as often as SRLDC records its weakest
  circuit above N-1. Spread over the substation network, the run's flows give
  Karaikudi (PG)–Pudukkottai a median of 103 MW (147 MW in the July week) and
  at most 200 MW, never above 210 MW.
- **The stress moves to Villupuram.** The substation network sends more of
  the north-bound flow down through the Neyveli transformers (NNTPS, NLC
  TS-II). At the N-1 limit they then bind almost all the time, the model buys
  around them through Puducherry and sheds 2.6 GWh at Villupuram in the
  evening. SRLDC records these transformers above N-1 in 4–77% of each
  month, so the real grid runs them beyond N-1 often, but less often than
  the fitted model would need (96–100% of hours with the exemption).
  Puducherry's own 400/230 kV substation, a parallel path into the same
  230 kV network, was then outside the AC grid and the substation network.
  Refitted with Puducherry (`grid.puducherry: ac`), the equivalent sheds
  62 GWh at Villupuram (table above).
- **Single circuits inside an area** are not in the model. The substation
  network gives KKNPP–TTPS 220 kV a median of 23 MW, where SRLDC records it
  above 210 MW in 3–29% of January–March.

## Transmission outages (optional)

`outages.grid` (with `outages.enabled: true`) takes transmission elements out
of service hour by hour, in `scripts/grid_outages.py`. It is off by default
(`none`).

**Data:** two sources.
- **SRLDC's monthly System Operation Reports** (*SR Monthly Grid Report*,
  April 2025–March 2026, downloaded by the user on 27 November 2026). Their
  tables "Major Transmission Element Outages (Lines & ICTs)", planned and
  forced, list every outage of the month in the Southern Region, for every
  owner (POWERGRID, TANTRANSCO, the other state utilities, generators), with
  the outage and revival time and the reason.
  - **Parsing:** `scripts/data_preparation/prepare_srldc_outages.py` (pypdf
    layout mode) gives 10,830 outages: 6,533 planned, 3,039 forced and 1,258
    switch-offs for voltage or power regulation (left out, as below).
  - **Outages across a month end** are listed in the month they began
    without a revival, and again in the month of their revival. The rows are
    combined per element and start. Outages begun before April 2025 appear in
    the month of their revival.
  - **No revival reported:** 98 outages. One that is never listed again
    ends at the end of the last month that lists it (it would otherwise be
    listed again with its revival), or at the element's next outage if that
    is earlier. Outages begun in March 2026 stay out to the end of the year.
  - The April 2025 and March 2026 reports are shorter than the others (51
    TANTRANSCO rows in March against 90–130 in other months).
- **POWERGRID's monthly outage statements for Southern Region-II**, filed with
  CERC (*Standard of Performance*, `apps.powergrid.in/cerc/docs/sop/`):
  every outage of POWERGRID's elements in Tamil Nadu, Karnataka, Kerala and
  Puducherry, April–September 2025 (October–March was not published on 26
  November 2026), with the outage code.
  `scripts/data_preparation/prepare_powergrid_outages.py` gives 2,385
  outages: 325 planned, 176 forced and 1,884 regulation switch-offs.
- **What counts as an outage:** planned shutdowns for works and trips.
  Switch-offs ordered by SRLDC for voltage or power regulation are left out.
  They are the dispatcher's choice at light load, mostly bus reactors and
  lines opened overnight, not a loss of capability.

**Mapping to the model** (`scripts/data_preparation/prepare_transmission_outages.py`
→ `data/model_inputs/tn_transmission_outages_FY2025_26.csv`):
- **Circuits:** matched by both ends and voltage to the grid workbook's
  circuits, with a table of each source's substation names. Only circuits
  between areas or to neighbouring states are in the workbook, so outages
  inside an area (for example Vallur–Alamathy or Kudankulam–TTPS) are left out
  and listed in `tn_transmission_outages_unmapped_FY2025_26.csv`.
- **Transformers:** matched to the 400/230 and 400/110 kV units of the ICT
  inventory by substation, unit number and ratio (POWERGRID's "Karur" is the
  inventory's Pugalur-PG; SRLDC's "Sungavarachatram" is S V Chathram). A unit
  number missing from the inventory for that ratio is left unmapped (for
  example Kamudhi ICT-4 and ICT-5, Kanarpatti ICT-4 and ICT-5). The 765/400 kV
  units are not modelled.
- **HVDC poles** (POWERGRID only): a pole is a quarter of Raigarh–Pugalur and
  half of Pugalur–Thrissur (kept in the record, not applied; see below).
- **The two sources overlap** on POWERGRID's elements from April to
  September 2025. There, an SRLDC outage that overlaps a POWERGRID outage of
  the same model element is the same event and is dropped.
- **Result:** 906 outages, 547 planned and 359 forced:
  - 471 on 101 circuits (121 from POWERGRID, 350 from SRLDC);
  - 411 on transformer units (24 from POWERGRID, 387 from SRLDC);
  - 24 on the HVDC poles.

TANTRANSCO's transformers make the main difference. With POWERGRID's record
alone, about 0.1% of any area's transformer capacity was out on average over
the year. With SRLDC's:

| Area | 400/230 and 400/110 kV MVA | Capacity out, year average |
|---|---:|---:|
| Chennai North | 5,435 | 15.6% |
| Chennai South | 4,835 | 6.3% |
| Erode | 2,360 | 2.5% |
| Tirunelveli | 8,550 | 1.9% |
| Villupuram | 1,500 | 0.8% |
| Other areas | | 0.2–0.4% |

The long outages are Korattur ICT-1 to ICT-4 (opened at Korattur for a DC
supply problem, 5 September 2025–3 March 2026), Kayathar ICT-3 (Buchholz
trip, June–October), Sriperumbudur ICT-2 (replacement, December 2024–May
2025), ICT-3 and ICT-4, S V Chathram ICT-2 (November–February), Manali ICT-4
(fire, December–January) and Alamathy ICT-1, ICT-2 and ICT-4.

**How an outage acts:**
- **Corridors and interstate ties:** the group of circuits loses the
  circuit's share of its capacity for the share of the hour it is out
  (`s_max_pu` of a line, `p_max_pu` of both directions of a tie). The
  circuits left keep the line's reactance.
- **A line with every circuit out is open.** Its limit is zero, but PyPSA
  keeps it in Kirchhoff's voltage law, so the zero flow would also hold the
  voltage angles at its two ends equal: a stiff tie that carries nothing.
  `open_lines_out_of_service` (in every solve's extra_functionality) adds a
  free angle difference across the line in those hours, which takes it out of
  the cycle constraints. Without it, the annual LP of 7 December 2026 shed
  693 MW at Villupuram on 22 January 2026 at 16:00: the NNTPP–Puducherry
  400 kV circuit was out, and the locked angles held the Villupuram
  transformers to 6.9 times the flow through Puducherry's (31 MW, against a
  limit of 808 MW). About 900 hours of the year have such a line, most of
  them Chennai South–Vellore (759 h) and Chennai North–Vellore (128 h).
- **Transformers** (two-level grid only): the unit is removed and the N-1 rule
  (`grid.transformer_n_minus_1`) is applied to the units left. A substation
  with 315, 315 and 500 MVA is secure for 630 MVA; with the 500 MVA unit out,
  for 315 MVA. Grid-India also revises the transfer capability for planned
  transformer outages, so the security rule is kept during them.
- **Forced transformer outages** (`grid.transformer_forced_outage`):
  `rating` (the default since 8 December 2026) takes the outage as the
  contingency itself: while it lasts, the other units of its substation may
  run to their rating, never above the intact limit. `n_minus_1` treats
  forced outages as planned ones. With `n_minus_1`, NNTPP's ICT-2 (forced out 20–26 August 2025) leaves the
  Villupuram transformers 332 MW instead of 808 MW (one 500 MVA unit, which
  the N-1 rule drops, and NLC TS-II with its protection scheme), and the
  annual LP sheds 27 GWh there that week. SRLDC's quarterly report shows NLC
  TS-II above its N-1 limit for 21% of August (37% in July, 2% in September;
  the outage covered 20% of August): the Neyveli transformers are run beyond
  N-1 routinely, during this outage too.
- **Interstate ties and HVDC links are not derated.** Their flows are the
  metered interchange, fixed hour by hour, which already contains the effect
  of their outages. Derating them too would count the outages twice, and can
  make an hour infeasible: Raigarh–Pugalur carried up to 5,258 MW in the week
  of 7 April 2025, more than its capacity with one of four poles out.

**Modes:**
- `actual`: the record. Planned outages apply unless `outages.planned` is
  `none`; forced outages when `outages.forced` is `actual`.
- `optimise`: planned shutdowns for every modelled element, all year:
  - how many and how long: the recorded planned outages per element and year
    of the element's kind (`transmission_maintenance_norms_FY2025_26.csv`,
    outages over 30 days left out as construction works), per modelled
    element (165 circuits, 130 transformer units): circuits 1.5 a year of 35
    hours on average, transformers 2.2 a year of 17 hours. With POWERGRID's
    record alone, per POWERGRID element, they were 2.9 a year of 36 hours and
    1.2 a year of 13 hours;
  - when: from 09:00 on the days of lowest daily peak residual load (Tamil
    Nadu load less wind and solar potential), never two elements of the same
    corridor, tie, transformer branch or HVDC link on the same day;
  - the recorded forced outages are added when `outages.forced` is `actual`.

**Effect on the network** (FY2025-26, two-level grid, POWERGRID's record
alone, before the SRLDC reports were added):
- `actual`: 19 model components are affected (inter-area lines and
  transformer branches). The largest cuts are Vallur–Kalivandapattu (both
  circuits out for about two weeks in July), Tiruvalam–Kalivandapattu (both
  out 10–24 June) and the Trichy transformers (−25% for 25 hours).
- `optimise`: 569 outages on 39 components. Each loses about 1% of its
  capacity on average over the year.

**Full-year test with POWERGRID's record alone** (26 November 2026; full
unit commitment, two-level grid with N-1 per substation, Grid-India limit,
coal and nuclear maintenance, interstate plants on metered output with the
seasonal wind factors): `outages.grid: actual` against `none` changes little.
It has not yet been repeated with the SRLDC outages.

| | Grid outages off | `actual` |
|---|---|---|
| Coal | 51,405 GWh | 51,400 GWh |
| Diesel | 94 GWh | 103 GWh |
| Unserved energy (all at Villupuram) | 7.5 GWh, 46 h | 7.4 GWh, 48 h |
| Transformer branch-hours at the limit | 6,249 | 6,213 |
| Corridor branch-hours at the limit | 3,185 | 3,176 |
| Tamil Nadu price, load-weighted mean | 4,824 INR/MWh | 4,857 INR/MWh |

The recorded outages fall on corridors that rarely bind, and the transformer
outages mostly at substations with spare N-1 capacity. Prices also move
slightly in October–March, where the record has no outages: rolling windows
pass their end state on, so the earlier months' changes carry into the later
ones.

**Event weeks (7 December 2026).** The two weeks in which the annual LP of 7
December shed load, solved as selected LP weeks with the same settings
(reference annual LP, Puducherry in the AC grid, PyPSA-Eur reactances, NLC
TS-II relief, pass-through charge 1,000 INR/MWh; `results/grid_checks/ge_events_cmd.sh`).
Values for 18–24 August 2025 / 19–25 January 2026:

| | Lines locked (before) | Open lines | Open lines, forced `rating` |
|---|---|---|---|
| Unserved energy, all at Villupuram | 21.4 / 0.7 GWh | 21.4 / 0 GWh | 0 / 0 GWh |
| Villupuram transformer limit, lowest | 332 / 808 MW | 332 / 808 MW | 808 / 808 MW |
| Villupuram transformers at the limit | 66% / 0% of hours | 66% / 3% | 22% / 3% |
| Villupuram price, mean (capped at 10,000) | 7,659 / 4,027 INR/MWh | 7,659 / 3,824 | 4,643 / 3,824 |

Over the year, `rating` raises transformer limits wherever a forced outage
leaves units at its substation: Chennai South in 4,402 hours (by 347 MW on
average), Tirunelveli 3,492 h (299 MW), Chennai North 3,255 h (297 MW), Erode
615 h, Coimbatore 486 h, Villupuram 156 h (461 MW) and Madurai, Trichy and
Vellore in under 30 h. Most of these hours come from forced outages lasting
weeks or months: Kayathar ICT-3 (June–October), Sriperumbudur ICT-4
(August–December), S V Chathram ICT-2, Alamathy ICT-2 and ICT-4, Manali ICT-4.
NNTPP's lasted six days. Running a substation without an N-1 margin for
months is a stronger assumption than for a few days, but outside Villupuram
it hardly matters: in the annual LP of 7 December those transformer branches
were at their limit in 0.1–0.3% of all hours, and in 5–11 of the raised hours
per area. Villupuram's were at the limit in 154 of its 156 raised hours.

## Tests

**Dispatch test (25 November 2026).** Four selected weeks, relaxed unit
commitment, fixed interstate schedule from the REA transactions
(`grid_single_level_weeks` vs `grid_two_level_weeks`):

- **Cost:** +1.1%.
- **Coal:** +0.5%, moving from the Tuticorin plants (−127 GWh) to North
  Chennai, ST-CMS, ITPCL, Vallur and Mettur.
- **Curtailment:** 2.3 → 12.2 GWh, mostly in the July wind week.
- **Price spreads:** hours with an area price spread above 500 INR/MWh went
  from 75 to 266.
- **Binding branches:** Madurai–Trichy 230 kV (236 h), the Villupuram
  transformers (123 h) and Coimbatore–Erode 230 kV (27 h). In the single-level
  grid no line reaches its limit.
- **Drawal:** the peak is 6.3 GW against an ATC of 14.2 GW, so an import limit
  at Grid-India's value cannot bind while the interstate schedule is fixed.

**Test with the metered interchange (26 November 2026).** Five selected
weeks, including the week of the 28 April drawal peak. Relaxed unit commitment,
coal outages off, runs `metered_*` in `results/run_results/selected_weeks_relaxed/`.
Costs include the warm-up and look-ahead days.

| | Single level | Two levels, area N-1 | Two levels, substation N-1 |
|---|---|---|---|
| Cost (bn INR) | 34.79 | 35.12 (+0.9%) | 35.29 (+1.4%) |
| Coal (GWh) | 5,021 | 5,050 | 5,056 |
| Curtailment (GWh) | 0.6 | 2.7 | 2.8 |
| Hours with an area price spread above 500 INR/MWh (of 840) | 54 | 240 | 706 |
| Villupuram transformers at their limit (h) | – | 186 | 701 |
| Madurai–Trichy 230 kV at its limit (h) | 0 | 166 | 162 |
| Coimbatore–Erode 230 kV at its limit (h) | 0 | 9 | 7 |

With N-1 per substation, coal moves from Tuticorin TPS (−119 GWh) and ITPCL
(−51 GWh) to the NLC units on the 230 kV bus (+114 GWh) and North Chennai
(+65 GWh). The Villupuram transformers are the NNTPS (2×500 MVA) and NLC TS-II
(2×250 MVA) groups, which Grid-India lists among Tamil Nadu's import
constraints. With N-1 per substation they carry 712 MW, about 0.7 GW short of
the area's 230 kV load, the rest of which comes over 230 kV lines from Trichy
and Chennai South. The Villupuram 230 kV price is then about 800 INR/MWh above
its 400 kV bus in the July week. Binding in 83% of hours is more than the
declarations suggest, so the area's 230 kV supply (demand share, plants at
230 kV) should be checked before using Villupuram prices. These runs used the
earlier projection shares (Villupuram 10.2% of demand); with the
consumption-based shares Villupuram has 7.2% ([Demand](02-areas-and-demand.md#demand)), about 0.6 GW
less at the peak, which should ease the transformer limit.

SRLDC confirms the direction. In CTUIL's 41st Southern Region planning
meeting (27 November 2025) it reported that the 400/230 kV transformers and
the 230 kV network at the Neyveli complex are "heavily overloaded" with the
existing system. NLC is adding a third 315 MVA transformer at TPS-II.
Substation-wise demand, which would settle the area's share, is not published.

**With coal maintenance and outages on** (`outages.enabled: true`, same five
weeks, runs `metered_outages_*`). Shares of coal generation are compared
with NITI monthly plant generation prorated to the weeks (gross):

| Share of coal generation | Single level | Two levels, substation N-1 | Observed |
|---|---|---|---|
| North (North Chennai, Vallur, OPG) | 35.8% | 35.9% | 27.9% |
| Neyveli and ITPCL | 38.6% | 36.5% | 35.6% |
| South (Tuticorin plants) | 24.8% | 26.2% | 25.0% |
| Mettur | 0.8% | 1.4% | 11.5% |

- **Outages, not the grid, drive the regional pattern.** Without them, North
  Chennai runs at about twice its observed output (1,387 against 770 GWh) and
  the north takes 46% of coal generation.
- **With outages on, the two-level grid moves coal south, not north:**
  Coastal Energen +67 GWh and the NLC unit on the 230 kV bus +102 GWh, both
  towards observed. ITPCL −196 GWh moves away from observed, because it sits
  behind the Villupuram transformers.
- **Cost:** +1.8%. Villupuram transformers at their limit 693 h,
  Madurai–Trichy 230 kV 231 h, Coimbatore–Erode 230 kV 42 h (of 840 h).
- **Drawal:** with a single level, the drawal reaches the April TTC of
  14,050 MW in 2 hours of the 28 April week, so the limit binds.
- **Mettur** stays far below observed (38–69 against 721 GWh), which is a
  cost-order issue unrelated to the grid.

**Line loadings against reported values.** Each model flow is the corridor's
flow times the circuit's share of the corridor's parallel admittance, the
maximum over the five weeks. Reported values come from CTUIL documents. The
500–600 MW is read as the double-circuit total, since after the planned
rearrangement the minutes give 250–300 and about 210 MW for the two circuits.

| Circuit | Reported | Single level (outages off / on) | Two levels, substation N-1 (off / on) |
|---|---|---|---|
| Tirunelveli–Madurai 400 kV D/c | max 500–600 MW | 528 / 587 | 368 / 438 |
| Udumalpet–Madurai 400 kV S/c | near SIL (about 515 MW) | 401 / 416 | 226 / 231 |
| Udumalpet–Tirunelveli 400 kV D/c | heavy | 718 / 763 | 440 / 465 |
| Pugalur–Madurai 400 kV D/c | heavy | 861 / 905 | 477 / 525 |
| Karur PS–Pugalur 400 kV D/c (quad) | high under N-1 | 1,417 / 1,412 | 1,221 / 1,252 |

The two-level grid carries 30–50% less south-to-north power on 400 kV than
reported. This is consistent with the model generating less in the south:
coal before outages are switched on, and wind throughout. The Tirunelveli
wind profile is about a third below the Tuticorin plants' output in the
monsoon ([Onshore wind](technologies/wind.md#validation-against-metered-plant-output)).

Over a full year with two voltage levels, the [results chapter](08-results.md#flows-between-areas)
shows the flows between areas and the most loaded circuits.

## Limitations

- The grid is a linearised AC formulation without reactive power; line
  losses are a two-segment approximation and corridor ratings approximate.
- Each area is one bus (or two with `grid.two_level`), so congestion inside
  an area, on its 230 kV network and at individual substations, is not
  represented.
- The interstate exchange is fixed by default and routed by the REA gateway
  shares, so the corridor declarations other than the state's import limit
  are not imposed.
- Transmission outages (`outages.grid: actual`) leave out outages inside an
  area and do not derate the interstate ties and HVDC links. The full-year
  test used POWERGRID's record alone (April–September 2025) and has not been
  repeated with the SRLDC outages.
