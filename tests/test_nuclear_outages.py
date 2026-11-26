"""Nuclear availability in the outage module: record, must-run, export cap."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from generator_outages import (  # noqa: E402
    OutageError,
    _cap_at_station_less_exports,
    apply_nuclear_outages,
    apply_outages,
    read_auxiliary,
    read_record,
    validate_section,
)
from prepare_coal_outages import merge_same_day  # noqa: E402
from run_config import load_run_config  # noqa: E402

DAYS = pd.date_range("2025-04-01", periods=3, freq="D")
HOURS = pd.date_range("2025-04-01", periods=3 * 24, freq="h")


def _network() -> pypsa.Network:
    network = pypsa.Network()
    network.set_snapshots(HOURS)
    network.add("Carrier", ["AC", "nuclear", "gas"])
    network.add("Bus", "Tirunelveli", carrier="AC")
    network.add("Load", "demand", bus="Tirunelveli", p_set=np.full(len(HOURS), 500.0))
    network.add("Generator", ["npp_1", "npp_2"], bus="Tirunelveli", carrier="nuclear", p_nom=200.0,
                marginal_cost=4_690.0)
    network.add("Generator", "gas", bus="Tirunelveli", carrier="gas", p_nom=600.0, marginal_cost=3_000.0)
    return network


def _settings(tmp_path: Path, rows: list[dict], **overrides) -> dict:
    record = pd.DataFrame(rows, columns=["component", "date", "kind", "reason", "outage_days", "capacity_mw"])
    record.to_csv(tmp_path / "nuclear_record.csv", index=False)
    pd.DataFrame({"component": ["npp_1", "npp_2"], "auxiliary_consumption_pct": [6.8, 10.0]}).to_csv(
        tmp_path / "nuclear_aux.csv", index=False
    )
    settings = {
        "enabled": True, "base_availability": "net_of_auxiliary", "partial_derating": "demonstrated",
        "central_availability": "record", "resolution": "hourly", "planned": "actual", "forced": "actual",
        "seed": 1, "record": "r.csv", "auxiliary": "a.csv", "capability": "c.csv",
        "declared_capacity": "d.csv", "declared_units": "u.csv", "maintenance_schedule": None,
        "nuclear": "record", "nuclear_record": str(tmp_path / "nuclear_record.csv"),
        "nuclear_auxiliary": str(tmp_path / "nuclear_aux.csv"),
    }
    return validate_section({**settings, **overrides})


def _row(component, day, kind, share=1.0):
    return {"component": component, "date": pd.Timestamp(day).strftime("%Y-%m-%d"), "kind": kind,
            "reason": "x", "outage_days": share, "capacity_mw": 200.0}


def test_nuclear_runs_at_net_availability_less_its_outages(tmp_path):
    network = _network()
    settings = _settings(tmp_path, [_row("npp_1", DAYS[1], "planned"), _row("npp_2", DAYS[2], "forced", 0.5)])
    result = apply_nuclear_outages(network, settings)
    p_max, p_min = network.generators_t.p_max_pu, network.generators_t.p_min_pu
    assert np.allclose(p_max["npp_1"]["2025-04-01"], 0.932)
    assert p_max["npp_1"]["2025-04-02"].eq(0.0).all()
    assert p_max["npp_2"]["2025-04-03"].sum() == pytest.approx(0.9 * 12)
    # Must-run: the minimum output is the availability.
    pd.testing.assert_frame_equal(p_min[["npp_1", "npp_2"]], p_max[["npp_1", "npp_2"]])
    assert result.units.loc["npp_1", "planned_hours"] == pytest.approx(24.0)
    assert result.units.loc["npp_2", "forced_hours"] == pytest.approx(12.0)
    assert "gas" not in p_max.columns
    status, _ = network.optimize(solver_name="highs")
    assert status == "ok"
    # Nuclear runs at its availability although gas is cheaper.
    output = network.generators_t.p[["npp_1", "npp_2"]]
    assert np.allclose(output, p_max[["npp_1", "npp_2"]] * 200.0)


def test_without_planned_and_forced_outages_nuclear_runs_at_base_availability(tmp_path):
    network = _network()
    rows = [_row("npp_1", DAYS[1], "planned")] + [_row("npp_2", day, "forced") for day in DAYS]
    settings = _settings(tmp_path, rows, planned="none", forced="none")
    result = apply_nuclear_outages(network, settings)
    p_max = network.generators_t.p_max_pu
    assert np.allclose(p_max["npp_1"], 0.932)
    # Out on every day of the period: out of service whatever the settings.
    assert p_max["npp_2"].eq(0.0).all()
    assert result.units.loc["npp_2", "out_of_service_hours"] == pytest.approx(72.0)


def test_apply_outages_adds_nuclear_unless_none(tmp_path, monkeypatch):
    coal_settings = {
        "enabled": True, "base_availability": "net_of_auxiliary", "partial_derating": "none",
        "central_availability": "record", "resolution": "hourly", "planned": "actual", "forced": "actual",
        "seed": 1, "maintenance_schedule": None,
    }
    pd.DataFrame(columns=["component", "date", "kind", "reason", "outage_days", "capacity_mw"]).to_csv(
        tmp_path / "coal_record.csv", index=False
    )
    pd.DataFrame({"component": ["coal"], "auxiliary_consumption_pct": [8.0]}).to_csv(tmp_path / "coal_aux.csv", index=False)
    pd.DataFrame({"component": ["coal"], "capability_pu": [1.0]}).to_csv(tmp_path / "coal_cap.csv", index=False)
    nuclear = _settings(tmp_path, [_row("npp_1", DAYS[1], "planned")])
    settings = {
        **nuclear, **coal_settings, "record": str(tmp_path / "coal_record.csv"),
        "auxiliary": str(tmp_path / "coal_aux.csv"), "capability": str(tmp_path / "coal_cap.csv"),
    }
    network = _network()
    network.add("Generator", "coal", bus="Tirunelveli", carrier="coal", p_nom=300.0, marginal_cost=3_500.0)
    result = apply_outages(network, settings)
    assert result.nuclear_units is not None
    assert network.generators_t.p_max_pu["npp_1"]["2025-04-02"].eq(0.0).all()
    untouched = _network()
    untouched.add("Generator", "coal", bus="Tirunelveli", carrier="coal", p_nom=300.0, marginal_cost=3_500.0)
    result = apply_outages(untouched, {**settings, "nuclear": "none"})
    assert result.nuclear_units is None
    assert "npp_1" not in untouched.generators_t.p_max_pu.columns


def test_export_schedule_and_units_stay_within_the_station(tmp_path):
    network = _network()
    # One station of two 220 MW units, Tamil Nadu's units sized 200 MW each
    # (rating less half the 40 MW export peak), unit 2 out: the export comes
    # from unit 1 alone.
    network.add("Generator", "export", bus="Tirunelveli", carrier="nuclear", p_nom=40.0,
                p_max_pu=0.75, p_min_pu=0.75)
    audit = tmp_path / "audit.csv"
    pd.DataFrame({"reservation_generator": ["export"], "component_ids": ["npp_1;npp_2"]}).to_csv(audit, index=False)
    out = pd.DataFrame({"npp_1": 0.0, "npp_2": 1.0}, index=HOURS)
    base = pd.Series({"npp_1": 0.932, "npp_2": 0.932})
    availability = (1.0 - out).mul(base, axis=1)
    physical = pd.Series({"npp_1": 220.0, "npp_2": 220.0})
    capped, names = _cap_at_station_less_exports(network, availability, out, base, physical, audit)
    station_net = 220.0 * 0.932
    assert names == ["export"]
    assert (capped["npp_1"] * 200.0 + 30.0).iloc[0] == pytest.approx(station_net)
    assert capped["npp_2"].eq(0.0).all()


def test_settings_default_to_record_and_reject_other_modes():
    base = {
        "enabled": True, "base_availability": "net_of_auxiliary", "partial_derating": "none",
        "central_availability": "record", "resolution": "hourly", "planned": "actual", "forced": "actual",
        "seed": 1, "record": "r.csv", "auxiliary": "a.csv", "capability": "c.csv",
        "declared_capacity": "d.csv", "declared_units": "u.csv", "maintenance_schedule": None,
    }
    settings = validate_section(base)
    assert settings["nuclear"] == "record"
    assert settings["nuclear_record"].endswith("nuclear_unit_outages_FY2025_26.csv")
    with pytest.raises(OutageError, match="nuclear"):
        validate_section({**base, "nuclear": "declared"})
    config = load_run_config(None, ["run.name=t", "outages.enabled=true"])
    assert config["outages"]["nuclear"] == "record"


def test_same_day_rows_are_merged_keeping_the_larger_kind():
    rows = pd.DataFrame({
        "component": ["u", "u", "u", "u"],
        "date": pd.to_datetime(["2025-10-03", "2025-10-03", "2025-11-15", "2025-11-15"]),
        "kind": ["planned", "forced", "planned", "forced"],
        "Outage Reasons": ["Other Planned Maintenance Works", "Technical Reason", "Annual Maintenance",
                           "Technical Reason"],
        "outage_days": [0.12, 0.12, 1.0, 0.67],
    })
    merged = merge_same_day(rows).set_index("date")
    assert merged.loc["2025-10-03", "outage_days"] == pytest.approx(0.24)
    assert merged.loc["2025-10-03", "kind"] == "planned"
    assert merged.loc["2025-11-15", "outage_days"] == pytest.approx(1.0)
    assert merged.loc["2025-11-15", "Outage Reasons"] == "Annual Maintenance + Technical Reason"


def test_shipped_nuclear_data_cover_the_model_units():
    record = read_record(ROOT / "data" / "model_inputs" / "nuclear_unit_outages_FY2025_26.csv")
    auxiliary = read_auxiliary(ROOT / "data" / "model_inputs" / "nuclear_auxiliary_consumption.csv")
    generators = pd.read_csv(ROOT / "model" / "generators.csv", index_col=0)
    units = generators.index[generators.carrier.eq("nuclear") & ~generators.index.str.startswith("rea_export")]
    assert set(units) == set(auxiliary.index)
    assert auxiliary.between(6.0, 7.0).all()
    assert not record.duplicated(["component", "date"]).any()
    # MAPS 1 has been shut since January 2018: out every day of FY2025-26.
    maps_1 = record[record.component.eq("madras_atomic_power_station__unit_01")]
    assert maps_1.date.nunique() == 365
