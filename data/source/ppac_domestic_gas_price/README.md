# Domestic (APM) natural gas price, FY2023-24 and FY2025-26

Tamil Nadu's gas stations (Valuthur, Kuttalam, Thirumakottai) burn domestic
gas from ONGC's Cauvery basin fields, supplied by GAIL at the administered
(APM) price. Since 8 April 2023 (MoPNG notification L-12015/1/2022-GP-II of
7 April 2023) the domestic gas price is 10% of the monthly Indian crude basket
price, and gas from ONGC/OIL nomination fields (APM gas) is capped at a
ceiling: US$6.50/MMBtu (GCV) in FY2023-24 and FY2024-25, US$6.75 in FY2025-26.
The Petroleum Planning & Analysis Cell (PPAC) notifies both every month
(https://ppac.gov.in/natural-gas/gas-price).

`apm_gas_price_fy2023_24_fy2025_26.csv`, one row per month:

| Column | Content |
|---|---|
| `domestic_price_usd_per_mmbtu` | The formula price notified by PPAC (empty where the notice is a scan that was not read) |
| `apm_ceiling_usd_per_mmbtu` | The APM ceiling |
| `apm_price_usd_per_mmbtu` | The APM price: the formula price, capped at the ceiling |
| `inr_per_usd` | FRED series EXINUS (monthly average of daily noon buying rates), https://fred.stlouisfed.org/data/EXINUS |
| `apm_price_inr_per_mmbtu` | APM price × exchange rate |
| `price_source` | Where the month's price comes from |

The notices are in `pdf/` (gitignored). The January–March 2026 notices are
scans; their prices (US$6.25, 6.21 and 6.81) are from FIPI's Policy & Economic
Reports of January–March 2026, which quote PPAC. In FY2023-24 the formula
price was US$7.48–9.12 in every month read, so the APM price was at the
ceiling all year.

| | APM price (US$/MMBtu) | INR per US$ | APM price (INR/MMBtu) |
|---|---|---|---|
| FY2023-24 | 6.50 | 82.78 | 538.1 |
| FY2025-26 | 6.60 | 88.37 | 582.7 |

The FY2025-26 APM gas cost in rupees is 8.3% higher than in FY2023-24. The
gas stations' energy charges in `data/model_inputs/plant_operating_costs.csv`
are TNERC's FY2023-24 approved charges scaled by this ratio.
