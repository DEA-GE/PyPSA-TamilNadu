"""Draw the figures of the model guide into ``docs/figures/``.

Input figures are drawn from the built network in ``model/``, the prepared
inputs in ``data/`` and the area shapes in ``data/source/TamilNadu_9BAs.gpkg``
(digitised from Figure 2 of NREL/TP-6A20-78266). Result figures are drawn from
one solved full-year run (``--run``: a rolling run's ``stitched_network.nc``
or an annual run's ``solved_network.nc``); they are skipped when that run
folder is missing. The overview map's shaded relief is fetched from Esri's World Shaded
Relief tiles and left out when they cannot be reached.

    python scripts/make_doc_figures.py                     # every figure
    python scripts/make_doc_figures.py network_map demand_heatmap
    python scripts/make_doc_figures.py --run results/run_results/<label>/<run>
    python scripts/make_doc_figures.py --list
"""

from __future__ import annotations

import argparse
import logging
import sys
import warnings
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable

import matplotlib

matplotlib.use("Agg")
import geopandas as gpd
import matplotlib.dates as mdates
import matplotlib.patheffects as patheffects
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pypsa
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from results_analysis.config import CARRIER_COLORS, CARRIER_LABELS  # noqa: E402

AREAS_FILE = ROOT / "data" / "source" / "TamilNadu_9BAs.gpkg"
FIGURES_DIR = ROOT / "docs" / "figures"
REFERENCE_RUN = (
    ROOT / "results" / "run_results" / "rolling_2025-04-01_2026-03-31_relaxed" / "year_two_level_sub_outages"
)
IEX_PRICES = ROOT / "data" / "source" / "iex_dam_fy2025_26" / "iex_dam_tamil_nadu_hourly_fy2025_26.csv"
ISTS_PLANTS = ROOT / "data" / "model_inputs" / "tn_ists_re_plants_FY2025_26.csv"
ISTS_SERIES = ROOT / "data" / "model_inputs" / "tn_ists_re_plant_series_FY2025_26.csv"
OBSERVED_SOC = ROOT / "model" / "hydro_observed_soc.csv"

# Categorical slots of the validated palette (light mode), in their fixed order.
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = (
    "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948",
)
SERIES = [BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED]
# Chart chrome and ink.
INK, INK_2, MUTED = "#0b0b0b", "#52514e", "#898781"
SURFACE, AREA_FILL, AREA_EDGE, GRID = "#fcfcfb", "#f0efec", "#c3c2b7", "#e1e0d9"
# Sequential blue ramp, steps 100 to 700.
BLUE_RAMP = LinearSegmentedColormap.from_list(
    "blue_ramp", ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
)
# Roles that recur across figures.
MODEL, AVAILABLE, OBSERVED = BLUE, ORANGE, INK_2
CORRIDOR, TIE, LOWER_LEVEL = BLUE, ORANGE, AQUA
HVDC_DASH = (0, (3.5, 1.8))

EXTENT = (75.7, 81.6, 7.85, 14.45)  # lon min, lon max, lat min, lat max
TN_EXTENT = (76.1, 80.75, 7.95, 13.7)
ASPECT = 1.0 / np.cos(np.deg2rad(11.0))
DPI = 160

AREAS = [
    "Chennai North", "Chennai South", "Vellore", "Villupuram", "Erode", "Coimbatore", "Trichy", "Madurai",
    "Tirunelveli",
]
# Text positions for area labels on choropleths; the two Chennai areas are labelled offshore.
OFFSHORE_LABEL = {"Chennai North": (80.55, 13.55), "Chennai South": (80.55, 12.55)}
MONTHS = pd.period_range("2025-04", "2026-03", freq="M")
SEASONS = {  # Indian seasons; months as numbers
    "Summer (Apr–May)": [4, 5],
    "Southwest monsoon (Jun–Sep)": [6, 7, 8, 9],
    "Northeast monsoon (Oct–Dec)": [10, 11, 12],
    "Winter (Jan–Mar)": [1, 2, 3],
}
THERMAL_TARGETS = ["nuclear", "oil_gas", "bio_power", "small_hydro"]


# --------------------------------------------------------------------------- style


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "DejaVu Sans", "Arial"],
        "font.size": 9,
        "axes.facecolor": SURFACE,
        "axes.edgecolor": AREA_EDGE,
        "axes.labelcolor": INK_2,
        "axes.titlecolor": INK,
        "axes.titlesize": 9.5,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.labelcolor": INK_2,
        "ytick.labelcolor": INK_2,
        "legend.frameon": False,
        "legend.fontsize": 8.5,
        "legend.labelcolor": INK_2,
        "figure.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "lines.linewidth": 2.0,
        "lines.solid_capstyle": "round",
    })


def figure(width: float, height: float, title: str, subtitle: str | None = None, **subplots) -> tuple:
    """A figure with a left-aligned title and subtitle above constrained axes."""
    fig, axes = plt.subplots(figsize=(width, height), layout="constrained", **subplots)
    header = 0.42 if subtitle else 0.28
    fig.get_layout_engine().set(rect=(0, 0, 1, 1 - header / height))
    fig.text(0.01, 1 - 0.06 / height, title, ha="left", va="top", fontsize=11.5, fontweight="bold", color=INK)
    if subtitle:
        fig.text(0.01, 1 - 0.27 / height, subtitle, ha="left", va="top", fontsize=8.5, color=INK_2)
    return fig, axes


def halo(width: float = 3.0) -> list:
    return [patheffects.withStroke(linewidth=width, foreground=SURFACE)]


def map_frame(ax, extent=EXTENT) -> None:
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_aspect(ASPECT)
    ax.set_axis_off()


def month_axis(ax) -> None:
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.margins(x=0)


def month_labels(periods=MONTHS) -> list[str]:
    return [p.strftime("%b") for p in periods]


def gw(mw: float) -> str:
    return f"{mw / 1000:.1f} GW" if mw >= 1000 else f"{mw:,.0f} MW"


def scale_bar(ax, km: float = 100, at=(0.05, 0.04)) -> None:
    """A plain scale bar in axes coordinates, measured at 11°N."""
    deg = km / (111.32 * np.cos(np.deg2rad(11.0)))
    x0 = ax.get_xlim()[0] + at[0] * (ax.get_xlim()[1] - ax.get_xlim()[0])
    y0 = ax.get_ylim()[0] + at[1] * (ax.get_ylim()[1] - ax.get_ylim()[0])
    ax.plot([x0, x0 + deg], [y0, y0], color=INK_2, lw=2, solid_capstyle="butt", zorder=9)
    ax.text(x0 + deg / 2, y0 + 0.06, f"{km:g} km", ha="center", va="bottom", fontsize=7.5, color=INK_2,
            zorder=9, path_effects=halo())


def mean_gw_by_month(series_mw: pd.Series) -> pd.Series:
    return series_mw.groupby(series_mw.index.to_period("M")).mean() / 1000


# --------------------------------------------------------------------------- data


def load_network(path: Path) -> pypsa.Network:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pypsa.Network(path)


@dataclass
class Context:
    network_dir: Path
    run_dir: Path

    @cached_property
    def model(self) -> pypsa.Network:
        return load_network(self.network_dir)

    @property
    def run_network_file(self) -> Path | None:
        """The run's full-year network: stitched (rolling) or solved (annual)."""
        for name in ("stitched_network.nc", "solved_network.nc"):
            if (self.run_dir / name).exists():
                return self.run_dir / name
        return None

    @cached_property
    def run(self) -> pypsa.Network:
        return load_network(self.run_network_file)

    @property
    def has_run(self) -> bool:
        return self.run_network_file is not None

    def run_table(self, relative: str) -> pd.DataFrame:
        return pd.read_csv(self.run_dir / relative)

    @cached_property
    def areas(self) -> gpd.GeoDataFrame:
        return gpd.read_file(AREAS_FILE).set_index("BA_NAME").loc[AREAS]

    @cached_property
    def label_points(self) -> dict[str, tuple[float, float]]:
        points = self.areas.geometry.representative_point()
        return {area: (points[area].x, points[area].y) for area in AREAS}

    @cached_property
    def capacity(self) -> pd.DataFrame:
        """Installed capacity by area and carrier, MW (physical rating)."""
        table = pd.read_csv(self.network_dir / "capacity_by_balancing_area.csv")
        table["carrier"] = table.carrier.replace({"hydro_run_of_river": "hydro"})
        return table.pivot_table(index="bus", columns="carrier", values="capacity_mw", aggfunc="sum").reindex(
            AREAS).fillna(0.0)

    @cached_property
    def monthly_generation(self) -> pd.DataFrame:
        table = self.run_table("analysis/tables/monthly_generation.csv")
        table["month"] = pd.PeriodIndex(table["month"], freq="M")
        return table

    def area_demand(self) -> pd.DataFrame:
        loads = self.model.loads
        demand = loads.index[loads.bus.isin(AREAS)]
        return self.model.loads_t.p_set[demand].T.groupby(loads.loc[demand, "bus"]).sum().T[AREAS]

    def available(self, network: pypsa.Network, carriers) -> pd.DataFrame:
        """Hourly available output (MW) of the generators of the given carriers."""
        gens = network.generators.index[network.generators.carrier.isin(carriers)]
        p_max_pu = network.get_switchable_as_dense("Generator", "p_max_pu")[gens]
        return p_max_pu * network.generators.loc[gens, "p_nom"]


