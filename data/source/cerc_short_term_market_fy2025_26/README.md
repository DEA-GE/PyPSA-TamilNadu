# Electricity prices besides the IEX day-ahead market — FY2025–26

The model's marginal prices have so far been compared with IEX prices only
(`../iex_dam_fy2025_26`: day-ahead, green day-ahead and real-time, Tamil Nadu
bid area, hourly). This folder adds other observed prices of electricity bought
and sold in or around Tamil Nadu.

| File | Content |
|---|---|
| `cerc_short_term_market_monthly_fy2025_26.csv` | One row per month, April 2025 to March 2026, from CERC's monthly short-term market reports (below) |
| `manifest.csv` | The twelve CERC workbooks used: URL, SHA-256, size, date retrieved |

## CERC monthly short-term market reports

CERC's Market Monitoring Cell publishes a monthly "Report on Short-term
Transactions of Electricity in India", with an Excel version
([2025](https://www.cercind.gov.in/report_MM-2025.html),
[2026](https://www.cercind.gov.in/report_MM-2026.html)). The workbooks were
downloaded on 7 December 2026 and are not kept. To rebuild, save them as
`YYYY-MM.xlsx` in a folder and run:

```text
python scripts/data_preparation/prepare_cerc_short_term_market.py --import-from <folder>
```

Columns (prices in INR/MWh, volumes in GWh):

| Column | Meaning | Table |
|---|---|---|
| `trader_weighted` | Sale price of electricity sold through trading licensees (bilateral), weighted average, all India | 3 |
| `trader_rtc`, `trader_peak`, `trader_off_peak` | The same for round-the-clock, peak and off-peak contracts ("other than peak" from November 2025) | 4 |
| `iex_dam`, `iex_gdam`, `iex_rtm`, `iex_tam` | IEX weighted average price: day-ahead, green day-ahead, real-time and term-ahead markets | 5, 6, 8, 10 |
| `dsm_mean`, `dsm_max` | All-India deviation settlement (DSM) charges: mean and maximum of the daily averages | 42 |
| `tn_bilateral_sale_gwh`, `tn_bilateral_purchase_gwh` | Tamil Nadu's short-term bilateral sales and purchases (traders, power exchange term-ahead, direct) | 41 |
| `tn_exchange_sale_gwh`, `tn_exchange_purchase_gwh` | Tamil Nadu's sales and purchases on the power exchanges (day-ahead, green, high-price and real-time) | 41 |
| `tn_net_purchase_gwh` | Tamil Nadu's net short-term purchase | 41 |

What they show for FY2025–26:

- **Peak contracts cost 8,100–9,800 INR/MWh in every month**, against
  4,600–6,400 round the clock and 2,900–4,400 for the IEX day-ahead monthly
  average. The peak premium over round the clock is 2,500–4,200 INR/MWh.
- **Tamil Nadu bought 5.7 TWh through short-term bilateral contracts** (109–796
  GWh a month, most in July and November–December) and 5.5 TWh on the
  exchanges, and sold 7.2 TWh on the exchanges, most in the solar months
  (May–June, February–March).
- **DSM charges** average 3,300–5,900 INR/MWh a month. Under the DSM
  Regulations 2024 their normal rate is set from exchange and ancillary-service
  prices, so they are not an independent signal.

`trader_peak` is also the price of the evening bilateral imports when
`exchange_trading.bilateral: dispatchable`
([Imports and exports](../../../docs/05-imports-and-exports.md#bilateral-purchases-optional)).

Limits: the trader and exchange prices are all-India; only the volumes are
Tamil Nadu's own. The bid areas rarely separate in FY2025–26 (see
`../iex_dam_fy2025_26/README.md`), so all-India exchange prices are close to
Tamil Nadu's.

## Tamil Nadu's own purchase prices (secondary sources)

These are not in a data file: they come from orders and press reports, and
cover parts of the year.

- **Short-term contracts for summer 2025.** TNERC approved TNPDCL's short-term
  procurement for 1 February–31 May 2025 (round the clock and peak hours,
  through the Ministry of Power's DEEP portal), with quantities split into
  00:00–18:00 and 18:00–24:00 blocks, for example 1,200 MW by day and 2,340 MW
  in the evening for April 2025. The discovered prices were about 5.60–12.00
  INR/kWh (a MERC order quoting TANGEDCO's procurement). Press reports put the
  evening rates at 8–10 INR/kWh and one April 2025 peak contract at
  9.29–20 INR/kWh. Sources: TNERC orders M.P. No. 50 and 53 of 2025 (not
  reachable from here); [MERC order in Case 04 of 2025](https://merc.gov.in/wp-content/uploads/2025/02/Final-Order_-Case-No-04-of-2025-IA-5-of-2025.pdf);
  [DT Next](https://www.dtnext.in/news/tamilnadu/thermal-projects-delayed-tn-to-spend-as-much-as-rs-20-per-unit-to-buy-high-cost-electricity).
- **Evening exchange purchases in 2024–25** ranged from 2.92 to 10.28 INR/kWh
  (TNERC order quoted by [DT Next](https://www.dtnext.in/news/tamilnadu/tnerc-okays-medium-term-power-purchase-bid-for-1000-mw-generator-855830)).
- **Energy Department white paper (25 June 2026)**, page 7, gives the average
  rate of each source at the 2026 peak day (21,307 MW met): central stations
  4.91 INR/kWh, long-term open access 5.22, medium-term 5.42, short-term open
  access 6.76, exchange purchases 8.91, IPPs 5.62, wind 2.92, solar 6.11.
  Page 8: in a summer month Tamil Nadu bought 2,483 GWh on the exchanges at
  8.91 INR/kWh and 254 GWh by short-term open access at 6.49. These are 2026
  figures, after the model year.
  [White paper (Tamil and English)](https://images.assettype.com/dailythanthi/2026-06-25/qnpzipah/Energy_Department_White_Paper___25_06_2026.pdf).

## Not used

- **MERIT portal** (meritindia.in, Ministry of Power and Grid-India): daily
  state-wise marginal variable cost of the costliest scheduled generator,
  uploaded by each SLDC. It would be the closest observed counterpart of the
  model's marginal price, but it could not be reached from here.
- **TNERC orders** (tnerc.tn.gov.in): not reachable from here; the figures
  above are quoted from other documents.
