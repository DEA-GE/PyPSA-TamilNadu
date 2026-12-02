[Model guide](README.md) › **3 Generation fleet**

# Generation fleet

The model has 48,224 MW of generating capacity, the fleet as of 31 July 2026.
This chapter gives the capacity by technology and area, how plants are placed
in areas, and the costs and penalties of the optimisation. Each technology has
its own chapter with its assets, assumptions and sources
([list](#technology-chapters)).

## Installed capacity

| Technology | Installed (MW) | Share | Model components |
|---|---:|---:|---|
| [Coal and lignite](technologies/coal-and-lignite.md) | 15,032.5 | 31.2% | 49 committable units (11,994 MW for Tamil Nadu) and 11 fixed export reservations |
| [Solar](technologies/solar.md) | 14,045.6 | 29.1% | 79 generators, including 1,635.8 MW of rooftop |
| [Onshore wind](technologies/wind.md#onshore-wind) | 12,299.5 | 25.5% | 27 generators |
| [Nuclear](technologies/nuclear-gas-diesel-bio.md#nuclear) | 2,440.0 | 5.1% | 7 generators, 3 of them export reservations |
| [Hydro](technologies/hydro.md#hydro) | 2,219.2 | 4.6% | 55 turbine links (Kadamparai 400 MW included), 14 run-of-river units, 1 storage unit |
| [Bio-power](technologies/nuclear-gas-diesel-bio.md#bio-power) | 1,027.6 | 2.1% | 81 generators |
| [Oil and gas](technologies/nuclear-gas-diesel-bio.md#oil-and-gas) | 844.6 | 1.8% | 14 generators |
| [Diesel](technologies/nuclear-gas-diesel-bio.md#diesel) | 211.7 | 0.4% | 14 generators |
| [Small hydro](technologies/hydro.md#small-hydro) | 103.1 | 0.2% | 38 generators |
| **Total** | **48,223.6** | | |

Installed capacity by area (MW):

| Area | Coal | Nuclear | Oil and gas | Diesel | Bio-power | Hydro | Small hydro | Solar | Wind | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Chennai North | 4,678 | – | 120 | – | 6 | – | – | 329 | 10 | 5,142 |
| Chennai South | – | 440 | – | – | 71 | – | – | 214 | 8 | 733 |
| Coimbatore | – | – | – | – | 13 | 1,404 | 59 | 923 | 3,490 | 5,889 |
| Erode | 1,440 | – | – | – | 114 | 460 | 16 | 373 | 133 | 2,535 |
| Madurai | – | – | 186 | 106 | 105 | 203 | 3 | 4,031 | 1,227 | 5,861 |
| Tirunelveli | 4,075 | 2,000 | – | – | 111 | 152 | 17 | 6,098 | 6,458 | 18,911 |
| Trichy | – | – | 538 | – | 243 | – | – | 1,361 | 776 | 2,918 |
| Vellore | – | – | – | 106 | 46 | – | – | 164 | 196 | 512 |
| Villupuram | 4,840 | – | – | – | 320 | – | 8 | 554 | 2 | 5,723 |

![Maps of installed capacity by technology and balancing area](figures/capacity_maps.png)

*Where the fleet is. Coal stands on the coast north of Chennai, at Neyveli
(Villupuram), Mettur (Erode) and Tuticorin (Tirunelveli); nuclear at
Kudankulam (Tirunelveli) and Kalpakkam (Chennai South); wind and solar in the
south and west; hydro in the Western Ghats.*

![Installed capacity mix by balancing area](figures/capacity_mix.png)

The installed capacity is a 31 July 2026 comparison vintage. Demand and
renewable profiles remain FY2025-26, so this is a capacity-vintage overlay
rather than a historical FY2025-26 fleet snapshot.
`data/model_inputs/additional_capacity_2026_07.csv` adds 563.9895 MW to the
plant inventory: 211.70 MW diesel, 212.33 MW solar and 139.9595 MW wind.
Project evidence locates the diesel stations and 22.60 MW of the solar; the
remaining 189.73 MW solar and 139.9595 MW wind are provisional, low-confidence
district proxies. The source comparison contains a further 49.31 MW
CEA–MNRE reporting-boundary difference. It is kept as `unassigned` in that
file but excluded from the network, because neither a Tamil Nadu district nor
a technology is substantiated.

Explicitly off-grid capacity is excluded: the 75.91 MW off-grid solar category
and the 27.57 MW off-grid waste-to-energy (bio-power) category. They must not
be added back when rebuilding unless the study scope is changed deliberately.

The model's 48,223.62 MW is 47,659.63 MW from the plant inventory plus the
563.99 MW overlay. Adding the excluded 49.31 MW reporting difference and the
103.48 MW of off-grid capacity gives 48,376.41 MW, the July 2026 comparison
total of 48,380.41 MW after a reviewed −4 MW correction (Moyar 36 MW, not
40 MW). `model/capacity_reconciliation_2026_07.csv` records the arithmetic on
every rebuild.

## Plant inventory and allocation to areas

`data/source/TamilNadu_ICED_all_source_1782910007272_prayas_OSM_validated.xlsx`
is the operational plant inventory. `PlantInfo` has one record per plant unit
or aggregate: `Source` (technology), `Commissioning Group`, plant name,
cleaned district and `Capacity (MW)`. Only `operational` records enter the
build. `District Allocation` may have several rows for one source record; it
gives `Original Row`, `Allocated District`, allocation share and MW, method,
confidence and evidence URL. The other sheets document allocation checks and
evidence.

Every operational `PlantInfo` row reconciles to one or more allocation rows,
and the workbook resolves every allocation to a district, before districts are
mapped to areas. Spelling variants are normalised (for
example `Kanchipuram` to `Kancheepuram`, `Kanyakumari` to `Kanniyakumari`,
`Nilgiris` to `The Nilgiris`). Allocations to the same area are recombined
before a PyPSA component is created. Of the inventory's 47,659.63 MW,
11,841.51 MW is medium-confidence, mostly OSM-backed solar and wind, and
103.65 MW low-confidence; the July 2026 overlay adds 329.69 MW of
low-confidence proxies.

`scripts/build_unit_level_model.py` regenerates the intermediate
`data/build_template/` tables (generators, storage units, availability and
component metadata) from the workbook. The `Source` categories map to the
carriers `coal`, `oil_gas`, `nuclear`, `bio_power`, `hydro`, `small_hydro`,
`solar` and `wind`; hydro is then rebuilt from its own registry
([Hydro](technologies/hydro.md#hydro)). The template's operating and cost values are model
assumptions, not workbook fields; the build replaces them where a technology
chapter names a source.

Outputs: `model/district_capacity_allocation.csv` (district-level allocation),
`model/component_metadata.csv` (each component's bus, method, confidence and
allocation share) and `model/capacity_by_balancing_area.csv`.

## Costs and penalties

Marginal costs are station energy charges (fuel and other variable costs,
without fixed charges) from regulatory orders, in INR/MWh. They are set per
component from `data/model_inputs/coal_operating_costs.csv` and
`data/model_inputs/plant_operating_costs.csv`; each technology chapter gives
its values and sources. Wind, solar, small hydro and the hydro turbines have
no marginal cost. Fixed costs are not modelled, except the annualised cost of
the scenario technologies.

![Supply cost curve of the dispatchable fleet](figures/supply_curve.png)

*The dispatchable units for Tamil Nadu sorted by marginal cost, each bar as
wide as the unit's rating. Lignite and the central coal stations are the
cheapest; nuclear lies among the coal units; oil and gas and diesel close the
curve. Nuclear, oil and gas and bio-power follow observed energy targets by
default, so their place on the curve matters only when the targets are
released.*

Model penalties, which the results report lists apart from operating cost:

- **Unserved energy:** one generator per area at 100,000 INR/MWh, sized by
  the area's share of demand (100 GW in total). It is not installed plant.
- **Measured-storage reconciliation:** the costly inflow or outflow that
  reconciles reservoir water balances with measured storage ([Hydro](technologies/hydro.md#hydro)).
- **Spill:** 0.01 INR/MWh on non-generating reservoir releases, a tie-break
  that prefers turbine discharge.
- **Corridor flow:** 1 INR/MWh on the flow of every corridor between areas, a
  routing tie-break ([Grid](04-transmission-grid.md#corridors-between-areas)).

## Technology chapters

| Chapter | Contents |
|---|---|
| [Coal and lignite](technologies/coal-and-lignite.md) | The 49 committable units and the export reservations: costs, flexibility, start-ups, initial state, outages |
| [Nuclear, oil and gas, diesel and bio-power](technologies/nuclear-gas-diesel-bio.md) | The dispatchable plants that follow observed energy |
| [Hydro and small hydro](technologies/hydro.md) | Reservoirs, cascades, Kadamparai pumped storage, inflows and storage |
| [Solar](technologies/solar.md) | Profiles, the seasonal correction, capacity through the year, rooftop solar |
| [Wind](technologies/wind.md) | Onshore profiles and their validation, the interstate plants, offshore wind (scenario) |
| [Battery storage](technologies/storage.md) | Batteries (scenario) |