def area_of(bus: str) -> str:
    return bus.removesuffix(" 400kV")


def draw_areas(ax, ctx: Context, *, color=AREA_FILL, edge=SURFACE, outline=AREA_EDGE, zorder=1) -> None:
    ctx.areas.plot(ax=ax, color=color, edgecolor=edge, linewidth=1.2, zorder=zorder)
    ctx.areas.dissolve().boundary.plot(ax=ax, color=outline, linewidth=0.7, zorder=zorder)


def choropleth(ax, ctx: Context, values: pd.Series, labels: dict[str, str], norm: Normalize, *,
               extent=TN_EXTENT, size: float = 8.0) -> None:
    """Areas coloured by value on the blue ramp, each with a label (offshore for the Chennai areas)."""
    colours = [BLUE_RAMP(norm(values[a])) for a in AREAS]
    ctx.areas.plot(ax=ax, color=colours, edgecolor=SURFACE, linewidth=1.2, zorder=1)
    ctx.areas.dissolve().boundary.plot(ax=ax, color=AREA_EDGE, linewidth=0.7, zorder=1)
    for area in AREAS:
        anchor = ctx.label_points[area]
        text_at = OFFSHORE_LABEL.get(area, anchor)
        if area in OFFSHORE_LABEL:
            ax.plot([anchor[0], text_at[0] - 0.05], [anchor[1], text_at[1]], color=INK_2, lw=0.6, zorder=3)
        ax.text(*text_at, labels[area], ha="left" if area in OFFSHORE_LABEL else "center", va="center",
                fontsize=size, color=INK, zorder=4, path_effects=halo(2.6), linespacing=1.15)
    map_frame(ax, extent)


def colourbar(fig, ax, norm: Normalize, label: str, *, rect=(0.62, 0.06, 0.3, 0.025), fmt="{x:g}") -> None:
    cax = ax.inset_axes(rect)
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=BLUE_RAMP), cax=cax, orientation="horizontal")
    bar.outline.set_visible(False)
    bar.ax.tick_params(labelsize=7.5, length=2, color=MUTED, labelcolor=INK_2)
    bar.ax.xaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter(fmt))
    bar.set_label(label, fontsize=8, color=INK_2)


# --------------------------------------------------------------------------- overview and grid maps


def fig_overview_map(ctx: Context):
    fig, ax = plt.subplots(figsize=(7.2, 8.2))
    map_frame(ax)
    relief = add_relief(ax)
    # Dim everything outside Tamil Nadu so the state stands out on the relief.
    tn = ctx.areas.dissolve().geometry.iloc[0]
    outside = gpd.GeoSeries([box(EXTENT[0], EXTENT[2], EXTENT[1], EXTENT[3]).difference(tn)])
    outside.plot(ax=ax, color=SURFACE, alpha=0.55 if relief else 0.0, linewidth=0, zorder=2)
    ctx.areas.plot(ax=ax, facecolor="none" if relief else AREA_FILL, edgecolor="#ffffff", linewidth=1.3, zorder=3)
    ctx.areas.dissolve().boundary.plot(ax=ax, color=INK_2, linewidth=0.9, zorder=3)
    for area in AREAS:
        anchor = ctx.label_points[area]
        if area in OFFSHORE_LABEL:
            text_at = OFFSHORE_LABEL[area]
            ax.plot([anchor[0], text_at[0] - 0.05], [anchor[1], text_at[1]], color=INK_2, lw=0.6, zorder=4)
            ax.text(*text_at, area, ha="left", va="center", fontsize=9.5, fontweight="bold", color=INK, zorder=5,
                    path_effects=halo())
        else:
            ax.text(*anchor, area, ha="center", va="center", fontsize=9.5, fontweight="bold", color=INK, zorder=5,
                    path_effects=halo())
    places = [  # (text, lon, lat, style)
        ("ANDHRA PRADESH", 79.35, 14.2, "region"), ("KARNATAKA", 76.75, 13.25, "region"),
        ("KERALA", 76.25, 9.95, "region"), ("SRI LANKA", 80.55, 8.45, "region"),
        ("Bay of Bengal", 81.0, 11.1, "sea"), ("Arabian Sea", 76.0, 8.45, "sea"),
        ("Gulf of Mannar", 78.85, 8.45, "sea"),
        ("Nilgiris", 76.68, 11.62, "relief"), ("Palghat Gap", 76.6, 10.6, "relief"),
        ("Western Ghats", 77.3, 9.62, "relief"), ("Aralvaimozhi Pass", 77.62, 8.2, "relief"),
    ]
    style = {
        "region": dict(fontsize=8.5, color=INK_2, fontweight="bold"),
        "sea": dict(fontsize=8.5, color=MUTED, style="italic"),
        "relief": dict(fontsize=7.5, color=INK_2, style="italic"),
    }
    for text, lon, lat, kind in places:
        rotation = 72 if text == "Western Ghats" else 0
        ax.text(lon, lat, text, ha="center", va="center", rotation=rotation, zorder=5, path_effects=halo(2.4),
                **style[kind])
    pud = (79.83, 11.93)
    ax.plot(*pud, marker="o", ms=3.5, color=INK_2, zorder=5)
    ax.text(pud[0] + 0.12, pud[1] - 0.12, "Puducherry", fontsize=7.5, color=INK_2, ha="left", va="top", zorder=5,
            path_effects=halo(2.4))
    scale_bar(ax)
    ax.text(0.0, 1.045, "Tamil Nadu and its nine balancing areas", transform=ax.transAxes, fontsize=11.5,
            color=INK, fontweight="bold", va="bottom")
    source = "Relief tiles © Esri. " if relief else ""
    ax.text(0.0, 1.015, f"{source}Area shapes digitised from NREL/TP-6A20-78266.", transform=ax.transAxes,
            fontsize=8.5, color=INK_2, va="bottom")
    return fig


def add_relief(ax) -> bool:
    """Esri World Shaded Relief under the map; False when the tiles cannot be fetched."""
    try:
        import contextily as cx

        cx.add_basemap(ax, crs="EPSG:4326", source=cx.providers.Esri.WorldShadedRelief, zoom=7,
                       attribution=False, zorder=0)
    except Exception as error:  # offline, or contextily missing
        print(f"  relief tiles unavailable ({error.__class__.__name__}); drawing without relief")
        return False
    map_frame(ax)
    return True


def tie_table(network: pypsa.Network) -> pd.DataFrame:
    """One row per interstate tie (pair of one-way links), rated into Tamil Nadu, at area level."""
    buses = network.buses
    ac = buses.index[buses.carrier.eq("AC")]
    tn = buses.index[buses.kind.fillna("").str.startswith("TN balancing area")]
    links = network.links[network.links.bus0.isin(ac) & network.links.bus1.isin(tn)
                          & ~network.links.bus0.isin(tn)]
    return pd.DataFrame({
        "area": links.bus1.map(area_of), "neighbour": links.bus0, "carrier": links.carrier,
        "limit_mw": links.p_nom * links.p_max_pu,
    }).groupby(["area", "neighbour", "carrier"], as_index=False).limit_mw.sum()


def line_width(mw) -> float:
    """Line width in points, linear in MW."""
    return 0.6 + np.asarray(mw) / 2_000.0


