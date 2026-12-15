[Model guide](README.md) › **5 Imports and exports**

# Imports and exports

Tamil Nadu imports about a tenth of its demand. The model fixes the state's
exchange with each neighbour in every hour, from the SRPC Regional Energy
Accounts corrected to the metered net import, and the grid routes it over the
12 interstate ties. Grid-India's monthly import limit applies to the total.
With exchange trading on, part of the exchange is instead bought and sold at
IEX prices.

![Map of annual imports and exports by neighbour](figures/exchange_map.png)

*Annual imports and exports of the fixed schedule at each neighbour bus, in
TWh. The Western Region, over the Raigarh–Pugalur HVDC link, supplies most
imports; Karnataka and Kerala take most exports.*

## Overview: what is fixed and what the model decides

Defaults as of 8 December 2026; the sections below give the details.

1. **Topology.** The neighbours (Andhra Pradesh, Karnataka, Kerala, Western
   Region) are single buses without load, not joined to each other. Each
   [interstate tie](#interstate-ties) is a pair of one-way links rated per
   circuit, delivering 97% of what it sends and carrying TNERC's short-term
   charge (241.81 INR/MWh). With the two-level grid a tie's 400/765 kV and
   HVDC part lands on the area's 400 kV bus, its 230 kV part on the 230 kV
   bus. Puducherry is part of the AC grid (`grid.puducherry: ac`), without
   load or schedule, so it only carries power through.
2. **The fixed schedule.** Loads at the neighbour buses fix Tamil Nadu's
   exchange with each neighbour in every hour; the grid only chooses the route
   over that neighbour's ties. Three layers: the resolved transactions of the
   SRPC Regional Energy Accounts (27.8 TWh imports, 15.5 TWh exports), the
   unresolved exports spread by gateway shares (8.0 TWh), and a
   [metered correction](#metered-interchange-default) that makes the net import
   after losses equal the metered 13.72 TWh in every hour (13.4 TWh imports,
   1.9 TWh exports). Untraced flows are placed by the gateway shares (imports:
   Western Region 59%, Karnataka 23%, Andhra Pradesh 18%). In the fixed
   schedule every contracted flow costs nothing at the margin, so none of them
   sets a price.
3. **Plants inside Tamil Nadu that serve other states.** Fifteen named plants
   get [export reservations](#exports-from-named-tamil-nadu-plants), generators
   pinned to their hourly export schedule (15.5 TWh) whose energy flows over
   the grid to the gateway export loads. The central stations serve Tamil
   Nadu with their entitlement share; the interstate wind and solar plants at
   Tuticorin and Karur run on their metered output (`ists_re_plants`).
4. **Limits on the total.** [Grid-India's import limit](#tamil-nadu-import-limit-grid-india)
   (`interstate.drawal_limit: ttc`) caps the drawal in every hour. The
   [pass-through charge](#interstate-ties) (`interstate.pass_through:
   charged`, 1,000 INR/MWh) prices power that a neighbour sends into Tamil
   Nadu beyond its schedule and its exchange or bilateral purchases.
5. **What the model decides.** With [exchange trading](#exchange-trading-at-iex-prices-optional)
   on, the observed exchange trades leave the fixed schedule and Tamil Nadu
   buys and sells on an `IEX` bus at the hourly IEX price, up to the observed
   volumes (`limit: observed`). With [`bilateral: dispatchable`](#bilateral-purchases-optional)
   the evening short-term bilateral imports leave it too and are bought back,
   up to the observed MW, at the month's contract price.

**What the fixed schedule contains, by hour.** SRPC's composite schedule for
Tamil Nadu (`commercial_sch_tamilnadu.csv` in the REA archives) splits the
scheduled drawal into channels; FY2025-26 means, MW (imports positive):

| Channel | 00–05 h | 10–14 h | 18–22 h |
|---|---:|---:|---:|
| Central-station allocations (long-term) | 4,450 | 3,300 | 4,620 |
| GNA contracts | 2,400 | 1,850 | 2,770 |
| Short-term bilateral (T-GNA) imports | 1,230 | 750 (none June–January) | 2,300 |
| Renewable energy market (REMC) | 35 | 540 | 150 |
| Power exchanges, net | +220 | −1,700 | +370 |

Tamil Nadu takes less central-station and GNA power at midday and sells about
1,700 MW on the exchanges; in the evening it buys about 2,300 MW of
short-term bilateral power and a little on the exchanges. The fixed schedule
keeps these contracted flows as they were, so it already contains the
dispatcher's choices; only the flows the model decides show whether it is
short or long of power at the same times as the real state.

**Weak points.** The routing of the metered correction and of untraced flows
comes from gateway shares, not real paths. Contracted flows cannot be reduced
or priced. With the observed limit the model sells only a quarter of the
observed exchange sales: an LP can back coal down at midday, while the real
fleet kept running and sold its surplus.

## Interstate ties

The workbook's 24 directional interstate links form 12 ties:

| Neighbour | Tamil Nadu area | Type | Into Tamil Nadu (MW) | Out of Tamil Nadu (MW) |
|---|---|---|---:|---:|
| Andhra Pradesh | Vellore | AC | 17,353 | 17,353 |
| Andhra Pradesh | Chennai South | AC | 3,079 | 3,079 |
| Andhra Pradesh | Chennai North | AC | 249 | 249 |
| Karnataka | Vellore | AC | 10,115 | 10,115 |
| Karnataka | Chennai South | AC | 1,032 | 1,032 |
| Kerala | Tirunelveli | AC | 6,558 | 6,558 |
| Kerala | Coimbatore | AC | 2,324 | 2,324 |
| Kerala | Coimbatore | HVDC Pugalur–Thrissur | 2,000 | 2,000 |
| Kerala | Madurai | AC | 260 | 260 |
| Puducherry | Villupuram | AC | 1,535 | 1,535 |
| Puducherry | Chennai South | AC | 1,015 | 1,015 |
| Western Region | Coimbatore | HVDC Raigarh–Pugalur (±800 kV) | 6,000 | 3,000 |
| **Total** | | | **51,520** | **48,520** |

- **Losses.** Each link delivers 97% of its sending-end power, the 3% loss on
  power imported through the interstate grid that CEA's *20th Electric Power
  Survey* (Volume I, section 1.4.6) assumes:
  <https://cea.nic.in/wp-content/uploads/ps___lf/2023/02/Volume_I_Report_of_20th_Electric_Power_Survey.pdf>.
- **Charge.** Each link carries TNERC's FY2025-26 short-term open-access
  transmission charge for TANTRANSCO, Rs 241.81/MW/hour (numerically
  Rs 241.81/MWh):
  <https://tnerc.tn.gov.in/Orders/files/TO-Intra-Stat010720251711.pdf>. With
  [exchange trading](#exchange-trading-at-iex-prices-optional) on, the charge
  moves to the trades.
- **Ratings.** The ties are rated per circuit and add up to about 51.5 GW
  into Tamil Nadu, so on their own they never limit the import; Grid-India's
  [import limit](#tamil-nadu-import-limit-grid-india) does. The Raigarh–Pugalur
  export is restricted to about 3,000 MW in operation (SR Annual Compendium
  2025-26), so its outward link has `p_max_pu` 0.5.
- **Why links.** Each neighbour is a single bus, and the neighbours are not
  connected to each other. As lines, the power flow would split a neighbour's
  injection over all its ties by impedance, so the smallest tie (the 249 MW
  Sullurpeta–Gummidipoondi 220 kV line) would cap the whole import. As links,
  each tie is limited by its own rating.
- **Pass-through.** Because each neighbour is one bus with freely
  controllable ties, power can leave Tamil Nadu through one tie and come
  straight back through another, bypassing Tamil Nadu's own grid. In the
  FY2025-26 runs this happened in 30–37% of hours: 4.6–4.7 TWh a year
  without exchange trading and 6.3 TWh with it, when the ties carry no
  per-MWh charge, almost all through Kerala (for example 4.7 GW from
  Tirunelveli and Madurai into Kerala and 4.2 GW back into Coimbatore, partly
  backwards on the Pugalur–Thrissur HVDC, at 13:00 on 20 August 2025).
  `interstate.pass_through: blocked` caps, in every hour, each neighbour's
  flow into Tamil Nadu at its net scheduled supply (its fixed loads, when
  negative) plus the exchange purchases delivered to it
  (`scripts/interstate_drawal_limit.py`). A solution without pass-through
  always meets the cap; with it, power can pass through a neighbour only up
  to the exchange trades at that neighbour. With exchange trading on, the
  market bus links all neighbours, and with only the cap the model moved the
  bypass there: it sold at the Kerala border and bought at the Andhra
  Pradesh and Karnataka borders in the same hour (about 1.6 GW at midday in
  the 5-week test), paying the access charge twice. So the block also splits
  purchases and sales over the neighbours in the fixed gateway shares that
  take the observed trades out of the schedule; power can then move between
  neighbours only if the model buys and sells in the same hour, within the
  trade limits and in the pattern the shares fix. `charged` (the default
  since 8 December 2026) allows the same excess but charges it
  `pass_through_charge_inr_per_mwh` (1,000 INR/MWh), like a wheeling charge
  across the neighbour's own network or the hurdle rates of production-cost
  models; `allowed` keeps the earlier behaviour.

  A 5-week full unit-commitment test (the weeks and settings of the
  trade-limit test below, `limit: observed`) showed that the bypass was
  relieving the 230 kV level of the two-level grid:

  | | `allowed` | `blocked` |
  |---|---|---|
  | Power through neighbours and the exchange (GWh) | 574 | 813 |
  | Net exchange purchase, 10–14 h (MW; observed −1,341) | −3 | +277 |
  | Median price 10–14 h, 7–13 July: Madurai / Trichy (INR/MWh) | 1,618 / 2,389 | 0 / 6,034 |
  | Wind and solar curtailed (GWh) | 0.6 | 169 |
  | Unserved energy, almost all at Villupuram (GWh) | 0 | 13 |

  The blocked run still moves power through neighbours and the exchange,
  but only as the block allows: 532 GWh by buying and selling in the same
  hour within the trade limits (in the pattern the shares fix) and 282 GWh
  through neighbours up to their exchange trades. Neither can carry the
  south's power north freely any more.

  The Madurai–Trichy 230 kV corridor (917 MW) is at its limit in 86–100% of
  midday hours in four of the five weeks even with the bypass, while the
  parallel 400 kV line has room (2,232 of 7,085 MW at 12:00 on 8 July): in the
  linear power flow the 230 kV path takes its share by impedance. With the
  block, the south's midday solar and wind is curtailed at Madurai, Trichy's
  230 kV area runs short, and Villupuram loses the Puducherry path around its
  transformers. Tamil Nadu buys more at midday, not less, so the block did
  not become the default.

  The 230 kV representation has since been reviewed
  ([Transmission grid](04-transmission-grid.md#reactances-of-the-corridors)):
  PyPSA-Eur reactances bring the corridor close to SRLDC's record, Puducherry
  is part of the AC grid, and the NLC TS-II protection scheme raises
  Villupuram's transformer limit. With these, the charge works where the
  block did not. 5-week test (`ge_pud_pypsaeur_weeks`, `ge_charge250_weeks`,
  `ge_charge1000_weeks`, `ge_charge3000_weeks`, without the protection
  scheme):

  | Charge (INR/MWh) | none | 250 | 1,000 | 3,000 |
  |---|---|---|---|---|
  | Power from neighbours beyond their schedule (GWh) | 919 | 835 | 630 | 200 |
  | Load-weighted price (IEX 4,178) | 4,517 | 4,600 | 4,678 | 4,837 |
  | Hourly correlation with IEX / MAE | 0.68 / 1,449 | 0.68 / 1,490 | 0.72 / 1,433 | 0.74 / 1,429 |
  | Gas (GWh) | 29 | 35 | 48 | 60 |
  | Unserved energy, Villupuram (GWh) | 1.3 | 4.6 | 4.9 | 4.5 |

  Most of what is left goes through Andhra Pradesh (195 of 200 GWh at
  3,000), where it relieves Villupuram and Chennai. With the protection
  scheme, the charge of 1,000 cuts the excess from 406 to 275 GWh and
  unserved energy is 0.6 GWh (the table in [Transmission grid](04-transmission-grid.md#two-voltage-levels-per-balancing-area-optional)).
  The higher charge correlates better with IEX because the price rises in
  the hours where Tamil Nadu has to buy; IEX is a check here, not a target.
- **Puducherry** has its two ties but no scheduled exchange. With
  `grid.puducherry: ac` (the default) they are AC lines and Puducherry is a
  bus of the grid ([Transmission grid](04-transmission-grid.md#two-voltage-levels-per-balancing-area-optional)),
  so the flow through it follows the impedances and no pass-through rule
  applies. With `link` and pass-through allowed, the ties can carry power
  between Villupuram and Chennai South, and between Villupuram's 400 kV and
  230 kV buses, at will; with `pass_through: blocked` they carry none.

## Interstate exchange: a fixed schedule

Tamil Nadu's exchange with the neighbours is fixed every hour by loads at the
neighbour buses: imports are negative `p_set` and exports positive. The loads
fix the total exchange at each neighbour bus, while the grid chooses the split
among parallel links; individual ties are not fixed, and no
`links-p_min_pu.csv` or `links-p_max_pu.csv` schedule is written. The former
dispatchable import-entitlement generators are not included, avoiding double
counting. The schedule has two layers: the transactions of the SRPC Regional
Energy Accounts (REA), and a correction that makes the net import match the
metered value.

FY2025-26 exchange at the neighbour buses (GWh):

| Measure | Imports | Exports |
|---|---:|---:|
| Resolved REA transactions | 27,766 | 15,505 |
| Unresolved REA exports, distributed by gateway shares | – | 8,000 |
| Metered correction (default) | 13,352 | 1,870 |
| **Total** | **41,118** | **25,375** |

| Neighbour bus | Imports | Exports |
|---|---:|---:|
| Andhra Pradesh | 7,469 | 5,518 |
| Karnataka | 9,387 | 12,587 |
| Kerala | – | 6,299 |
| Western Region | 24,262 | 970 |

After the 3% loss on the ties, the net import delivered into Tamil Nadu is
13.72 TWh, the metered value. Unresolved REA imports (20.8 TWh) are excluded.
`model/interstate_flow_audit.csv` has the hourly values, shares, capacity
limits and redistribution flags, and `model/interstate_flow_reconciliation.csv`
the annual totals by measure and gateway.

![Monthly imports and exports by neighbour](figures/exchange_monthly.png)

*The fixed schedule by month: imports above zero, exports below, and the net
import. Net imports are highest in March and April and from November to
December, and close to zero from June to September, the southwest-monsoon
months of high wind.*

### REA transactions

The REA schedules are commercial accounts, not metered flows. The REA
pipeline (`scripts/run_rea_fy2025_26.ps1`; report in
[`outputs/rea_fy2025_26/`](../outputs/rea_fy2025_26/README.md)) reconstructs a
deduplicated transaction ledger from the twelve SRPC REA archives, and
`scripts/prepare_rea_interstate_flows.py --ledger <ledger.parquet>` turns it
into the hourly input `data/model_inputs/rea_interstate_hourly_flows_FY2025_26.csv`.

- **Resolved** imports use the generating plant's mapped state, and resolved
  exports the beneficiary state. States are grouped into four gateways
  (`STATE_TO_GATEWAY` in the script): Andhra Pradesh (with Telangana),
  Karnataka (with Odisha, Bihar and West Bengal, a Talcher–Kolar proxy),
  Kerala, and the Western Region (the western, northern and remaining states,
  a Raigarh–Pugalur proxy). The resolved energy per gateway gives the shares
  in `data/model_inputs/rea_interstate_gateway_shares_FY2025_26.csv`.
- **Unresolved** records are kept as a separate hourly total, not relabelled
  as verified. Unresolved imports are excluded from the loads; their energy
  remains visible in the audit with zero modelled flow. Unresolved exports are
  allocated in proportion to annual resolved export flow and kept under the
  `unresolved_distributed` measure. If a provisional export allocation exceeds
  a gateway's remaining capacity, the excess is redistributed across the other
  positive-share gateways; the build fails if the total cannot be placed.
- Imports and exports are never netted.

### Metered interchange (default)

Summing REA transactions leaves Tamil Nadu short of supply in April–May and
in surplus in the wind season: 20.8 TWh of imports cannot be attributed to a
plant (all from sellers outside Tamil Nadu, but partly trading and
duplication), and 7.5 TWh of interstate-grid wind and solar inside Tamil Nadu
is sold to other states without passing through Tamil Nadu's account. The
build therefore matches the measured total instead
(`INTERCHANGE_BASIS = "metered"` in `scripts/build_9ba_model.py`, the
default; `python scripts/build_9ba_model.py --interchange transactions`
restores the transaction-only exchange). `scripts/prepare_metered_interchange.py`
reads from the twelve SRPC REA archives (`data/source/REA data`, not in Git):

- the actual metered net drawal of Tamil Nadu's control area from the
  interstate grid (`commercial_dev2022_tamilnadu.csv`, `act_total`): 67.85
  TWh, 1.1% below schedule;
- the output of the interstate-grid plants inside Tamil Nadu, which reaches
  the state as drawal: central stations including Kudankulam and MAPS
  (station-wide schedules, 39.66 TWh), Coastal Energen and ITPCL (schedules to
  Tamil Nadu, 6.98 TWh) and the wind and solar at Tuticorin, Karur and
  Pugalur (7.48 TWh).

Their difference, 13.72 TWh, is the physical net import of the Tamil Nadu
area (`data/model_inputs/tn_metered_interchange_FY2025_26.csv`, hourly). The
transaction loads deliver 4.3 TWh, so each hour a correction load
(`interstate_metered_correction_import_*` or `_export_*`, measure
`metered_correction` in the audit) is added at the gateways, split by the
same shares and within gateway capacity, so that the net import delivered
into Tamil Nadu after the 3% loss equals the metered value. The correction
adds 13.35 TWh of imports and 1.87 TWh of exports: 2.4 TWh in April, 1.6 TWh
in May, near zero in June–September.

Limitations: Coastal Energen and ITPCL sales to other states are not
subtracted; the interstate-grid wind and solar inside Tamil Nadu follow the
model's wind and solar profiles, not their scheduled output; the transaction
loads keep their gateway routing, so the correction changes totals, not
routes.

### Exports from named Tamil Nadu plants

Verified exports with a named Tamil Nadu generator are also prepared at plant
level (`data/model_inputs/rea_plant_export_mapping.csv`,
`rea_plant_export_hourly_FY2025_26.csv`). Fifteen REA plant labels map to
modelled units and cover 15,496.913 GWh of the 15,504.698 GWh resolved export
total. The remaining 7.785 GWh from Kamachi Steels and ARKAY Energy stays
unmatched because those plants are not in the inventory. For every matched
plant, the build creates a fixed-dispatch generator at the plant's own bus
(`rea_export_reservation__*`, `p_min_pu` = `p_max_pu` = the hourly schedule),
reserving capacity equal to its peak concurrent export schedule. The gateway
export loads are unchanged, so the reservation does not double count
interstate energy: the reserved energy flows from the plant's area to the
gateway over the grid.

| Plant | Area | Carrier | Reserved (MW) | Scheduled export (GWh) |
|---|---|---|---:|---:|
| Kudankulam I and II | Tirunelveli | nuclear | 766 | 5,224 |
| MAPS | Chennai South | nuclear | 43 | 267 |
| NTPL Tuticorin | Tirunelveli | coal | 812 | 2,441 |
| NTECL Vallur | Chennai North | coal | 844 | 2,127 |
| NLC NNTPS | Villupuram | coal | 367 | 1,147 |
| NLC TPS-II Stage I and II | Villupuram | coal | 629 | 2,069 |
| NLC TPS-I and TPS-II Expansion | Villupuram | coal | 475 | 1,587 |
| OPG units 1, 2 and 4 | Chennai North | coal | 315 | 564 |
| Tulsyan NEC | Chennai North | coal | 55 | 65 |
| EID Parry, Pugalur | Trichy | bio-power | 8 | 5 |

The units that serve Tamil Nadu keep the central stations' entitlement share
([Coal](technologies/coal-and-lignite.md#central-stations-and-export-reservations)). OPG and Tulsyan keep their
full rating less the export of each hour, so Tamil Nadu gets the capacity the
exports leave. Elsewhere (nuclear) they keep the rating less the export peak,
which conserves the physical nameplate and keeps unused reserved capacity from
serving Tamil Nadu. Released energy targets never
rescale the reservations; their energy is subtracted from the observed total
first. `model/rea_plant_export_reservation_audit.csv` records each plant.

`data/model_inputs/tn_export_capacity_allocations.csv` records four thermal
stations physically in Tamil Nadu whose full capacity is not allocated to
Tamil Nadu. It no longer derates the fleet: the plant-level REA schedules
supersede that four-station proxy and also cover nuclear, further Neyveli
stages, OPG, Tulsyan and EID Parry. Its copy
`model/tn_export_capacity_allocations.csv` is for reference only.

## Tamil Nadu import limit (Grid-India)

Grid-India declares one simultaneous limit on Tamil Nadu's drawal from the
interstate grid each month: the total transfer capability (TTC), and the TTC
less a reliability margin as the available transfer capability (ATC) for
schedules. The value is the same in all 96 blocks of a month: 14,050 MW (ATC
13,700) in April–June, October and February, which are held as early
revisions only, and 14,600 MW (ATC 14,180) in the other months. May, for
which no declaration was found, takes April's value
(`data/source/grid_india_ttc_fy2025_26`). Grid-India names N-1 of the
400/230 kV transformers at Salem, Kalivandapattu, NLC TS-II/NNTPS and Pugalur
as the limiting constraints.

`interstate.drawal_limit` (`scripts/interstate_drawal_limit.py`, on by
default) adds, in every solve and hour:

```text
net import delivered over the interstate ties
+ output of the interstate-connected stations inside Tamil Nadu
<= declared limit - metered output of the interstate-connected wind and solar
```

The left side plus the wind and solar is Grid-India's drawal, the flow from
the interstate grid into the state grid. It is the same decomposition that
reproduces the metered drawal in the [metered interchange](#metered-interchange-default).

- **Stations:** the central stations with the other states' export
  reservations (Vallur, NTPL, NNTPS, NLC TS-II and the NLC expansions,
  Kudankulam, MAPS) and the two IPPs on interstate pooling stations (Coastal
  Energen, IL&FS).
- **Wind and solar:** the interstate-connected wind and solar at Tuticorin,
  Karur and Pugalur is not separate in the network, so its metered output
  (`interstate_re_mw`) is taken as given.

`ttc` (the default) limits the actual flow, which in real time may use the
reliability margin: the metered drawal of FY2025-26 peaks at 14,240 MW (28
April 2025, 18:00), above the ATC in 10 hours and above the TTC in 2. `atc`
limits the flow to the schedulable value; `none` leaves only the per-tie
ratings.

The run writes `drawal_limit.csv`: the hourly limit, the interstate wind and
solar, the drawal fixed by the inputs (the neighbours' fixed exchange and the
pinned export reservations) and the headroom left for the stations. It stops
if the fixed part alone exceeds the limit. With the metered interchange, at
least 3.8 GW is always left. While the interstate schedule is fixed, the limit
can only reduce the stations' output: with all of them at full output, the
drawal would exceed the TTC in about 400 hours. Once imports are traded, the
same constraint limits the trades.

In the five-week test of the [grid chapter](04-transmission-grid.md#tests), the limit never binds. The model's drawal peaks
at 13.8 GW in the 28 April week, against 14.24 GW metered and a TTC of
14.05 GW. The weekly peaks are within 0.7 GW of the metered drawal (12.5 vs
12.5 GW, 11.5 vs 11.4, 11.4 vs 12.0, 11.5 vs 12.2), which confirms that the
constrained quantity is Grid-India's drawal.

Grid-India's other corridor declarations are not imposed. S1→(S2&S3)
(11,300 MW in December 2025) and Kerala's import (4,575 MW) would act on the
model's per-neighbour exchange. That exchange is fixed by the REA routing, and
its S1 share peaks at 3.1 GW.

![Hourly drawal against Grid-India's import limit](figures/drawal_limit.png)

*Tamil Nadu's drawal in every hour of the [reference run](08-results.md#the-reference-run)
against the month's TTC. The drawal reaches the limit in 13 hours, all in
April, where the limit holds back the interstate-connected stations.*

## Exchange trading at IEX prices (optional)

The fixed interstate schedule includes Tamil Nadu's power-exchange trades. In
FY2025-26 the state bought 5.30 TWh on the exchanges (day-ahead 2.60, green
day-ahead 0.85, real-time 1.85) and sold 7.24 TWh (day-ahead 2.98, real-time
4.26), per the SRPC REA (`data/model_inputs/tn_exchange_trades_FY2025_26.csv`,
from `scripts/prepare_exchange_trades.py`). `exchange_trading.enabled: true`
(`scripts/exchange_trading.py`, off by default) makes these trades a decision
of the model, taken against the exchange price:

- **Observed trades out of the schedule.** Loads at the gateway buses equal
  to the observed trades take them out of the fixed schedule (imports split
  by the import gateway shares, exports by the export shares). Contracted
  flows (long-term, GNA, T-GNA, REMC) stay fixed; with no trading, the state's
  net import falls by exactly the observed trades.
- **Market bus.** An `IEX` bus is connected to every gateway bus by one-way
  buy and sell links, so traded power reaches Tamil Nadu over the existing
  interstate ties, with their capacity and 3% loss.
- **Price.** Import steps (generators at the market bus) sell to Tamil Nadu at
  the hourly IEX day-ahead price of Tamil Nadu's bid area
  (`data/source/iex_dam_fy2025_26/iex_dam_tamil_nadu_hourly_fy2025_26.csv`)
  plus a step adder; export steps buy at the price minus the adder. The
  default is one step without adder: Tamil Nadu trades as a price taker, and
  the only frictions are the transmission charge and the interstate loss.
  Further steps with non-decreasing adders (`import_steps`, `export_steps`)
  form a convex merit order, so the problem stays linear.
- **Transmission charge.** The short-term charge
  (`access_charge_inr_per_mwh`, TNERC's 241.81 INR/MWh) is charged on the
  market links, on purchases and on sales, and the interstate ties lose their
  per-MWh charge: contracted flows pay transmission charges per MW of
  capacity, so a MWh more or less of contracted flow costs nothing at the
  margin. With the charge on every interstate MWh, reselling a contracted
  import at the gateway would appear to save it.
- **Volume.** `limit: headroom` (the default) leaves the volume to the steps
  and to the interstate capacity left by the fixed flows; `observed` caps
  each hour's imports and exports at the observed exchange trades;
  `weekly_max` caps each hour's imports and exports at the largest hourly
  import and export observed in the same week (Monday to Sunday). Under
  `weekly_max` the exchange price decides in which hours of the week Tamil
  Nadu trades, up to the volumes it traded in its busiest hour that week;
  the traded energy is not capped.

  `volume_cap` caps the traded energy on top of the hourly limit: `daily`
  holds each day's purchases and sales to the observed exchange purchases
  and sales of that day, `weekly` each week's. In a rolling run the week is
  the window's committed days, and the look-ahead day gets its own day's
  volume; other solves use Monday-to-Sunday weeks. Without a volume cap,
  a full-year unit-commitment run with `limit: headroom` (the `cost_optimal`
  settings of 10 December 2026) bought 21.8 TWh on the exchange and sold
  3.4 TWh, against 5.3 and 7.2 TWh observed, and ran Tamil Nadu's coal at
  27 TWh, against 60 TWh: as a price taker with unlimited volume, the state
  replaced its own coal with purchases at night and at midday.

  A 5-week full unit-commitment test (weeks starting 7 and 28 April, 7 July
  and 13 October 2025 and 16 February 2026; annual gas cap, bio-power
  must-run, hydro outages) compared the two limits:

  | | `observed` | `weekly_max` | Observed |
  |---|---|---|---|
  | Net exchange purchase, 10–14 h (MW) | −3 | +566 | −1,342 |
  | Net exchange purchase, 18–22 h (MW) | +103 | −417 | +308 |
  | Price, 18–22 h (INR/MWh; IEX 6,912) | 5,309 | 6,968 | |
  | Hourly price correlation with IEX | 0.67 | 0.94 | |
  | Gas generation (GWh) | 26 | 46 | 130 |

  Under `weekly_max` the prices follow IEX, but the model, as a price taker,
  buys at midday and sells in the evening: the reverse of what Tamil Nadu
  did. The evening sales come mostly from Mettur (+290 MW), diesel and gas,
  and the midday purchases replace coal. Gas still generates about a third
  of the observed energy, and the real stations' daily output is unrelated
  to the IEX price (correlation −0.03 to 0.00 with the daily average).

- **Export buffer for new plants.** The observed trades cannot contain a
  plant that did not exist in FY2025-26. `export_buffer` lists generator
  carriers (the offshore wind scenario sets `[offshore_wind]`) whose available
  output raises the sale limits:
  - with `observed` or `weekly_max`, each hour's sale cap rises by the
    carriers' available MW in that hour;
  - with a `volume_cap`, each period's sale volume rises by their available
    energy.

  The extra sales earn the same exchange price less the access charge. The
  buffer is a volume, not a reservation: the model may sell any power up to
  it, though in practice it is the plant's surplus.

  **Export limits in Indian sources (checked 15 December 2026).**

  - **Tamil Nadu itself:** no export limit is published. Grid-India's
    monthly declarations for the state (`data/source/grid_india_ttc_fy2025_26`)
    cover imports only.
  - **Southern Region:** the five southern states together can export to the
    rest of India about 6,400 MW (total transfer capability), or 5,750 MW
    available after the reliability margin, in NLDC's late-2024 revisions.
    The Raigarh–Pugalur HVDC link carries at most 3,000 MW northward. Its
    upgrade to 6,000 MW is approved by the Southern Region power committee
    but not yet scheduled (58th SRPC agenda, July 2026).
  - **Southern Tamil Nadu's 400 kV lines:** the same agenda reports repeated
    violations of the single-outage (N-1) security rule under high renewable
    output on the 400 kV Madurai–Udumalpet, Tirunelveli–Udumalpet and
    Madurai–Pugalur lines. In FY2025-26, 2,935 MW of renewables were added in
    Tamil Nadu without new 400/765 kV lines. The overloading can stop the
    Raigarh–Pugalur link running northward.
  - **Exchange congestion was rare.** CERC's monthly short-term market
    reports:

    | Month | Congestion |
    |---|---|
    | March 2025 | Real-time market only, 0.16% of the volume |
    | June 2025 | Day-ahead market 0.003%, on Southern Region exports, one day; real-time market 0.66% |
    | July 2025 | Day-ahead market 0.83%, mostly 18–24 h and 0–6 h |
    | October 2025 | None |

  - **Tamil Nadu's own sales** reached 7,114 MW in one hour (March 2026), and
    exceeded 2,000 MW in 1,226 hours.

  In the offshore year run of 14 December 2026, the farm's 1,186 GWh of
  curtailed energy would fit almost entirely (99–100%) under any of these
  caps on Tamil Nadu's total hourly sales:
  - its largest observed hourly sale;
  - its largest observed sale in each month;
  - the Southern Region's 5,750 MW.

  So a cap on Tamil Nadu's sales alone would not bind. The binding limits
  are physical: the Southern Region's capacity, shared with Karnataka and
  Andhra Pradesh, and N-1 security in the south. The model has neither; near
  Tirunelveli its corridors stay at or below 63% of their rating in the
  curtailed hours. Results with the buffer are therefore an upper bound on
  what the farm can export.

Trading needs the metered interchange basis, because the transaction-only
schedule does not contain the exchange trades. The import limit applies to
the traded flows too. The step adders are not fitted to the observed
volumes: where trading is unconstrained, the model's prices follow the
exchange price, so a trading run is validated on its traded volumes and coal
output rather than on prices.

The results report checks the direction of the trades against the observed
ones ([Results](08-results.md#the-results-report)). In the reference run the
model trades the observed way in 48% of the hours with a clear observed
direction (net trade above 100 MW), and buys 2.6 TWh net over the year where
Tamil Nadu sold 1.9 TWh net. The real state sold up to 1.9 GW net at midday;
at 9–16h the model reaches its buy limit in 78–88% of the hours, and none of
its coal is cheap enough to sell at the midday exchange price. At 18–20h it
reaches its sell limit in 62–79% of the hours, with a median 0.2–0.9 GW of
coal and diesel left that a sale would pay for, while Tamil Nadu bought. The
model holds energy back at midday and has more than the real state to sell in
the evening.

## Bilateral purchases (optional)

Tamil Nadu buys power for the evening through short-term bilateral contracts
(T-GNA in SRPC's composite schedule): 12.1 TWh in FY2025-26, 4.9 TWh of it
between 18:00 and 24:00, the evening block of its short-term tenders
(`data/model_inputs/tn_bilateral_trades_FY2025_26.csv`, from
`scripts/prepare_exchange_trades.py`). In the fixed schedule these imports
cost nothing at the margin, so their price, about 8–10 INR/kWh in the
evening, never sets a price in the model. CERC's monthly reports put peak
contracts through traders at 8,110–9,790 INR/MWh in every month of the year
(`data/source/cerc_short_term_market_fy2025_26`). CERC counts 5.7 TWh of
short-term bilateral purchases by Tamil Nadu, less than the T-GNA imports:
not every T-GNA import is a traded contract.

`exchange_trading.bilateral: dispatchable` (default `fixed`; needs
`exchange_trading.enabled`) takes the observed bilateral imports in
`bilateral_hours` (default 18–24 h) out of the fixed schedule, as the
exchange trades are, and lets the model buy them back on a `Bilateral` bus:
up to the observed MW of each hour, at the month's CERC peak-contract price
(`bilateral_price_column: trader_peak`), with the same short-term charge,
interstate loss and gateway shares as exchange purchases. The rest of the
T-GNA imports stays fixed.

**12-week LP test** (8 December 2026): one week a month, reference annual LP
settings with the defaults of 8 December (`bil_fixed_12w`,
`bil_dispatch_12w`):

| | `fixed` | `dispatchable` | Observed |
|---|---|---|---|
| Price, all hours (INR/MWh) | 4,246 | 4,774 | IEX 3,957 |
| Price, 18–24 h | 4,961 | 6,882 | IEX 6,456; CERC peak contracts 8,980 |
| Price, 10–14 h | 3,320 | 3,371 | IEX 1,877 |
| Hourly correlation with IEX / MAE | 0.54 / 1,685 | 0.70 / 1,526 | |
| Bilateral imports, 18–24 h | 1,117 GWh (fixed) | 236 GWh | 1,117 GWh |
| Coal | 10,602 GWh | 11,314 GWh | |
| Unserved energy | 0 | 0 | |

At the contract price the model buys 21% of the evening volume Tamil Nadu
bought: 59% in the April week, 44% in May, 9–33% from June to December and
0–2% from January to March. It runs its own coal instead (+7%), and the
evening price rises to the cost of the units it then needs, close to IEX's
evening average. Midday prices do not change. So the model's own fleet can
cover most of the evening at less than the contract price, where Tamil Nadu
contracted the power ahead of the season (its summer 2025 contracts ran from
1 February to 31 May; see the README of the CERC data).

**Price and hours.** The same 12 weeks with other prices for the evening
imports (`bil_flat4000_12w` … `bil_flat7000_12w`, `bil_rtc_12w`) and with
every hour's T-GNA imports dispatchable at the round-the-clock contract price
(`bil_allhours_rtc_12w`, `bilateral_hours: [0, 24]`):

| Evening price of the imports (INR/MWh) | fixed | 4,000 | 5,000 | 6,000 | 7,000 | RTC (4,600–6,440) | peak (8,110–9,790) | all hours, RTC |
|---|---|---|---|---|---|---|---|---|
| Evening volume bought | 100% | 63% | 39% | 25% | 24% | 28% | 21% | 33% |
| Price 18–24 h (IEX 6,456) | 4,961 | 5,018 | 5,395 | 5,821 | 6,260 | 5,735 | 6,882 | 5,807 |
| Price 10–14 h (IEX 1,877) | 3,320 | 3,323 | 3,343 | 3,370 | 3,370 | 3,371 | 3,371 | 3,716 |
| Hourly correlation with IEX / MAE | 0.54 / 1,685 | 0.56 / 1,684 | 0.60 / 1,681 | 0.64 / 1,647 | 0.68 / 1,592 | 0.63 / 1,654 | 0.70 / 1,526 | 0.59 / 1,827 |
| Coal (GWh; NITI 15,307 gross) | 10,602 | 10,971 | 11,212 | 11,308 | 11,313 | 11,299 | 11,314 | 12,458 |

Even at 4,000 INR/MWh, about the cost of the dearest coal unit the model
runs in the evening, the model buys only 63% of the evening volume. Above
6,000 it buys about a quarter, the energy it is short of in the April and May
weeks, and in those hours the contract price sets the evening price: the
better evening fit comes from that. The model's evening coal has 800–4,700 MW
to spare in the fixed run, while the real fleet's average output (NITI, gross)
was about as high as the model's available capacity. Making the midday
imports optional as well raises the midday price further (3,716): Tamil Nadu
took its round-the-clock contracts at midday and sold its surplus on the
exchange, which a model that can back coal down freely at midday does not
reproduce.
