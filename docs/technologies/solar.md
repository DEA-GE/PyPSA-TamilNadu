[Model guide](../README.md) › Technologies › **Solar**

# Solar

79 generators, 14,045.55 MW, including 1,635.8 MW of grid-connected rooftop
(one generator per area) and 212.33 MW from the July 2026 overlay; the
75.91 MW off-grid category is excluded. Tirunelveli (6,098 MW) and Madurai
(4,031 MW) hold 72% of the fleet. Observed FY2025-26 generation was
19,690.99 GWh. Solar has no marginal cost.

## Availability

Hourly availability (`p_max_pu` in `model/generators-p_max_pu.csv`) is built
in four steps; the [solar availability methodology](../solar-availability-methodology.md)
gives the method, parameters, validation and references:

1. **Profiles.** Each area's capacity factor comes from the LAVA/atlite `9BA`
   area profile (CSi panel, latitude-optimal fixed tilt, ERA5), the solar
   columns of `data/model_inputs/renewable_profiles.csv`. atlite labels each
   value at the end of its UTC hour, and model hours begin at their IST label,
   so each model hour is the mean of the two atlite hours it overlaps
   (`scripts/prepare_lava_profiles.py`, methodology §7).
2. **Seasonal correction** (`scripts/solar_seasonal_correction.py`) for
   effects atlite does not model: a physical layer of daily soiling and wind
   cooling with literature parameters, driven by ERA5 precipitation and wind
   at each area centroid, and a seasonal layer of one factor per calendar
   month (0.93 in March to 1.10 in July), the median over FY2020-21 to
   FY2024-25 of observed monthly generation against an ERA5 reconstruction of
   the profile. FY2025-26 is not used in the fit.
3. **Capacity through the year.** `p_nom` is the July 2026 fleet, but Tamil
   Nadu's grid-connected solar grew from 10,083 MW on 31 March 2025 to
   13,505 MW on 31 March 2026 (NITI Dashboard monthly installed capacity, the
   MNRE series, less off-grid). Each hour's availability is multiplied by the
   installed share of the fleet, interpolated linearly between month ends
   (`scripts/solar_capacity_trajectory.py`). The data are statewide, so the
   area distribution of the fleet is unchanged.
4. **Annual calibration.** One multiplier, 1.1863, makes the year's solar
   potential equal the NITI Dashboard's observed 19,690.99 GWh.

On FY2025-26, which no fit uses, the monthly RMSE of solar potential against
observed generation is 40 GWh, against 108 GWh with the capacity trajectory
alone and 86 GWh with the former constant fleet and fixed factor (0.9304).
The resulting capacity factor is about 0.16 in every area.
`model/solar_capacity_trajectory.csv`, `model/solar_seasonal_correction.csv`
and `model/solar_availability_calibration.csv` report each step.

![Maps of solar and onshore wind capacity factor by balancing area](../figures/renewable_cf_maps.png)

*Capacity factor of the available energy by area, on one scale with wind.
Solar is close to 16% in every area.*

![Solar availability over the day by season](../figures/solar_daily_profiles.png)

*The average day in each season, relative to the capacity installed at the
time. Midday availability is lowest in the northeast monsoon (October to
December) and highest in winter. It reaches about 70% of the installed
capacity, after the calibration factor of 1.1863.*

## Rooftop solar

Grid-connected rooftop solar is one generator per area, from the inventory
record "Tamil Nadu N.A. Rooftop (Grid Connected) 1635.8". It follows the same
profiles and scaling as the rest of the fleet, so it supplies 2,265 GWh of the
19,691 GWh solar potential (11.5%). The demand series ("Demand Met") counts
only generation the state load despatch centre sees, and rooftop systems
report to no one in real time. Whether self-consumed or exported to the
distribution network, rooftop output reaches the centre only as lower load,
so the demand is very likely already net of it and modelling it as supply
counts it twice. `rooftop_solar.include: false` (`scripts/rooftop_solar.py`)
removes the nine rooftop generators before the solve; the default keeps them,
as built. The evidence and what remains open are in the
[methodology, §6](../solar-availability-methodology.md#6-limitations-and-open-questions).

## Interstate-connected solar plants

The interstate pooling stations at Tuticorin, Karur and Pugalur also connect
solar plants. Their metered output agrees with the model's timing (hourly
correlation 0.95, best lag 0 h, diurnal centroid within 0.15 h) and its
seasonality within about ±10% (the model is relatively low in May–July and
high in October). With `ists_re_plants.enabled: true`, 398 MW of them run on
their real output ([Onshore wind](wind.md#interstate-wind-and-solar-plants-on-their-real-output-optional)).

## Limitations

See the [methodology, §6](../solar-availability-methodology.md#6-limitations-and-open-questions):
the NITI daily solar series is 22% below the monthly one used for calibration,
rooftop solar is very likely double counted, monthly capacity records lag
commissioning, the seasonal factors rest on five years, weather is taken at
area centroids, and the correction does not change the shape within a day.