NETWORK_LABEL_OFFSET = {  # points from each bus, chosen to keep names clear of the lines
    "Chennai North": (8, 6), "Chennai South": (9, -10), "Vellore": (-12, 9), "Villupuram": (9, -17),
    "Erode": (-10, 9), "Coimbatore": (-9, -14), "Trichy": (9, 2), "Madurai": (9, -6), "Tirunelveli": (9, -8),
    "Andhra Pradesh": (8, 4), "Karnataka": (-8, -10), "Kerala": (-8, -10), "Puducherry": (8, -4),
    "Western Region": (8, 5),
}


def bus_label(ax, text: str, xy, offset, *, color: str, size: float, weight: str = "normal") -> None:
    dx, dy = offset
    ax.annotate(text, xy, xytext=(dx, dy), textcoords="offset points", color=color, fontsize=size,
                fontweight=weight, ha="left" if dx >= 0 else "right", va="center", zorder=8,
                path_effects=halo())


def draw_buses(ax, network: pypsa.Network, *, area_labels: dict[str, str] | None = None) -> None:
    buses = network.buses
    neighbours = list(buses.index[buses.kind.fillna("").str.startswith("neighbouring")])
    ax.scatter(buses.loc[AREAS, "x"], buses.loc[AREAS, "y"], s=46, color=INK, edgecolor=SURFACE, linewidth=1.6,
               zorder=6)
    ax.scatter(buses.loc[neighbours, "x"], buses.loc[neighbours, "y"], s=58, marker="s", color=MUTED,
               edgecolor=SURFACE, linewidth=1.6, zorder=6)
    for bus in AREAS:
        text = area_labels.get(bus, bus) if area_labels else bus
        bus_label(ax, text, buses.loc[bus, ["x", "y"]], NETWORK_LABEL_OFFSET[bus], color=INK, size=9.5,
                  weight="bold")
    for bus in neighbours:
        bus_label(ax, bus, buses.loc[bus, ["x", "y"]], NETWORK_LABEL_OFFSET[bus], color=INK_2, size=9)


def draw_ties(ax, network: pypsa.Network) -> None:
    buses = network.buses
    for row in tie_table(network).itertuples():
        (x0, y0), (x1, y1) = buses.loc[row.area, ["x", "y"]], buses.loc[row.neighbour, ["x", "y"]]
        ax.plot([x0, x1], [y0, y1], color=TIE, lw=line_width(row.limit_mw), solid_capstyle="round",
                linestyle=HVDC_DASH if row.carrier == "DC" else "-", zorder=2)


def size_legend(ax, title: str, values_mw=(1_000, 5_000, 10_000), *, anchor=(1.0, 0.19)):
    sizes = [Line2D([], [], color=INK_2, lw=line_width(mw), solid_capstyle="butt", label=f"{mw / 1000:g} GW")
             for mw in values_mw]
    return ax.legend(handles=sizes, title=title, title_fontsize=8, loc="lower right", bbox_to_anchor=anchor,
                     fontsize=8, handlelength=2.6, borderaxespad=0.2, alignment="left")


def map_title(ax, title: str, subtitle: str) -> None:
    ax.text(0.0, 1.045, title, transform=ax.transAxes, fontsize=11.5, color=INK, fontweight="bold", va="bottom")
    ax.text(0.0, 1.015, subtitle, transform=ax.transAxes, fontsize=8.5, color=INK_2, va="bottom")


def fig_network_map(ctx: Context):
    network = ctx.model
    buses = network.buses
    fig, ax = plt.subplots(figsize=(7.2, 8.4))
    draw_areas(ax, ctx)
    draw_ties(ax, network)
    for row in network.lines.itertuples():
        (x0, y0), (x1, y1) = buses.loc[row.bus0, ["x", "y"]], buses.loc[row.bus1, ["x", "y"]]
        ax.plot([x0, x1], [y0, y1], color=CORRIDOR, lw=line_width(row.s_nom * row.s_max_pu), zorder=3)
    draw_buses(ax, network)
    kinds = [
        Line2D([], [], color=CORRIDOR, lw=3, label="Corridor between areas (AC Line)"),
        Line2D([], [], color=TIE, lw=3, label="Interstate tie, AC (Link pair)"),
        Line2D([], [], color=TIE, lw=3, linestyle=HVDC_DASH, label="Interstate tie, HVDC (Link pair)"),
        Line2D([], [], marker="o", color=INK, lw=0, markersize=6, label="Tamil Nadu balancing area"),
        Line2D([], [], marker="s", color=MUTED, lw=0, markersize=6, label="Neighbouring state or region"),
    ]
    first = ax.legend(handles=kinds, loc="lower right", bbox_to_anchor=(1.0, 0.0), fontsize=8, handlelength=2.6,
                      borderaxespad=0.2)
    ax.add_artist(first)
    size_legend(ax, "Operating limit")
    map_frame(ax)
    map_title(ax, "Balancing areas, corridors and interstate ties",
              "Line width is the operating limit. Area shapes digitised from NREL/TP-6A20-78266.")
    return fig


def fig_two_level_map(ctx: Context):
    """The two-level grid of the reference run: 400 kV and 230 kV corridors, ties and transformer limits."""
    network = ctx.run
    buses = network.buses
    lines = network.lines.assign(limit=lambda d: d.s_nom * d.s_max_pu,
                                 a0=lambda d: d.bus0.map(area_of), a1=lambda d: d.bus1.map(area_of))
    icts = lines[lines.a0 == lines.a1]
    corridors = lines[lines.a0 != lines.a1]
    fig, ax = plt.subplots(figsize=(7.2, 8.4))
    draw_areas(ax, ctx)
    draw_ties(ax, network)
    for row in corridors.itertuples():
        (x0, y0), (x1, y1) = buses.loc[row.a0, ["x", "y"]], buses.loc[row.a1, ["x", "y"]]
        upper = row.bus0.endswith("400kV")
        # Offset the two levels to either side of the straight connection.
        dx, dy = x1 - x0, (y1 - y0) * ASPECT
        length = np.hypot(dx, dy)
        nx, ny = -dy / length, dx / length
        shift = 0.035 if upper else -0.035
        ox, oy = nx * shift, ny * shift / ASPECT
        ax.plot([x0 + ox, x1 + ox], [y0 + oy, y1 + oy], color=CORRIDOR if upper else LOWER_LEVEL,
                lw=line_width(row.limit), zorder=3 if upper else 4)
    ict = icts.groupby("a0").limit.sum()
    ax.scatter(buses.loc[AREAS, "x"], buses.loc[AREAS, "y"], s=ict[AREAS] / 14, facecolor="none",
               edgecolor=INK_2, linewidth=1.2, zorder=5)
    draw_buses(ax, network, area_labels={a: f"{a}\nICT {ict[a] / 1000:.1f} GW" for a in AREAS})
    kinds = [
        Line2D([], [], color=CORRIDOR, lw=3, label="400 kV and 765 kV circuits"),
        Line2D([], [], color=LOWER_LEVEL, lw=3, label="230 kV and 110 kV circuits"),
        Line2D([], [], color=TIE, lw=3, label="Interstate tie (both levels)"),
        Line2D([], [], marker="o", color=INK_2, markerfacecolor="none", lw=0, markersize=9,
               label="Transformers 400/230+110 kV, N-1 limit"),
    ]
    first = ax.legend(handles=kinds, loc="lower right", bbox_to_anchor=(1.0, 0.0), fontsize=8, handlelength=2.6,
                      borderaxespad=0.2)
    ax.add_artist(first)
    size_legend(ax, "Operating limit", anchor=(1.0, 0.16))
    map_frame(ax)
    map_title(ax, "Two voltage levels per balancing area",
              "Each area has a 400 kV and a 230 kV bus joined by its transformers. Line width is the operating "
              "limit.")
    return fig


# --------------------------------------------------------------------------- areas and demand


def fig_demand_by_area_map(ctx: Context):
    demand = ctx.area_demand()
    energy, peak = demand.sum() / 1e6, demand.max()
    fig, ax = plt.subplots(figsize=(6.4, 7.4))
    norm = Normalize(vmin=energy.min() * 0.85, vmax=energy.max())
    labels = {a: f"{a}\n{energy[a]:.1f} TWh · {peak[a] / 1000:.1f} GW" for a in AREAS}
    choropleth(ax, ctx, energy, labels, norm)
    colourbar(fig, ax, norm, "Annual demand (TWh)", rect=(0.6, 0.08, 0.34, 0.022))
    map_title(ax, "Demand by balancing area",
              "Annual energy and peak, FY2025-26. Shares of TNPDCL circle consumption (FY2024-25).")
    return fig


