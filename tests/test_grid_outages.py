from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "data_preparation"))

import grid_outages as go  # noqa: E402
import prepare_transmission_outages as prep  # noqa: E402

HOURS = pd.date_range("2025-04-01", periods=48, freq="h")


def _record(**rows) -> pd.DataFrame:
    base = {"source": "test", "element": "", "code": "", "reason": "", "line_id": None, "bus": None,
            "ict_id": None, "ict_kv": None, "share": 1.0}
    return pd.DataFrame([{**base, **row} for row in rows.values()])


def test_hourly_out_takes_the_share_of_each_hour():
    record = _record(a={"kind": "circuit", "category": "planned", "line_id": "L1",
                        "start": pd.Timestamp("2025-04-01 09:30"), "end": pd.Timestamp("2025-04-01 11:00")})
    out = go.hourly_out(record, HOURS)
    assert list(out.columns) == ["L1"]
    assert out.loc["2025-04-01 09:00", "L1"] == pytest.approx(0.5)
    assert out.loc["2025-04-01 10:00", "L1"] == pytest.approx(1.0)
    assert out.L1.sum() == pytest.approx(1.5)


def _network() -> tuple[pypsa.Network, pd.DataFrame, pd.DataFrame]:
    n = pypsa.Network()
    n.set_snapshots(HOURS)
    for bus in ("A", "B", "A 400kV"):
        n.add("Bus", bus, kind="TN balancing area")
    n.add("Line", "A–B", bus0="A", bus1="B", x=1.0, s_nom=3000.0, s_max_pu=0.7, line_ids="L1 L2")
    n.add("Line", "A" + go.ICT_SUFFIX, bus0="A 400kV", bus1="A", x=1.0, s_nom=1000.0, s_max_pu=0.5)
    circuits = pd.DataFrame({"capacity_mw": [1000.0, 2000.0], "circuit": ["1", "2"]}, index=["L1", "L2"])
    units = pd.DataFrame({"bus": ["S1", "S1", "S1"], "kv": ["400/230"] * 3, "ict_id": [1, 2, 3],
                          "mva": [315.0, 315.0, 500.0], "area": ["A"] * 3})
    return n, circuits, units


def test_circuit_outage_takes_its_share_of_the_corridor(monkeypatch, tmp_path):
    n, circuits, units = _network()
    record = _record(a={"kind": "circuit", "category": "planned", "line_id": "L2",
                        "start": pd.Timestamp("2025-04-01 09:00"), "end": pd.Timestamp("2025-04-01 12:00")})
    path = tmp_path / "record.csv"
    record.to_csv(path, index=False)
    units_path = tmp_path / "units.csv"
    units.to_csv(units_path, index=False)
    monkeypatch.setattr("two_level_grid.read_circuits", lambda path: circuits)
    result = go.apply_grid_outages(n, {"enabled": True, "grid": "actual", "grid_record": str(path),
                                       "planned": "actual", "forced": "none"},
                                   {"transformers": str(units_path), "transformer_n_minus_1": "substation"})
    limit = n.get_switchable_as_dense("Line", "s_max_pu")["A–B"]
    assert limit["2025-04-01 10:00"] == pytest.approx(0.7 * 1000.0 / 3000.0)
    assert limit["2025-04-01 08:00"] == pytest.approx(0.7)
    assert result.components.hours_affected.iloc[0] == 3


def test_transformer_outage_applies_n_minus_1_to_the_units_left(monkeypatch, tmp_path):
    n, circuits, units = _network()
    # Static rating: secure = 1130 - 500 = 630 of 1130 MVA. With the 500 MVA unit
    # out: 630 - 315 = 315, half of the normal secure capacity.
    record = _record(a={"kind": "ict", "category": "forced", "bus": "S1", "ict_id": 3, "ict_kv": "400/230",
                        "start": pd.Timestamp("2025-04-02 00:00"), "end": pd.Timestamp("2025-04-02 02:00")})
    path = tmp_path / "record.csv"
    record.to_csv(path, index=False)
    units_path = tmp_path / "units.csv"
    units.to_csv(units_path, index=False)
    monkeypatch.setattr("two_level_grid.read_circuits", lambda path: circuits)
    go.apply_grid_outages(n, {"enabled": True, "grid": "actual", "grid_record": str(path),
                              "planned": "actual", "forced": "actual"},
                          {"transformers": str(units_path), "transformer_n_minus_1": "substation"})
    limit = n.get_switchable_as_dense("Line", "s_max_pu")["A" + go.ICT_SUFFIX]
    assert limit["2025-04-02 01:00"] == pytest.approx(0.5 * 315.0 / 630.0)
    assert limit["2025-04-02 03:00"] == pytest.approx(0.5)


