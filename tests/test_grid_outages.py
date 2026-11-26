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
