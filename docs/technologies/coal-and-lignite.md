[Model guide](../README.md) › Technologies › **Coal and lignite**

# Coal and lignite

Coal and lignite units (carrier `coal`) are the only units with unit
commitment (`COMMITTABLE_CARRIERS` in `scripts/build_9ba_model.py`). The model
has 49 committable units with 12,364 MW for Tamil Nadu, and 11 fixed
generators that carry other states' shares of nine stations (3,497 MW). The
physical rating of the fleet is 15,032.5 MW. Observed FY2025-26 generation was
65,299 GWh, gross of auxiliary consumption.

| Station | Area | Units × MW | Rating (MW) | Tamil Nadu units (MW) | Export reservation (MW) |
|---|---|---|---:|---:|---:|
| North Chennai TPS-I, II, III | Chennai North | 3 × 210, 2 × 600, 1 × 800 | 2,630 | 2,630 | – |
| NTECL Vallur | Chennai North | 3 × 500 | 1,500 | 1,040 | 844 |
| OPG Power Gummidipoondi | Chennai North | 4 units, 77–180 | 414 | 414, less the hourly export | 315 |
| TCP Limited | Chennai North | 1 × 63.5 | 64 | 64 | – |
| Tulsyan NEC | Chennai North | 2 × 35 | 70 | 70, less the hourly export | 55 |
| Mettur TPS-I, II | Erode | 4 × 210, 1 × 600 | 1,440 | 1,440 | – |
| Coastal Energen Mutiara | Tirunelveli | 2 × 600 | 1,200 | 1,200 | – |
| Tuticorin TPS | Tirunelveli | 5 × 210 | 1,050 | 1,050 | – |
| NTPL Tuticorin | Tirunelveli | 2 × 500 | 1,000 | 411 | 812 |
| SEPC Tuticorin | Tirunelveli | 1 × 525 | 525 | 525 | – |
| Tuticorin private TPP | Tirunelveli | 2 × 150 | 300 | 300 | – |
| ITPCL Cuddalore | Villupuram | 2 × 600 | 1,200 | 1,200 | – |
| NLC New Neyveli TPS (NNTPS) | Villupuram | 2 × 500 | 1,000 | 701 | 367 |
| NLC TPS-II Stage I, Stage II | Villupuram | 3 × 210, 4 × 210 | 1,470 | 618 | 629 |
| NLC TPS-II Expansion | Villupuram | 2 × 250 | 500 | 245 | 229 |
| NLC TPS-I Expansion | Villupuram | 2 × 210 | 420 | 207 | 246 |
| TAQA Neyveli (ST-CMS) | Villupuram | 1 × 250 | 250 | 250 | – |

`model/coal_operating_cost_audit.csv` lists every coal component with its
station, rating, cost and start-up series.

## Central stations and export reservations

The seven central stations (Vallur, NTPL, NNTPS, NLC TPS-II Stage I and II,
TPS-I and TPS-II Expansion) are shared with other states. Their Tamil Nadu
units are sized at Tamil Nadu's **entitlement share** of the rating: its
entitlement in the SRPC accounts (`commercial_ent_tamilnadu.csv`) over the
station's declared capacity, for the year
(`data/model_inputs/central_station_tn_entitlement_FY2025_26.csv`, from
`scripts/prepare_declared_capacity.py`). The shares follow the Ministry of
Power's allocation and hardly change through the year: Vallur 69%, NTPL 41%,
NNTPS 70%, NLC TPS-II Stage I 39% and Stage II 45%, TPS-I and TPS-II
Expansion 49%. Tamil Nadu's peak hourly withdrawal from each station is close
to the share times the rating (Vallur 1,036 MW drawn against 1,040 MW).
Sizing the units at the rating less the other states' peak schedule, as
before, left them 25% short of Tamil Nadu's actual share (NTPL: 188 MW
against an average withdrawal of 242 MW).

