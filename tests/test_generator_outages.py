"""Coal unit availability: auxiliary consumption, planned maintenance and forced outages."""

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
    OWN_PLANT_SIZING,
    OUTPUT_CAP_META,
    _less_hourly_exports,
    OutageError,
    add_coal_energy_floor,
    allocate_declared,
    apply_outages,
    forced_outage_parameters,
    hourly_outage,
    out_of_service_units,
    read_auxiliary,
    read_capability,
    read_declared,
    read_record,
    sample_forced_outages,
    validate_section,
)
from run_config import ConfigError, load_run_config  # noqa: E402

DAYS = pd.date_range("2025-04-01", periods=4, freq="D")
HOURS = pd.date_range("2025-04-01", periods=4 * 24, freq="h")


def _network(hours: pd.DatetimeIndex = HOURS, demand: list[float] | np.ndarray | None = None) -> pypsa.Network:
    network = pypsa.Network()
    network.set_snapshots(hours)
    network.add("Carrier", ["AC", "coal", "gas"])
    network.add("Bus", "Erode", carrier="AC")
    load = np.full(len(hours), 150.0) if demand is None else np.asarray(demand, dtype=float)
    network.add("Load", "demand", bus="Erode", p_set=load)
    network.add(
        "Generator", ["coal_a", "coal_b"], bus="Erode", carrier="coal", p_nom=100.0,
        p_max_pu=0.85, p_min_pu=0.0, marginal_cost=3_000.0, committable=False,
    )
    network.add("Generator", "gas", bus="Erode", carrier="gas", p_nom=300.0, marginal_cost=9_000.0)
    return network


def _files(
    tmp_path: Path, rows: list[dict], aux: dict[str, float] | None = None,
    capability: dict[str, float] | None = None, declared: pd.Series | None = None,
) -> dict:
    record = pd.DataFrame(rows, columns=["component", "date", "kind", "reason", "outage_days", "capacity_mw"])
    record_path = tmp_path / "record.csv"
    record.to_csv(record_path, index=False)
    aux = aux or {"coal_a": 8.0, "coal_b": 6.0}
    aux_path = tmp_path / "aux.csv"
    pd.DataFrame({"component": list(aux), "auxiliary_consumption_pct": list(aux.values())}).to_csv(aux_path, index=False)
    capability = capability or {"coal_a": 1.0, "coal_b": 1.0}
    capability_path = tmp_path / "capability.csv"
    pd.DataFrame({"component": list(capability), "capability_pu": list(capability.values())}).to_csv(
        capability_path, index=False
    )
    # One central station "st" made of coal_a and coal_b (100 MW each).
    declared_path = tmp_path / "declared.csv"
    hours = HOURS if declared is None else declared.index
    values = pd.Series(200.0, index=hours) if declared is None else declared
    pd.DataFrame({"st": values.to_numpy()}, index=pd.Index(hours, name="snapshot")).to_csv(declared_path)
    units_path = tmp_path / "declared_units.csv"
    pd.DataFrame({"station": "st", "component": ["coal_a", "coal_b"], "unit_rating_mw": 100.0}).to_csv(
        units_path, index=False
    )
    return {
        "enabled": True, "base_availability": "net_of_auxiliary", "partial_derating": "demonstrated",
        "central_availability": "record", "resolution": "hourly",
        "planned": "actual", "forced": "actual", "seed": 1, "record": str(record_path),
        "auxiliary": str(aux_path), "capability": str(capability_path),
        "declared_capacity": str(declared_path), "declared_units": str(units_path),
        "maintenance_schedule": None,
    }


def _row(component, day, kind, share=1.0, reason="x", capacity=100.0):
    return {"component": component, "date": pd.Timestamp(day).strftime("%Y-%m-%d"), "kind": kind,
            "reason": reason, "outage_days": share, "capacity_mw": capacity}


def test_partial_days_are_placed_next_to_the_outage_they_belong_to():
    rows = pd.DataFrame([
        _row("a", DAYS[0], "forced", 0.25),   # alone: middle of the day, 09:00-15:00
        _row("u", DAYS[1], "planned", 0.5),   # followed by an outage: end of the day
        _row("u", DAYS[2], "planned", 1.0),
        _row("u", DAYS[3], "planned", 0.25),  # preceded by an outage: start of the day
    ])
    shares = hourly_outage(rows, HOURS)
    forced = shares["forced"]["a"]
    assert forced.sum() == pytest.approx(6.0)
    assert forced["2025-04-01 09:00":"2025-04-01 14:00"].eq(1.0).all()
    planned = shares["planned"]["u"]
    assert planned["2025-04-02 00:00":"2025-04-02 11:00"].eq(0.0).all()
    assert planned["2025-04-02 12:00":"2025-04-04 05:00"].eq(1.0).all()
    assert planned["2025-04-04 06:00":].eq(0.0).all()
    # A fractional hour at the edge of an outage.
    edge = hourly_outage(pd.DataFrame([_row("u", DAYS[1], "planned", 0.9), _row("u", DAYS[2], "planned")]), HOURS)
    assert edge["planned"]["u"]["2025-04-02 02:00"] == pytest.approx(0.6)