def fig_demand_heatmap(ctx: Context):
    statewide = ctx.area_demand().sum(axis=1) / 1000
    grid = statewide.to_frame("gw").assign(day=statewide.index.normalize(), hour=statewide.index.hour)
    table = grid.pivot_table(index="hour", columns="day", values="gw")
    fig, ax = figure(9.0, 3.6, "Statewide demand by day and hour",
                     "GW, FY2025-26, Indian Standard Time. March 2026 repeats January in the source data.")
    days = mdates.date2num(table.columns.to_pydatetime())
    image = ax.imshow(table.values, aspect="auto", origin="lower", cmap=BLUE_RAMP, interpolation="nearest",
                      extent=(days[0], days[-1] + 1, -0.5, 23.5))
    ax.xaxis_date()
    month_axis(ax)
    ax.set_yticks([0, 6, 12, 18, 23])
    ax.set_ylabel("Hour of day")
    ax.grid(False)
    bar = fig.colorbar(image, ax=ax, fraction=0.025, pad=0.01)
    bar.outline.set_visible(False)
    bar.ax.tick_params(labelsize=7.5, color=MUTED, labelcolor=INK_2)
    bar.set_label("GW", color=INK_2)
    return fig


def fig_demand_monthly(ctx: Context):
    statewide = ctx.area_demand().sum(axis=1)
    by_month = statewide.groupby(statewide.index.to_period("M"))
    energy, peak = by_month.sum() / 1e6, by_month.max() / 1000
    fig, (left, right) = figure(9.0, 3.4, "Statewide demand by month",
                                "March 2026 (hatched) is a copy of January 2026 in the source data.", ncols=2)
    x = np.arange(len(MONTHS))
    for ax, values, unit, fmt in ((left, energy, "Energy (TWh)", "{:.1f}"), (right, peak, "Peak (GW)", "{:.1f}")):
        bars = ax.bar(x, values.values, width=0.72, color=BLUE, edgecolor=SURFACE, linewidth=1)
        bars[-1].set_facecolor("#86b6ef")
        bars[-1].set_hatch("////")
        bars[-1].set_edgecolor(SURFACE)
        ax.set_xticks(x, month_labels())
        ax.set_title(unit)
        ax.grid(axis="x", visible=False)
        ax.bar_label(bars, labels=[fmt.format(v) for v in values.values], fontsize=7, color=INK_2, padding=2)
        ax.set_ylim(0, values.max() * 1.15)
    return fig


# --------------------------------------------------------------------------- generation fleet

CAPACITY_GROUPS = [  # (title, carriers, colour)
    ("Coal and lignite", ["coal"], CARRIER_COLORS["coal"]),
    ("Solar", ["solar"], CARRIER_COLORS["solar"]),
    ("Onshore wind", ["wind"], CARRIER_COLORS["wind"]),
    ("Nuclear", ["nuclear"], CARRIER_COLORS["nuclear"]),
    ("Hydro and small hydro", ["hydro", "small_hydro"], CARRIER_COLORS["hydro"]),
    ("Oil and gas, diesel, bio-power", ["oil_gas", "diesel", "bio_power"], CARRIER_COLORS["oil_gas"]),
]
CAPACITY_SCALE = 0.2  # marker area (points²) per MW


def fig_capacity_maps(ctx: Context):
    capacity = ctx.capacity
    buses = ctx.model.buses
    fig, axes = figure(9.6, 8.6, "Installed capacity by technology and balancing area",
                       "July 2026 vintage, physical rating. Circle area is proportional to capacity; all panels share "
                       "one scale.", nrows=2, ncols=3)
    for ax, (title, carriers, colour) in zip(axes.flat, CAPACITY_GROUPS, strict=False):
        values = capacity[[c for c in carriers if c in capacity]].sum(axis=1)
        draw_areas(ax, ctx)
        shown = values[values > 0]
        ax.scatter(buses.loc[shown.index, "x"], buses.loc[shown.index, "y"], s=shown * CAPACITY_SCALE,
                   color=colour, alpha=0.88, edgecolor=SURFACE, linewidth=1.2, zorder=3)
        for area, mw in shown.items():
            radius = np.sqrt(mw * CAPACITY_SCALE / np.pi)
            ax.annotate(gw(mw), (buses.at[area, "x"], buses.at[area, "y"]), xytext=(radius + 3, 0),
                        textcoords="offset points", fontsize=7, color=INK, va="center", zorder=4,
                        path_effects=halo(2.2))
        ax.set_title(f"{title} · {values.sum() / 1000:.1f} GW", fontsize=9)
        map_frame(ax, (76.1, 80.6, 7.95, 13.65))
    handles = [plt.scatter([], [], s=mw * CAPACITY_SCALE, color=MUTED, alpha=0.6, edgecolor=SURFACE,
                           label=gw(mw)) for mw in (500, 2_000, 5_000)]
    fig.legend(handles=handles, loc="outside lower center", ncols=3, title="Installed capacity",
               title_fontsize=8, labelspacing=1.6, borderpad=1.0, columnspacing=4, handletextpad=1.8)
    return fig


FLEET_CARRIERS = ["coal", "nuclear", "oil_gas", "diesel", "bio_power", "hydro", "small_hydro", "solar", "wind"]


def fig_capacity_mix(ctx: Context):
    capacity = ctx.capacity.reindex(columns=FLEET_CARRIERS, fill_value=0.0) / 1000
    capacity = capacity.loc[capacity.sum(axis=1).sort_values().index]
    fig, ax = figure(9.0, 4.4, "Installed capacity mix by balancing area", "GW, July 2026 vintage.")
    left = np.zeros(len(capacity))
    for carrier in FLEET_CARRIERS:
        ax.barh(capacity.index, capacity[carrier], left=left, color=CARRIER_COLORS[carrier], height=0.66,
                edgecolor=SURFACE, linewidth=1, label=CARRIER_LABELS[carrier].replace(
                    " incl. pumped-storage discharge", ""))
        left += capacity[carrier].values
    for y, total in enumerate(left):
        ax.text(total + 0.15, y, f"{total:.1f}", va="center", fontsize=8, color=INK_2)
    ax.set_xlabel("GW")
    ax.grid(axis="y", visible=False)
    ax.legend(ncols=5, loc="lower right", fontsize=8)
    ax.set_xlim(0, left.max() * 1.08)
    return fig


def fig_supply_curve(ctx: Context):
    network = ctx.model
    gens = network.generators
    cost = network.get_switchable_as_dense("Generator", "marginal_cost").mean()
    dispatchable = gens.carrier.isin(["coal", "nuclear", "oil_gas", "diesel", "bio_power"])
    reserved = gens.index.str.startswith("rea_export_reservation")
    fleet = gens[dispatchable & ~reserved].assign(cost=cost).sort_values("cost")
    fig, ax = figure(9.0, 4.2, "Supply cost curve of the dispatchable fleet",
                     "Marginal cost (energy charge) against cumulative capacity; FY2025-26 mean for the central "
                     "stations' monthly charges.")
    x = 0.0
    for row in fleet.itertuples():
        ax.bar(x / 1000, row.cost, width=row.p_nom / 1000, align="edge", color=CARRIER_COLORS[row.carrier],
               edgecolor=SURFACE, linewidth=0.4)
        x += row.p_nom
    zero = gens.loc[gens.carrier.isin(["solar", "wind", "small_hydro"]), "p_nom"].sum()
    ax.text(0.01, 0.97, f"Not shown: solar, wind and small hydro ({zero / 1000:.1f} GW) and hydro have no fuel "
            "cost; other states' shares of central stations run on fixed schedules.", transform=ax.transAxes,
            fontsize=8, color=INK_2, va="top")
    present = [c for c in ["coal", "nuclear", "oil_gas", "diesel", "bio_power"] if c in set(fleet.carrier)]
    ax.legend(handles=[Patch(color=CARRIER_COLORS[c], label=CARRIER_LABELS[c]) for c in present], loc="center left",
              fontsize=8)
    ax.set_xlabel("Cumulative capacity (GW)")
    ax.set_ylabel("INR/MWh")
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    ax.set_xlim(0, x / 1000)
    ax.set_ylim(0, fleet.cost.max() * 1.12)
    ax.grid(axis="x", visible=False)
    return fig


