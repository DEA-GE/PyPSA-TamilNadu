# CEA Daily Generation Report, Sub-Report 2, FY2025-26

The Central Electricity Authority's Daily Generation Report, Sub-Report 2:
"Region wise, state wise, sector wise, type wise, station wise, unit wise
generation report", one PDF per day on the National Power Portal:

    https://npp.gov.in/public-reports/cea/daily/dgr/<DD-MM-YYYY>/dgr2-<YYYY-MM-DD>.pdf

Every monitored station has a row with its capacity (MW), the day's
programmed and actual generation, the programmed and actual generation since
1 April (MU) and the **capacity under outage** (MW). Coal and nuclear stations
also list each unit out with its outage start, expected return and reason
(the same data as Sub-Report 10 and NITI ICED's outage dashboard). Hydro and
gas stations have the station row only: their capacity under outage has no
reason and no planned/forced split.

| File | Content |
|---|---|
| `pdf/dgr2-<YYYY-MM-DD>.pdf` | The 365 reports of 1 April 2025–31 March 2026 (gitignored, about 170 MB) |

`scripts/data_preparation/prepare_cea_hydro_gas_outages.py --download` fetches
the missing reports (the site was reachable from Europe on 3 December 2026,
unlike grid-india.in) and writes Tamil Nadu's hydro and gas station rows to
`data/model_inputs/tn_hydro_gas_station_outages_FY2025_26.csv` (`date`,
`type`, `station`, `capacity_mw`, `generation_mu`, `outage_mw`).
`scripts/hydro_outages.py` uses the hydro rows (`outages.hydro: actual`).
The coal and lignite station rows (gross daily generation) go to
`data/model_inputs/tn_coal_station_daily_generation_FY2025_26.csv`, with the
model plant of each station (`plant_name`), for `outages.energy_floor`.
`--pdf-dir` reads the reports from another folder.

## Checks

- Coal stations: the FY2025-26 sum of the daily generation matches NITI
  ICED's monthly plant generation within 0.3% for every plant except North
  Chennai (8,376 against 8,502 GWh, -1.5%); Mettur and Muthiara agree month
  by month within 4 GWh. North Chennai is split into stages 1-3 from November
  2025 and Mettur TPS-II is spelt two ways; both are mapped to one plant.

- Kadamparai (4 × 100 MW): 300 MW under outage on 9 July 2025, matching the
  SRLDC System Operation Reports (unit 2 out 3 April–22 October 2025 with a
  runner problem, unit 1 from 16 June, unit 4 from 24 June to 13 July).
- Idle stations are not counted as out: Periyar and Sholayar on 1 April 2025
  and the Bhavani barrages on 9 July 2025 generated nothing with no capacity
  under outage.
