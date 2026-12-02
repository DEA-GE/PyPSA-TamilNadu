# NITI ICED power purchase parameter analysis, Tamil Nadu

`niti_iced_power_purchase_parameter_analysis_tn.xlsx` is an export of the
"Power Purchase Parameter Analysis" page of NITI Aayog's India Climate and
Energy Dashboard (https://iced.niti.gov.in), downloaded on 20 Nov 2026 with
Tamil Nadu selected.

- `Electricity Purchase`, `Total Cost (Weighted avg.)`: TNPDCL purchases (MU)
  and weighted average cost (INR/kWh) by source, FY2015-16 to FY2024-25.
- `Discoms`: per plant, TNPDCL's total, variable and fixed cost (INR/kWh).
  The sheet gives no year. The dashboard shows the latest year,
  FY2024-25.
- `Discoms Quantum Purchase`: per plant, TNPDCL's purchases (MU).

The `Discoms` variable costs set the energy charges of Tuticorin TPS, Mettur,
North Chennai, TAQA Neyveli (ST-CMS) and SEPC in
`data/model_inputs/coal_operating_costs.csv` (source `NITI_ICED_PPPA_FY2024_25`).