# --------------------------------------------------------------------------- technologies


def observed_and_model(ctx: Context, carrier: str) -> pd.DataFrame:
    table = ctx.monthly_generation
    return table[table.carrier == carrier].set_index("month")[["modeled_gwh", "observed_gwh"]].reindex(MONTHS)


def hours_in_month() -> pd.Series:
    return pd.Series([p.days_in_month * 24 for p in MONTHS], index=MONTHS)


def fig_coal_monthly(ctx: Context):
    network = ctx.run
    available = ctx.available(network, ["coal"]).sum(axis=1)
    available_gw = mean_gw_by_month(available).reindex(MONTHS)
    gen = observed_and_model(ctx, "coal")
    hours = hours_in_month()
    installed = ctx.capacity["coal"].sum() / 1000
    fig, ax = figure(9.0, 3.8, "Coal and lignite by month",
                     "Monthly mean, GW. Reference run; model generation includes auxiliary consumption, "
                     "like the observed gross generation.")
    x = np.arange(len(MONTHS))
    ax.axhline(installed, color=MUTED, lw=1, ls=(0, (4, 3)))
    ax.text(x[-1], installed + 0.2, f"Installed {installed:.1f} GW", ha="right", va="bottom", fontsize=8,
            color=INK_2)
    ax.plot(x, available_gw.values, color=AVAILABLE, marker="o", ms=4, label="Available after outages (net)")
    ax.plot(x, (gen.modeled_gwh / hours).values, color=MODEL, marker="o", ms=4, label="Generation, model")
    ax.plot(x, (gen.observed_gwh / hours).values, color=OBSERVED, marker="o", ms=4, ls=(0, (4, 2)),
            label="Generation, observed")
    ax.set_xticks(x, month_labels())
    ax.set_ylim(0, installed * 1.1)
    ax.set_ylabel("GW")
    ax.legend(loc="lower left", ncols=3)
    return fig


def fig_thermal_targets(ctx: Context):
    capacity = ctx.capacity.sum()
    fig, axes = figure(9.0, 4.6, "Observed monthly energy imposed as targets",
                       "Observed GWh per month, FY2025-26, as the runs impose them. Label: installed capacity · "
                       "capacity factor over the year.",
                       nrows=1, ncols=4)
    x = np.arange(len(MONTHS))
    for ax, carrier in zip(axes, THERMAL_TARGETS, strict=False):
        observed = observed_and_model(ctx, carrier).observed_gwh
        ax.bar(x, observed.values, color=CARRIER_COLORS[carrier], width=0.72, edgecolor=SURFACE, linewidth=1)
        cf = observed.sum() * 1000 / (capacity.get(carrier, np.nan) * 8760)
        ax.set_title(f"{CARRIER_LABELS[carrier]}\n{capacity.get(carrier, 0):,.0f} MW · {cf:.0%}", fontsize=9)
        ax.set_xticks(x[::3], month_labels()[::3])
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("GWh")
    return fig


HYDRO_PANELS = [
    "Mettur_reservoir", "Periyar_reservoir", "Parambikulam", "Sholayar", "Papanasam_reservoir", "Upper_Aliyar",
    "Upper_Bhavani", "Upper_Kodayar",
]


def fig_hydro_storage(ctx: Context):
    network = ctx.run
    observed = pd.read_csv(OBSERVED_SOC, parse_dates=["date"])
    fig, axes = figure(9.0, 5.4, "Reservoir storage through the year",
                       "Share of storage capacity. Model: reference run, daily mean. Observed: daily readings of the "
                       "Tamil Nadu Agriculture Department (five measured reservoirs).", nrows=2, ncols=4, sharex=True,
                       sharey=True)
    for ax, store in zip(axes.flat, HYDRO_PANELS, strict=False):
        level = network.stores_t.e[store] / network.stores.at[store, "e_nom"] * 100
        daily = level.resample("D").mean()
        ax.plot(daily.index, daily.values, color=MODEL, lw=1.6)
        obs = observed[(observed.pypsa_component == store) & observed.soc_source.str.startswith("observed")]
        if obs.empty:
            ax.text(0.03, 0.06, "not measured", transform=ax.transAxes, fontsize=7.5, color=INK_2)
        else:
            ax.plot(obs.date, obs.soc_fraction * 100, color=OBSERVED, lw=1.4, ls=(0, (4, 2)))
        capacity = network.stores.at[store, "e_nom"] / 1000
        ax.set_title(f"{store.replace('_reservoir', '').replace('_', ' ')} · {capacity:,.0f} GWh", fontsize=8.5)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[4, 7, 10, 1]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax.set_ylim(0, 105)
    axes[0, 0].set_ylabel("% full")
    axes[1, 0].set_ylabel("% full")
    fig.legend(handles=[Line2D([], [], color=MODEL, label="Model"),
                        Line2D([], [], color=OBSERVED, ls=(0, (4, 2)), label="Observed")],
               loc="outside lower center", ncols=2)
    return fig


def capacity_factor_by_area(ctx: Context, carrier: str) -> pd.Series:
    network = ctx.model
    available = ctx.available(network, [carrier])
    gens = network.generators.loc[available.columns]
    return available.sum().groupby(gens.bus).sum() / (gens.p_nom.groupby(gens.bus).sum() * len(available))


def fig_renewable_cf_maps(ctx: Context):
    """Solar and onshore wind capacity factor by area, on one shared scale."""
    norm = Normalize(vmin=0, vmax=28)
    fig, axes = figure(10.0, 6.6, "Capacity factor of solar and onshore wind by balancing area",
                       "Available energy over installed capacity, FY2025-26, on one colour scale. "
                       "Label: capacity factor · installed capacity.", ncols=2)
    for ax, carrier, title in zip(axes, ["solar", "wind"], ["Solar", "Onshore wind"], strict=False):
        cf = capacity_factor_by_area(ctx, carrier).reindex(AREAS)
        installed = ctx.capacity[carrier]
        labels = {a: f"{a}\n{cf[a]:.1%} · {gw(installed[a])}" for a in AREAS}
        choropleth(ax, ctx, cf * 100, labels, norm, size=7.2)
        statewide = (ctx.available(ctx.model, [carrier]).sum().sum()
                     / (ctx.model.generators.loc[ctx.model.generators.carrier == carrier, "p_nom"].sum() * 8760))
        ax.set_title(f"{title} · statewide {statewide:.1%}", fontsize=9.5)
    colourbar(fig, axes[1], norm, "Capacity factor (%)", rect=(0.55, 0.06, 0.4, 0.025), fmt="{x:.0f}")
    return fig


def solar_installed_share(index: pd.DatetimeIndex) -> pd.Series:
    """Installed share of the July 2026 solar fleet, interpolated linearly between month ends."""
    trajectory = pd.read_csv(ROOT / "model" / "solar_capacity_trajectory.csv", parse_dates=["as_on_date"])
    share = trajectory.set_index(trajectory.as_on_date + pd.Timedelta(days=1)).installed_share_of_fleet
    combined = share.reindex(share.index.union(index)).interpolate(method="time").ffill().bfill()
    return combined.reindex(index)


def fig_solar_daily_profiles(ctx: Context):
    network = ctx.model
    available = ctx.available(network, ["solar"]).sum(axis=1)
    fleet = network.generators.loc[network.generators.carrier == "solar", "p_nom"].sum()
    cf = available / (fleet * solar_installed_share(available.index)) * 100
    fig, ax = figure(7.2, 3.8, "Solar availability over the day, by season",
                     "Mean available output as % of the capacity installed at the time, all solar generators, IST.")
    for colour, (season, months) in zip(SERIES, SEASONS.items(), strict=False):
        part = cf[cf.index.month.isin(months)]
        profile = part.groupby(part.index.hour).mean()
        ax.plot(profile.index, profile.values, color=colour, label=season)
    ax.set_xticks(range(0, 24, 3))
    ax.set_xlim(0, 23)
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("%")
    ax.set_ylim(0, None)
    ax.legend(loc="upper left")
    return fig


