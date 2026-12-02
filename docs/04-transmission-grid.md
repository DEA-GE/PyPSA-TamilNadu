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
