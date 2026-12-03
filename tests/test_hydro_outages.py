from pathlib import Path
import sys

import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hydro_outages as ho  # noqa: E402
from generator_outages import OutageError, validate_section  # noqa: E402


def _network() -> pypsa.Network:
    n = pypsa.Network()
    n.set_snapshots(pd.date_range("2025-04-01", periods=72, freq="h"))
    n.add("Bus", ["a", "b"])
    n.add("Link", "turbine_1", bus0="a", bus1="b", p_nom=100.0)
    n.add("Link", "turbine_2", bus0="a", bus1="b", p_nom=100.0, p_max_pu=0.5)
    n.add("Generator", "ror_1", bus="b", p_nom=15.0, p_max_pu=pd.Series(0.8, index=n.snapshots))
    n.add("StorageUnit", "store", bus="b", p_nom=35.0, max_hours=10.0)
    return n


def _inputs(tmp_path: Path) -> dict:
    record = pd.DataFrame([
        # Big station: half out on day 1, no report on day 2, all in on day 3.
        ("2025-04-01", "hydro", "BIG HPS", 200.0, 1.0, 100.0),
        ("2025-04-03", "hydro", "BIG HPS", 200.0, 1.0, 0.0),
        ("2025-04-01", "hydro", "BARRAGE", 15.0, 0.1, 15.0),
        ("2025-04-03", "hydro", "BARRAGE", 15.0, 0.1, 0.0),
        ("2025-04-01", "hydro", "SMALL", 35.0, 0.1, 0.0),
        ("2025-04-03", "hydro", "SMALL", 35.0, 0.1, 35.0),
        ("2025-04-01", "gas", "GT", 100.0, 0.0, 100.0),
    ], columns=["date", "type", "station", "capacity_mw", "generation_mu", "outage_mw"])
    record.to_csv(tmp_path / "record.csv", index=False)
    pd.DataFrame({
        "cea_station": ["BIG HPS", "BIG HPS", "BARRAGE", "SMALL"],
        "component": ["turbine_1", "turbine_2", "ror_1", "store"],
    }).to_csv(tmp_path / "map.csv", index=False)
    return {"enabled": True, "hydro": "actual", "hydro_record": str(tmp_path / "record.csv"),
            "hydro_components": str(tmp_path / "map.csv"), "resolution": "hourly"}


def test_station_share_scales_each_component_type(tmp_path):
    n = _network()
    result = ho.apply_hydro_outages(n, _inputs(tmp_path))
    day = n.snapshots.normalize()
    links = n.get_switchable_as_dense("Link", "p_max_pu")
    # Day 2 has no report and keeps day 1's share.
    assert links.loc[day < "2025-04-03", "turbine_1"].eq(0.5).all()
    assert links.loc[day == "2025-04-03", "turbine_1"].eq(1.0).all()
    # The static p_max_pu is kept underneath the outage share.
    assert links.loc[day == "2025-04-01", "turbine_2"].eq(0.25).all()
    ror = n.get_switchable_as_dense("Generator", "p_max_pu")["ror_1"]
    assert ror[day < "2025-04-03"].eq(0.0).all() and ror[day == "2025-04-03"].eq(0.8).all()
    store = n.get_switchable_as_dense("StorageUnit", "p_max_pu")["store"]
    assert store[day < "2025-04-03"].eq(1.0).all() and store[day == "2025-04-03"].eq(0.0).all()
    summary = result.components
    assert summary.loc["turbine_1", "days_partly_out"] == 2
    assert summary.loc["ror_1", "days_fully_out"] == 2


def test_monthly_resolution_averages_the_share(tmp_path):
    n = _network()
    ho.apply_hydro_outages(n, {**_inputs(tmp_path), "resolution": "monthly"})
    links = n.get_switchable_as_dense("Link", "p_max_pu")["turbine_1"]
    assert links.nunique() == 1
    assert links.iloc[0] == pytest.approx((0.5 + 0.5 + 1.0) / 3)


def test_off_unless_enabled_and_actual(tmp_path):
    settings = _inputs(tmp_path)
    for override in ({"hydro": "none"}, {"enabled": False}):
        n = _network()
        assert ho.apply_hydro_outages(n, {**settings, **override}) is None
        assert n.links_t.p_max_pu.empty


def test_unknown_station_in_mapping_is_rejected(tmp_path):
    settings = _inputs(tmp_path)
    pd.DataFrame({"cea_station": ["NOWHERE"], "component": ["turbine_1"]}).to_csv(tmp_path / "map.csv", index=False)
    with pytest.raises(ho.HydroOutageError, match="NOWHERE"):
        ho.apply_hydro_outages(_network(), settings)


def test_outages_section_accepts_hydro_settings():
    settings = validate_section({"enabled": True, "base_availability": "net_of_auxiliary",
                                 "partial_derating": "demonstrated", "central_availability": "declared",
                                 "resolution": "hourly", "planned": "actual", "forced": "actual", "seed": 1,
                                 "record": "r.csv", "auxiliary": "a.csv", "capability": "c.csv",
                                 "declared_capacity": "d.csv", "declared_units": "u.csv", "hydro": "Actual"})
    assert settings["hydro"] == "actual"
    assert settings["hydro_record"] == ho.HYDRO_DEFAULTS["hydro_record"]
    with pytest.raises(OutageError, match="outages.hydro"):
        validate_section({**settings, "hydro": "sampled"})


def test_shipped_mapping_matches_the_model_and_the_record():
    mapping = pd.read_csv(ROOT / ho.HYDRO_DEFAULTS["hydro_components"])
    components = set()
    for name in ("links", "generators", "storage_units"):
        components |= set(pd.read_csv(ROOT / "model" / f"{name}.csv").name)
    assert set(mapping.component) <= components
    assert mapping.component.is_unique
    record = ROOT / ho.HYDRO_DEFAULTS["hydro_record"]
    if record.exists():
        assert set(mapping.cea_station) <= set(ho.read_record(record).station)


def test_equality_target_cascades_are_left_out(tmp_path, monkeypatch):
    settings = _inputs(tmp_path)
    monkeypatch.setattr(ho, "equality_target_components", lambda model_dir=ho.MODEL_DIR: {"store"})
    n = _network()
    result = ho.apply_hydro_outages(n, settings)
    assert "store" not in result.components.index
    assert n.get_switchable_as_dense("StorageUnit", "p_max_pu")["store"].eq(1.0).all()
    assert any("SMALL" in note for note in result.notes)


def test_shipped_equality_cascades_include_suruliyar():
    components = ho.equality_target_components()
    assert "hydro_suruliyar" in components
    assert "kadamparai_generation__kadmparai_power_house__unit_01" not in components
