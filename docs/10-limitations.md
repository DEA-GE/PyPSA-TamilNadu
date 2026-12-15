[Model guide](README.md) › **10 Limitations**

# Limitations

The main limitations across the model. Each chapter lists its own
([below](#limitations-by-chapter)).

- **Spatial detail.** Plant allocation is partly geographically unspecified
  (low- and medium-confidence district proxies), area demand is the
  statewide series split by FY2024-25 circle consumption without
  distribution losses, and the provisional July 2026 capacity overlay should be replaced when a
  district-level commissioning register becomes available.
- **Vintages.** Installed capacity is the July 2026 vintage, while demand,
  weather and the interstate schedule are FY2025-26.
- **Demand data.** March 2026 repeats January's demand in the source. Runs
  scale it to Grid-India's monthly energy (12,234 GWh), but the hourly shape
  is still January's, and the scaled peak is 3.6% above the reported one
  ([Demand](02-areas-and-demand.md#demand)).
- **Interstate exchange.** The exchange is a fixed schedule by default, and
  20.8 TWh of REA imports cannot be attributed to a plant; the metered
  correction fixes the total, not the routes.
- **Costs.** The NLC stations and Vallur use their monthly FY2025-26
  charges, and ITPCL and Coastal Energen their PPA rates from July 2025
  (April–June is an estimate). The state stations, SEPC and TAQA use NITI
  ICED's FY2024-25 variable costs, a year before the modelled one. North
  Chennai TPS-III and the small private plants use proxies, the latter
  SEPC's FY2023-24 charge. The gas stations use TNERC's FY2023-24 true-up or
  older approvals. Diesel and the run-of-river and Suruliyar hydro units use
  placeholders ([Coal and lignite](technologies/coal-and-lignite.md#marginal-costs),
  [Oil and gas](technologies/nuclear-gas-diesel-bio.md#oil-and-gas)).
- **Foresight.** Every solve knows its inputs (demand, weather, outages) in
  advance.
- **Grid.** Linearised AC power flow without reactive power, approximate
  ratings and losses, and one bus (or two) per area. No fault, contingency or
  short-circuit representation is included; coal and nuclear outages and,
  with `outages.grid`, transmission outages are the only equipment
  unavailability, and only with `outages.enabled`.
- **Problem size.** The full-year mixed-integer problem is large; use a
  shorter horizon or the rolling mode for unit-commitment runs unless a
  full-year solve is intentional.

## Limitations by chapter

- [Demand](02-areas-and-demand.md#demand): no hourly area data, shares without
  distribution losses, March 2026.
- [Coal and lignite](technologies/coal-and-lignite.md#limitations)
- [Solar](technologies/solar.md#limitations), in full in the
  [methodology](solar-availability-methodology.md#6-limitations-and-open-questions)
- [Onshore wind](technologies/wind.md#limitations)
- [Transmission grid](04-transmission-grid.md#limitations)
- [Releasing the energy targets](06-calibration.md#releasing-the-energy-targets)
