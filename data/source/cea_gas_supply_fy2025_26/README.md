# CEA monthly gas supply to gas-based power stations, FY2025-26

The Central Electricity Authority's Fuel Management Division publishes a
monthly "report on fuel supply/consumption for gas based power stations in the
country" on the National Power Portal:

    https://npp.gov.in/public-reports/cea/monthly/fuel/<YYYY>/<MON>/monthlyGasSupply-<YYYY>-<Mon>.pdf

Each station has its installed capacity, tentative generation (MU), the
domestic gas allotted (APM/non-APM, KG-D6) and long-term RLNG contracted, and
the gas consumed (domestic, RLNG long-term and spot), all in MMSCMD (million
standard cubic metres per day, monthly average).

`tn_gas_supply_fy2025_26.csv` holds Tamil Nadu's rows for the seven months
published at that address (July and October 2025–March 2026; April–June,
August and September 2025 return "not found"): `capacity_mw`,
`generation_mu`, `domestic_gas_allotted_mmscmd`,
`domestic_gas_consumed_mmscmd`, `rlng_consumed_mmscmd`,
`gas_consumed_mmscmd`, `days`, `gas_mmscm` (consumed × days),
`scm_per_kwh_gross` (gas per kWh generated) and
`supply_share_of_allocation`. The reports are in `pdf/` (gitignored).

## Findings

- All Tamil Nadu gas stations are on GAIL's isolated Cauvery basin network
  ("I"), not the national grid, and burn only domestic (APM) gas; no RLNG.
- Supply is below allocation. Valuthur (allotted 0.89 MMSCMD) received
  0.36–0.54 MMSCMD, 51% of its allocation over the seven months; Kuttalam
  (0.45) received 0.33–0.40, 84%. Thirumakottai (0.45) and Pillaiperumalnallur
  (1.50) received none and did not generate.
- Gas per kWh: Valuthur 0.264 SCM/kWh (0.223–0.340 by month), a gross heat
  rate of 2,564 kcal/kWh at TNERC's GCV of 9,719 kcal/SCM; Kuttalam 0.205
  SCM/kWh (0.199–0.215), 2,135 kcal/kWh at 10,417 kcal/SCM. TNERC's normative
  heat rate is 1,850 kcal/kWh for both: Valuthur burns 39% and Kuttalam 15%
  more gas per kWh, as stations running part-loaded on short gas supply.
- The monthly generation agrees with the sum of CEA's daily reports
  (`data/model_inputs/tn_hydro_gas_station_outages_FY2025_26.csv`) within
  1 MU.