def fig_wind_monthly(ctx: Context):
    available = ctx.available(ctx.model, ["wind"]).sum(axis=1)
    model_share = available.groupby(available.index.to_period("M")).sum().reindex(MONTHS)
    model_share = model_share / model_share.sum() * 100
    observed = observed_and_model(ctx, "wind").observed_gwh
    observed_share = observed / observed.sum() * 100
    plants = pd.read_csv(ISTS_PLANTS)
    wind_sellers = plants.loc[plants.technology == "wind", "seller"]
    series = pd.read_csv(ISTS_SERIES, parse_dates=["snapshot"])
    series = series[series.seller.isin(wind_sellers)]
    metered = series.groupby(series.snapshot.dt.to_period("M")).output_mw.sum().reindex(MONTHS)
    metered_share = metered / metered.sum() * 100
    fig, ax = figure(9.0, 3.9, "Onshore wind: seasonal shape",
                     "Share of annual energy by month. Model profiles against observed statewide generation and "
                     f"the {len(wind_sellers)} metered interstate wind plants.")
    x = np.arange(len(MONTHS))
    ax.plot(x, model_share.values, color=AVAILABLE, marker="o", ms=4, label="Model availability (all wind)")
    ax.plot(x, observed_share.values, color=OBSERVED, marker="o", ms=4, ls=(0, (4, 2)),
            label="Observed statewide generation")
    ax.plot(x, metered_share.values, color=AQUA, marker="o", ms=4, label="Metered interstate wind plants")
    ax.set_xticks(x, month_labels())
    ax.set_ylabel("% of annual energy")
    ax.set_ylim(0, None)
    ax.legend(loc="upper right")
    return fig


# --------------------------------------------------------------------------- imports and exports

NEIGHBOURS = ["Andhra Pradesh", "Karnataka", "Kerala", "Western Region"]
GATEWAY = {"Andhra Pradesh": "Vellore", "Karnataka": "Vellore", "Kerala": "Tirunelveli",
           "Western Region": "Coimbatore"}


def exchange_by_neighbour(network: pypsa.Network) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hourly scheduled imports and exports (MW, both positive) at each neighbour bus."""
    loads = network.loads
    fixed = loads.index[loads.bus.isin(NEIGHBOURS)]
    p = network.loads_t.p_set[fixed]
    by_bus = loads.loc[fixed, "bus"]
    imports = (-p.clip(upper=0)).T.groupby(by_bus).sum().T.reindex(columns=NEIGHBOURS, fill_value=0.0)
    exports = p.clip(lower=0).T.groupby(by_bus).sum().T.reindex(columns=NEIGHBOURS, fill_value=0.0)
    return imports, exports


def fig_exchange_map(ctx: Context):
    network = ctx.model
    buses = network.buses
    imports, exports = exchange_by_neighbour(network)
    imp_twh, exp_twh = imports.sum() / 1e6, exports.sum() / 1e6
    fig, ax = plt.subplots(figsize=(7.2, 8.4))
    draw_areas(ax, ctx)
    for neighbour in NEIGHBOURS:
        start = np.array(buses.loc[neighbour, ["x", "y"]], dtype=float)
        end = np.array(buses.loc[GATEWAY[neighbour], ["x", "y"]], dtype=float)
        direction = (end - start) / np.linalg.norm(end - start)
        normal = np.array([-direction[1], direction[0]])
        length = min(1.0, np.linalg.norm(end - start) - 0.45)
        for twh, sign, colour, into in ((imp_twh[neighbour], 1, BLUE, True), (exp_twh[neighbour], -1, RED, False)):
            if twh < 0.05:
                continue
            offset = normal * 0.11 * sign
            a, b = start + offset + direction * 0.22, start + offset + direction * (0.22 + length)
            tail, head = (a, b) if into else (b, a)
            ax.add_patch(FancyArrowPatch(tail, head, arrowstyle="-|>", mutation_scale=10 + twh * 0.5,
                                         lw=1.0 + twh * 0.4, color=colour, zorder=6, shrinkA=0, shrinkB=0))
            mid = (a + b) / 2 + normal * sign * (0.2 + twh * 0.008)
            ax.text(*mid, f"{twh:.1f}", fontsize=8.5, color=INK, ha="center", va="center", zorder=7,
                    fontweight="bold", path_effects=halo(2.4))
    draw_buses(ax, network)
    kinds = [
        Line2D([], [], color=BLUE, lw=3, label="Import into Tamil Nadu (TWh)"),
        Line2D([], [], color=RED, lw=3, label="Export from Tamil Nadu (TWh)"),
    ]
    ax.legend(handles=kinds, loc="lower right", fontsize=8, handlelength=2.6, borderaxespad=0.2)
    map_frame(ax)
    total_in, total_out = imp_twh.sum(), exp_twh.sum()
    map_title(ax, "Interstate exchange: the fixed annual schedule",
              f"TWh at the neighbour buses, FY2025-26: imports {total_in:.1f}, exports {total_out:.1f}, "
              f"net {total_in - total_out:.1f}. Puducherry has no flows.")
    return fig


def fig_exchange_monthly(ctx: Context):
    imports, exports = exchange_by_neighbour(ctx.model)
    monthly_in = imports.groupby(imports.index.to_period("M")).sum().reindex(MONTHS) / 1e6
    monthly_out = exports.groupby(exports.index.to_period("M")).sum().reindex(MONTHS) / 1e6
    fig, ax = figure(9.0, 4.4, "Interstate exchange by month and neighbour",
                     "TWh of the fixed schedule: imports above zero, exports below; the line is the net import.")
    x = np.arange(len(MONTHS))
    up, down = np.zeros(len(MONTHS)), np.zeros(len(MONTHS))
    for colour, neighbour in zip(SERIES, NEIGHBOURS, strict=False):
        ax.bar(x, monthly_in[neighbour], bottom=up, color=colour, width=0.7, edgecolor=SURFACE, linewidth=1,
               label=neighbour)
        ax.bar(x, -monthly_out[neighbour], bottom=-down, color=colour, width=0.7, edgecolor=SURFACE, linewidth=1)
        up += monthly_in[neighbour].values
        down += monthly_out[neighbour].values
    ax.plot(x, up - down, color=INK, marker="o", ms=4, lw=1.6, label="Net import")
    ax.axhline(0, color=AREA_EDGE, lw=1)
    ax.set_xticks(x, month_labels())
    ax.set_ylabel("TWh")
    ax.grid(axis="x", visible=False)
    ax.legend(ncols=5, loc="upper center", bbox_to_anchor=(0.5, 1.0))
    ax.set_ylim(-down.max() * 1.15, up.max() * 1.3)
    return fig


def fig_drawal_limit(ctx: Context):
    from interstate_drawal_limit import drawal_mw

    table = ctx.run_table("drawal_limit.csv").assign(snapshot=lambda d: pd.to_datetime(d.snapshot)).set_index(
        "snapshot")
    drawal = drawal_mw(ctx.run) / 1000
    fig, ax = figure(9.0, 3.6, "Tamil Nadu's drawal against Grid-India's import limit",
                     "GW per hour of the reference run: net import over the ties, interstate-connected stations and "
                     "wind and solar, against the month's total transfer capability (TTC).")
    ax.plot(drawal.index, drawal.values, color=BLUE, lw=0.5, label="Drawal")
    ax.step(table.index, table.limit_mw / 1000, where="post", color=INK, lw=1.6, label="Import limit (TTC)")
    month_axis(ax)
    ax.set_ylabel("GW")
    fig.legend(loc="outside lower center", ncols=2)
    return fig


# --------------------------------------------------------------------------- calibration and results

COMPARED = ["coal", "nuclear", "oil_gas", "hydro", "small_hydro", "bio_power", "solar", "wind"]


def fig_generation_vs_observed(ctx: Context):
    table = ctx.run_table("analysis/tables/generation_comparison.csv").set_index("carrier").loc[COMPARED]
    table = table.sort_values("observed_generation_gwh")
    fig, ax = figure(9.0, 4.2, "Annual generation: model against observed",
                     "TWh, FY2025-26. Reference run; observed: NITI Dashboard (coal gross of auxiliary "
                     "consumption, as is the model value).")
    y = np.arange(len(table))
    model, observed = table.modeled_generation_gwh / 1000, table.observed_generation_gwh / 1000
    ax.barh(y + 0.19, model, height=0.36, color=MODEL, label="Model", edgecolor=SURFACE)
    ax.barh(y - 0.19, observed, height=0.36, color=MUTED, label="Observed", edgecolor=SURFACE)
    for yi, m, o in zip(y, model, observed, strict=False):
        change = (m - o) / o
        ax.text(max(m, o) + 0.6, yi, "0%" if abs(change) < 0.0005 else f"{change:+.1%}", va="center",
                fontsize=8, color=INK_2)
    ax.set_yticks(y, [CARRIER_LABELS[c].replace(" incl. pumped-storage discharge", "") for c in table.index])
    ax.set_xlabel("TWh")
    ax.set_xlim(0, max(model.max(), observed.max()) * 1.12)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right")
    return fig


def fig_generation_monthly(ctx: Context):
    fig, axes = figure(9.0, 5.6, "Monthly generation: model against observed",
                       "GWh per month. Reference run; observed: NITI Dashboard.", nrows=2, ncols=2, sharex=True)
    x = np.arange(len(MONTHS))
    for ax, carrier in zip(axes.flat, ["coal", "hydro", "solar", "wind"], strict=False):
        gen = observed_and_model(ctx, carrier)
        ax.plot(x, gen.modeled_gwh.values, color=MODEL, marker="o", ms=3.5)
        ax.plot(x, gen.observed_gwh.values, color=OBSERVED, marker="o", ms=3.5, ls=(0, (4, 2)))
        ax.set_title(CARRIER_LABELS[carrier].replace(" incl. pumped-storage discharge", ""))
        ax.set_ylim(0, max(gen.max()) * 1.15)
        ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
        ax.set_xticks(x, month_labels())
    fig.legend(handles=[Line2D([], [], color=MODEL, marker="o", ms=3.5, label="Model"),
                        Line2D([], [], color=OBSERVED, marker="o", ms=3.5, ls=(0, (4, 2)), label="Observed")],
               loc="outside lower center", ncols=2)
    return fig


def corridor_flows(network: pypsa.Network) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hourly net flow and per-line loading of the corridors between areas, at area level."""
    lines = network.lines.assign(a0=lambda d: d.bus0.map(area_of), a1=lambda d: d.bus1.map(area_of),
                                 limit=lambda d: d.s_nom * d.s_max_pu)
    lines = lines[lines.a0 != lines.a1]
    flows, loading = {}, {}
    for (a, b), group in lines.groupby(lines.apply(lambda r: tuple(sorted((r.a0, r.a1))), axis=1)):
        sign = np.where(group.a0 == a, 1.0, -1.0)
        p0 = network.lines_t.p0[group.index]
        flows[(a, b)] = (p0 * sign).sum(axis=1)
        loading[(a, b)] = (p0.abs() / group.limit).max(axis=1)
    return pd.DataFrame(flows), pd.DataFrame(loading)