def test_outages_and_net_availability_set_the_coal_units_hourly_limit(tmp_path):
    network = _network()
    settings = _files(tmp_path, [
        _row("coal_a", DAYS[1], "planned"),
        _row("coal_b", DAYS[2], "forced", 0.5),
        _row("coal_b", DAYS[3], "reserve_shutdown"),  # economic: never imposed
    ])
    result = apply_outages(network, settings)
    p_max = network.generators_t.p_max_pu
    assert network.generators.loc["coal_a", "p_max_pu"] == pytest.approx(0.92)
    assert p_max["coal_a"]["2025-04-01"].eq(0.92).all()
    assert p_max["coal_a"]["2025-04-02"].eq(0.0).all()
    assert p_max["coal_b"]["2025-04-03"].sum() == pytest.approx(0.94 * 12)
    assert p_max["coal_b"]["2025-04-04"].eq(0.94).all()
    assert "gas" not in p_max.columns
    assert result.units.loc["coal_a", "planned_hours"] == pytest.approx(24.0)
    assert result.units.loc["coal_b", "forced_hours"] == pytest.approx(12.0)
    status, _ = network.optimize(solver_name="highs")
    assert status == "ok"
    assert network.generators_t.p["coal_a"]["2025-04-02"].abs().max() < 1e-6


def test_demonstrated_capability_caps_running_units(tmp_path):
    settings = _files(tmp_path, [_row("coal_a", DAYS[1], "planned", 0.5)], capability={"coal_a": 0.75})
    network = _network()
    result = apply_outages(network, settings)
    p_max = network.generators_t.p_max_pu
    assert np.allclose(p_max["coal_a"]["2025-04-01"], 0.92 * 0.75)
    assert p_max["coal_a"]["2025-04-02"].sum() == pytest.approx(0.92 * 0.75 * 12)
    # Units missing from the capability table are not capped.
    assert p_max["coal_b"].eq(0.94).all()
    assert result.units.loc["coal_a", "capability_pu"] == pytest.approx(0.75)
    network = _network()
    apply_outages(network, {**settings, "partial_derating": "none"})
    assert network.generators_t.p_max_pu["coal_a"]["2025-04-01"].eq(0.92).all()


def test_declared_capacity_goes_to_as_few_units_as_possible_above_minimum_load():
    hours = pd.date_range("2025-04-01", periods=5, freq="h")
    declared = pd.Series([942.0, 510.0, 471.25, 260.0, 0.0], index=hours)
    priority = pd.DataFrame(1.0, index=hours, columns=["u1", "u2", "u3"])
    priority.loc[hours[0], "u2"] = 0.0  # u2 is out in the record: the others run
    mw = allocate_declared(declared, 500.0, priority, p_min_pu=0.55)
    assert mw.iloc[0].tolist() == [471.0, 0.0, 471.0]
    assert mw.iloc[1].tolist() == [500.0, 0.0, 0.0]      # 2 x 255 MW would be below minimum load
    assert mw.iloc[2].tolist() == [471.25, 0.0, 0.0]
    assert mw.iloc[3].sum() == 0.0                         # 260 MW is below one unit's minimum load
    assert mw.iloc[4].sum() == 0.0
    # Without a minimum load (no unit commitment) any amount is usable.
    assert allocate_declared(declared, 500.0, priority).iloc[3].tolist() == [260.0, 0.0, 0.0]


def test_declared_capacity_replaces_the_record_hour_by_hour(tmp_path):
    declared = pd.Series(np.repeat([200.0, 100.0, 50.0, 150.0], 24), index=HOURS)
    settings = _files(tmp_path, [_row("coal_a", DAYS[1], "planned")], declared=declared)
    settings["central_availability"] = "declared"
    network = _network()
    result = apply_outages(network, settings)
    p_max = network.generators_t.p_max_pu[["coal_a", "coal_b"]]
    assert p_max.loc["2025-04-01"].eq(1.0).all().all()                    # ex-bus MW / rating
    assert p_max.loc["2025-04-02"].mean().tolist() == [0.0, 1.0]          # coal_a is in maintenance
    assert p_max.loc["2025-04-03"].mean().tolist() == [0.5, 0.0]
    assert p_max.loc["2025-04-04"].mean().tolist() == [0.75, 0.75]
    assert result.units.availability_source.str.startswith("declared capacity, hourly").all()
    # On a gross basis declared capacity is divided by (1 - auxiliary consumption).
    network = _network()
    apply_outages(network, {**settings, "base_availability": "gross"})
    gross = network.generators_t.p_max_pu.loc["2025-04-04"].mean()
    assert gross["coal_a"] == pytest.approx(0.75 / 0.92)
    assert gross["coal_b"] == pytest.approx(0.75 / 0.94)


def test_declared_capacity_becomes_a_station_factor_with_sampled_or_optimised_outages(tmp_path):
    # The record leaves 2 x 100 MW x (1 - aux) available; the station declares 150 MW.
    declared = pd.Series(150.0, index=HOURS)
    settings = {**_files(tmp_path, [], declared=declared), "central_availability": "declared", "forced": "none"}
    network = _network()
    result = apply_outages(network, settings)
    factor = 150.0 / (100.0 * 0.92 + 100.0 * 0.94)
    assert result.units.loc["coal_a", "capability_pu"] == pytest.approx(factor)
    assert np.allclose(network.generators_t.p_max_pu["coal_a"], 0.92 * factor)
    assert result.units.availability_source.str.endswith("station factor").all()


