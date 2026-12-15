from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "data_preparation"))

import prepare_grid_equivalent as eq  # noqa: E402
import prepare_tn_substation_network as net  # noqa: E402
import two_level_grid as grid  # noqa: E402


# ------------------------------------------------------------ line list
def test_line_cells_join_split_names_and_conductors():
    cells = ["358", "TANTRANSCO", "400", "KAYATHAR", "400/230/110", "KANARPATTI", "1", "D/C", "TWIN ACSR MOOSE", "13",
             "787", "TANTRANSCO", "230", "SHOOLAGIRI", "GURUPARAPALLY", "1", "S/C", "SINGLE ACSR KUNDAH",
             "+ SINGLE ACSR ZEBRA", "23",
             "31", "KTL", "765@400", "TUMKUR-PG", "DHARAMAPURI", "1", "D/C", "HEXA ACSR ZEBRA", "204"]

    rows = net.parse_line_cells(cells).set_index("sno")

    assert rows.parsed.all()
    assert rows.loc[358, ["bus0", "bus1", "length_km"]].tolist() == ["KAYATHAR 400/230/110", "KANARPATTI", 13.0]
    assert rows.loc[787, "conductor"] == "SINGLE ACSR KUNDAH + SINGLE ACSR ZEBRA"
    assert rows.loc[31, ["kv", "kv_design"]].tolist() == [400, 765]


def test_line_impedance_matches_the_grid_workbook():
    # Karaikudi PG-Pudukottai (L0301): 49 km single Zebra at 230 kV, 58.96 ohm on 400 kV in the workbook.
    assert net.line_impedance(230, "SINGLE ACSR ZEBRA", "S/C", 49.0)[1] == pytest.approx(58.963, rel=1e-3)
    # A 765 kV line run at 400 kV keeps its ohm (Tumkur-Dharmapuri, 204 km, 52.05 ohm in the workbook).
    assert net.line_impedance(400, "HEXA ACSR ZEBRA", "D/C", 204.0, kv_design=765)[1] == pytest.approx(52.05, rel=1e-3)


def test_areas_follow_lines_inside_an_area_and_flag_conflicts():
    internal = pd.DataFrame({"bus0": ["A1", "B1"], "bus1": ["A2", "B2"]})
    circuits = pd.DataFrame({"line_id": ["L1", "L2"], "frm": ["A2", "B2"], "to": ["X", "A1"],
                             "ba_from": ["Madurai", "Trichy"], "ba_to": ["Trichy", "Madurai"]})
    yards = pd.DataFrame({"substation": ["A1"], "upper": ["A1"], "lower": ["A1"]})
    units = pd.DataFrame({"bus": ["A1"], "area": ["Madurai"]})
    hints = pd.DataFrame(columns=["substation", "area", "basis"])

    areas = net.assign_areas(internal, circuits, yards, units, hints, {"A1", "A2", "B1", "B2"}).set_index("substation")

    assert areas.loc[["A1", "A2"], "area"].tolist() == ["Madurai", "Madurai"]
    assert areas.loc["B1", "status"] == "ambiguous"  # B2 ends a Madurai-Trichy circuit only

    conflict = net.assign_areas(internal, circuits, yards, pd.DataFrame({"bus": ["A1"], "area": ["Erode"]}), hints,
                                {"A1", "A2", "B1", "B2"}).set_index("substation")
    assert conflict.loc["A2", "status"] == "conflict"  # A2 ends a Madurai-Trichy circuit, A1 is in Erode


# -------------------------------------------------------------- the fit
def test_ptdf_of_a_triangle():
    # Equal reactances: a transfer from a to c splits 2/3 direct, 1/3 via b.
    p = eq.ptdf(pd.Series(["a", "a", "b"]), pd.Series(["b", "c", "c"]), np.ones(3), pd.Index(["a", "b", "c"]), "c")

    assert p[:, 0] == pytest.approx([1 / 3, 2 / 3, 1 / 3])
    assert p[:, 2] == pytest.approx([0, 0, 0])


def _branches(extra_x: float | None = None) -> pd.DataFrame:
    """Two areas, each with a 400 kV and a 230 kV bus; optionally a second 230 kV substation in area A."""
    rows = [
        ("t A", "A1|400", "A1|230", 4.0, "A ICT 400/230+110 kV", 1, "A", "A"),
        ("t B", "B1|400", "B1|230", 5.0, "B ICT 400/230+110 kV", 1, "B", "B"),
        ("u", "A1|400", "B1|400", 3.0, "A–B", 1, "A", "B"),
        ("l", "A1|230", "B1|230", 10.0, "A–B (230 kV)", 1, "A", "B"),
    ]
    if extra_x:
        rows.append(("inside A", "A2|230", "A1|230", extra_x, "", 0, "A", "A"))
    return pd.DataFrame(rows, columns=["branch", "bus0", "bus1", "x_ohm", "model_branch", "sign", "area0", "area1"])