def test_off_and_none_change_nothing():
    n, _, _ = _network()
    assert go.apply_grid_outages(n, {"enabled": False, "grid": "actual"}, {}) is None
    assert go.apply_grid_outages(n, {"enabled": True, "grid": "none"}, {}) is None


def test_circuit_names_map_to_workbook_circuits():
    circuits = pd.DataFrame({
        "line_id": ["L0023", "L0024", "L0135"], "frm": ["KALIVANTHAPATU", "KALIVANTHAPATU", "ABISHEKAPATTI"],
        "to": ["THIRUVALAM-PG", "THIRUVALAM-PG", "EDAMON"], "kv": [400.0, 400.0, 220.0], "circuit": ["1", "2", "1"],
    })
    assert prep.match_circuit("400kV TIRUVALAM-KALVINDAPATTU-2", circuits) == "L0024"
    assert prep.match_circuit("220kV TIRUNELVELI-EDAMON(KSEB)-1", circuits) == "L0135"
    assert prep.match_circuit("400kV KUDAMKULAM(NPCIL)-TIRUNELVELI-1", circuits) is None
    assert prep.circuit_ends("400KV TUTICORIN GIS -TUTICORIN PS- 1") == (400.0, "TUTICORIN GIS", "TUTICORIN PS", 1)


def test_exempt_substation_loses_only_the_unit_out(monkeypatch, tmp_path):
    n, circuits, units = _network()
    n.lines.loc["A" + go.ICT_SUFFIX, "s_max_pu"] = 1.0  # exempt: all 1130 MVA usable
    record = _record(a={"kind": "ict", "category": "forced", "bus": "S1", "ict_id": 3, "ict_kv": "400/230",
                        "start": pd.Timestamp("2025-04-02 00:00"), "end": pd.Timestamp("2025-04-02 02:00")})
    path = tmp_path / "record.csv"
    record.to_csv(path, index=False)
    units_path = tmp_path / "units.csv"
    units.to_csv(units_path, index=False)
    monkeypatch.setattr("two_level_grid.read_circuits", lambda path: circuits)
    go.apply_grid_outages(n, {"enabled": True, "grid": "actual", "grid_record": str(path),
                              "planned": "actual", "forced": "actual"},
                          {"transformers": str(units_path), "transformer_n_minus_1": "substation",
                           "transformer_n_minus_1_exempt": ["S1"]})
    limit = n.get_switchable_as_dense("Line", "s_max_pu")["A" + go.ICT_SUFFIX]
    assert limit["2025-04-02 01:00"] == pytest.approx(630.0 / 1130.0)
    assert limit["2025-04-02 03:00"] == pytest.approx(1.0)


def test_srldc_names_map_to_circuits_and_transformers():
    circuits = pd.DataFrame({
        "line_id": ["L0014", "L0015", "L0513", "L0129"],
        "frm": ["ALAMATHI", "ALAMATHI", "CHITTOOR 220/132", "S V CHATHRAM"],
        "to": ["THIRUVALAM-TN", "THIRUVALAM-TN", "THIRUVALAM 230/110", "NCTPS STG2"],
        "kv": [400.0, 400.0, 220.0, 400.0], "circuit": ["1", "2", "1", "1"],
    })
    units = pd.DataFrame({"bus": ["KORATTUR", "KORATTUR", "S V CHATHRAM"], "ict_id": [3, 4, 2],
                          "kv": ["400/230", "400/110", "400/230"]})
    assert prep.srldc_circuit_ends("400KV-NCTPS_STAGE_II- SUNGAVARACHATRAM-1") == (
        400.0, "NCTPS_STAGE_II", "SUNGAVARACHATRAM", 1)
    assert prep.srldc_circuit_ends("230KV-NLC-TNEB-NEYVELI_TS_II- 2") == (230.0, "NLC_TNEB", "NEYVELI_TS_II", 2)
    assert prep.srldc_circuit_ends("400KV/230KV KORATTUR-ICT-3") is None

    def match(name):
        return prep.match_circuit(name, circuits, prep.SRLDC_ALIASES, prep.srldc_circuit_ends)

    assert match("400KV-ALAMATHY-TIRUVALAM_TN-2") == "L0015"
    assert match("220KV-CHITTOOR_AP-THIRUVALAM_TN-1") == "L0513"
    assert match("400KV-NCTPS_STAGE_II- SUNGAVARACHATRAM-1") == "L0129"
    assert match("400KV-VALLUR-ALAMATHY-1") is None
    assert prep.match_srldc_ict("400KV/230KV KORATTUR-ICT-3", units) == ("KORATTUR", 3, "400/230")
    assert prep.match_srldc_ict("400KV/110KV KORATTUR-ICT-4", units) == ("KORATTUR", 4, "400/110")
    assert prep.match_srldc_ict("400KV/230KV SUNGAVARACHATRAM-ICT-2", units) == ("S V CHATHRAM", 2, "400/230")
    assert prep.match_srldc_ict("400KV/230KV KORATTUR-ICT-4", units) is None  # the ratio must match