def test_monthly_and_annual_resolution_smooth_availability_and_scale_minimum_load(tmp_path):
    hours = pd.date_range("2025-04-01", "2025-05-31 23:00", freq="h")
    network = _network(hours)
    network.generators.loc[["coal_a", "coal_b"], "committable"] = True
    network.generators.loc[["coal_a", "coal_b"], "p_min_pu"] = 0.5
    april = pd.date_range("2025-04-01", "2025-04-15", freq="D")
    rows = [_row("coal_a", day, "planned") for day in april]
    rows += [_row("coal_b", day, "commissioning") for day in pd.date_range("2025-04-01", "2025-05-09", freq="D")]
    settings = _files(tmp_path, rows)
    monthly = network.copy()
    apply_outages(monthly, {**settings, "resolution": "monthly"})
    p_max, p_min = monthly.generators_t.p_max_pu, monthly.generators_t.p_min_pu
    assert np.allclose(p_max["coal_a"]["2025-04"], 0.92 * 0.5)      # out half of April
    assert np.allclose(p_max["coal_a"]["2025-05"], 0.92)
    assert np.allclose(p_min["coal_a"]["2025-04"], 0.25)            # a half-size unit
    assert np.allclose(p_min["coal_a"]["2025-05"], 0.5)
    # Commissioning stays exact: coal_b is unavailable until 10 May, fully available after.
    assert p_max["coal_b"][:"2025-05-09"].eq(0.0).all()
    assert np.allclose(p_max["coal_b"]["2025-05-10":], 0.94)
    annual = network.copy()
    apply_outages(annual, {**settings, "resolution": "annual"})
    share = 1.0 - 15 / 61
    assert np.allclose(annual.generators_t.p_max_pu["coal_a"], 0.92 * share)
    assert np.allclose(annual.generators_t.p_min_pu["coal_a"], 0.5 * share)
    status, _ = annual.optimize(solver_name="highs")
    assert status == "ok"


def test_choices_switch_kinds_and_base_availability(tmp_path):
    settings = _files(tmp_path, [_row("coal_a", DAYS[1], "planned"), _row("coal_b", DAYS[2], "forced")])
    network = _network()
    apply_outages(network, {**settings, "planned": "none", "forced": "none", "base_availability": "gross"})
    assert network.generators_t.p_max_pu[["coal_a", "coal_b"]].eq(1.0).all().all()
    network = _network()
    apply_outages(network, {**settings, "base_availability": "model"})
    assert network.generators_t.p_max_pu["coal_b"]["2025-04-01"].eq(0.85).all()
    network = _network()
    assert apply_outages(network, {**settings, "enabled": False}) is None
    assert network.generators_t.p_max_pu.empty


def test_units_out_all_period_are_out_of_service_and_start_offline(tmp_path):
    rows = [_row("coal_a", day, "forced") for day in DAYS] + [_row("coal_b", DAYS[0], "planned")]
    settings = _files(tmp_path, rows)
    assert out_of_service_units(read_record(settings["record"])) == ["coal_a"]
    assert out_of_service_units(read_record(settings["record"]), DAYS[:1]) == ["coal_a", "coal_b"]
    network = _network()
    network.generators.loc[["coal_a", "coal_b"], "committable"] = True
    network.generators.loc[["coal_a", "coal_b"], "up_time_before"] = 168
    result = apply_outages(network, {**settings, "forced": "none"})
    # Out of service applies even without forced outages.
    assert network.generators_t.p_max_pu["coal_a"].eq(0.0).all()
    assert result.units.loc["coal_a", "out_of_service_hours"] == pytest.approx(96.0)
    assert network.generators.loc["coal_a", ["up_time_before", "down_time_before"]].tolist() == [0, 168]
    assert network.generators.loc["coal_b", ["up_time_before", "down_time_before"]].tolist() == [0, 168]


def test_forced_outage_parameters_merge_consecutive_days():
    record = pd.DataFrame([
        _row("a", "2025-04-01", "forced", 1.0, capacity=210.0),
        _row("a", "2025-04-02", "forced", 1.0, capacity=210.0),
        _row("a", "2025-04-03", "forced", 0.5, capacity=210.0),
        _row("a", "2025-04-10", "forced", 0.25, capacity=210.0),
        _row("a", "2025-04-20", "planned", 1.0, capacity=210.0),
        _row("b", "2025-04-30", "commercial", 1.0, capacity=210.0),
    ])
    record["date"] = pd.to_datetime(record.date)
    parameters = forced_outage_parameters(record, pd.Series({"a": 210.0, "b": 210.0}))
    row = parameters.loc["200-400 MW"]
    assert sorted(row.durations_h) == [6.0, 60.0]
    assert row.outages == 2
    exposure = 2 * 30 * 24 - 2 * 24
    assert row.exposure_h == pytest.approx(exposure)
    assert row.forced_outage_rate == pytest.approx(66.0 / exposure)


def test_sampled_outages_are_reproducible_per_unit_and_match_the_rate():
    parameters = pd.DataFrame(
        {"forced_outage_rate": [0.1], "mean_time_between_h": [540.0], "durations_h": [[30.0, 60.0, 90.0]]},
        index=pd.Index(["200-400 MW"], name="size_class"),
    )
    hours = pd.date_range("2025-04-01", periods=24 * 365 * 4, freq="h")
    units = pd.Series(210.0, index=[f"u{i}" for i in range(6)])
    first = sample_forced_outages(parameters, units, hours, seed=7)
    again = sample_forced_outages(parameters, units[["u3", "u1"]], hours, seed=7)
    assert first[["u3", "u1"]].equals(again)
    assert not first.u0.equals(first.u1)
    assert not first.equals(sample_forced_outages(parameters, units, hours, seed=8))
    assert first.to_numpy().mean() == pytest.approx(60.0 / 600.0, abs=0.02)
    assert first.isin([0.0, 1.0]).to_numpy().mean() > 0.99


