# SRLDC quarterly reports — transformer N-1 violations, FY2025–26

Grid-India's Southern Regional Load Despatch Centre publishes a quarterly
report (`qtr0<q>2526.pdf`). Section 6(e)(ii), "ICT constraints", lists each
400/220 and 400/230 kV substation whose transformers were loaded beyond their
N-1 secure limit: the load was such that losing one transformer would
overload the others. For each month of the quarter it gives the share of the
time N-1 was violated. A substation that is not listed had no violation in
that quarter, or under 1% of the time.

| File | Content |
|---|---|
| `pdf/quarterly_2025q<q>.pdf` | The four reports, Q1 (April–June 2025) to Q4 (January–March 2026) (gitignored) |
| `ict_n_minus_1_violations_fy2025_26.csv` | One row per substation and month: `quarter`, `substation`, `kv`, `configuration` (units and MVA), `month`, `violated_pct`, and, for Tamil Nadu and Puducherry, the ICT inventory substation (`bus`) and model `area` |

## Source

The user downloaded the reports from the Grid-India website on 27 November
2026 (`Quarterly Report.zip`). To rebuild (pypdf is not in
`requirements.txt`):

```text
uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_srldc_ict_constraints.py --import-from "<folder or zip>"
```

## Tamil Nadu, % of time N-1 violated

| Substation (area) | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | Jan | Feb | Mar |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| NNTPS 2×500 MVA (Villupuram) | 77 | 35 | 31 | 50 | 4 | 18 | 6 | 12 | 14 | 16 | 29 | 52 |
| NLC TS-II 2×250 MVA (Villupuram) | 43 | 41 | 4 | 37 | 21 | 2 | 4 | 1 | 0 | 0 | 4 | 2 |
| Udumalpet 3×315 MVA (Coimbatore) | 1 | 0 | 1 | 1 | 1 | 1 | 0 | 1 | 3 | 4 | 11 | 12 |
| Salem 2×315 + 500 MVA (Erode) | 0 | 23 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 0 |
| Kalivandapattu 2×315 + 500 MVA (Chennai South) | 2 | 4 | 4 | 13 | 2 | 2 | 1 | 0 | 0 | 0 | 0 | 1 |
| Arasur 2×315 + 2×500 MVA (Coimbatore) | 1 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 2 | 6 |
| Pugalur 2×315 + 500 MVA (Trichy) | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 2 |

Thiruvalam (June), Karamadai and Kudankulam (March) have 1% each.

## Other content not parsed

The reports also list heavily loaded 230 kV lines by area, which match the
intra-area limits found in the grid assessment: Chennai (Kalivandapattu–
Siruseri, Alamathy–Tiruverkadu), Neyveli (NNTPP–NLC TNEB, NLC TS-II–
Kadalangudi, NLC TS-II–Karaikal), Coimbatore, Tuticorin/Madurai and Hosur.
They also list newly commissioned lines, transformers and units, the same as
the Annual Compendium already used for the ICT inventory, and grid
disturbances.

### Tuticorin and Madurai area 230 kV lines (read from the plots, not parsed)

Section 6, "Tamil Nadu 230kV System in Tuticorin and Madurai area", peak
demand scenario, lists these heavily loaded lines. Each has a monthly
loading-duration plot with its N-1 limit and the share of time above it;
the values below were read off the plots.

| Line | Quarters listed | Above N-1 limit (% of time) |
|---|---|---|
| 230 kV Karaikudi–Pudukottai S/C (N-1 limit 210 MW) | Q1–Q3 | Apr 0, May 1, Jun 3, Jul 4, Aug 3, Sep 1, Oct 1, Nov 0, Dec 0 |
| 230 kV Pugulur–Kurukathy S/C (210 MW) | Q1–Q4 | Apr 5, May 2, Jun 1, Jul 0, Aug 1, Sep 1, Oct 3, Nov 1, Dec 13, Jan 18, Feb 33, Mar 34 |
| 220 kV KKNPP–TTPS S/C (210 MW) | Q1–Q4 | Jan 3, Feb 13, Mar 29 (earlier quarters not read) |
| 230 kV Pugulur_PG–Pugulur_TN D/C, Alundur–Trichy_TN D/C, Madurai_TN–Samayanallur S/C, Karaikudi_PG–Karaikudi_TN D/C | Q1–Q4 | plots not read |
| 230 kV Udayathoor–Tirunelveli S/C | Q1, Q2, Q4 | plots not read |
| 230 kV Pugulur–Puthansanthai S/C | Q1, Q2 | plots not read |
| 230 kV Pugulur–Valayapatty S/C, Valayapatty–Alandur S/C | Q3, Q4 (Valayapatty–Alandur), Q2 and Q4 (Pugulur–Valayapatty) | plots not read |

Karaikudi–Pudukottai is one of the five circuits of the model's
Madurai–Trichy 230 kV corridor; the comparison with the model is in
docs/04-transmission-grid.md.