Other states' shares are fixed generators with their observed hourly
schedules ([Exports from named Tamil Nadu plants](../05-imports-and-exports.md#exports-from-named-tamil-nadu-plants)).
Other states also take Tamil Nadu's undrawn share (unrequisitioned surplus),
so at Vallur, NTPL, NNTPS and TPS-I Expansion the export peak plus Tamil
Nadu's share exceeds the rating (by 707 MW in total); at the NLC TPS-II
stations it falls short (by 249 MW). `capacity_overlap_mw` in
`model/rea_plant_export_reservation_audit.csv` records the difference, and the
reported installed capacity removes it.

OPG and Tulsyan, which are no central stations, keep their full rating, and
in every hour their availability is cut by that hour's export schedule
(hourly `p_max_pu` in the build; with outages on, `generator_outages` takes
the export off the hourly availability after the outages). Tamil Nadu gets
what the exports leave in each hour: at OPG 289 MW on average of 352 MW
available, against 99 MW before December 2026, when the units kept the
rating less the export peak (315 MW) in every hour although OPG exported
only 564 GWh of its 1,745 GWh net generation in FY2025-26. The reported
installed capacity removes the reservations' 370 MW as overlap.

## Marginal costs

`data/model_inputs/coal_operating_costs.csv` gives every coal component,
including the export reservations, a station energy charge (fuel and secondary
oil, no fixed charge) and, for committable units, the physical unit rating.
Each row matches components by a regular expression (`component_regex`); the
build fails if a coal component matches no row or more than one. Only sources
dated 2024 or later are used.

| Station | INR/MWh | Basis | Source |
|---|---:|---|---|
| NLC New Neyveli TPS (NNTPS) | 2,753–3,154 (mean 2,921) | FY2025-26 actual, monthly | APSPDCL |
| NLC TPS-I Expansion | 2,905–3,344 (mean 3,067) | FY2025-26 actual, monthly | APSPDCL |
| NLC TPS-II Expansion | 3,142–3,579 (mean 3,301) | FY2025-26 actual, monthly | APSPDCL |
| NLC TPS-II Stage I / Stage II | 3,220–3,534 (mean 3,309) | FY2025-26 actual, monthly | APSPDCL |
| NTECL Vallur | 4,079 (Apr) to 2,873 (Mar), mean 3,496 | FY2025-26 actual, monthly | APSPDCL |
| North Chennai TPS-I | 3,600 | FY2024-25 | NITI ICED |
| SEPC Tuticorin | 3,150 | FY2024-25 | NITI ICED |
| TAQA Neyveli (ST-CMS) | 3,810 | FY2024-25 | NITI ICED |
| ITPCL Cuddalore | 4,500 (Apr–Jun), 3,582 (Jul–Mar), mean 3,812 | Section 11 benchmark (estimate), then PPA | ICRA, CERC |
| North Chennai TPS-II | 3,940 | FY2024-25 | NITI ICED |
| North Chennai TPS-III | 3,940 | proxy: Stage II | NITI ICED |
| Tuticorin TPS | 3,970 | FY2024-25 | NITI ICED |
| Coastal Energen Mutiara | 4,500 (Apr–Jun), 4,096 (Jul–Mar), mean 4,197 | Section 11 benchmark (estimate), then PPA | ICRA, CERC |
| Tuticorin private TPP, OPG, TCP, Tulsyan | 4,280 | proxy: SEPC FY2023-24 | TNERC |
| Mettur TPS-II | 4,990 | FY2024-25 | NITI ICED |
| Mettur TPS-I | 5,010 | FY2024-25 | NITI ICED |

The central stations (NLC, NTPL, Vallur) have one charge per month, from
`data/model_inputs/central_coal_energy_charges_FY2025_26.csv`
(`scripts/data_preparation/prepare_central_coal_energy_charges.py`; see
`data/source/apspdcl_fppca_fy2025_26/README.md`). The build writes them to
`model/generators-marginal_cost.csv`, and their static `marginal_cost` is the
annual mean. The NLC stations' charges step up by about INR 300/MWh from
January 2026, and Vallur's fall steadily through the year.

ITPCL and Coastal Energen burn imported coal. Until 30 June 2025 they ran
under the Ministry of Power's Section 11 directions for imported-coal plants,
paid at a benchmark energy charge set fortnightly from coal indices; from
July 2025 their 2013 PPAs apply. No benchmark rate for April–June 2025 is
published, so 4,500 is an estimate: ITPCL's energy cost of INR 5.09/kWh in
April–September 2024 less its reported under-recovery of INR 0.4–0.8/kWh at
the benchmark (ICRA, CARE). Their monthly charges are in
`data/model_inputs/ipp_coal_energy_charges_FY2025_26.csv`. The build applies
them like the central stations' charges.

Until December 2026 the state stations, SEPC and TAQA used TNERC's FY2023-24
true-up, and ITPCL and Coastal Energen used SEPC's charge as a proxy: 4,280,
which made ITPCL the most frequent price-setting unit. Mettur was 5,400 and
6,190.
The update lowered the mean Tamil Nadu price over five test weeks (full unit
commitment, weeks of 7 and 28 April, 7 July, 13 October 2025 and 16 February
2026) by only 20 INR/MWh with fixed interstate flows and by 70 with
`exchange_trading.limit: observed`. Coal energy was unchanged. At night the
online coal units are almost fully loaded and reservoir hydro sets the price
at its water value; at midday most prices come from congestion inside the
state rather than from a coal unit's charge.

Sources:

- NITI Aayog, India Climate and Energy Dashboard, *Power Purchase Parameter
  Analysis*, Tamil Nadu, `Discoms` sheet: TNPDCL's variable cost per plant
  for FY2024-25 (the sheet does not state the year; the dashboard shows the
  latest one). Export in `data/source/NITI dashboard/power_purchase/`.
  https://iced.niti.gov.in
- CERC: orders in Petitions 162/MP/2022 (ITPCL, 13 October 2025, energy charge
  INR 3.5817/kWh) and 161/MP/2022 (Coastal Energen, 22 May 2025,
  INR 4.0960/kWh).
  https://cercind.gov.in/2025/orders/162-MP-2022.pdf,
  https://cercind.gov.in/2025/orders/161-MP-2022.pdf
- ICRA, IL&FS Tamil Nadu Power Company rationale, 3 January 2025; CARE Ratings
  press release, 2 January 2025 (Section 11 billing and under-recovery).
  https://www.icra.in/Rating/GetRationalReportFilePdf?id=132266
- TNERC: *Approval of True Up of TNPDCL (formerly TANGEDCO) for FY 2023-24*,
  order of 30 April 2025 (M.P. No. 18 of 2025). Table 2-42 (energy charge
  approved after true-up) and the power-purchase cost table; now only the
  SEPC value, used as the proxy for the small private plants.
  https://www.tnerc.tn.gov.in/Orders/files/TO-MP%20No%201300420251931.pdf
  (archived copy:
  http://web.archive.org/web/20250505210653/http://www.tnerc.tn.gov.in/Orders/files/TO-MP%20No%201300420251931.pdf)
- APSPDCL: *FPPCA application for FY 2025-26* (true-up of fuel and power
  purchase cost adjustment), Annexure-1, monthly actual energy and variable
  cost per station. Andhra Pradesh buys from the same central stations as
  Tamil Nadu, and a station's energy charge rate is the same for every
  beneficiary.
  https://apspdcl.in/files/regulatory/True-up%20of%20FPPCA%20application%20for%20FY%202025-26.rar
- JERC (Goa and UTs): Electricity Department of Puducherry tariff order of
  24 September 2025 (Petition 139/2025), Table 5-14, "Variable rate
  (FY 2025-26)". These approved rates were used for the central stations
  before the FY2025-26 actuals were added; they were about 600 and
  250 INR/MWh above the actual annual means for Vallur and NTPL.
  https://electricity.py.gov.in/sites/default/files/Tariff%20Order%202025-25-to-FY-2029-30.pdf

## Flexibility

Committable coal units use the values of CEA's *Indian Technology Catalogue –
Generation and Storage of Electricity* (January 2022), data sheets 01a
(subcritical, 210–600 MW) and 01b (supercritical, 660–800 MW), which give the
same values for both:

| Parameter | Model | Catalogue (2020) | Other evidence |
|---|---|---|---|
| Minimum stable load | 55% of rating | 55% (range 50–75%); the normative central-station technical minimum of the grid code | Central-sector stations back down to about 55% of declared capacity in solar hours; NTPC considers operation below 55% not feasible today (CEA wear-and-tear report, Aug 2026). CEA's Flexible Operation Regulations 2023 set a 40% target under a phasing plan |
| Ramp up / down | 0.6 of rating per hour | 1% of full load per minute | The 2023 regulations require 3%/min at 70–100% load and 2%/min at 55–70% |
| Minimum up time | 6 h | 6 h | — |
| Minimum down time | 4 h | 4 h | Tuticorin 5×210 MW and Mettur 4×210 MW two-shift over the solar hours: units stop between 07:20 and 11:45 and restart between 15:31 and 19:14 (CEA, Aug 2026) |
| Start-up ramp | 0.55 (minimum load in the first hour) | Hot / warm / cold start 2–3 / 3–5 / 5–10 h | The model reaches minimum load faster than a real start |

https://cdnbbsr.s3waas.gov.in/s3716e1b8c6cd17b771da77391355749f3/uploads/2023/10/202310121323054265.pdf
(pp. 38–41). Until November 2026 the model used 8-hour minimum up and down
times without a cited source. An 8-hour stop (for example 10:00–18:00) still
covers the solar trough, but it ruled out the shorter stops seen at
Tuticorin and Mettur, which last from about 4 to 12 hours.

Sensitivity (relaxed unit commitment, `selected_weeks` mode with the weeks of
7 Apr, 7 Jul, 13 Oct 2025 and 16 Feb 2026, outages on, November 2026):
moving from 8 h / 8 h to 6 h / 4 h changed the mean Tamil Nadu price by at
most 0.5% in any week (the April week was identical), weekly coal energy by
less than 0.1%, and coal start-ups by less than 1 per week. With continuous
(relaxed) commitment, a unit can be partly committed, which largely bypasses
the minimum up/down constraints. The same weeks with full (binary) unit
commitment (each week solved at the root node within the 1% gap, about
1 minute per week) changed weekly coal energy by at most 0.2% and variable
cost by at most 0.3%. Start-ups changed by −5 to +4 per week and midday
coal output by −2% to +1%, with no consistent direction. Both settings
already let units stop over the midday trough (24 unit-days in the February
week with 8 h, 21 with 4 h). The minimum up/down times therefore do not
explain the gap between the model's flat midday price and the exchange
price, which comes from the fixed interstate schedule.

## Start-up and shut-down costs

The anchor is the Central Electricity Authority's *Report of the Committee
on Wear & Tear, O&M and Plant Lifespan Implications due to flexible
operation* (August 2026). CEA and BHEL analysed two-shift operation of the
5×210 MW Tuticorin TPS and found shutdown and start-up costs of
29.42 paise/kWh and increased O&M of 16.68 paise/kWh, charged on a two-shift
day of 16 generating hours that contains one stop–start cycle. That is
INR 7,376 per MW of unit capacity per cycle (`COAL_CYCLE_COST_PER_MW` in
`scripts/build_unit_level_model.py`); retrofit capital cost is a fixed cost
and is excluded.
https://cea.nic.in/whats-new/file?path=/home/cea_website/reports/general/en/18082026_Wear_and_Tear_Report_Final_ry_merged___with_Appendix_2.pdf&mode=view

Larger units need less start-up oil per MW, so the per-MW cost is scaled by
unit size with CEA's *Recommendations on Operational norms of secondary fuel
oil consumption* to CERC (13 January 2025), which give oil per hot start of
20, 30, 45 and 60 kl for the 210 MW, 500 MW, 660 MW and 800 MW series.
https://cercind.gov.in/2024/draft_reg/Recommendations-of-CEA-130125.pdf
Each unit is assigned a series from its physical rating (below 300 MW: 210;
300–650 MW: 500; 650–750 MW: 660; 750 MW and above: 800) and its cost per MW
is INR 7,376 times the series' oil per start per MW divided by the 210 MW
series' value:

| Series | Units in the model | Cycle cost (INR/MW) |
|---|---|---:|
| 210 MW | all units below 300 MW, including 250 MW and the small captive units | 7,376 |
| 500 MW | 500, 525 and 600 MW units | 4,647 |
| 800 MW | North Chennai TPS-III | 5,809 |

The physical rating is used, not the Tamil Nadu share in `p_nom`: for
stations shared with other states it is the Tamil Nadu share plus the export
reservation (for example Vallur, 656 + 844 MW = 3×500 MW). Each committable
unit's start-up cost and shut-down cost are each half of `p_nom` × cycle
cost, because equal start-up and shut-down costs activate PyPSA's tightening
constraints for linearised unit commitment.

Sensitivity (relaxed unit commitment, rolling week 1, November 2026): halving
or doubling all start-up and shut-down costs changed weekly coal energy by
less than 0.1% and the mean Tamil Nadu price by about 1%, but changed
cycling strongly. Fractional coal start-ups after the first hour were 26.7,
10.4 and 0.8 at 0.5×, 1× and 2×, almost all at Mettur TPS-I, the most
expensive coal station. The cycling cost level therefore matters for how
often the expensive stations two-shift, not for energy or prices.

## Initial commitment state

Committable coal units start the horizon online: `up_time_before` = 168 h,
`down_time_before` = 0 and `p_init` empty, so there is no ramp reference for
the first hour and the optimiser chooses the opening dispatch (and pays the
shut-down cost for any unit it turns off). The build template instead marks
every thermal unit offline for its minimum down time, which made the whole
coal fleet cold-start at 00:00 on 1 April. Observed Tamil Nadu coal generation
on 1 April 2025 was 196.6 MU, about 8.2 GW on average, so the fleet was
running; unit-level status is not available, so all committable coal units
start online. This applies to every run mode; in rolling runs, later windows
take their state from the previous window. In the relaxed rolling week-1 test
this removed 49 forced start-ups and all 1,134 MWh of unserved energy (caused
by start-up ramp limits in the opening hours), and the week's peak Tamil Nadu
price fell from the INR 100,000/MWh unserved-energy cost to INR 6,908/MWh.

## Availability, maintenance and outages

The same `outages` section covers the nuclear units (see
[Nuclear availability and outages](nuclear-gas-diesel-bio.md#availability-and-outages)) and, with
`outages.grid`, transmission (see [Transmission outages](../04-transmission-grid.md#transmission-outages-optional)).

By default every coal unit has a static `p_max_pu` of 0.85: the "85%
availability" of CEA's *Report on Resource Adequacy Plan (Generation) for
Tamil Nadu* (April 2026), which equals CERC's normative annual plant
availability factor. That factor is defined on declared capacity net of
auxiliary consumption and already includes planned, forced and partial
outages (CERC Tariff Regulations 2024, Reg. 3(59)), so it must not be
combined with explicit outages.

The `outages` section of a run config (`outages.enabled: true`, off by
default; `scripts/generator_outages.py`) instead sets the hourly `p_max_pu` of
the 49 committable units to

    base availability × capability × (1 − share of the hour the unit is out)

or, for the seven central stations, to their declared capacity. Days before
commissioning, commercial unavailability (no fuel supply agreement, no PPA)
and units out all year always apply; reserve shutdowns never do.

**Base availability.** `base_availability: net_of_auxiliary` (the default)
uses 1 − auxiliary consumption, so the model dispatches net (ex-bus) coal
output. Tamil Nadu demand is on that basis: CEA's *Load Generation Balance
Report 2025-26* (§4.2.4, §5.2.2) compares each state's energy requirement and
peak demand with net availability, i.e. gross generation minus normative
auxiliary consumption. The FY2025-26 energy balance agrees: demand
(131.38 TWh) plus exports (23.51) minus imports (27.77) needs 127.12 TWh from
in-state plants, 5.09 TWh less than their observed generation (132.21 TWh),
about the auxiliary consumption of the coal and nuclear fleet. The observed
generation is gross: CEA's daily generation report, the source of the NITI
series, states "Actual generation is gross generation". `gross` uses 1.0 and
`model` keeps the network's 0.85.

Auxiliary consumption (% of gross generation) per unit is in
`data/model_inputs/coal_auxiliary_consumption.csv`
(`scripts/prepare_coal_outages.py`), capacity-weighted 8.4%:

| Basis | Units | Values |
|---|---:|---|
| FY2025-26 accounts: 1 − (SRPC REA ex-bus output + supply to the NLC mines) / CEA gross generation (`data/model_inputs/central_station_rea_energy_FY2025_26.csv`, `scripts/prepare_central_station_energy.py`) | 13 | NNTPS 7.00 (July–March; the accounts carry its mine supply from July), NLC TPS-I Exp 11.41, NLC TPS-II 11.87, NLC TPS-II Exp 16.23 |
| CEA actual 2017-18 (NITI export, `data/source/NITI dashboard/auxiliary consumption Tamil Nadu`) | 25 | Vallur 6.46, Mettur-II 6.79, Muthiara 7.07, ITPCL 7.51, NCTPS-I 7.97, Tuticorin TPS 8.28, NTPL 8.59, Mettur-I 8.64, TAQA 9.78, Tuticorin (P) 12.36 |
| TNERC approved FY2025-26 (Order 07 of 2022, Table 4-41) | 3 | NCTPS-II and III 7.00 |
| CERC 2024 norm, Reg. 70(E) | 1 | SEPC 5.25 (500 MW and above with steam-driven feed pumps) |
| Assumption | 7 | OPG, TCP, Tulsyan 10.0 (no CERC norm below 200 MW) |

The NLC lignite stations' earlier values (CEA 2017-18: TPS-I Exp 7.70, TPS-II
9.25, TPS-II Exp 12.61; CERC norm for NNTPS 6.75) were 0.25–3.7 points below
the FY2025-26 accounts. Their ex-bus output is net of what a station draws
from the grid while its units are off, so the account values are the
stations' effective own use. For the central stations the value changes only
the reported gross generation (`coal_own_use`) and the energy floor: their
availability is their declared capacity, which is ex-bus. SEPC's feed-pump
drive is assumed; with electric pumps the norm would be 8.0%. CEA's 2017-18
value for NCTPS-I (7.97%) is below TNERC's approved 8.5% and its 2016-21
actuals (9.05–10.40%).

**Capability (partial deratings).** The outage record lists only whole units
out; a running unit that cannot reach full load (mill problems, wet or poor
coal, condenser vacuum, tube leaks) leaves no trace in it. With
`partial_derating: demonstrated` (the default) each unit is capped at its best
whole day of FY2025-26 on days without any recorded outage, as a share of its
rating (daily gross energy from
`data/model_inputs/niti_dashboard_tamil_nadu_generation_FY2025_26.csv` ÷
(rating × 24 h)); `data/model_inputs/coal_unit_capability_FY2025_26.csv`
lists it with the median and 95th-percentile day. The cap applies to 33 of
the 49 units and removes 1,308 MW of their 15,032 MW rating. The lowest are
Neyveli TPS-II Expansion unit 2 (0.745), North Chennai units 6 (0.754, from
40 days after commissioning), 4 (0.760), 2 (0.810) and 5 (0.828), and Mettur
unit 5 (0.847). Units with fewer than 20 days without outage (those out all
year, Tulsyan) and units whose best day reaches the rating are not capped.
Every capped unit can still run at its 55% minimum stable output. A daily
average is a lower bound on what a unit can do in an hour, because units are
backed down at night and in solar hours, so the cap errs on the low side and
partly reflects dispatch rather than derating. SRPC's 15-minute declared
capacity would separate the two for the central stations. `none` leaves units
at their full rating.

**Outage record.** `data/model_inputs/coal_unit_outages_FY2025_26.csv` holds one
row per unit and day out in FY2025-26, with the share of the day, from the NITI
Dashboard's unit outage exports (`data/source/NITI dashboard/unit outages Tamil
Nadu`), which compile CEA's daily outage reports. Units are matched by plant name
and unit number; all 47 reported coal units match a model unit with the same
capacity (Tulsyan NEC is not reported). Kinds and FY2025-26 totals:

| Kind | Reasons | Unit-days | Imposed |
|---|---|---:|---|
| `planned` | annual, boiler, capital and other planned maintenance | 1,244 | `planned: actual` |
| `forced` | technical, raw water, grid, fuel shortage | 2,767 | `forced: actual` |
| `commercial` | no fuel supply agreement, no PPA | 728 | always |
| `commissioning` | days before the commissioning date (NCTPS-III 24 Jan 2026, Tulsyan 1 Mar 2026) | 966 | always |
| `reserve_shutdown` | reserve shutdown, low schedule, no demand | 845 | never (unit commitment decides) |

Units out on at least 99% of the days are out of service for the whole run:
Tuticorin TPS units 1–2 (cable-gallery fire on 15 March 2025), Tuticorin (P)
TPP units 1–2 (no fuel supply agreement since 2016) and TCP (planned
maintenance since 2021), 783.5 MW. A day's share is placed in hours at the
start of the day when the unit was out the day before, at the end when it is
out the day after, otherwise in the middle. Units out in the first hour of the
year start offline instead of being shut down in it.

**Planned maintenance.** `planned: actual` replays the record.
`planned: optimise` uses PyPSA's maintenance scheduling (generators with
`maintainable=True`, `maintenance_duration`, `maintenance_events`): each unit
takes its FY2025-26 maintenance duration (whole days, one event) at dates chosen
by a MILP. A maintenance event must fit inside one optimisation horizon, so the
schedule is solved once over the whole year at daily resolution without unit
commitment, with the units' commissioning, commercial and out-of-service
unavailability, and is then fixed as hourly availability in every run mode.
Among dates of similar cost, a small cost (INR 100 per MW out per hour at the
year's highest daily residual load, scaled by the day's residual load) prefers
days of low demand net of wind and solar. On `model/` it schedules 891
unit-days for 26 units in about 20 s. Average capacity on maintenance by month
(MW, Tamil Nadu share):

| Month | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Jan | Feb | Mar |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Actual FY2025-26 | 204 | 98 | 605 | 1,210 | 1,133 | 1,043 | 823 | 679 | 1,706 | 1,141 | 131 | 64 |
| Optimised | 0 | 191 | 363 | 0 | 0 | 0 | 0 | 492 | 1,980 | 3,248 | 1,182 | 772 |

The optimiser moves maintenance to December–March, the lowest-demand months,
whereas the utilities took most of it during the south-west monsoon (June to
October). `scripts/schedule_maintenance.py` writes a schedule for runs to share
(`outages.maintenance_schedule`); the Snakemake workflow does this once per
scenario on the base network without the scenario's technologies, so scenarios
with the same outage settings get the same dates.

**Forced outages.** `forced: actual` replays the record. `forced: sampled`
draws outages at random with a fixed `seed`: each unit alternates between
available spells, exponentially distributed with its size class's mean time
between outages, and outages whose durations are resampled from the class's
observed outages. Each unit has its own random stream, so scenarios with the
same seed get the same outages. Parameters from the FY2025-26 record (exposure
excludes planned, commercial and pre-commissioning time; out-of-service units
excluded):

| Unit size | Units | Forced-outage rate | Outages per unit-year | Mean duration (h) | Median duration (h) |
|---|---:|---:|---:|---:|---:|
| below 200 MW | 8 | 3.3% | 2.9 | 101 | 47 |
| 200–400 MW | 22 | 18.4% | 12.6 | 128 | 40 |
| 400 MW and above | 16 | 11.7% | 10.5 | 97 | 46 |

Outages per unit-year are per year of exposure. CEA's last station review
(*Review of Performance of Thermal Power Stations 2017-18*) counted 6,026
forced outages on 626 units, 9.6 per unit and year, including reserve
shutdowns. NERC GADS (Generating Unit Statistical Brochure 3, 2021–2025)
reports weighted forced-outage rates of 6.4–15.0% by size class for US coal
units, 8.0% overall.

**Central stations: declared capacity.** For the seven central stations,
`central_availability: declared` (the default) uses the capacity they
declared to the Southern Regional Load Dispatch Centre for every 15-minute
block, from the SRPC Regional Energy Accounts (`commercial_on_off_dc_isgs.csv`
in each month's archive). Declared capacity is ex-bus and covers whole-unit
outages, partial deratings and fuel; CERC pays the stations' capacity charge on
it. On-bar (units running) and off-bar (available units shut down)
declarations are added, so reserve shutdowns still count as available.
`scripts/prepare_declared_capacity.py` reads the twelve archives
(`data/source/REA data`, not in Git) and writes the hourly means to
`data/model_inputs/central_station_declared_capacity_FY2025_26.csv` and the
station units to `central_station_units.csv`:

| Station (REA code) | Units | Rating (MW) | Mean declared (MW) | Share |
|---|---:|---:|---:|---:|
| NTECL Vallur (`vallur`) | 3 × 500 | 1,500 | 1,250 | 0.83 |
| NTPL Tuticorin (`ntpl`) | 2 × 500 | 1,000 | 851 | 0.85 |
| NLC NNTPS (`nntpp`) | 2 × 500 | 1,000 | 625 | 0.63 |
| NLC TPS-I Expansion (`nlcexp`) | 2 × 210 | 420 | 244 | 0.58 |
| NLC TPS-II Stage I (`nlc21`) | 3 × 210 | 630 | 269 | 0.43 |
| NLC TPS-II Stage II (`nlc22`) | 4 × 210 | 840 | 343 | 0.41 |
| NLC TPS-II Expansion (`nlc2exp`) | 2 × 250 | 500 | 201 | 0.40 |

The Tamil Nadu units are then available at their entitlement share times the
station's declared capacity, hour by hour, which is Tamil Nadu's entitlement.
The outage record follows declared capacity closely in time (hourly
correlation 0.85–0.97), but the record alone overstates the NLC stations and
NNTPS by 21–58%, while the capability cap understates Vallur and NTPL by
9–14%.

With `planned: actual` and `forced: actual` declared capacity replaces the
record and the capability cap of these 18 units hour by hour. Each hour a
station's capacity is spread evenly over the number of its identical units
that gives the most usable capacity, each at or below its rating and at or
above its minimum load, preferring fewer units (942 MW at Vallur is two units
at 471 MW); units the record shows available are used first. This keeps 98.7%
of the declared capacity; the rest is hours when a station declared less than
one unit's minimum load. In the other modes each station gets one factor in
place of the capability cap, its declared capacity over the capacity the
record leaves available (Vallur 1.00, NTPL 1.03, NNTPS 0.83, NLC TPS-I
Expansion 0.78, TPS-II Expansion 0.77, TPS-II Stage I 0.65, Stage II 0.63), and
maintenance and forced outages come from those modes. `central_availability:
record` treats the stations like the other units.

**Resolution.** `resolution: hourly` (the default) keeps the hourly
availability. `monthly` and `annual` replace each unit's availability by its
mean over the month or the year, for a less restricted run without outage
timing. A unit available on average a share of its best hour then acts as a
smaller unit: its minimum load (`p_min_pu`) is scaled by the same share, so it
can still run. Means are taken over the hours after commissioning, and the
commissioning dates stay exact. Means are preserved, so the available energy
is the same as hourly.

**Coal dispatch is net, observed generation gross.** With `net_of_auxiliary`,
every coal generator carries an `auxiliary_consumption` share (the export
reservations take their station's capacity-weighted value, from
`model/coal_operating_cost_audit.csv`), and the comparisons with observed
generation add the auxiliary consumption back: the runner's daily table has a
`coal_own_use` column (GWh) that the runner's and the report's comparisons
add to coal, and the report's generation tables show it as `own_use_gwh`. All
other results (dispatch, energy balance, costs) stay net.

**Must-run plants (optional).** `outages.must_run` lists plants (by
`plant_name` in `coal_auxiliary_consumption.csv`) whose units run at their
hourly availability in every hour: they are not committable, their minimum
output equals their availability and their ramp limits are dropped (an
outage step would otherwise make the unit infeasible). The list is empty by
default. In FY2025-26 Tamil Nadu scheduled 90–96% of its entitlement from
the four NLC lignite stations (Neyveli (New) TPP /Neyveli Extension, Neyveli
(EXT) TPS I and II, Neyveli TPS II; 13 units, Tamil Nadu's share 1,770 MW):
7.4 of 8.0 TWh in the SRPC Regional Energy Account. Unit commitment loads
them at 57–77% at midday. `outages.must_run_share` sets the share of its
availability a must-run plant produces and may produce; the defaults are
those scheduled shares (Neyveli TPS II 0.960, TPS I Expansion 0.924, TPS II
Expansion 0.922, NNTPS 0.905), and the rest of Tamil Nadu's entitlement is
neither dispatched nor available. The share is annual: Tamil Nadu took more
than its entitlement from Neyveli TPS II from April to September (102–108%
by month and stage) and less from November to March (73–98%). Over the 12
selected weeks (full unit commitment, weekly floor on Mettur and Muthiara,
December 2026) the shares cut lignite by 186 GWh; other coal (North Chennai,
ITPCL, Vallur) made up 152 GWh of it, and the interstate flows and prices
barely moved (mean flow error 655 → 651 MW). A test over the 12
selected weeks (full unit commitment, interstate flows fixed) with the
lignite stations must-run changed little: coal output rose from 127 to 129
GWh/day (NITI net about 164), Tamil Nadu's midday (12–14 h) net exchange
sale rose from about 360 to 530 MW (observed about 1,850), and the mean
error of the free interstate flow fell from 710 to 676 MW. The extra lignite
displaces other coal rather than raising exports.

**Observed daily curve (optional).** A flat share misses how Tamil Nadu
ran the central stations through the day: it cut them at midday and took
them back for the evening. `outages.must_run_profile` names a table of
Tamil Nadu's schedule over its entitled share of the declared capacity by
station, month and hour of day
(`data/model_inputs/central_station_tn_schedule_shape_FY2025_26.csv`,
written by `scripts/prepare_central_station_energy.py` from the SRPC
Regional Energy Accounts). For the must-run stations it covers, the minimum
output in each hour is the availability times the share of that month and
hour, and the maximum is the full availability, so a tight hour can take
more than Tamil Nadu scheduled on average; `must_run_share` no longer
applies to them. Over FY2025-26 the curve is:

| Station | 00 h | 06 h | 12 h | 18 h | 22 h | Year |
|---|---|---|---|---|---|---|
| Vallur | 0.89 | 0.92 | 0.63 | 0.94 | 0.90 | 0.83 |
| NTPL | 0.85 | 0.87 | 0.31 | 0.89 | 0.85 | 0.69 |
| NNTPS | 0.98 | 0.97 | 0.67 | 0.99 | 0.98 | 0.90 |
| Neyveli TPS II Stage II | 0.99 | 1.00 | 0.84 | 0.99 | 0.98 | 0.95 |

NTPL's share at 10–14 h is 0.00–0.17 from April to September and 0.45–0.81
from October to March. Each day's energy spread on its month's curve
matches the hourly schedule better than spread flat: the mean hourly error
falls from 0.14 to 0.09 of the availability at Vallur, 0.25 to 0.14 at NTPL
and 0.10 to 0.07 at NNTPS. Where Tamil Nadu took more than its entitlement
(Neyveli TPS II, April to September) the minimum is capped at the
availability, so the curve gives Neyveli TPS II 0.92 of its availability
against the flat 0.96.

In the 12 selected weeks under `tn_practice` (December 2026 test), with
Vallur and NTPL added to the must-run list, the curve puts these stations on
Tamil Nadu's schedule in every block of the day: Vallur 563 MW at 10–15 h
and 830 MW at 18–24 h against 583 and 828 scheduled, NTPL 117 and 304
against 130 and 293. A flat share gives about 720 and 236 MW at all hours.
The system as a whole moves the other way: the extra night and evening coal
makes Tamil Nadu sell at night (−44 to −182 MW at 0–6 h, against +214 to +408 MW
bought) and buy about 500 MW less than observed in the evening. Against the
flat share the mean flow error rises from 566 to 605 MW and the price falls
further below IEX (mean 1,827 against 2,251 INR/MWh; IEX 3,957). With the
central stations on their schedule, the remaining night and evening surplus
lies elsewhere in the supply or the demand.

**Comparing the central stations with observed output.** The model's
units at the central stations are Tamil Nadu's share only; the REA export
reservations carry the schedules to Andhra Pradesh, Bihar, Karnataka, Kerala
and Telangana. Station-wide output (CEA daily report, NITI ICED) is larger
than these two together, for reasons none of which is energy scheduled to
Tamil Nadu: Puducherry's schedules (0.96 TWh in FY2025-26 from the six
stations; Puducherry has no load in the model), supply to the NLC lignite
mines (0.52 TWh from Neyveli TPS II; 0.22 TWh from Neyveli (New) TPP in July
to March, the months the accounts carry it) and auxiliary consumption (see
the table above). Neyveli TPS II, for example: CEA gross 5.90 TWh; ex-bus
4.67 TWh (Tamil Nadu 2.16, the five states 2.07, Puducherry 0.29, the rest
losses and deviation from schedule); mine supply 0.52 TWh; auxiliary
consumption 0.70 TWh (11.9%). The model's Tamil Nadu units produced 2.18 TWh
in a full-year run with the station must-run. For a fair comparison use the
REA schedule to Tamil Nadu
(`data/model_inputs/central_station_rea_energy_FY2025_26.csv`,
`schedule_tamilnadu`), not station output.

**Weekly energy floor (optional).** `outages.energy_floor` lists plants that
must produce at least their observed energy in each Monday-to-Sunday week
(each window's seven committed days in rolling runs); the model chooses the
hours. The observed energy is the station's daily generation in CEA's Daily
Generation Report, Sub-Report 2
(`data/model_inputs/tn_coal_station_daily_generation_FY2025_26.csv`, from
`data/source/cea_dgr_fy2025_26/`), net of the plant's auxiliary consumption,
and at most 95% of the plant's available energy in the period, so that
start-ups and minimum up and down times leave it reachable. A shortfall
variable at 30,000 INR/MWh keeps a window feasible if unit commitment still
cannot reach it. The list is empty by default. It is meant for plants that run
far more than their energy charge explains. In FY2025-26 Mettur generated
7.0 TWh net of auxiliary use and Coastal Energen (Muthiara TPP) 4.7 TWh; an
annual LP (no unit commitment, outages on, December 2026) dispatched 1.1 and
2.2 TWh. The floor's shadow price lowers the
plants' effective cost in the solve, so it also changes prices.

**Observed output cap (optional).** `outages.output_cap` lists plants whose
output is capped in every hour at their best day of the month in the same CEA
report, as an average MW net of auxiliary consumption (a plant-level
constraint; the plant still chooses which units run). It stands in for the
partial deratings, coal supply and quality limits and short outages that the
outage record misses: a plant that never averaged more than that on any day
of the month is taken to have been unable to. With the floor, the floor's
available energy counts the capped output.

**REA exports.** A plant that sells part of its output to other states
through its fixed export reservation (OPG of the eight plants below) delivers
that part outside its own units. The floor, the cap and the daily energy
therefore take the plant's observed energy net of its daily export in the
Regional Energy Accounts
(`data/model_inputs/rea_plant_export_hourly_FY2025_26.csv`, matched to the
units through `rea_plant_export_mapping.csv`). Without the reservation in the
network the full energy counts. The list is empty by default. The
reason to try it: in FY2025-26 Tamil Nadu bought on the exchange in every
evening hour (up to the observed volume, the model's exchange limit) at about
6,500 INR/MWh, above the energy charge of its coal, while the model left
1.7–1.9 GW of Tamil Nadu coal unused in the evening and bought only about 40%
of the observed evening volume.

**Kept on bar at the technical minimum (optional).** `outages.on_bar` lists
central stations whose units never stop while available. In every hour the
station as a whole, Tamil Nadu's units plus the other beneficiaries'
observed schedule, runs at least `on_bar_min_load` (0.55) of its declared
capacity; Tamil Nadu's units cover what the other states leave of that, at
most their availability, and cost decides the rest. A plant that is not a
central station runs at least 0.55 of its available output, at most its
output cap. The units are not committable and have no ramp limits. The other
states' schedule is the
station's total schedule less Tamil Nadu's in the SRPC Regional Energy
Accounts, hourly
(`data/model_inputs/central_station_other_states_schedule_FY2025_26.csv`,
`scripts/prepare_central_station_energy.py`).

This is how the accounts show Vallur and NTPL running in FY2025-26 (station
schedule over declared capacity, all beneficiaries):

| Station | 0–6 h | 10–15 h | 18–24 h | Year | Hours at or below 0.57 |
|---|---|---|---|---|---|
| Vallur | 0.66 | 0.54 | 0.80 | 0.68 | 44% |
| NTPL | 0.64 | 0.54 | 0.77 | 0.65 | 51% |
| NNTPS | 0.92 | 0.69 | 0.98 | 0.87 | 4% |

Vallur and NTPL came down to about 0.55 of their declared capacity at
midday on 96–97% of days and rose above 0.9 later on 86–87% of days; they
were never scheduled to zero while capacity was declared, and below 0.45 in
3–6% of hours. 0.55 is the grid code's technical minimum of central
stations; CERC's order 2/SM/2025 notes that plants scheduled at their
minimum in the solar hours "are required to be On-bar to meet the evening
peak", and CEA's wear-and-tear report (August 2026) that central stations
back down to about 55% of declared capacity in the solar hours. With the
other states' observed schedule, the rule gives Tamil Nadu's units a
minimum of 562 MW at Vallur and 128 MW at NTPL at 10–15 h, against 560 and
116 MW scheduled; at night and in the evening the minimum (Vallur 530 and
451 MW, NTPL 222 and 136 MW) lies below Tamil Nadu's schedule (738 and
797 MW, 280 and 303 MW), and cost decides. Tamil Nadu's schedule fell below
the minimum in 9–10% of hours. At Vallur, Tamil Nadu's schedule exceeds the
station's in 29% of hours (most in October–November, when Tamil Nadu's
energy is 1.02 of the station's); the other states' schedule is then zero.

**Off all year (optional).** `outages.off_all_year` lists plants that
produced nothing in the year: no output and no commitment decision. TCP
Limited and Tuticorin (P) TPP have no generation in the CEA report and
Tulsyan NEC is not in it; the outage record already leaves them at zero or
near zero availability, so the list only removes their unit-commitment
variables.

**Observed daily energy (optional).** `outages.daily_energy` lists plants
that produce their observed daily energy (the same CEA report, net of
auxiliary consumption and exports) on a fixed hourly curve: Tamil Nadu's
average daily schedule shape of Vallur and NTPL in the Regional Energy
Accounts, per month
(`data/model_inputs/central_station_tn_schedule_shape_FY2025_26.csv`,
`outages.daily_energy_shape_stations`), times the plant's available output in
the hour, at most the available output. The CEA report gives only daily
energy for state and private plants; the curve borrows the shape the
central stations were scheduled on: at midday 0.68 of the day's mean, in the
evening up to 1.19 (19 h), with the midday dip deepest in July (midday over
evening 0.38) and shallowest in November (0.83). The units are not
committable and have no ramp limits, so the model has no choice at these
plants; a plant listed here is in none of the other lists. For the eight
plants of `tn_practice` the curve places all but 8 GWh of the 33.2 TWh observed
net energy; the rest falls on days on which an outage leaves less than the
observed energy.

**The coal settings of `tn_practice`.** The operation scenario `tn_practice`
sets these together: the NLC lignite stations must-run at Tamil Nadu's share;
Vallur and NTPL on bar; the eight state and private plants (Mettur, Coastal
Energen (Muthiara), North Chennai, Tuticorin TPS, ITPCL, OPG, Tuticorin
Thermal and Neyveli TPS Zero) on bar at 0.55 of their available output, with
the weekly floor and the output cap; and TCP, Tulsyan NEC and Tuticorin (P)
off all year. No coal unit has an on/off decision, so every week is an LP.
`cost_optimal` uses none of them. See
[Operation scenarios](../09-scenarios.md#operation-scenarios).

Until 16 December 2026 the eight plants were under unit commitment, with the
floor and the cap. Three ways of running them were compared over the 12
selected weeks (December 2026, OPG at its full rating less its hourly
sales). The flow is Tamil Nadu's exchange net purchase plus the evening
bilateral imports, the part the model decides; + means Tamil Nadu buys.

| 12 selected weeks | Unit commitment (until 16 Dec) | On bar at 0.55 (now) | Observed daily energy on a fixed curve | Observed |
|---|---|---|---|---|
| Solve time | 191 min | 9 min | 4 min | |
| Mean hourly error of the flow | 586 MW | 574 MW | 603 MW | |
| Hours with the observed trade direction | 77% | 77% | 77% | |
| Flow at 10–14 h | −1,309 MW | −1,386 MW | −1,126 MW | −1,650 MW |
| Flow at 18–24 h | 2,005 MW | 2,003 MW | 2,039 MW | 2,498 MW |
| Net purchase | 318 GWh | 262 GWh | 448 GWh | 700 GWh |
| Mean price (IEX 3,957 INR/MWh) | 2,630 | 2,433 | 2,527 | |
| Hourly correlation with IEX | 0.48 | 0.46 | 0.30 | |

On bar gives the flows of unit commitment, a little closer to observed at
midday, in a twentieth of the time; the price is about 200 INR/MWh lower and
follows IEX slightly less. The 0.55 minimum lifts ITPCL 8% and Muthiara 3%
above their observed energy in these weeks; under unit commitment the floor
held every plant at its observed energy. The fixed daily curve
(`outages.daily_energy`) solves fastest but follows IEX clearly worse and
sells less at midday. Over the full year (rolling, March at the NITI
profile) on bar gives a flow error of 567 MW against 575 MW, the observed
direction in 76.7% of hours against 77.3%, a mean price of 1,889 against
2,235 INR/MWh (IEX 3,848; correlation 0.32 against 0.38) and 7.9 against
27.6 GWh unserved, in 13 minutes of solve time (HiPO) against 7.3 hours. ITPCL
produces 6% and Muthiara 2% more than observed; OPG 1.34 TWh against 1.75
observed (the unit-commitment year run predates the OPG correction and gave
0.61).

Each run with outages writes `coal_unit_availability.csv` (per unit:
availability source, auxiliary consumption, capability or station factor, base
availability, hours out by kind, mean availability), and
`forced_outage_parameters.csv` or `maintenance_schedule.csv` when used.

![Coal and lignite by month: available capacity, model and observed generation](../figures/coal_monthly.png)

*The coal fleet in the [reference run](../08-results.md#the-reference-run)
(annual LP, outages on): monthly mean of the capacity available after
outages, of model generation and of observed generation. The model runs coal
1–2.5 GW below the observed output in every month but April. Tamil Nadu buys
more and sells less on the exchange than it did (3.9 and 1.3 TWh against 5.3
and 7.2), and from February the gap widens: model wind is higher than
observed in the winter months
([Wind](wind.md#validation-against-metered-plant-output)), and March demand
is about 2 TWh too low ([Demand](../02-areas-and-demand.md#demand)).*

## Limitations

- State stations, SEPC and TAQA use NITI ICED's FY2024-25 variable costs, a
  year before the modelled one; imported coal prices fell further into
  FY2025-26. For the TNPGCL stations these equal TNERC's 2022 multi-year
  projections for FY2024-25 (Order No. 07 of 2022, Table 4-47: Tuticorin 3.97,
  Mettur-I 5.01, Mettur-II 4.99, North Chennai I 3.60 and II 3.94 INR/kWh),
  made with coal prices of INR 4,200–5,600/t (Table 4-45), not actual costs.
  TNERC's true-up of FY2023-24 has actual charges, but its website did not
  respond on 3 December 2026. ITPCL's and Coastal Energen's April–June 2025 charge is an
  estimate. The small private plants (Tuticorin private TPP, OPG, TCP,
  Tulsyan) still use SEPC's FY2023-24 charge: no later value was found.
- Mettur is dispatched on cost and runs far less than observed. CEA's
  generation reports give a FY2025-26 PLF of 65.5% for Mettur-I and 52.2%
  for Mettur-II (51–68% in FY2024-25), about 85% of the units' modelled
  availability, although their charges (5,010 and 4,990 INR/MWh; 5,400 and
  6,190 when this was measured) exceed the
  IEX Tamil Nadu area price in 83% and 85% of FY2025-26 hours. No must-run
  or grid-support order was found. Over four test weeks with fixed
  interstate flows, Mettur is 96% below its observed generation and accounts
  for about 90% of the model's coal shortfall.
  (CEA monthly generation report, March 2026, sub-report 16:
  https://npp.gov.in/public-reports/cea/monthly/generation/18_col_act/2026/MAR/18_col_act-16_2026-MAR.pdf)
- No 2024+ energy charge was found for North Chennai TPS-III, ITPCL,
  Coastal Energen, OPG, TCP, Tulsyan or the Tuticorin private TPP. These use
  the proxies in the table (25% of committable coal capacity is on the SEPC
  proxy, 7% on the Stage II proxy).
- TNERC's FY2023-24 power-purchase costs for the NLC lignite stations are
  INR 0.6–1.3/kWh higher than JERC's FY2024-25 figures, probably because they
  include arrears. The APSPDCL monthly bills show the same effect: months
  with arrears or credits are replaced by the next month's charge.
- The start-up cost anchor is one plant (old state-owned 210 MW units) in hot
  two-shift operation (units offline roughly 4–12 hours over the solar
  period). Warm or cold starts use more oil (CEA 2025: 40 and 60 kl for a
  210 MW unit, against 20 kl hot), so restarts after long outages are likely
  under-costed. The catalogue's start-up costs (INR 25,000 / 30,000 /
  52,000 per MW for hot / warm / cold starts, from CEA's 2019 flexibility
  study; labelled "cr./MW" in the sheet) are three to seven times higher than
  this cycle cost.
- Lignite units (about 19% of committable coal capacity) and imported-coal
  units are scaled like domestic-coal units; CEA's 2025 analysis reports
  higher oil use per start at NLC. CEA does not break the Tuticorin figure
  into oil, coal, auxiliary power and maintenance.
- Partial deratings are measured for the central stations (declared
  capacity) and approximated for the other units by each unit's best day
  without outage, constant over the year; the record itself has only
  whole-unit outages.
- Outages are known in advance within each solve (perfect foresight), as for
  all other inputs.
- Auxiliary consumption is normative or from 2017-18, and constant over the
  year; part-load running raises it in reality.
- Daily, monthly, peak and selected-week runs start each solve with the
  units online, as without outages; a unit out in a solve's first hour is shut
  down in it.