def test_settings_are_validated():
    good = validate_section({
        "enabled": True, "base_availability": "Gross", "partial_derating": "none",
        "central_availability": "declared", "resolution": "Monthly", "planned": "actual",
        "forced": "sampled", "seed": 3, "record": "r.csv", "auxiliary": "a.csv", "capability": "c.csv",
        "declared_capacity": "d.csv", "declared_units": "u.csv", "maintenance_schedule": None,
    })
    assert good["base_availability"] == "gross"
    assert good["resolution"] == "monthly"
    with pytest.raises(OutageError, match="partial_derating"):
        validate_section({**good, "partial_derating": "observed"})
    with pytest.raises(OutageError, match="resolution"):
        validate_section({**good, "resolution": "weekly"})
    with pytest.raises(OutageError, match="ex-bus"):
        validate_section({**good, "base_availability": "model"})
    with pytest.raises(OutageError, match="planned"):
        validate_section({**good, "planned": "sometimes"})
    with pytest.raises(OutageError, match="maintenance_schedule"):
        validate_section({**good, "maintenance_schedule": "s.csv"})
    with pytest.raises(OutageError, match="seed"):
        validate_section({**good, "seed": -1})
    with pytest.raises(OutageError, match="unknown"):
        validate_section({**good, "rate": 0.1})


def test_run_config_carries_the_outages_section(tmp_path):
    config = load_run_config(None, ["run.name=t", "outages.enabled=true", "outages.forced=sampled"])
    assert config["outages"]["forced"] == "sampled"
    with pytest.raises(ConfigError, match="outages.forced"):
        load_run_config(None, ["run.name=t", "outages.forced=often"])
    defaults = load_run_config(None, ["run.name=t"])
    assert defaults["outages"]["enabled"] is False


def test_shipped_outage_data_covers_every_committable_coal_unit():
    generators = pd.read_csv(ROOT / "model" / "generators.csv", index_col=0)
    coal = set(generators.index[(generators.carrier == "coal") & generators.committable])
    auxiliary = read_auxiliary()
    assert set(auxiliary.index) == coal
    assert auxiliary.between(5.0, 17.0).all()  # Neyveli TPS II Expansion: 16.2% in the FY2025-26 accounts
    record = read_record()
    assert set(record.component) <= coal
    assert not record.duplicated(["component", "date"]).any()
    assert record.date.min() >= pd.Timestamp("2025-04-01") and record.date.max() <= pd.Timestamp("2026-03-31")
    # Tuticorin TPS units 1-2 (cable-gallery fire), Tuticorin (P) TPP (no fuel
    # supply agreement; 2 June 2025 is missing from the data) and TCP were out all year.
    assert set(out_of_service_units(record)) == {
        "tuticorin_tps__unit_01", "tuticorin_tps__unit_02",
        "tuticorin_p_tpp__unit_01", "tuticorin_p_tpp__unit_02", "tcp_limited__unit_01",
    }
    # North Chennai Stage III was commissioned on 24 January 2026.
    late = record[(record.component == "north_chennai_tps__unit_06") & (record.kind == "commissioning")]
    assert late.date.max() == pd.Timestamp("2026-01-23")
    # Every unit has a capability; capped units can still run at minimum load.
    capability = read_capability()
    assert set(capability.index) == coal
    assert capability.between(0.7, 1.0).all()
    assert capability["north_chennai_tps__unit_04"] == pytest.approx(0.76)
    static = capability * (1.0 - auxiliary / 100.0)
    assert (static >= generators.loc[static.index, "p_min_pu"]).all()
    # Declared capacity: every hour of FY2025-26 for the seven central stations,
    # never above the station rating; their 18 units are committable coal units.
    declared, stations = read_declared()
    assert len(declared) == 8760 and declared.notna().all().all()
    assert set(stations.component) <= coal and len(stations) == 18
    rating = stations.groupby("station").unit_rating_mw.sum()
    assert (declared[rating.index] <= rating + 1e-6).all().all()


def test_maintenance_is_optimised_into_low_demand_days(tmp_path):
    hours = pd.date_range("2025-04-01", periods=20 * 24, freq="h")
    demand = np.where(np.arange(len(hours)) < 10 * 24, 180.0, 80.0)
    network = _network(hours, demand)
    rows = [_row(unit, day, "planned") for unit in ("coal_a", "coal_b") for day in hours[:72:24]]
    settings = {**_files(tmp_path, rows), "planned": "optimise", "forced": "none"}
    result = apply_outages(network, settings)
    schedule = result.maintenance_schedule
    assert schedule.groupby("component").outage_days.sum().to_dict() == {"coal_a": 3.0, "coal_b": 3.0}
    assert (pd.to_datetime(schedule.date) >= pd.Timestamp("2025-04-11")).all()
    p_max = network.generators_t.p_max_pu
    assert (p_max[["coal_a", "coal_b"]] == 0.0).sum().to_dict() == {"coal_a": 72, "coal_b": 72}
    # A saved schedule is reused instead of scheduling again.
    path = tmp_path / "schedule.csv"
    schedule.to_csv(path, index=False)
    again = _network(hours, demand)
    apply_outages(again, {**settings, "maintenance_schedule": str(path)})
    assert again.generators_t.p_max_pu[["coal_a", "coal_b"]].equals(p_max[["coal_a", "coal_b"]])