def _mapped(**rows) -> pd.DataFrame:
    base = {"source": "srldc", "element": "", "category": "forced", "code": "", "reason": "", "kind": "circuit",
            "line_id": "L1", "bus": None, "ict_id": None, "ict_kv": None, "share": 1.0, "report_months": "2025-05"}
    return pd.DataFrame([{**base, **row} for row in rows.values()])


def test_open_srldc_outages_end_at_next_outage_month_end_or_year_end():
    frame = _mapped(
        a={"start": pd.Timestamp("2025-05-14 23:55"), "end": pd.NaT},
        b={"start": pd.Timestamp("2025-05-20 10:00"), "end": pd.Timestamp("2025-05-20 12:00")},
        c={"line_id": "L2", "start": pd.Timestamp("2025-05-10 09:00"), "end": pd.NaT},
        d={"line_id": "L3", "start": pd.Timestamp("2026-03-11 14:00"), "end": pd.NaT, "report_months": "2026-03"},
    )
    closed = prep.close_open_outages(frame, "2026-04-01")
    assert closed.end.tolist() == [pd.Timestamp("2025-05-20 10:00"), pd.Timestamp("2025-05-20 12:00"),
                                   pd.Timestamp("2025-06-01"), pd.Timestamp("2026-04-01")]
    assert closed.revival.tolist() == ["next outage", "reported", "end of last listed month", "still out at year end"]


def test_srldc_outages_repeating_a_powergrid_outage_are_dropped():
    powergrid = _mapped(a={"source": "powergrid", "start": pd.Timestamp("2025-05-01 09:00"),
                           "end": pd.Timestamp("2025-05-01 17:00")})
    srldc = _mapped(
        a={"start": pd.Timestamp("2025-05-01 09:05"), "end": pd.Timestamp("2025-05-01 16:55")},  # the same event
        b={"start": pd.Timestamp("2025-05-03 09:00"), "end": pd.Timestamp("2025-05-03 12:00")},
        c={"line_id": "L2", "start": pd.Timestamp("2025-05-01 09:00"), "end": pd.Timestamp("2025-05-01 12:00")},
    )
    merged = prep.merge_sources(powergrid, srldc)
    assert merged.source.tolist() == ["powergrid", "srldc", "srldc"]
    assert merged.start.tolist()[1:] == [pd.Timestamp("2025-05-03 09:00"), pd.Timestamp("2025-05-01 09:00")]


def test_left_out_pooling_transformers_are_not_mapped_to_the_area(monkeypatch, tmp_path):
    import two_level_grid

    assert go.DEDICATED_KEY == two_level_grid.DEDICATED_KEY
    n, circuits, units = _network()
    units = pd.concat([units, pd.DataFrame({"bus": ["P1", "P1"], "kv": ["400/230"] * 2, "ict_id": [1, 2],
                                            "mva": [500.0, 500.0], "area": ["A"] * 2})], ignore_index=True)
    n.meta = {go.DEDICATED_KEY: ["P1"]}
    record = _record(a={"kind": "ict", "category": "forced", "bus": "P1", "ict_id": 1, "ict_kv": "400/230",
                        "start": pd.Timestamp("2025-04-02 00:00"), "end": pd.Timestamp("2025-04-02 02:00")})
    path = tmp_path / "record.csv"
    record.to_csv(path, index=False)
    units_path = tmp_path / "units.csv"
    units.to_csv(units_path, index=False)
    monkeypatch.setattr("two_level_grid.read_circuits", lambda path: circuits)

    elements = go.modelled_elements(n, circuits, units)
    go.apply_grid_outages(n, {"enabled": True, "grid": "actual", "grid_record": str(path),
                              "planned": "actual", "forced": "actual"},
                          {"transformers": str(units_path), "transformer_n_minus_1": "substation"})

    assert not elements.bus.eq("P1").any()
    limit = n.get_switchable_as_dense("Line", "s_max_pu")["A" + go.ICT_SUFFIX]
    assert limit.eq(0.5).all()


