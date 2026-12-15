[Model guide](README.md) › **2 Balancing areas and demand**

# Balancing areas and demand

Demand and generation sit in different places. Chennai South and Coimbatore
have the most demand, while the generation is concentrated in Tirunelveli
(wind, solar, coal and nuclear), on the coast north of Chennai and at Neyveli
in Villupuram (coal). Each area's demand is the statewide hourly demand times
the area's share of the state's electricity consumption, so all areas have
the statewide shape.

## Balancing areas

Tamil Nadu is split into nine balancing areas, each one electrical bus.
`data/model_inputs/Balancing_areas.txt` maps the 38 districts to the areas.

| Area | Districts | Area (km²) | Demand (TWh) | Share | Peak (MW) | Installed (MW) |
|---|---|---:|---:|---:|---:|---:|
| Chennai North | Chennai, Tiruvallur | 3,570 | 16.56 | 12.6% | 2,519 | 5,142 |
| Chennai South | Chengalpattu, Kancheepuram | 4,670 | 21.17 | 16.1% | 3,221 | 733 |
| Coimbatore | The Nilgiris, Coimbatore, Tiruppur | 12,230 | 19.67 | 15.0% | 2,993 | 5,889 |
| Erode | Salem, Namakkal, Erode | 14,450 | 15.78 | 12.0% | 2,400 | 2,535 |
| Madurai | Dindigul, Theni, Madurai, Sivagangai, Ramanathapuram | 20,740 | 11.61 | 8.8% | 1,766 | 5,861 |
| Tirunelveli | Virudhunagar, Tenkasi, Tirunelveli, Thoothukudi, Kanniyakumari | 17,210 | 11.46 | 8.7% | 1,743 | 18,911 |
| Trichy | Ariyalur, Perambalur, Tiruchirappalli, Thanjavur, Thiruvarur, Mayiladuthurai, Nagapattinam, Pudukkottai, Karur | 23,790 | 13.92 | 10.6% | 2,118 | 2,918 |
| Vellore | Ranipet, Vellore, Tirupathur, Krishnagiri, Dharmapuri | 15,830 | 11.74 | 8.9% | 1,786 | 512 |
| Villupuram | Tiruvannamalai, Viluppuram, Kallakurichi, Cuddalore | 17,190 | 9.48 | 7.2% | 1,442 | 5,723 |
| **Tamil Nadu** | 38 districts | 129,680 | 131.38 | 100% | 19,987 | 48,224 |