def test_coal_comparisons_add_back_auxiliary_consumption(tmp_path):
    from generator_outages import coal_auxiliary_by_generator, coal_own_use, gross_coal_for_comparison

    network = _network()
    network.add("Generator", "rea_export_st", bus="Erode", carrier="coal", p_nom=50.0)
    audit = tmp_path / "audit.csv"
    pd.DataFrame({"name": ["coal_a", "coal_b", "rea_export_st"], "station": ["S", "T", "S"]}).to_csv(audit, index=False)
    share = coal_auxiliary_by_generator(network, pd.Series({"coal_a": 8.0, "coal_b": 6.0}), audit)
    assert share.to_dict() == pytest.approx({"coal_a": 0.08, "coal_b": 0.06, "rea_export_st": 0.08})

    apply_outages(network, _files(tmp_path, []))
    assert network.generators.loc[["coal_a", "coal_b"], "auxiliary_consumption"].tolist() == pytest.approx([0.08, 0.06])
    network.generators_t.p = pd.DataFrame({"coal_a": 92.0, "coal_b": 94.0, "gas": 10.0}, index=HOURS)
    assert np.allclose(coal_own_use(network), 92.0 * 0.08 / 0.92 + 94.0 * 0.06 / 0.94)   # 8 + 6 MW

    daily = pd.DataFrame({"coal": [100.0], "comparable_total": [150.0], "coal_own_use": [7.0]},
                         index=pd.DatetimeIndex(["2025-04-01"], name="date"))
    gross = gross_coal_for_comparison(daily)
    assert gross.loc["2025-04-01", ["coal", "comparable_total"]].tolist() == [107.0, 157.0]


def test_must_run_plants_produce_their_availability_every_hour(tmp_path):
    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0  # dearer than gas: idle on cost
    network.generators.loc[["coal_a", "coal_b"], "ramp_limit_up"] = 0.5  # the outage needs a 0.92 step
    network.generators.loc[["coal_a", "coal_b"], "ramp_limit_down"] = 0.5
    settings = _files(tmp_path, [_row("coal_a", DAYS[1], "planned")])
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=["Plant A", "Plant B"])
    aux.to_csv(settings["auxiliary"], index=False)

    result = apply_outages(network, {**settings, "must_run": ["Plant A"]})
    network.optimize(solver_name="highs")

    # coal_a is the dearest unit, yet runs at its availability (0.92 x 100 MW), off on its planned day.
    p = network.generators_t.p
    assert not network.generators.at["coal_a", "committable"]
    assert p["coal_a"]["2025-04-01"].tolist() == pytest.approx([92.0] * 24)
    assert p["coal_a"]["2025-04-02"].abs().max() < 1e-6
    assert any("Must-run" in note for note in result.notes)
    with pytest.raises(OutageError, match="must_run"):
        apply_outages(_network(), {**settings, "must_run": ["Plant X"]})


def test_must_run_profile_follows_the_daily_curve(tmp_path):
    settings = _files(tmp_path, [_row("coal_a", DAYS[1], "planned")])
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=["Plant A", "Plant B"])
    aux.to_csv(settings["auxiliary"], index=False)
    # Station "st" (coal_a and coal_b): half its availability before noon, 90% after.
    profile = pd.DataFrame(
        [{"station": "st", "month": month, "hour": hour, "share": 0.5 if hour < 12 else 0.9}
         for month in range(1, 13) for hour in range(24)]
    )
    profile_path = tmp_path / "profile.csv"
    profile.to_csv(profile_path, index=False)
    run = {**settings, "must_run": ["Plant A"], "must_run_share": {"Plant A": 0.3},
           "must_run_profile": str(profile_path)}

    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0  # dearer than gas: at its minimum
    result = apply_outages(network, run)
    network.optimize(solver_name="highs")
    p = network.generators_t.p
    # The curve x availability (0.92 x 100 MW) is the minimum; the share 0.3 is ignored.
    assert p["coal_a"]["2025-04-01"].tolist() == pytest.approx([46.0] * 12 + [82.8] * 12)
    assert p["coal_a"]["2025-04-02"].abs().max() < 1e-6
    assert network.generators_t.p_max_pu["coal_a"]["2025-04-01"].tolist() == pytest.approx([0.92] * 24)
    assert any("observed daily curve" in note and "Plant A 0.700" in note for note in result.notes)

    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 1_000.0  # cheapest: up to the full availability
    apply_outages(network, run)
    network.optimize(solver_name="highs")
    assert network.generators_t.p["coal_a"]["2025-04-01"].tolist() == pytest.approx([92.0] * 24)

    profile[profile.month != 4].to_csv(profile_path, index=False)
    with pytest.raises(OutageError, match="no share for st"):
        apply_outages(_network(), run)
    with pytest.raises(OutageError, match="must_run_profile"):
        apply_outages(_network(), {**run, "must_run_profile": 3})


def test_on_bar_keeps_the_station_at_its_technical_minimum(tmp_path):
    settings = _files(tmp_path, [])
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=["Plant A", "Plant A"])
    aux.to_csv(settings["auxiliary"], index=False)

    def solve(others_mw, cost):
        # The other states' observed schedule from station "st" (declared 200 MW).
        others = tmp_path / "others.csv"
        pd.DataFrame({"st": others_mw}, index=pd.Index(HOURS, name="snapshot")).to_csv(others)
        network = _network()
        network.generators.loc[["coal_a", "coal_b"], "marginal_cost"] = cost
        network.generators.loc[["coal_a", "coal_b"], "ramp_limit_up"] = 0.1
        result = apply_outages(network, {**settings, "on_bar": ["Plant A"], "on_bar_other_states": str(others)})
        network.optimize(solver_name="highs")
        return network, result

    # The station keeps 110 MW; the other states take 30, Tamil Nadu's units (available
    # 92 + 94 MW) the remaining 80 MW in proportion, although coal is dearer than gas.
    network, result = solve(30.0, 20_000.0)
    p = network.generators_t.p
    assert not network.generators.loc[["coal_a", "coal_b"], "committable"].any()
    assert network.generators.loc[["coal_a", "coal_b"], "ramp_limit_up"].isna().all()
    assert (p["coal_a"] + p["coal_b"]).tolist() == pytest.approx([80.0] * len(HOURS))
    assert p["coal_a"].iloc[0] == pytest.approx(80.0 * 92 / 186)
    assert any("Kept on bar at 55%" in note and "Plant A 0.430" in note for note in result.notes)
    # Without the other states Tamil Nadu covers the whole minimum, 110 MW; with more than
    # the minimum from the other states, Tamil Nadu's units may stand idle.
    for others_mw, expected in ((0.0, 110.0), (150.0, 0.0)):
        network, _ = solve(others_mw, 20_000.0)
        produced = network.generators_t.p["coal_a"] + network.generators_t.p["coal_b"]
        assert produced.tolist() == pytest.approx([expected] * len(HOURS))
    # Cheap coal runs above the minimum, up to the load.
    network, _ = solve(30.0, 1_000.0)
    assert (network.generators_t.p["coal_a"] + network.generators_t.p["coal_b"]).tolist() == pytest.approx(
        [150.0] * len(HOURS)
    )
    run = {**settings, "on_bar": ["Plant A"], "on_bar_other_states": str(tmp_path / "others.csv")}
    with pytest.raises(OutageError, match="on_bar and outages.must_run"):
        apply_outages(_network(), {**run, "must_run": ["Plant A"]})
    with pytest.raises(OutageError, match="on_bar: plants not in"):
        apply_outages(_network(), {**run, "on_bar": ["Plant X"]})
    with pytest.raises(OutageError, match="on_bar_min_load"):
        apply_outages(_network(), {**run, "on_bar_min_load": 1.5})