def test_sps_relief_keeps_its_share_when_a_unit_is_out(monkeypatch, tmp_path):
    n, circuits, units = _network()
    # S1: 315 + 315 + 500 MVA. N-1 with 95 MW relief (100 MVA at pf 0.95): 630 + 100 = 730.
    # With the 500 MVA unit out: 315 + 100 = 415.
    record = _record(a={"kind": "ict", "category": "forced", "bus": "S1", "ict_id": 3, "ict_kv": "400/230",
                        "start": pd.Timestamp("2025-04-02 00:00"), "end": pd.Timestamp("2025-04-02 02:00")})
    path = tmp_path / "record.csv"
    record.to_csv(path, index=False)
    units_path = tmp_path / "units.csv"
    units.to_csv(units_path, index=False)
    monkeypatch.setattr("two_level_grid.read_circuits", lambda path: circuits)
    go.apply_grid_outages(n, {"enabled": True, "grid": "actual", "grid_record": str(path),
                              "planned": "actual", "forced": "actual"},
                          {"transformers": str(units_path), "transformer_n_minus_1": "substation",
                           "transformer_power_factor": 0.95, "transformer_sps_relief_mw": {"S1": 95.0}})
    limit = n.get_switchable_as_dense("Line", "s_max_pu")["A" + go.ICT_SUFFIX]
    assert limit["2025-04-02 01:00"] == pytest.approx(0.5 * 415.0 / 730.0)


def _triangle(open_hook: bool, drop_line: bool = False) -> pypsa.Network:
    """A -> C through the direct line or through B. The direct line is out in the second hour."""
    n = pypsa.Network()
    n.set_snapshots(HOURS[:2])
    for bus in ("A", "B", "C"):
        n.add("Bus", bus, v_nom=400.0)
    n.add("Line", "A–B", bus0="A", bus1="B", x=10.0, s_nom=1000.0)
    n.add("Line", "B–C", bus0="B", bus1="C", x=10.0, s_nom=1000.0)
    if not drop_line:
        n.add("Line", "A–C", bus0="A", bus1="C", x=10.0, s_nom=1000.0)
        n.lines_t.s_max_pu["A–C"] = pd.Series([1.0, 0.0], index=n.snapshots)
    n.add("Generator", "gen", bus="A", p_nom=1000.0, marginal_cost=10.0)
    n.add("Generator", "shed", bus="C", p_nom=1000.0, marginal_cost=10_000.0)
    n.add("Load", "load", bus="C", p_set=300.0)
    n.optimize(solver_name="highs", extra_functionality=go.open_lines_out_of_service if open_hook else None)
    return n


def test_line_with_every_circuit_out_leaves_the_voltage_law():
    # Without the hook the zero-flow line holds A and C at the same angle, so
    # nothing can reach C through B and the load is shed.
    locked = _triangle(open_hook=False)
    assert locked.generators_t.p.loc[HOURS[1], "shed"] == pytest.approx(300.0)
    opened = _triangle(open_hook=True)
    assert opened.generators_t.p.loc[HOURS[1], "shed"] == pytest.approx(0.0, abs=1e-6)
    without = _triangle(open_hook=False, drop_line=True)
    flows = opened.lines_t.p0.loc[HOURS[1], ["A–B", "B–C"]]
    assert flows.to_numpy() == pytest.approx(without.lines_t.p0.loc[HOURS[1], ["A–B", "B–C"]].to_numpy())
    assert opened.lines_t.p0.loc[HOURS[1], "A–C"] == pytest.approx(0.0, abs=1e-6)
    # In service, the line takes its share: 2/3 direct, 1/3 through B.
    assert opened.lines_t.p0.loc[HOURS[0], "A–C"] == pytest.approx(200.0)
    assert opened.lines_t.p0.loc[HOURS[0], "A–B"] == pytest.approx(100.0)


@pytest.mark.parametrize("rule, category, expected", [
    ("n_minus_1", "forced", 0.25),  # 315 + 315 left, one more dropped: 315 of 630
    ("rating", "forced", 0.5),      # the outage is the contingency: 630 of 630
    ("rating", "planned", 0.25),    # planned outages keep N-1
])
def test_forced_outage_rule_for_the_units_left(monkeypatch, tmp_path, rule, category, expected):
    n, circuits, units = _network()
    record = _record(a={"kind": "ict", "category": category, "bus": "S1", "ict_id": 3, "ict_kv": "400/230",
                        "start": pd.Timestamp("2025-04-02 00:00"), "end": pd.Timestamp("2025-04-02 02:00")})
    path = tmp_path / "record.csv"
    record.to_csv(path, index=False)
    units_path = tmp_path / "units.csv"
    units.to_csv(units_path, index=False)
    monkeypatch.setattr("two_level_grid.read_circuits", lambda path: circuits)
    go.apply_grid_outages(n, {"enabled": True, "grid": "actual", "grid_record": str(path),
                              "planned": "actual", "forced": "actual"},
                          {"transformers": str(units_path), "transformer_n_minus_1": "substation",
                           "transformer_forced_outage": rule})
    limit = n.get_switchable_as_dense("Line", "s_max_pu")["A" + go.ICT_SUFFIX]
    assert limit["2025-04-02 01:00"] == pytest.approx(expected)
    assert limit["2025-04-02 03:00"] == pytest.approx(0.5)