def fig_flow_map(ctx: Context):
    network = ctx.run
    buses = network.buses
    flows, loading = corridor_flows(network)
    fig, ax = plt.subplots(figsize=(7.2, 8.4))
    draw_areas(ax, ctx)
    for (a, b) in flows.columns:
        net = flows[(a, b)].sum() / 1e6
        src, dst = (a, b) if net >= 0 else (b, a)
        p_src = np.array(buses.loc[src, ["x", "y"]], dtype=float)
        p_dst = np.array(buses.loc[dst, ["x", "y"]], dtype=float)
        hours = int((loading[(a, b)] >= 0.99).sum())
        ax.add_patch(FancyArrowPatch(p_src, p_dst, arrowstyle="-|>", mutation_scale=9 + abs(net) * 0.6,
                                     lw=0.8 + abs(net) * 0.5, color=CORRIDOR, zorder=3, shrinkA=7, shrinkB=7))
        mid = (p_src + p_dst) / 2
        label = f"{abs(net):.1f}" + (f"\n{hours:,} h at limit" if hours else "")
        ax.text(*mid, label, fontsize=7.2, color=INK if hours == 0 else RED, ha="center", va="center", zorder=7,
                path_effects=halo(2.2), fontweight="bold" if hours else "normal")
    # Net interstate flow per neighbour, over all its ties.
    tn = set(buses.index[buses.kind.fillna("").str.startswith("TN balancing area")])
    links = network.links[network.links.carrier.isin(["AC", "DC"])]
    for neighbour in NEIGHBOURS:
        inward = links.index[(links.bus0 == neighbour) & links.bus1.isin(tn)]
        outward = links.index[(links.bus1 == neighbour) & links.bus0.isin(tn)]
        net = (-network.links_t.p1[inward].sum().sum() - network.links_t.p0[outward].sum().sum()) / 1e6
        start = np.array(buses.loc[neighbour, ["x", "y"]], dtype=float)
        end = np.array(buses.loc[GATEWAY[neighbour], ["x", "y"]], dtype=float)
        tail, head = (start, end) if net >= 0 else (end, start)
        ax.add_patch(FancyArrowPatch(tail, head, arrowstyle="-|>", mutation_scale=9 + abs(net) * 0.5,
                                     lw=0.8 + abs(net) * 0.4, color=TIE, zorder=2, shrinkA=8, shrinkB=8))
        mid = start + (end - start) * 0.35
        ax.text(*mid, f"{abs(net):.1f}", fontsize=7.5, color=INK, ha="center", va="center", zorder=7,
                path_effects=halo(2.2))
    draw_buses(ax, network)
    kinds = [
        Line2D([], [], color=CORRIDOR, lw=3, label="Net flow between areas (TWh)"),
        Line2D([], [], color=TIE, lw=3, label="Net flow over a neighbour's ties (TWh)"),
    ]
    ax.legend(handles=kinds, loc="lower right", fontsize=8, handlelength=2.6, borderaxespad=0.2)
    map_frame(ax)
    map_title(ax, "Annual net flows in the reference run",
              "Net energy over FY2025-26 (TWh) in the net direction. In red: hours in which a circuit of the "
              "corridor is at its limit.")
    return fig


def tn_supply(network: pypsa.Network) -> tuple[pd.DataFrame, pd.Series]:
    """Hourly supply into the Tamil Nadu buses by carrier (MW) and Tamil Nadu demand (MW)."""
    buses = network.buses
    tn = buses.index[buses.kind.fillna("").str.startswith("TN balancing area")]
    gens = network.generators[network.generators.bus.isin(tn)]
    carrier = gens.carrier.replace({"hydro_run_of_river": "hydro", "small_hydro": "other_res",
                                    "bio_power": "other_res"})
    supply = network.generators_t.p[gens.index].T.groupby(carrier).sum().T
    links = network.links
    turbines = links.index[links.carrier.eq("hydro_turbine") & links.bus1.isin(tn)]
    pumps = links.index[links.carrier.eq("hydro_pump") & links.bus0.isin(tn)]
    supply["hydro"] = supply.get("hydro", 0) - network.links_t.p1[turbines].sum(axis=1)
    supply["hydro"] += network.storage_units_t.p.sum(axis=1)
    supply["storage_charging"] = -network.links_t.p0[pumps].sum(axis=1)
    ties = links[links.carrier.isin(["AC", "DC"])]
    inward = ties.index[~ties.bus0.isin(tn) & ties.bus1.isin(tn)]
    outward = ties.index[ties.bus0.isin(tn) & ~ties.bus1.isin(tn)]
    supply["imports"] = -network.links_t.p1[inward].sum(axis=1) - network.links_t.p0[outward].sum(axis=1)
    loads = network.loads.index[network.loads.bus.isin(tn)]
    demand = network.loads_t.p[loads].sum(axis=1)
    return supply, demand


STACK = ["nuclear", "coal", "oil_gas", "diesel", "other_res", "hydro", "wind", "solar", "imports",
         "unserved_energy"]
STACK_COLOURS = {**CARRIER_COLORS, "other_res": CARRIER_COLORS["bio_power"]}
STACK_LABELS = {**CARRIER_LABELS, "other_res": "Bio-power and small hydro", "hydro": "Hydro",
                "storage_charging": "Pumping", "imports": "Net imports"}
DISPATCH_WEEKS = {"Dry season: 7–13 April 2025": "2025-04-07", "Southwest monsoon: 7–13 July 2025": "2025-07-07"}