def test_must_run_share_scales_the_must_run_output(tmp_path):
    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0
    settings = _files(tmp_path, [_row("coal_a", DAYS[1], "planned")])
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=["Plant A", "Plant B"])
    aux.to_csv(settings["auxiliary"], index=False)

    # Plant B's share is ignored: it is not must-run.
    result = apply_outages(network, {**settings, "must_run": ["Plant A"], "must_run_share": {"Plant A": 0.5, "Plant B": 0.1}})
    network.optimize(solver_name="highs")

    p = network.generators_t.p
    assert p["coal_a"]["2025-04-01"].tolist() == pytest.approx([46.0] * 24)  # 0.5 x 0.92 x 100 MW
    assert network.generators_t.p_max_pu["coal_a"]["2025-04-01"].tolist() == pytest.approx([0.46] * 24)
    assert network.generators_t.p_max_pu["coal_b"]["2025-04-01"].tolist() == pytest.approx([0.94] * 24)
    assert any("share of availability: Plant A 0.500" in note for note in result.notes)
    for bad in ({"Plant A": 1.5}, {"Plant A": 0.0}, ["Plant A"]):
        with pytest.raises(OutageError, match="must_run_share"):
            apply_outages(_network(), {**settings, "must_run": ["Plant A"], "must_run_share": bad})


@pytest.mark.parametrize(
    ("daily_mu", "periods", "expected_mwh"),
    [
        (1.0, None, 4 * 920.0),  # observed net energy: 1 GWh/day x (1 - 8% auxiliary)
        (1.0, "first two days", 2 * 920.0),  # a rolling window's committed days
        (5.0, None, 0.95 * 92.0 * 96),  # capped at 95% of the available energy
    ],
)
def test_energy_floor_makes_a_dear_plant_produce_its_observed_energy(tmp_path, daily_mu, periods, expected_mwh):
    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0  # dearer than gas: idle on cost
    settings = _files(tmp_path, [])
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=["Plant A", "Plant B"], capacity_mw=100.0)
    aux.to_csv(settings["auxiliary"], index=False)
    stations = tmp_path / "stations.csv"
    pd.DataFrame({"date": DAYS.strftime("%Y-%m-%d"), "station": "PLANT A TPS", "plant_name": "Plant A",
                  "generation_mu": daily_mu}).to_csv(stations, index=False)

    result = apply_outages(network, {**settings, "energy_floor": ["Plant A"], "station_generation": str(stations)})
    windows = [HOURS[:48]] if periods else None
    network.optimize(solver_name="highs", extra_functionality=lambda n, s: add_coal_energy_floor(n, s, windows))

    produced = network.generators_t.p["coal_a"]
    assert produced.sum() == pytest.approx(expected_mwh, rel=1e-6)
    if periods:
        assert produced.iloc[48:].abs().max() < 1e-6
    assert any("energy floor" in note for note in result.notes)
    with pytest.raises(OutageError, match="energy_floor"):
        apply_outages(_network(), {**settings, "energy_floor": ["Plant X"], "station_generation": str(stations)})


def test_output_cap_limits_a_plant_to_its_best_observed_day(tmp_path):
    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 1.0  # cheapest: runs flat out unless capped
    settings = _files(tmp_path, [])
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=["Plant A", "Plant B"], capacity_mw=100.0)
    aux.to_csv(settings["auxiliary"], index=False)
    stations = tmp_path / "stations.csv"
    # Best day 1.2 GWh gross -> 1,200 x 0.92 / 24 = 46 MW net in every hour of the month.
    pd.DataFrame({"date": DAYS.strftime("%Y-%m-%d"), "station": "PLANT A TPS", "plant_name": "Plant A",
                  "generation_mu": [0.6, 1.2, 0.9, 0.3]}).to_csv(stations, index=False)

    result = apply_outages(network, {**settings, "output_cap": ["Plant A"], "station_generation": str(stations)})
    network.optimize(solver_name="highs", extra_functionality=add_coal_energy_floor)

    produced = network.generators_t.p["coal_a"]
    assert produced.tolist() == pytest.approx([46.0] * 96)  # availability 0.92 x 100 MW, capped
    assert network.meta[OUTPUT_CAP_META]["plants"]["Plant A"]["monthly_mw"] == {"2025-04": pytest.approx(46.0)}
    assert any("output cap" in note and "Plant A 46-46 MW" in note for note in result.notes)

    # The energy floor counts the capped output as available.
    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0
    pd.DataFrame({"date": DAYS.strftime("%Y-%m-%d"), "station": "PLANT A TPS", "plant_name": "Plant A",
                  "generation_mu": [1.2, 1.2, 1.2, 1.2]}).to_csv(stations, index=False)
    apply_outages(network, {**settings, "output_cap": ["Plant A"], "energy_floor": ["Plant A"],
                            "station_generation": str(stations)})
    network.optimize(solver_name="highs", extra_functionality=add_coal_energy_floor)
    # Observed 4 x 1,104 MWh equals the capped availability: the floor is 95% of it.
    assert network.generators_t.p["coal_a"].sum() == pytest.approx(0.95 * 46.0 * 96, rel=1e-6)
    with pytest.raises(OutageError, match="output_cap"):
        apply_outages(_network(), {**settings, "output_cap": "Plant A", "station_generation": str(stations)})