def test_fit_keeps_the_reactances_when_each_bus_is_one_substation():
    network = eq.Network(_branches())
    target = network.zonal_ptdf(eq.uniform_keys(network), "A 400kV")

    x = eq.fit(network, target, "A 400kV")

    assert x.to_numpy() == pytest.approx(network.x_circuits.to_numpy(), rel=1e-3)


def test_impedance_inside_an_area_shifts_flow_off_the_230kV_corridor():
    network = eq.Network(_branches(extra_x=20.0))
    keys = eq.uniform_keys(network)
    target = network.zonal_ptdf(keys, "A 400kV")
    before = network.reduced_ptdf(network.x_circuits.to_numpy(), "A 400kV")

    # Half of area A's 230 kV injection enters 20 ohm away: less of it takes the 230 kV corridor.
    share = lambda table: table.loc["A–B (230 kV)", "A"] - table.loc["A–B (230 kV)", "B"]
    assert share(target) < share(before)
    assert keys.sum().to_numpy() == pytest.approx(np.ones(len(network.zones)))


# ------------------------------------------------------ model option
def _two_level(tmp_path, monkeypatch, plant: bool) -> tuple[pypsa.Network, dict]:
    n = pypsa.Network()
    n.set_snapshots(pd.date_range("2025-04-01", periods=2, freq="h"))
    for name in ("A", "B"):
        n.add("Bus", name, v_nom=400.0, kind=grid.TN_KIND, carrier="AC")
    n.add("Bus", "Puducherry", v_nom=400.0, kind="neighbouring state", carrier="AC")
    n.add("Line", "A–B", bus0="A", bus1="B", x=1.0, r=0.1, s_nom=1300.0, s_max_pu=0.7, line_ids="L1 L2")
    for name, bus0, bus1 in (("B–Puducherry (AC tie) →", "B", "Puducherry"), ("B–Puducherry (AC tie) ←", "Puducherry", "B")):
        n.add("Link", name, bus0=bus0, bus1=bus1, p_nom=1300.0, efficiency=0.97, marginal_cost=241.81, carrier="AC",
              line_ids="L3 L4")
    if plant:
        n.add("Generator", "ists_re_plant__pool_wind", bus="A", p_nom=100.0)
    circuits = pd.DataFrame({"line_id": ["L1", "L2", "L3", "L4"], "kv": [400, 230, 400, 230],
                             "capacity_mw": [1000.0, 300.0, 1000.0, 260.0], "x_ohm": [2.0, 4.0, 3.0, 9.0],
                             "r_ohm": [0.2, 0.4, 0.3, 0.9], "b_siemens": [0.0] * 4}).set_index("line_id")
    monkeypatch.setattr(grid, "read_circuits", lambda path: circuits.assign(level=["upper", "lower"] * 2))
    units = pd.DataFrame({"area": ["A", "A", "B", "B", "A", "A", "A", "Puducherry", "Puducherry"],
                          "bus": ["S1", "S1", "S2", "S2", "TTGS", "TTGS", "KARUR PS", "PONDY", "PONDY"],
                          "kv": ["400/230"] * 9, "ict_id": [1, 2, 1, 2, 1, 2, 1, 1, 2], "mva": [315.0] * 9})
    levels = pd.DataFrame({"pattern": ["^ists_re_plant__pool_"], "level": [400], "plant": ["pool"], "basis": ["test"],
                           "dedicated_transformers": ["TTGS;KARUR PS"]})
    table = pd.DataFrame({"model_branch": ["A–B", "A–B (230 kV)", "A ICT 400/230+110 kV", "B ICT 400/230+110 kV",
                                           "B–Puducherry", "B–Puducherry (230 kV)", "Puducherry ICT 400/230+110 kV"],
                          "x_mixed": [2.5, 9.0, 7.0, 8.0, 4.0, 12.0, 20.0]})
    units.to_csv(tmp_path / "units.csv", index=False)
    levels.to_csv(tmp_path / "levels.csv", index=False)
    table.to_csv(tmp_path / "equivalent.csv", index=False)
    return n, {"two_level": True, "transformers": str(tmp_path / "units.csv"), "plant_levels": str(tmp_path / "levels.csv"),
               "reactances": "equivalent", "equivalent": str(tmp_path / "equivalent.csv"), "puducherry": "ac"}