def fig_dispatch_weeks(ctx: Context):
    supply, demand = tn_supply(ctx.run)
    fig, axes = figure(9.0, 6.8, "Hourly supply in two weeks of the reference run",
                       "GW, Tamil Nadu's nine areas. Net imports below zero are net exports; the line is demand.",
                       nrows=2, ncols=1)
    for ax, (title, start) in zip(axes, DISPATCH_WEEKS.items(), strict=False):
        window = slice(pd.Timestamp(start), pd.Timestamp(start) + pd.Timedelta(hours=167))
        week = supply.loc[window] / 1000
        positive = week.clip(lower=0)
        negative = week.clip(upper=0)
        hours = week.index
        base_up = np.zeros(len(week))
        base_down = np.zeros(len(week))
        for carrier in STACK + ["storage_charging"]:
            if carrier not in week or not week[carrier].abs().gt(1e-3).any():
                continue
            colour = STACK_COLOURS[carrier]
            ax.fill_between(hours, base_up, base_up + positive[carrier], color=colour, lw=0, step="post",
                            label=STACK_LABELS.get(carrier, carrier))
            base_up += positive[carrier].values
            if negative[carrier].lt(0).any():
                ax.fill_between(hours, base_down + negative[carrier], base_down, color=colour, lw=0, step="post")
                base_down += negative[carrier].values
        ax.step(hours, demand.loc[window] / 1000, where="post", color=INK, lw=1.4, label="Demand")
        ax.axhline(0, color=AREA_EDGE, lw=0.8)
        ax.set_title(title)
        ax.xaxis.set_major_locator(mdates.DayLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%a %d"))
        ax.margins(x=0)
        ax.set_ylabel("GW")
    handles, labels = axes[0].get_legend_handles_labels()
    more_h, more_l = axes[1].get_legend_handles_labels()
    for handle, label in zip(more_h, more_l, strict=True):
        if label not in labels:
            handles.append(handle)
            labels.append(label)
    fig.legend(handles, labels, loc="outside lower center", ncols=6)
    return fig


def fig_corridor_loading(ctx: Context):
    network = ctx.run
    lines = network.lines.assign(limit=lambda d: d.s_nom * d.s_max_pu)
    loading = network.lines_t.p0.abs() / lines.limit * 100
    top = loading.quantile(0.95).sort_values(ascending=False).index[:6]
    fig, ax = figure(9.0, 4.0, "Loading duration curves of the most loaded circuits",
                     "Hourly flow as % of the operating limit, sorted; reference run with two voltage levels. "
                     "ICT: the area's transformers.")
    hours = np.arange(1, len(loading) + 1)
    for colour, name in zip(SERIES, top, strict=False):
        ax.plot(hours, np.sort(loading[name].values)[::-1], color=colour, lw=1.8,
                label=name.replace(" 400/230+110 kV", ""))
    ax.axhline(100, color=MUTED, lw=1, ls=(0, (4, 3)))
    ax.set_xlim(0, len(loading))
    ax.set_ylim(0, 105)
    ax.set_xlabel("Hours of the year")
    ax.set_ylabel("% of limit")
    ax.xaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    fig.legend(loc="outside lower center", ncols=3)
    return fig


def fig_prices(ctx: Context):
    network = ctx.run
    price = network.buses_t.marginal_price[AREAS]
    loads = network.loads.index[network.loads.bus.isin(AREAS)]
    weights = network.loads_t.p[loads].T.groupby(network.loads.loc[loads, "bus"]).sum().T[AREAS]
    model = (price * weights).sum(axis=1) / weights.sum(axis=1)
    iex = pd.read_csv(IEX_PRICES, parse_dates=["timestamp"]).set_index("timestamp").price_inr_per_mwh
    iex = iex.reindex(model.index)
    fig, (left, right) = figure(9.0, 3.8, "Tamil Nadu price: model against the IEX day-ahead market",
                                "INR/MWh. Model: demand-weighted mean of the nine areas' marginal prices, reference "
                                "run. IEX: Tamil Nadu's bid area.", ncols=2)
    hours = np.arange(1, len(model) + 1)
    left.plot(hours, np.sort(model.values)[::-1], color=MODEL, lw=1.8, label="Model")
    left.plot(hours, np.sort(iex.dropna().values)[::-1][: len(hours)], color=OBSERVED, lw=1.6, ls=(0, (4, 2)),
              label="IEX day-ahead")
    left.set_title("Price duration curve")
    left.set_xlabel("Hours of the year")
    left.set_xlim(0, len(hours))
    left.xaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    right.plot(range(24), model.groupby(model.index.hour).mean().values, color=MODEL, label="Model")
    right.plot(range(24), iex.groupby(iex.index.hour).mean().values, color=OBSERVED, ls=(0, (4, 2)),
               label="IEX day-ahead")
    right.set_title("Average day")
    right.set_xlabel("Hour of day")
    right.set_xticks(range(0, 24, 3))
    right.set_xlim(0, 23)
    for ax in (left, right):
        ax.set_ylim(0, 12_000)
        ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    left.legend(loc="upper right")
    return fig


# --------------------------------------------------------------------------- registry and command line


@dataclass(frozen=True)
class Figure:
    draw: Callable
    needs_run: bool = False


FIGURES: dict[str, Figure] = {
    "overview_map": Figure(fig_overview_map),
    "network_map": Figure(fig_network_map),
    "demand_by_area_map": Figure(fig_demand_by_area_map),
    "demand_heatmap": Figure(fig_demand_heatmap),
    "demand_monthly": Figure(fig_demand_monthly),
    "capacity_maps": Figure(fig_capacity_maps),
    "capacity_mix": Figure(fig_capacity_mix),
    "supply_curve": Figure(fig_supply_curve),
    "renewable_cf_maps": Figure(fig_renewable_cf_maps),
    "solar_daily_profiles": Figure(fig_solar_daily_profiles),
    "exchange_map": Figure(fig_exchange_map),
    "exchange_monthly": Figure(fig_exchange_monthly),
    "coal_monthly": Figure(fig_coal_monthly, needs_run=True),
    "thermal_targets": Figure(fig_thermal_targets, needs_run=True),
    "hydro_storage": Figure(fig_hydro_storage, needs_run=True),
    "wind_monthly": Figure(fig_wind_monthly, needs_run=True),
    "two_level_map": Figure(fig_two_level_map, needs_run=True),
    "drawal_limit": Figure(fig_drawal_limit, needs_run=True),
    "generation_vs_observed": Figure(fig_generation_vs_observed, needs_run=True),
    "generation_monthly": Figure(fig_generation_monthly, needs_run=True),
    "flow_map": Figure(fig_flow_map, needs_run=True),
    "dispatch_weeks": Figure(fig_dispatch_weeks, needs_run=True),
    "corridor_loading": Figure(fig_corridor_loading, needs_run=True),
    "prices": Figure(fig_prices, needs_run=True),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("names", nargs="*", help="figures to draw (default: all)")
    parser.add_argument("--network", type=Path, default=ROOT / "model")
    parser.add_argument("--run", type=Path, default=REFERENCE_RUN,
                        help="solved full-year run folder with stitched_network.nc")
    parser.add_argument("--output", type=Path, default=FIGURES_DIR)
    parser.add_argument("--list", action="store_true", help="list the figures and exit")
    args = parser.parse_args()
    if args.list:
        for name, spec in FIGURES.items():
            print(f"{name}{'  (needs a run)' if spec.needs_run else ''}")
        return
    unknown = set(args.names) - set(FIGURES)
    if unknown:
        parser.error(f"unknown figure(s): {', '.join(sorted(unknown))}")
    logging.getLogger("pypsa").setLevel(logging.ERROR)
    setup_style()
    ctx = Context(args.network, args.run)
    args.output.mkdir(parents=True, exist_ok=True)
    for name in args.names or FIGURES:
        spec = FIGURES[name]
        if spec.needs_run and not ctx.has_run:
            print(f"skip {name}: no stitched_network.nc or solved_network.nc in {args.run}")
            continue
        fig = spec.draw(ctx)
        path = args.output / f"{name}.png"
        fig.savefig(path, dpi=DPI, bbox_inches="tight", pad_inches=0.12)
        plt.close(fig)
        print(f"wrote {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")


if __name__ == "__main__":
    main()
