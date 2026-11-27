# SRLDC System Operation Reports — transmission outages, FY2025–26

The monthly *System Operation Report* of Grid-India's Southern Regional Load
Despatch Centre (file name `SR Monthly Grid Report_<Month><Year>.pdf`). Its
tables "Major Transmission Element Outages (Lines & ICTs)", planned and forced,
list every outage of the month in the Southern Region for every owner
(POWERGRID, TANTRANSCO, the other state utilities, generators). Each outage
has the element, owner, voltage, type, outage and revival date and time, and
the reason.

| File | Content |
|---|---|
| `pdf/sor_<YYYY-MM>.pdf` | The twelve monthly reports, April 2025–March 2026 (gitignored, about 110 MB) |
| `srldc_transmission_outages_fy2025_26.csv` | One row per element and outage start: `element`, `element_type` (line, ict, fsc, hvdc), `voltage_kv`, `owner`, `table` (planned/forced), `category` (planned, forced, regulation), `start`, `end` (empty when no report gives the revival), `status`, `report_months` (the reports that list it), `reason` |

## Source

The user downloaded the reports from the Grid-India website on 27 November
2026 (`System Operation Report.zip`). The site is only reachable from an
Indian location. To rebuild (pypdf is not in `requirements.txt`):

```text
uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_srldc_outages.py --import-from "<folder or zip>"
```

## Notes

- **Outages across a month end** appear twice: in the month they began
  without a revival, and in the month of their revival with it. Outages that
  began before April 2025 appear in the month of their revival. The CSV has
  one row per element and start.
- **Regulation:** elements switched off on SRLDC's instruction for voltage or
  power regulation ("H/T ON VOLTAGE REGULATION") are `regulation` in either
  table. The model ignores them.
- **Parsing:** the tables are read with pypdf's layout mode. Where the text
  puts columns out of order, the first pairing of dates and times in which
  the revival follows the outage is taken. 98 of 10,830 outages have no
  revival in any report. See `prepare_transmission_outages.py` for how the
  model ends them.
- **Thin months:** the April 2025 and March 2026 reports list fewer outages
  than the others (51 TANTRANSCO rows in March against 90–130 in other
  months).
- **Not parsed:** the reports also hold generating-unit outages, state
  generation and drawal, demand, frequency, reservoir levels and grid
  disturbances.
- The daily SRLDC forced-outage reports (`forcedtloutage`) were checked:
  93% of their events are in these monthly tables, with revival times.