Demand and peaks are those of the model's synthetic area series
([Demand](#demand)); every area peaks in the state's peak hour.
Installed capacity is by physical rating (`model/capacity_by_balancing_area.csv`).

![Map of annual demand and peak by balancing area](figures/demand_by_area_map.png)

*Annual energy and peak of each area's demand. Every area peaks in the same
hour as the state.*

The area shapes in `data/source/TamilNadu_9BAs.gpkg` were digitised from
Figure 2 of NREL's *Pathways for Tamil Nadu's Electric Power Sector,
2020–2030* (NREL/TP-6A20-78266). They are approximate. They place the
substations of the grid workbook and of the transformer inventory in areas,
give the area centroids of the ERA5 weather in the solar correction, and draw
the maps.

Five further buses represent the neighbours: Andhra Pradesh, Karnataka,
Kerala, Puducherry and the Western Region. Twenty-five water buses carry the
hydraulics of reservoirs and cascades ([Hydro](technologies/hydro.md#hydro)).

## Demand

The statewide input is `data/build_template/loads-p_set.csv`: 8,760 rows, one
`Tamil_Nadu_demand` column in MW, with timestamps in
`data/build_template/snapshots.csv`. It is the FY2025-26 part of
`data/source/Tamilnadu_Yearly Demand Profile_2025.xlsx` and
`..._2026.xlsx`, sheet `Yearly Demand Profile`, column `Hourly Demand Met
(in MW)`, from the NITI Dashboard. The build reads the template; there is no
workbook import in `scripts/build_9ba_model.py`. Demand totals 131.3834 TWh and
peaks at 19,987.33 MW (11 July 2025, 16:00).

![Heatmap of statewide demand by day and hour](figures/demand_heatmap.png)

*Statewide demand by day (columns) and hour (rows). Demand is highest from
April to September; from November to March the nights are lower and the day
has a morning and an evening peak.*

"Demand Met" is the load the state load despatch centre sees, so it is:

- **very likely net of rooftop solar** and other output behind the meter
  ([Solar](technologies/solar.md#rooftop-solar));
- **ex-bus**: generation net of auxiliary consumption, which is why coal is
  dispatched net ([Coal](technologies/coal-and-lignite.md#availability-maintenance-and-outages)).

**Area profiles.** No hourly area data exist. Each area's load is its share
of electricity consumption times the statewide series, so the nine loads sum
to the statewide load in every hour (the build checks this) and all have the
statewide shape.

The shares come from the BEE Annual Energy Audit Report of TNPDCL for
FY2024-25, which gives billed energy for each of TNPDCL's 45 distribution
circles (`scripts/data_preparation/prepare_tnpdcl_circle_consumption.py`):

- Circle billed energy includes open-access sales (100,250 MU over the 45
  circles).
- Unmetered agricultural and hut supply, 16,500 MU, is reported for the
  state only; it is split over circles by agricultural connected load.
- Circles go to areas by district (`data/model_inputs/Balancing_areas.txt`).
  The exception is the Chennai South-1 and South-2 circles, which go to
  Chennai South by name; the district table puts all of Chennai district in
  Chennai North.
- These are shares of consumption at the meter. The report gives no input
  energy per circle, so distribution losses, probably higher in rural
  circles, are not in the shares.

| Area | Consumption FY2024-25 (GWh) | Share | Earlier projection share |
|---|---:|---:|---:|
| Chennai North | 14,714 | 12.6% | 8.5% |
| Chennai South | 18,815 | 16.1% | 10.6% |
| Coimbatore | 17,480 | 15.0% | 15.3% |
| Erode | 14,018 | 12.0% | 13.0% |
| Madurai | 10,313 | 8.8% | 9.8% |
| Tirunelveli | 10,180 | 8.7% | 8.4% |
| Trichy | 12,370 | 10.6% | 12.1% |
| Vellore | 10,434 | 8.9% | 12.1% |
| Villupuram | 8,426 | 7.2% | 10.2% |

The earlier shares, from a projection of area energy and peak
(`data/model_inputs/tamil_nadu_balancing_area_demand.xlsx`, sheet `FY2025-26
Calibration`), are still written to `model/demand_allocation.csv` as
`projection_energy_share` and `projection_peak_share`. That file also records
the shares used, each area's modelled energy and peak, and the slope and
intercept of the area series (slope = share, intercept 0).

Test results in this guide dated before 27 November 2026 used the projection
shares; the [reference run](08-results.md#the-reference-run) uses the new ones. With the new shares, four seasonal
test weeks (relaxed unit commitment) have no unserved energy and an operating
cost within 0.2% of the projection shares; the Erode–Trichy corridor, already
near its limit, is near it in 64 instead of 55 hours of the July week.

**March 2026.** In the source, March 2026 is an hour-for-hour copy of January
2026 (10,143 GWh, peak 17,359 MW). The fault is in the NITI Dashboard export
and affects every state. Grid-India's daily reports put March 2026 at
12,234 GWh, peak 20,211 MW on 6 March. As a stand-in until the real hourly
March demand is available, runs scale the nine area demands of March by one
factor, 1.2062, so the month matches 12,234 GWh (`demand.monthly_energy_gwh`,
`scripts/demand_adjustment.py`). Annual demand becomes 133.5 TWh. The shape
within the month stays January's, so the Pongal dip falls on 15–18 March
(309–341 GWh a day against a March median of 411). The scaled peak,
20,938 MW at 18:00 on 5 March, is 3.6% above the reported one and becomes the
model's annual peak. `demand.monthly_energy_gwh: {}` keeps the series as
built. Runs before 15 December 2026 used the copy unscaled, about 2 TWh too
low.

![Statewide demand by month: energy and peak](figures/demand_monthly.png)

*Monthly energy and peak of the statewide demand as built. March 2026
(hatched) repeats January; runs scale it to 12,234 GWh.*
