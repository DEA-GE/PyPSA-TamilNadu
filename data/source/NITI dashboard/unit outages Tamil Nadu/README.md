# NITI Dashboard unit outages, Tamil Nadu coal and nuclear, 2019–2026

Two India Climate & Energy Dashboard (https://iced.niti.gov.in) exports of
Tamil Nadu thermal unit outages, supplied by the project team on 2026-11-20:

- `Electricity_Planned_Outage_1795169249625_coal.xlsx`: planned outages.
  Reasons: annual maintenance, annual maintenance (boiler overhaul), boiler
  inspection / re-certification, capital maintenance, other planned
  maintenance works, financial problem.
- `Electricity_Forced_Outage1795168629170_Coal.xlsx`: forced outages.
  Reasons: technical reason, technical grid, raw water unavailability, coal
  and other fuel shortage, natural disaster, pollution problem, no fuel supply
  agreement, no power purchase agreement, other commercial reasons, reserve
  shutdown / low schedule, no demand from distribution / reserve shutdown.

Each workbook has a wide sheet (one row per reason, one column per day, MU
lost) and a table sheet (`Plant Outage Table data`, `Generation Loss Table
data`) with one row per unit, day and reason: plant, unit, reason, date
(`Duration`), the share of the day the unit was out (`… Outage Days`),
generation lost in MU (= capacity × 24 h × share) and unit capacity in MW. The
data run from January 2019 to 1 November 2026. The coal planned-outage export
also contains three nuclear units (Kudankulam 1–2, MAPS 2); the forced-outage
export contains some hydro units in earlier years.

The data are CEA's daily outage reports (Daily Generation Report Sub-report
10, https://npp.gov.in/public-reports/cea/daily/dgr/), compiled by unit and
day. For 15 July 2025 the units, kinds and reasons match Sub-report 10 exactly,
and the share of the first day of an outage gives its start time (ITPCL unit 2
capital maintenance, 1 August 2025: share 0.93, i.e. from 01:40; CEA: 01:36).
2 June 2025 is missing for Tuticorin (P) TPP. Partial deratings of running
units are not included.

Two more exports of the same layout cover the nuclear units (Kudankulam 1-2,
MAPS 1-2), supplied on 2026-11-20:

- `Electricity_Planned_Outage_1795169216511_Nuclear.xlsx`: planned outages
  (annual maintenance, other planned maintenance works).
- `Electricity_Forced_Outage1795168494288_nuclear.xlsx`: forced outages
  (technical reason, reserve shutdown / low schedule). MAPS 1 is out on every
  day of FY2025-26.

`scripts/prepare_coal_outages.py` turns the FY2025-26 rows into
`data/model_inputs/coal_unit_outages_FY2025_26.csv` and
`data/model_inputs/nuclear_unit_outages_FY2025_26.csv`, used by
`scripts/generator_outages.py`.

A fifth export covers Tamil Nadu's hydro units, supplied on 2026-12-03:

- `Electricity_Forced_Outage1796295533961_hydro.xlsx`: forced outages of 48
  hydro units (1,461 MW), 4 July 2017 to 30 July 2019 only; NITI has no later
  hydro outages. Reasons: technical reason (on average 129 MW out, 8.8% of
  the capacity), reserve shutdown / low schedule (51 MW), no demand from
  distribution / reserve shutdown (36 MW), raw water unavailability (4 MW),
  technical grid. Outages are heavy-tailed: half last one day, a few units
  were out for more than a year (Aliyar, Kundah IV unit 12, Bhavani Kattalai
  Barrage III). Kadamparai is not in the export.

It is kept for reference. The model's hydro outages for FY2025-26 come from
CEA's Daily Generation Report Sub-report 2 instead
(`data/source/cea_dgr_fy2025_26/`).