def _plants(settings: dict, names: list[str]) -> None:
    """Name the plants of coal_a and coal_b (100 MW each) in the auxiliary table."""
    aux = pd.read_csv(settings["auxiliary"]).assign(plant_name=names, capacity_mw=100.0)
    aux.to_csv(settings["auxiliary"], index=False)


def _stations(tmp_path: Path, generation_mu: list[float], plant: str = "Plant A") -> str:
    """CEA daily station generation (MU, gross) of one plant over DAYS."""
    path = tmp_path / "stations.csv"
    pd.DataFrame({"date": DAYS.strftime("%Y-%m-%d")[: len(generation_mu)], "station": "TPS", "plant_name": plant,
                  "generation_mu": generation_mu}).to_csv(path, index=False)
    return str(path)


def test_on_bar_keeps_an_own_plant_at_its_minimum_of_the_available_output(tmp_path):
    settings = _files(tmp_path, [])
    _plants(settings, ["Plant A", "Plant B"])
    # Plant A is no central station: its units are not in declared_units.
    pd.DataFrame({"station": "st", "component": ["elsewhere"], "unit_rating_mw": 100.0}).to_csv(
        settings["declared_units"], index=False
    )
    others = tmp_path / "others.csv"
    pd.DataFrame({"st": 0.0}, index=pd.Index(HOURS, name="snapshot")).to_csv(others)
    run = {**settings, "on_bar": ["Plant A"], "on_bar_other_states": str(others)}

    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0  # dearer than gas: only the minimum
    result = apply_outages(network, run)
    network.optimize(solver_name="highs")
    assert not network.generators.at["coal_a", "committable"]
    assert network.generators_t.p["coal_a"].tolist() == pytest.approx([0.55 * 92.0] * len(HOURS))
    assert any("Plant A 0.550" in note for note in result.notes)

    # The output cap (best day 1.2 GWh gross -> 46 MW net) bounds the minimum too.
    network = _network()
    network.generators.at["coal_a", "marginal_cost"] = 20_000.0
    apply_outages(network, {**run, "output_cap": ["Plant A"], "station_generation": _stations(tmp_path, [1.2] * 4)})
    network.optimize(solver_name="highs", extra_functionality=add_coal_energy_floor)
    assert network.generators_t.p["coal_a"].tolist() == pytest.approx([46.0] * len(HOURS))


def test_off_plants_produce_nothing(tmp_path):
    settings = _files(tmp_path, [])
    _plants(settings, ["Plant A", "Plant B"])
    network = _network()
    network.generators.loc[["coal_a", "coal_b"], "committable"] = True
    network.generators.at["coal_a", "marginal_cost"] = 1.0  # cheapest, but off
    result = apply_outages(network, {**settings, "off_all_year": ["Plant A"]})
    network.optimize(solver_name="highs")
    assert network.generators_t.p["coal_a"].abs().max() < 1e-6
    assert not network.generators.at["coal_a", "committable"]
    assert network.generators.at["coal_b", "committable"]
    assert result.units.at["coal_a", "mean_availability"] == 0.0
    assert any("Off all year: 1 units of Plant A" in note for note in result.notes)
    with pytest.raises(OutageError, match="off_all_year: plants not in"):
        apply_outages(_network(), {**settings, "off_all_year": ["Plant X"]})
    with pytest.raises(OutageError, match="outages.off_all_year and outages.energy_floor both list"):
        apply_outages(_network(), {**settings, "off_all_year": ["Plant A"], "energy_floor": ["Plant A"]})


def _shape(tmp_path: Path, night: float, day: float) -> str:
    """Tamil Nadu's schedule share of vallur and ntpl: ``night`` in hours 0-11, ``day`` in hours 12-23."""
    rows = [
        {"station": station, "month": month, "hour": hour, "tn_schedule_mwh": night if hour < 12 else day,
         "tn_entitled_mwh": 1.0}
        for station in ("vallur", "ntpl") for month in range(1, 13) for hour in range(24)
    ]
    path = tmp_path / "shape.csv"
    pd.DataFrame(rows).assign(share=lambda t: t.tn_schedule_mwh).to_csv(path, index=False)
    return str(path)


