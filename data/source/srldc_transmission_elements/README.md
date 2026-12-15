# Tamil Nadu's 400 kV inter-connecting transformers (ICTs)

The transformers from the 765 and 400 kV grid down to Tamil Nadu's 230 and
110 kV networks. They are what limit Tamil Nadu's import capability according
to Grid-India (see `../grid_india_ttc_fy2025_26`). They are the input for
modelling two voltage levels per balancing area.

| File | Content |
|---|---|
| `tn_icts_2023-05.csv` | Every 765/400, 400/230 and 400/110 kV unit in Tamil Nadu and Puducherry on 31 May 2023, as listed in the compendium |
| `tn_ict_additions_2023-06_2026-03.csv` | Units commissioned from June 2023 to March 2026, transcribed by hand, with the source table and row |
| `tn_icts_2026-03.csv` | Units on 31 March 2026, with balancing area, how the area was found, commissioning date and the basis of the MVA rating |
| `../../model_inputs/tn_ict_capacity_by_area_FY2025_26.csv` | Units and MVA per balancing area and voltage ratio, May 2023 and March 2026, with the MVA that rests on assumed ratings |
| `tn_plant_connection_levels.csv` | Generator-name patterns of the plants that connect at 400/765 kV, with the source of each and the substation (`node`); `dedicated_transformers` names the pooling stations whose transformers serve only the row's plants (see below) |
| `tn_lines_2023-05.csv` | The compendium's lines with an end in Tamil Nadu (400/765 and 230 kV; Tamil Nadu owners' rows), extracted by `prepare_tn_substation_network.py --compendium` |
| `tn_line_changes_2023-06_2026-03.csv` | Lines added and removed (LILOs) inside Tamil Nadu from June 2023 to March 2026, from the annual compendiums, transcribed by hand with table and row |
| `tn_substation_yards.csv` | For transformer substations whose 400 kV or 230 kV bus has another name in the line list (or none), the bus taken, with the evidence |
| `tn_substation_areas.csv` | Area of the few substations that the lines and transformers leave between two areas |
| `tn_substations.csv` | Every Tamil Nadu substation of the line list with its balancing area and how it was found |
| `tn_substation_keys.csv` | Per substation: position (OpenStreetMap) and the 110 kV substations, wind turbines and solar MW nearest to it, for the shift keys of `prepare_grid_equivalent.py` |

## Sources

- **Base list:** SRLDC, *Compendium of Southern Region Transmission Elements
  2023* (31 May 2023), section "Inter-Connecting Transformer Details".
  Julius Meier passed it on as `SR_elements_2023_2.pdf`. SRLDC classifies it
  as internal and issues it on request, so the PDF is not in the repository;
  only the extracted Tamil Nadu rows are.
- **Additions:** SRLDC annual compendiums 2023-24 (Table 32), 2024-25 (Table
  63) and 2025-26 (Table 56), "Commissioning of New ICTs / GTs / STs".
  Generator, station and renewable-pooling (230/33 kV) transformers are left
  out.

To rebuild (the first form re-extracts the base from the PDF):

```text
uv run --no-project --with pypdf --with pandas python scripts/data_preparation/prepare_tn_ict_inventory.py --compendium <SR_elements_2023 pdf>
python scripts/data_preparation/prepare_tn_ict_inventory.py
```

## Method

- **Replacements:** a unit whose substation and ICT number are already in the
  base replaces the earlier unit. Trichy ICT-2 went from 315 to 500 MVA, and
  Salem ICT-4 and Sriperumbudur ICT-1 were replaced. A replacement must keep
  the voltage ratio.
- **Assumed ratings:** the 2024-25 table gives no MVA. New units are set to
  the size of the other Tamil Nadu units added in 2023-26: 400/230 kV 500 MVA,
  400/110 kV 200 MVA, 765/400 kV 1,500 MVA. Replacements keep the previous
  rating. These units are marked in `mva_basis`. They total 1,500 MVA at
  400/230 kV, 600 MVA at 400/110 kV and 4,500 MVA at 765/400 kV.
- **Areas** (see `SUBSTATION_AREAS` in the script):
  - `corridors`: where the grid workbook's circuits reach the substation, its
    area is the only one shared by all the corridors those circuits belong to.
    The workbook's `ba_from`/`ba_to` columns are the corridor's two areas, not
    the area of each circuit end.
  - `OSM`: otherwise the substation's location in OpenStreetMap (Julius
    Meier's Overpass export, 13 October 2026), placed in the balancing-area
    polygons.
  - `district`: where neither applies, the district-to-area table.
  - Sholinganallur is in Chennai district but goes to Chennai South, because
    the workbook puts its 230 kV substation (KITZ) there.
- **Check:** for the five 400/230 kV groups that Grid-India names as limiting
  in December 2025 (Salem, Pugalur, Kalivandapattu, NNTPP, NLC Stage 2), the
  inventory gives the declared unit sizes. `tests/test_prepare_tn_ict_inventory.py`
  checks this.

## Result, 31 March 2026 (MVA)

