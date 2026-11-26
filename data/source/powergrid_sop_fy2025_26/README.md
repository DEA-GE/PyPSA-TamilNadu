# POWERGRID Southern Region-II outage statements, April-September 2025

POWERGRID's monthly *Standard of Performance* statements for its Southern
Region-II transmission elements (Tamil Nadu, Karnataka, Kerala, Puducherry),
filed with CERC: one row per outage with element, outage code, outage and
restoration date and time, duration, attribution and the reason.

| File | Content |
|---|---|
| `pdf/` | The monthly PDFs (gitignored; fetch them with `--download`) |
| `powergrid_sr2_outages_fy2025_26.csv` | Every outage row, with its category (planned, forced, regulation) |
| `powergrid_sr2_elements_fy2025_26.csv` | Every element listed, with the months it appears in |

Source URLs: `https://apps.powergrid.in/cerc/docs/sop/Southern%20Region%20II/OCT2025/SR2_<month>_25.pdf`
(`SR2_Apr_25`, `SR2_May_25`, `SR2_Jun_25`, `SR2_July_25`, `SR2_Aug_25`,
`SR2_Sept_25`). October 2025-March 2026 (folder `APR2026`) was not published on
26 November 2026.

```text
uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_powergrid_outages.py --download
python scripts/data_preparation/prepare_transmission_outages.py
```

The codes and the categories are explained in
`scripts/data_preparation/prepare_powergrid_outages.py`.