def test_equivalent_reactances_replace_the_circuit_values(tmp_path, monkeypatch):
    n, settings = _two_level(tmp_path, monkeypatch, plant=True)

    report = grid.apply_two_level_grid(n, settings)

    assert n.lines.loc[["A–B", "A–B (230 kV)", "A ICT 400/230+110 kV"], "x"].tolist() == [2.5, 9.0, 7.0]
    assert report.level.eq("equivalent reactance").sum() == 7


def test_equivalent_reactances_need_the_pooling_plants_at_400kV(tmp_path, monkeypatch):
    n, settings = _two_level(tmp_path, monkeypatch, plant=False)

    with pytest.raises(grid.TwoLevelGridError, match="pooling-station plants"):
        grid.apply_two_level_grid(n, settings)
    with pytest.raises(grid.TwoLevelGridError, match="equivalent_key"):
        grid.validate_section({"equivalent_key": "nodal"})


def test_repository_equivalent_covers_every_model_branch():
    table = pd.read_csv(ROOT / grid.DEFAULTS["equivalent"])
    branches = pd.read_csv(eq.BRANCHES)

    assert set(table.model_branch) == set(branches.model_branch.dropna()) - {""}
    for key in grid.EQUIVALENT_KEYS:
        assert table[f"x_{key}"].gt(0).all()


def test_puducherry_joins_the_ac_grid_with_its_transformers(tmp_path, monkeypatch):
    n, settings = _two_level(tmp_path, monkeypatch, plant=True)
    settings = {**settings, "reactances": "circuits"}

    grid.apply_two_level_grid(n, settings)

    assert not n.links.index.str.contains("Puducherry").any()
    lines = n.lines
    assert lines.loc["B–Puducherry", ["bus0", "bus1", "s_nom", "x"]].tolist() == ["B 400kV", "Puducherry 400kV", 1000.0, 3.0]
    assert lines.loc["B–Puducherry (230 kV)", ["bus0", "bus1", "s_nom"]].tolist() == ["B", "Puducherry", 260.0]
    assert lines.loc["Puducherry ICT 400/230+110 kV", "s_max_pu"] == pytest.approx(0.5)  # N-1 of 2 x 315 MVA
    assert n.buses.loc[["Puducherry", "Puducherry 400kV"], "kind"].eq(grid.PUDUCHERRY_KIND).all()


def test_equivalent_reactances_need_puducherry_in_the_grid(tmp_path, monkeypatch):
    n, settings = _two_level(tmp_path, monkeypatch, plant=True)

    with pytest.raises(grid.TwoLevelGridError, match="puducherry: ac"):
        grid.apply_two_level_grid(n, {**settings, "puducherry": "link"})


def test_pypsa_eur_reactances_stretch_circuits_to_the_distance_between_buses(tmp_path, monkeypatch):
    n, settings = _two_level(tmp_path, monkeypatch, plant=True)
    n.buses.loc["A", ["x", "y"]] = [78.0, 10.0]
    n.buses.loc["B", ["x", "y"]] = [78.0, 11.0]  # 111.2 km north
    monkeypatch.setattr(grid, "read_circuits", lambda path: pd.DataFrame({
        "kv": [400, 230, 400, 230], "capacity_mw": [1000.0, 300.0, 1000.0, 260.0], "x_ohm": [2.0, 4.0, 3.0, 9.0],
        "r_ohm": [0.2, 0.4, 0.3, 0.9], "b_siemens": [0.0] * 4, "length_km": [100.0, 50.0, 60.0, 60.0],
        "level": ["upper", "lower"] * 2}, index=pd.Index(["L1", "L2", "L3", "L4"], name="line_id")))

    grid.apply_two_level_grid(n, {**settings, "reactances": "pypsa_eur", "line_length_factor": 1.25})

    length = 111.19 * 1.25
    assert n.lines.at["A–B", "x"] == pytest.approx(2.0 * length / 100.0, rel=1e-3)
    assert n.lines.at["A–B (230 kV)", "x"] == pytest.approx(4.0 * length / 50.0, rel=1e-3)
    assert n.lines.at["A ICT 400/230+110 kV", "x"] == pytest.approx(grid.BASE_KV**2 * 0.125 / 630.0, rel=1e-3)
