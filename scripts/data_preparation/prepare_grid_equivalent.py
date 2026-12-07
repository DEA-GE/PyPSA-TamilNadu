"""Reactances for the two-level grid's corridors and transformer branches from the substation network.

    python scripts/data_preparation/prepare_grid_equivalent.py

The model joins each area's 400 kV bus and 230 kV bus by one transformer
branch and joins areas by one line per voltage level, each with the parallel
reactance of its own circuits or transformer units. Inside an area every
substation is one point, so a 230 kV corridor starts where the area's
transformers are, and in the linear power flow it carries a larger share of
a transfer than the real grid gives it.

This script takes the substation network of
``data/model_inputs/tn_substation_branches_FY2025_26.csv``
(``prepare_tn_substation_network.py``), computes for every transfer between
two of the model's buses how the flow splits over the model's branches
(power transfer distribution factors, PTDFs), and fits one reactance per
model branch so that the model's own PTDFs come as close as possible to
these. A transfer from a model bus is spread over its substations by a shift
key:

- ``uniform``: equally over the bus's substations;
- ``load``: 230 kV substations by the 110 kV substations around them (the
  OpenStreetMap substations of the area, each counted at its nearest 230 kV
  substation), 400 kV substations equally;
- ``generation``: 230 kV substations by the wind turbines and solar plants
  around them (OpenStreetMap, each at its nearest 230 kV substation, scaled
  to the area's wind and solar capacity), 400 kV substations by the plants
  connected there;
- ``mixed``: the mean of ``load`` and ``generation``, the default.

Writes data/model_inputs/tn_grid_equivalent_FY2025_26.csv: per model branch
the parallel reactance of its circuits (``x_circuits``, what the model uses
now), the fitted reactance for each key, and the fit errors.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
BRANCHES = ROOT / "data" / "model_inputs" / "tn_substation_branches_FY2025_26.csv"
KEYS = ROOT / "data" / "source" / "srldc_transmission_elements" / "tn_substation_keys.csv"
OUTPUT = ROOT / "data" / "model_inputs" / "tn_grid_equivalent_FY2025_26.csv"
UPPER_SUFFIX = " 400kV"
KEY_CHOICES = ("uniform", "load", "generation", "mixed")
REGULARISATION = 0.02  # weight of log(x / x_circuits) against the PTDF errors


def zone_of(node: str, area: str) -> str:
    level = node.rsplit("|", 1)[1]
    return area if level == "230" else area + UPPER_SUFFIX


def incidence(bus0: pd.Series, bus1: pd.Series, nodes: pd.Index) -> np.ndarray:
    matrix = np.zeros((len(bus0), len(nodes)))
    position = pd.Series(np.arange(len(nodes)), index=nodes)
    matrix[np.arange(len(bus0)), position[bus0].to_numpy()] = 1.0
    matrix[np.arange(len(bus1)), position[bus1].to_numpy()] = -1.0
    return matrix


def ptdf(bus0: pd.Series, bus1: pd.Series, x: np.ndarray, nodes: pd.Index, slack: str) -> np.ndarray:
    """Branch flow per unit injection at each node, withdrawn at ``slack`` (branches x nodes)."""
    a = incidence(bus0, bus1, nodes)
    y = 1.0 / np.asarray(x, dtype=float)
    keep = np.asarray(nodes != slack)
    b = a.T @ (y[:, None] * a)
    result = np.zeros((len(x), len(nodes)))
    result[:, keep] = (y[:, None] * a[:, keep]) @ np.linalg.inv(b[np.ix_(keep, keep)])
    return result


class Network:
    """The substation network with its model buses (zones) and model branches (groups)."""

    def __init__(self, branches: pd.DataFrame) -> None:
        self.branches = branches.reset_index(drop=True)
        nodes = pd.concat([branches.bus0, branches.bus1]).drop_duplicates().sort_values()
        self.nodes = pd.Index(nodes)
        area = pd.concat([branches.set_index("bus0").area0, branches.set_index("bus1").area1])
        area = area[~area.index.duplicated()]
        self.zone = pd.Series([zone_of(n, area[n]) for n in self.nodes], index=self.nodes)
        self.zones = pd.Index(sorted(self.zone.unique()))
        grouped = self.branches[self.branches.model_branch.notna() & self.branches.model_branch.ne("")]
        self.groups = pd.Index(sorted(grouped.model_branch.unique()))
        ends = {}
        for name, members in grouped.groupby("model_branch"):
            first = members.iloc[0]
            z0, z1 = self.zone[first.bus0], self.zone[first.bus1]
            ends[name] = (z0, z1) if first.sign > 0 else (z1, z0)
        self.ends = pd.DataFrame(ends, index=["bus0", "bus1"]).T.reindex(self.groups)
        # group matrix: group flow (bus0 -> bus1 of the model branch) = G @ branch flows
        g = np.zeros((len(self.groups), len(self.branches)))
        position = pd.Series(np.arange(len(self.groups)), index=self.groups)
        for i, row in grouped.iterrows():
            g[position[row.model_branch], i] = float(row.sign)
        self.g = g
        x = grouped.groupby("model_branch").x_ohm.apply(lambda s: 1.0 / (1.0 / s).sum())
        self.x_circuits = x.reindex(self.groups)

    def zonal_ptdf(self, keys: pd.DataFrame, reference: str) -> pd.DataFrame:
        """Model-branch flow per unit transfer from each zone to ``reference`` (groups x zones)."""
        slack = self.nodes[0]
        nodal = ptdf(self.branches.bus0, self.branches.bus1, self.branches.x_ohm.to_numpy(), self.nodes, slack)
        weights = keys.reindex(index=self.nodes, columns=self.zones).fillna(0.0).to_numpy()
        zonal = self.g @ nodal @ weights
        zonal = zonal - zonal[:, [self.zones.get_loc(reference)]]
        return pd.DataFrame(zonal, index=self.groups, columns=self.zones)

    def reduced_ptdf(self, x: np.ndarray, reference: str) -> pd.DataFrame:
        result = ptdf(self.ends.bus0, self.ends.bus1, x, self.zones, reference)
        return pd.DataFrame(result, index=self.groups, columns=self.zones)


def uniform_keys(network: Network) -> pd.DataFrame:
    keys = pd.get_dummies(network.zone).astype(float)
    return keys / keys.sum()


# ------------------------------------------------------------------ key weights
POLYGONS = ROOT / "data" / "source" / "TamilNadu_9BAs.gpkg"
ICED = ROOT / "data" / "source" / "TamilNadu_ICED_all_source_1782910007272_prayas_OSM_validated.xlsx"
SUBSTATIONS = ROOT / "data" / "source" / "srldc_transmission_elements" / "tn_substations.csv"
MATCH_SCORE = 0.85
# OpenStreetMap names that the name match misses.
OSM_NAMES = {
    "CHECKANURANI": "Madurai (Cheackanurani)",
    "KAMUTHI": "Kamudi",
    "S V CHATHRAM": "Sungavarchatram",
    "TTPS": "TuticorinTPS",
    "TTPS-AUTO": "Tuticorin Auto",
    "NNTPP": "New Neyveli Thermal Power Plant",
    "NLC STG2": "Neyveli Thermal Station II",
    "NLC STG2 EXP": "Neyveli2Expansion",
    "NLC STG1 EXP": "Neyveli Thermal Station I Expansion",
    "NLC TNEB": "Neyveli TNEB",
    "ALUNDUR": "Alundur",
    "OTHAKALMANDAPAM": "TNEB Power Station-Othakalmandapam",
}
_STOP = (r"\b(SUB ?STATION|SUBSTATION|SS|SUB|STATION|KV|PGCIL|POWERGRID|TANTRANSCO|TNEB|TANGEDCO|NEW|LTD|"
         r"LIMITED|PS|TPS|STPP|STAGE|STG|GIS|AUTO|PG|TN)\b")


def _name_key(text: object) -> str:
    import re

    text = re.sub(r"\(.*?\)", " ", str(text).upper())
    text = re.sub(r"[\d/\-_.,]+", " ", text)
    return re.sub(r"[^A-Z]", "", re.sub(_STOP, " ", text))


def osm_key_weights(osm_path: Path, branches: pd.DataFrame) -> pd.DataFrame:
    """Per substation bus: coordinates and the 110 kV substations, wind turbines and solar MW nearest to it.

    Substations take the OpenStreetMap substation or plant of the same area
    whose name matches best (score >= 0.85, or ``OSM_NAMES``); the others take
    the mean position of their matched neighbours. Each OSM 110 kV substation,
    wind turbine and solar plant (the plant inventory's OSM sheets) counts at
    the nearest 230 kV bus of its area.
    """
    import difflib

    import geopandas as gpd

    polygons = gpd.read_file(POLYGONS)[["BA_NAME", "geometry"]].rename(columns={"BA_NAME": "ba"})
    osm = gpd.read_file(osm_path)
    points = osm[osm["power"].isin(["substation", "plant"])][["name", "voltage", "power", "geometry"]].copy()
    points["geometry"] = points.geometry.representative_point()
    points = gpd.sjoin(points.to_crs(polygons.crs), polygons, how="inner", predicate="within").to_crs(32644)
    voltage = points.voltage.fillna("")
    high = points[voltage.str.contains("400000|230000|220000|765000") | points["power"].eq("plant")].copy()
    high["key"] = high.name.map(_name_key)
    substations = pd.read_csv(SUBSTATIONS)
    rows = []
    for sub in substations.itertuples():
        options = high[high["ba"].eq(sub.area) & high.key.ne("")]
        wanted, best, score = _name_key(sub.substation), None, 0.0
        if sub.substation in OSM_NAMES:
            named = options[options.name.eq(OSM_NAMES[sub.substation])]
            best, score = (named.iloc[0], 1.0) if len(named) else (None, 0.0)
        else:
            for option in options.itertuples():
                value = difflib.SequenceMatcher(None, wanted, option.key).ratio()
                if min(len(wanted), len(option.key)) >= 5 and (option.key.startswith(wanted)
                                                                or wanted.startswith(option.key)):
                    value = max(value, 0.9)
                if value > score:
                    best, score = option, value
        matched = best is not None and score >= MATCH_SCORE
        rows.append({"substation": sub.substation, "area": sub.area,
                     "x": best.geometry.x if matched else np.nan, "y": best.geometry.y if matched else np.nan,
                     "position": f"OSM '{best['name'] if isinstance(best, pd.Series) else best.name}'" if matched else ""})
    table = pd.DataFrame(rows).set_index("substation")
    neighbours = {}
    for row in branches.itertuples():
        a, b = row.bus0.rsplit("|", 1)[0], row.bus1.rsplit("|", 1)[0]
        neighbours.setdefault(a, set()).add(b)
        neighbours.setdefault(b, set()).add(a)
    for _ in range(4):
        missing = table.index[table.x.isna()]
        for name in missing:
            known = [n for n in neighbours.get(name, ()) if n in table.index and pd.notna(table.at[n, "x"])]
            if known:
                table.loc[name, ["x", "y"]] = table.loc[known, ["x", "y"]].mean().to_numpy()
                table.at[name, "position"] = "mean of neighbours " + ", ".join(sorted(known)[:3])
    buses = pd.concat([branches.bus0, branches.bus1]).drop_duplicates()
    lower = buses[buses.str.endswith("|230")].str.rsplit("|", n=1).str[0]
    lower = table.loc[table.index.intersection(lower)].dropna(subset=["x"])

    def nearest(x: np.ndarray, y: np.ndarray, area: np.ndarray, weight: np.ndarray) -> pd.Series:
        counts = pd.Series(0.0, index=lower.index)
        for a in np.unique(area):
            here = lower[lower.area.eq(a)]
            if here.empty:
                continue
            pick = area == a
            d = (x[pick, None] - here.x.to_numpy()) ** 2 + (y[pick, None] - here.y.to_numpy()) ** 2
            counts = counts.add(pd.Series(weight[pick], index=here.index[d.argmin(axis=1)]).groupby(level=0).sum(),
                                fill_value=0.0)
        return counts

    sub110 = points[voltage.str.contains("110000") & points["power"].eq("substation")]
    load = nearest(sub110.geometry.x.to_numpy(), sub110.geometry.y.to_numpy(), sub110["ba"].to_numpy(),
                   np.ones(len(sub110)))
    re_points = []
    for sheet, mw in (("Overpass Wind Turbines", "Proxy MW"), ("Overpass Solar Plants", "Estimated MW")):
        frame = pd.read_excel(ICED, sheet_name=sheet, header=3).dropna(subset=["Latitude", "Longitude"])
        geo = gpd.GeoDataFrame(frame, geometry=gpd.points_from_xy(frame.Longitude, frame.Latitude), crs=4326)
        geo = gpd.sjoin(geo, polygons, how="inner", predicate="within").to_crs(32644)
        weight = pd.to_numeric(geo[mw], errors="coerce").fillna(0.0).to_numpy()
        re_points.append(nearest(geo.geometry.x.to_numpy(), geo.geometry.y.to_numpy(), geo["ba"].to_numpy(), weight))
    table["load_110kv_substations"] = load.reindex(table.index).fillna(0.0)
    table["wind_mw_osm"] = re_points[0].reindex(table.index).fillna(0.0)
    table["solar_mw_osm"] = re_points[1].reindex(table.index).fillna(0.0)
    return table.reset_index()


def fit(network: Network, target: pd.DataFrame, reference: str) -> pd.Series:
    """Reactance per model branch whose reduced-model PTDFs best match ``target``."""
    x0 = network.x_circuits.to_numpy()
    columns = [z for z in network.zones if z != reference]

    def residual(theta: np.ndarray) -> np.ndarray:
        model = network.reduced_ptdf(x0 * np.exp(theta), reference)[columns].to_numpy()
        return np.concatenate([(model - target[columns].to_numpy()).ravel(), REGULARISATION * theta])

    solution = least_squares(residual, np.zeros(len(x0)), bounds=(np.log(0.05), np.log(50.0)))
    return pd.Series(x0 * np.exp(solution.x), index=network.groups)


# --------------------------------------------------------------------- keys
PLANT_LEVELS = ROOT / "data" / "source" / "srldc_transmission_elements" / "tn_plant_connection_levels.csv"
ISTS_PLANTS = ROOT / "data" / "model_inputs" / "tn_ists_re_plants_FY2025_26.csv"
GENERATORS = ROOT / "model" / "generators.csv"


def plant_capacity_by_bus(network: Network) -> pd.Series:
    """MW of the 400/765 kV plants at each substation bus (tn_plant_connection_levels.csv ``node``)."""
    import re

    levels = pd.read_csv(PLANT_LEVELS)
    generators = pd.read_csv(GENERATORS, index_col="name")
    plants = pd.read_csv(ISTS_PLANTS)
    names = pd.Series(plants.capacity_mw.to_numpy(),
                      index="ists_re_plant__" + plants.seller.str.lower().str.replace(r"[^a-z0-9]+", "_", regex=True))
    capacity = pd.concat([generators.p_nom, names])
    result = {}
    for row in levels.itertuples():
        mw = capacity[capacity.index.str.contains(row.pattern, regex=True, flags=re.IGNORECASE)].sum()
        bus = next((f"{row.node}|{level}" for level in ("400", "765") if f"{row.node}|{level}" in network.nodes), None)
        if bus is None:
            raise ValueError(f"No 400/765 kV bus for plant node {row.node}")
        result[bus] = result.get(bus, 0.0) + float(mw)
    return pd.Series(result)


def shift_keys(network: Network, weights: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Share of each zone's injection at each of its buses (nodes x zones), for one key ``kind``."""
    if kind == "mixed":
        return (shift_keys(network, weights, "load") + shift_keys(network, weights, "generation")) / 2.0
    zone = network.zone
    level = pd.Series(network.nodes.str.rsplit("|", n=1).str[1], index=network.nodes)
    substation = pd.Series(network.nodes.str.rsplit("|", n=1).str[0], index=network.nodes)
    w = weights.set_index("substation")
    value = pd.Series(1.0, index=network.nodes)
    if kind in ("load", "generation"):
        lower = level.eq("230")
        if kind == "load":
            value[lower] = substation[lower].map(w.load_110kv_substations).fillna(0.0)
        else:
            generators = pd.read_csv(GENERATORS)
            fleet = generators[generators.carrier.isin(["wind", "solar"])].groupby(["bus", "carrier"]).p_nom.sum()
            for area_bus in network.zones[~network.zones.str.endswith(UPPER_SUFFIX)]:
                here = network.nodes[lower & zone.eq(area_bus)]
                value[here] = 0.0
                for carrier, column in (("wind", "wind_mw_osm"), ("solar", "solar_mw_osm")):
                    osm = substation[here].map(w[column]).fillna(0.0)
                    if osm.sum() > 0:
                        value[here] += fleet.get((area_bus, carrier), 0.0) * osm / osm.sum()
            plants = plant_capacity_by_bus(network)
            upper = ~lower
            value[upper] = 0.0
            value[plants.index] = plants
        empty = value.groupby(zone).transform("sum").le(0)
        value[empty] = 1.0  # a zone without weights takes all its buses equally
    keys = pd.DataFrame(0.0, index=network.nodes, columns=network.zones)
    for z in network.zones:
        here = zone.eq(z)
        keys.loc[here, z] = value[here] / value[here].sum()
    return keys


def transfer_shares(table: pd.DataFrame, pairs: list[tuple[str, str]], branches: list[str]) -> pd.DataFrame:
    return pd.DataFrame({f"{a} -> {b}": table[a] - table[b] for a, b in pairs}).loc[branches]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--osm", type=Path, help="OpenStreetMap power export (GeoJSON); recomputes the key weights")
    args = parser.parse_args()

    branches = pd.read_csv(BRANCHES)
    network = Network(branches)
    if args.osm:
        osm_key_weights(args.osm, branches).to_csv(KEYS, index=False, lineterminator="\n")
    weights = pd.read_csv(KEYS)
    reference = "Chennai North" + UPPER_SUFFIX
    before = network.reduced_ptdf(network.x_circuits.to_numpy(), reference)
    table = pd.DataFrame({"x_circuits": network.x_circuits, "bus0": network.ends.bus0, "bus1": network.ends.bus1})
    pairs = [("Madurai", "Trichy"), ("Madurai", "Chennai South"), ("Tirunelveli", "Chennai South"),
             ("Madurai" + UPPER_SUFFIX, "Trichy" + UPPER_SUFFIX)]
    watch = ["Madurai–Trichy (230 kV)", "Madurai–Trichy", "Madurai–Tirunelveli (230 kV)",
             "Madurai ICT 400/230+110 kV"]
    print("Share of a transfer on the corridors (model now):")
    print(transfer_shares(before, pairs, watch).round(2).to_string())
    for kind in KEY_CHOICES:
        target = network.zonal_ptdf(shift_keys(network, weights, kind), reference)
        x = fit(network, target, reference)
        after = network.reduced_ptdf(x.to_numpy(), reference)
        table[f"x_{kind}"] = x
        table[f"error_before_{kind}"] = (before - target).abs().max(axis=1)
        table[f"error_after_{kind}"] = (after - target).abs().max(axis=1)
        print(f"\nKey {kind}: substation network | fitted model")
        print(pd.concat({"substations": transfer_shares(target, pairs, watch),
                         "fitted": transfer_shares(after, pairs, watch)}, axis=1).round(2).to_string())
    table.rename_axis("model_branch").reset_index().to_csv(OUTPUT, index=False, lineterminator="\n")
    print(f"\nWrote {OUTPUT.name}")


if __name__ == "__main__":
    main()