@pytest.mark.parametrize(
    ("generation_mu", "night_mw", "day_mw"),
    [
        (1.0, 920.0 / 36, 2 * 920.0 / 36),  # 920 MWh net, day hours twice the night hours
        (2.2, (2.2 * 920 - 12 * 92.0) / 12, 92.0),  # day hours at the availability, the rest at night
    ],
)
def test_daily_energy_fixes_the_observed_energy_on_the_daily_shape(tmp_path, generation_mu, night_mw, day_mw):
    settings = _files(tmp_path, [])
    _plants(settings, ["Plant A", "Plant B"])
    run = {**settings, "daily_energy": ["Plant A"], "daily_energy_shape": _shape(tmp_path, 0.5, 1.0),
           "station_generation": _stations(tmp_path, [generation_mu] * 3)}
    for cost in (1.0, 20_000.0):  # fixed whatever the cost
        network = _network()
        network.generators.at["coal_a", "marginal_cost"] = cost
        result = apply_outages(network, run)
        network.optimize(solver_name="highs")
        p = network.generators_t.p["coal_a"]
        assert p["2025-04-01 00:00":"2025-04-03 23:00"].tolist() == pytest.approx(
            ([night_mw] * 12 + [day_mw] * 12) * 3
        )
        assert p["2025-04-04"].abs().max() < 1e-6  # no observed energy: nothing
        assert not network.generators.at["coal_a", "committable"]
    assert any("Observed daily energy" in note and "Plant A" in note for note in result.notes)
    with pytest.raises(OutageError, match="outages.daily_energy and outages.output_cap both list"):
        apply_outages(_network(), {**run, "output_cap": ["Plant A"]})
    with pytest.raises(OutageError, match="no schedule for"):
        apply_outages(_network(), {**run, "daily_energy_shape_stations": ["nowhere"]})


def test_floor_counts_only_the_output_left_after_rea_exports(tmp_path):
    settings = _files(tmp_path, [])
    _plants(settings, ["Plant A", "Plant B"])
    mapping = tmp_path / "mapping.csv"
    pd.DataFrame({"rea_generator_name": ["Plant A Unit 1"], "component_ids": ["coal_a"]}).to_csv(mapping, index=False)
    exports = tmp_path / "exports.csv"
    pd.DataFrame({"snapshot": HOURS, "generator_name": "Plant A Unit 1", "flow_MW": 10.0, "energy_MWh": 10.0}).to_csv(
        exports, index=False
    )
    run = {**settings, "energy_floor": ["Plant A"], "station_generation": _stations(tmp_path, [1.0] * 4),
           "export_mapping": str(mapping), "export_hourly": str(exports)}

    def floor(with_reservation: bool) -> float:
        network = _network()
        network.generators.at["coal_a", "marginal_cost"] = 20_000.0
        if with_reservation:
            network.add("Generator", "rea_export_reservation__plant_a_unit_1", bus="Erode", carrier="coal",
                        p_nom=10.0, p_min_pu=0.0, p_max_pu=0.0)
        result = apply_outages(network, run)
        network.optimize(solver_name="highs", extra_functionality=add_coal_energy_floor)
        return network.generators_t.p["coal_a"].sum(), result

    # 920 MWh net a day, of which 240 MWh are exported through the reservation.
    produced, result = floor(True)
    assert produced == pytest.approx(4 * (920.0 - 240.0), rel=1e-6)
    assert any("less REA exports for Plant A" in note for note in result.notes)
    # Without the reservation in the network the plant delivers it all.
    produced, _ = floor(False)
    assert produced == pytest.approx(4 * 920.0, rel=1e-6)


def test_own_coal_plant_units_get_what_the_hourly_export_leaves(tmp_path):
    network = _network()
    export = np.tile([0.0, 30.0, 92.0, 120.0], len(HOURS) // 4)
    network.add("Generator", "rea_export_reservation__plant_a", bus="Erode", carrier="coal", p_nom=120.0,
                p_max_pu=export / 120.0, p_min_pu=export / 120.0)
    audit = tmp_path / "audit.csv"
    pd.DataFrame({
        "rea_generator_name": ["Plant A", "Plant B"],
        "reservation_generator": ["rea_export_reservation__plant_a", "rea_export_reservation__plant_b"],
        "component_ids": ["coal_a;coal_b", "coal_b"],
        "tn_capacity_sizing": [OWN_PLANT_SIZING, OWN_PLANT_SIZING],
    }).to_csv(audit, index=False)
    availability = pd.DataFrame({"coal_a": 0.92, "coal_b": 0.46}, index=HOURS)  # 92 + 46 = 138 MW

    result, taken = _less_hourly_exports(network, availability, audit)

    own = result.mul(100.0).sum(axis=1).to_numpy()
    assert own[:4] == pytest.approx([138.0, 108.0, 46.0, 18.0])
    assert result["coal_a"].iloc[1] / result["coal_b"].iloc[1] == pytest.approx(2.0)  # shared by availability
    assert taken == ["Plant A"]  # Plant B's reservation is not in the network
    unchanged, none = _less_hourly_exports(network, availability, tmp_path / "missing.csv")
    assert none == [] and unchanged.equals(availability)


def test_built_model_gives_opg_its_rating_less_the_hourly_export():
    model = ROOT / "model"
    audit = pd.read_csv(model / "rea_plant_export_reservation_audit.csv")
    opg = audit[audit.rea_generator_name.str.startswith("OPG")]
    assert set(opg.tn_capacity_sizing) == {OWN_PLANT_SIZING}
    generators = pd.read_csv(model / "generators.csv").set_index("name")
    p_max = pd.read_csv(model / "generators-p_max_pu.csv", index_col=0)
    for row in opg.itertuples():
        unit = row.component_ids
        assert generators.at[unit, "p_nom"] == pytest.approx(row.physical_capacity_mw)
        own = p_max[unit] * generators.at[unit, "p_nom"]
        exported = p_max[row.reservation_generator] * generators.at[row.reservation_generator, "p_nom"]
        static = generators.at[unit, "p_max_pu"] * generators.at[unit, "p_nom"]
        assert (own + exported).max() <= max(static, exported.max()) + 1e-6
        assert own.max() == pytest.approx(static)  # hours without export: the whole availability
