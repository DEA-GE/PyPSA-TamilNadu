"""Generator and transmission outages as the solved network saw them.

``scripts/generator_outages.py`` sets each coal and nuclear unit's static
``p_max_pu`` to its base availability and its hourly ``p_max_pu`` to the
availability left by outages (and, for the central stations, by their declared
capacity). The capacity out is therefore ``p_nom * (static - hourly)``.

``scripts/grid_outages.py`` lowers the hourly ``s_max_pu`` of an inter-area
line or an area transformer branch while elements are out; the capacity lost
is ``s_nom * (static - hourly)``.

Units and lines without hourly limits had no outage. Export reservations
(fixed other-state shares of central stations) are left out.
"""

from __future__ import annotations

from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .coal import RESERVATION_PREFIX, station_name
from .config import CARRIER_COLORS, canonical_carrier
from .loaders import AnalysisRun

TECHNOLOGIES = ("coal", "nuclear")
TRANSFORMER_SUFFIX = " ICT 400/230+110 kV"


@dataclass
class Outages:
    """Hourly capacity out (MW): generator units and transmission branches as columns."""

    generators: pd.DataFrame
    generator_units: pd.DataFrame
    lines: pd.DataFrame
    line_table: pd.DataFrame
    weights: pd.Series


def outages(run: AnalysisRun) -> Outages | None:
    """Hourly capacity out of the coal and nuclear units and of the lines; None when nothing was out."""
    network = run.network
    generators = network.generators
    carrier = generators.carrier.map(canonical_carrier)
    units = generators.index[carrier.isin(TECHNOLOGIES) & ~generators.index.astype(str).str.startswith(RESERVATION_PREFIX)]
    varying = units.intersection(network.generators_t.p_max_pu.columns)
    static = generators.loc[varying, "p_max_pu"].astype(float)
    hourly = run.frame("generators", "p_max_pu").reindex(columns=varying).astype(float)
    p_nom = generators.loc[varying, "p_nom"].astype(float)
    out = hourly.rsub(static, axis=1).clip(lower=0.0).mul(p_nom, axis=1)
    out = out.loc[:, out.gt(1e-6).any()]
    table = pd.DataFrame(index=out.columns)
    table.index.name = "unit"
    table["technology"] = carrier[out.columns]
    table["station"] = [station_name(unit) for unit in out.columns]
    table["capacity_mw"] = p_nom[out.columns]
    table["base_availability"] = static[out.columns]
    table["mean_mw_out"] = out.mul(run.weights, axis=0).sum() / run.weights.sum()
    table["full_outage_equivalent_hours"] = out.mul(run.weights, axis=0).sum() / (
        table.capacity_mw * table.base_availability).replace(0.0, np.nan)
    table["hours_affected"] = out.gt(1e-6).mul(run.weights, axis=0).sum()
    table = table.sort_values(["technology", "full_outage_equivalent_hours"], ascending=[True, False])

    lines = network.lines
    limited = lines.index.intersection(network.lines_t.s_max_pu.columns)
    line_static = lines.loc[limited, "s_max_pu"].astype(float)
    line_hourly = run.frame("lines", "s_max_pu").reindex(columns=limited).astype(float)
    lost = line_hourly.rsub(line_static, axis=1).clip(lower=0.0).mul(lines.loc[limited, "s_nom"].astype(float), axis=1)
    lost = lost.loc[:, lost.gt(1e-6).any()]
    rating = lines.loc[lost.columns, "s_nom"].astype(float) * line_static[lost.columns]
    line_table = pd.DataFrame(index=lost.columns)
    line_table.index.name = "branch"
    line_table["kind"] = np.where(lost.columns.str.endswith(TRANSFORMER_SUFFIX), "transformers", "corridor")
    line_table["limit_mw"] = rating
    line_table["hours_affected"] = lost.gt(1e-6).mul(run.weights, axis=0).sum()
    line_table["mean_mw_lost"] = lost.mul(run.weights, axis=0).sum() / run.weights.sum()
    line_table["mean_share_lost_pct"] = 100.0 * line_table.mean_mw_lost / rating
    line_table["max_share_lost_pct"] = 100.0 * lost.max() / rating
    line_table = line_table.sort_values("mean_share_lost_pct", ascending=False)
    if out.empty and lost.empty:
        return None
    return Outages(out, table, lost, line_table, run.weights)


def generator_outages_monthly(result: Outages) -> pd.DataFrame:
    """Mean capacity out (MW) by month and technology."""
    frame = result.generators.T.groupby(result.generator_units.technology).sum().T
    monthly = frame.groupby(frame.index.to_period("M")).mean()
    monthly.index = monthly.index.astype(str)
    monthly.index.name = "month"
    return monthly.round(1)


def transmission_outages_monthly(result: Outages) -> pd.DataFrame:
    """Mean share of each branch's limit lost (%), by month."""
    if result.lines.empty:
        return pd.DataFrame()
    share = result.lines.div(result.line_table.limit_mw, axis=1) * 100.0
    monthly = share.groupby(share.index.to_period("M")).mean().T
    monthly.columns = monthly.columns.astype(str)
    monthly.index.name = "branch"
    return monthly.round(1)


def outages_figure(result: Outages):
    """Daily capacity out: coal and nuclear units, and each affected grid branch (% of its limit)."""
    has_lines = not result.lines.empty
    figure, axes = plt.subplots(2 if has_lines else 1, 1, figsize=(14, 9 if has_lines else 4.5), squeeze=False,
                                gridspec_kw={"height_ratios": [1, 1.3] if has_lines else [1]})
    axis = axes[0, 0]
    daily = result.generators.T.groupby(result.generator_units.technology).sum().T.resample("D").mean()
    bottom = np.zeros(len(daily))
    for technology in [t for t in TECHNOLOGIES if t in daily]:
        values = daily[technology].to_numpy()
        axis.fill_between(daily.index, bottom, bottom + values, step="post", linewidth=0,
                          color=CARRIER_COLORS.get(technology, "#888888"), label=technology.capitalize())
        bottom = bottom + values
    axis.set_ylabel("MW out (daily mean)")
    axis.set_title("Coal and nuclear capacity out: maintenance, forced outages, deratings below base availability")
    axis.legend(loc="upper right", fontsize=8)
    axis.grid(axis="y", alpha=0.2)
    if has_lines:
        axis = axes[1, 0]
        share = (result.lines.div(result.line_table.limit_mw, axis=1) * 100.0).resample("D").mean()
        order = result.line_table.index
        grid = share[order].T
        days = pd.DatetimeIndex(grid.columns)
        image = axis.pcolormesh(days.append(pd.DatetimeIndex([days[-1] + pd.Timedelta(days=1)])),
                                np.arange(len(order) + 1), grid.to_numpy(), cmap="Reds", vmin=0.0,
                                vmax=max(50.0, float(np.nanmax(grid.to_numpy()))), shading="flat")
        axis.set_yticks(np.arange(len(order)) + 0.5)
        axis.set_yticklabels(order, fontsize=7)
        axis.invert_yaxis()
        axis.set_title("Grid branches: share of the limit lost to outages (daily mean, %)")
        figure.colorbar(image, ax=axis, pad=0.01, label="% of limit")
    figure.tight_layout()
    return figure