| Area | 400/230 kV | 400/110 kV | 765/400 kV |
|---|---|---|---|
| Chennai North | 3,835 | 1,600 | 3,000 |
| Chennai South | 3,835 | 1,000 | – |
| Coimbatore | 6,095 | 1,000 | – |
| Erode | 1,760 | 600 | – |
| Madurai | 2,890 | 1,200 | – |
| Tirunelveli | 7,150 | 1,400 | 3,000 |
| Trichy | 3,075 | 200 | – |
| Vellore | 2,705 | 400 | 3,000 |
| Villupuram | 1,500 | – | 3,000 |
| **Tamil Nadu** | **32,845** | **7,400** | **12,000** |

Puducherry has 1,130 MVA at 400/230 kV.

Some 400/230 kV units sit at power-station switchyards: NLC Stage 2, NNTPP,
Kudankulam, NTPL and Mettur Stage 3. In Villupuram these are the area's only
400/230 kV units.

## Connection levels of wind and solar plants

Checked on 7 December 2026 against the element compendium's line list
(31 May 2023), the new units, transformers and lines in the annual
compendiums 2023-24 (Tables 31–34), 2024-25 (Tables 62–65) and 2025-26
(Tables 55–58), and the 2025-26 list of interstate wind and solar plants
(Table 51):

- **Interstate pooling stations.** Every 230 kV line at Tuticorin-II GIS
  (`TTGS`) goes to a wind or solar plant: BETAM, GIREL, GRT, MYTRAH, NTPC,
  ORANGE and JSW (Savalperi and Vilathikulam pooling substations). The
  station's only other lines are four 400 kV circuits to Tuticorin PS. Karur
  PS (Karur Transmission Ltd, October 2023) has 400 kV lines into Pugalur and
  Pugalur HVDC, and 230 kV lines only to JSW Dharapuram, TP Vardhaman and
  SPRNG Akshaya Urja. Their 400/230 kV transformers (TTGS 5×500 MVA, Karur PS
  2×500 MVA) carry only these plants' output, so the two rows for the
  interstate plants (`ists_re_plant__tuticorin_*`, `ists_re_plant__karur_*`)
  move them to 400 kV and take the transformers out of the area branch.
- **Pugalur.** The plant line SPRING-PGLR ends at Paramathy, a state 230 kV
  substation with lines to Kurkathi, Pugalur and Valayapatty, so PGLR_SREPL
  (300 MW) stays at 230 kV. Sprng Akshaya Urja (PGLR_SAUPL_W) is accounted
  under Pugalur but connects at 230 kV Karur PS (2025-26 Table 55), so it
  moves with the Karur plants.
- **State-connected plants.** The large ones at state 400 kV substations use
  the 230 kV bays: Adani's Kamuthi plants (AGETL, KSPL) at Kamuthi, NLC
  solar, Nellai Renew and CSES at Kanarpatti, NLC Refex and ReNew at
  Thenampatty, and Regen at Anaikadavu. Each of these 230 kV buses also has
  state 230 kV lines (Kamuthi–Tiruchuli and Kavanur, Kanarpatti–Vagaikulam,
  Thenampatty–TTPS Auto, Anaikadavu–Periyapatti and Othakalmandapam), so these
  plants stay at 230 kV. No wind or solar plant in the compendiums connects
  at 400 kV in Tamil Nadu.

## Substation network

`scripts/data_preparation/prepare_tn_substation_network.py` builds Tamil
Nadu's 400/765 and 230 kV grid substation by substation
(`data/model_inputs/tn_substation_branches_FY2025_26.csv`), for the
reactances of `scripts/data_preparation/prepare_grid_equivalent.py`:

```text
uv run --no-project --with pymupdf --with pandas --with openpyxl python scripts/data_preparation/prepare_tn_substation_network.py --compendium <SR_elements_2023 pdf>
python scripts/data_preparation/prepare_tn_substation_network.py
```

- **Lines:** all 2,018 rows of the compendium's line table parse; the 156
  rows that the grid workbook cites match it in ends, voltage and length.
  Rows of Tamil Nadu owners (TANTRANSCO, POWERGRID, the plants) from a Tamil
  Nadu substation are followed; names repeat across states (RENEW, SUZLON),
  so other owners' rows are not. Lines between areas and to other states are
  the workbook's circuits, which already carry the changes to March 2026.
- **Changes since May 2023:** 25 rows: the LILOs at Karur PS, Ariyalur,
  Ottapidaram, Virudhunagar and Ennore SEZ, the 765 kV North Chennai PS-NCTPS
  stage III and the Udangudi lines. New 230 kV lines are not itemised in
  these sources, so the 230 kV network is that of May 2023.
- **Impedances:** from conductor and length with the compendium's
  per-kilometre values (page 110), as in the workbook; they reproduce the
  workbook's reactance for 152 of its 153 compendium circuits (the other mixes
  overhead line and cable). Underground cables (Chennai) take a typical
  0.11 ohm/km; links listed with 0 km take 1 km.
- **Areas:** lines inside an area and the two buses of each transformer
  substation join substations into groups of one area; each group takes the
  area that its transformer inventory entries and workbook circuits allow.
  Three substations need a hint (`tn_substation_areas.csv`).
- **Result:** 232 substations, 254 buses (197 at 230 kV, 52 at 400 kV,
  5 at 765 kV), 492 circuits and 128 transformer units. Left out: the
  Tuticorin-II GIS collection bus and its plants, whose transformers serve
  only them.
