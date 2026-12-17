from pathlib import Path
import hashlib
import json
import logging
import sys

import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import hydro_water_values as hydro  # noqa: E402
from energy_target_policy import DEFAULT_POLICY, normalise_policy, policy_tag  # noqa: E402

logging.getLogger("pypsa").setLevel(logging.ERROR)
logging.getLogger("linopy").setLevel(logging.ERROR)

# Two hours at the end of April and two at the start of May.
SNAPSHOTS = pd.date_range("2025-04-30 22:00", periods=4, freq="h")
GAS_COST = 6000.0


@pytest.fixture
def components(tmp_path, monkeypatch):
    """Asset "a": a reservoir turbine (Link); asset "b": a run-of-river unit."""
    path = tmp_path / "components.csv"
    pd.DataFrame({
        "asset_id": ["a", "a", "b", None],
        "model_component": ["turb_a1", "turb_a2", "ror_b", "res"],
        "model_component_type": [
            "Link (hydro_turbine)", "Link (hydro_turbine)", "Generator (run-of-river)",
            "Store (hydraulic only)",
        ],
    }).to_csv(path, index=False)
    monkeypatch.setattr(hydro, "COMPONENT_FILE", path)
    return path


def _targets(kind_a: str = "maximum") -> pd.DataFrame:
    """CEA months of the two assets; April's share of 2 h is tiny, so it binds."""
    rows = [
        (pd.Period("2025-04", "M"), "a", 720 * 20.0, kind_a),
        (pd.Period("2025-05", "M"), "a", 744 * 30.0, kind_a),
        (pd.Period("2025-04", "M"), "b", 720 * 5.0, "maximum"),
        (pd.Period("2025-05", "M"), "b", 744 * 5.0, "maximum"),
    ]
    return pd.DataFrame(rows, columns=["month", "asset_id", "target_mwh", "constraint_kind"]).set_index(
        ["month", "asset_id"]
    )


def _network() -> pypsa.Network:
    network = pypsa.Network()
    network.set_snapshots(SNAPSHOTS)
    network.add("Bus", "e")
    network.add("Bus", "w", carrier="water")
    network.add("Load", "load", bus="e", p_set=[150.0, 150.0, 150.0, 150.0])
    network.add("Generator", "gas", bus="e", p_nom=500.0, marginal_cost=GAS_COST)
    network.add("Generator", "ror_b", bus="e", p_nom=50.0, marginal_cost=300.0)
    network.add("Generator", "inflow", bus="w", carrier="water_inflow", p_nom=100.0)
    network.generators_t.p_min_pu["inflow"] = [0.1, 0.1, 0.1, 0.1]
    network.generators_t.p_max_pu["inflow"] = [0.1, 0.1, 0.1, 0.1]
    network.add("Store", "res", bus="w", e_nom=10_000.0, e_initial=5_000.0)
    for name in ("turb_a1", "turb_a2"):
        network.add("Link", name, bus0="w", bus1="e", p_nom=100.0, efficiency=1.0)
    return network


def _solve(network: pypsa.Network, extra) -> None:
    status, condition = network.optimize(
        extra_functionality=extra, solver_name="highs", solver_options={"output_flag": False},
    )
    assert (status, condition) == ("ok", "optimal")


def test_monthly_targets_match_the_weekly_targets():
    monthly = hydro.monthly_targets()
    weekly = hydro.weekly_targets()
    assert monthly.index.get_level_values("month").nunique() == 12
    assert set(monthly.index.get_level_values("asset_id")) == set(weekly.index.get_level_values("asset_id"))
    totals = monthly.groupby(level="asset_id").target_mwh.sum()
    weekly_totals = weekly.groupby(level="asset_id").weekly_generation_target_mwh.sum()
    pd.testing.assert_series_equal(totals, weekly_totals.reindex(totals.index), check_names=False)
    kinds = monthly.groupby(level="asset_id").constraint_kind.first()
    assert kinds["kundah"] == "equality" and kinds["mettur"] == "maximum"


def test_monthly_targets_are_prorated_and_their_duals_are_water_values(components):
    network = _network()
    targets = _targets()
    rows: list[dict] = []

    def extra(n, snapshots):
        rows.extend(hydro.add_monthly_targets(n, snapshots, targets))

    _solve(network, extra)
    table = hydro.water_value_table(network, rows)
    assert len(table) == 4
    april_a = table.set_index(["asset_id", "period_start"]).loc[("a", SNAPSHOTS[0])]
    # Two of April's 720 hours: the target is 2/720 of the month.
    assert april_a.target_mwh == pytest.approx(40.0)
    assert april_a.generation_mwh == pytest.approx(40.0)
    # The cap binds; one more MWh of hydro saves a gas MWh.
    assert april_a.water_value_inr_per_mwh == pytest.approx(GAS_COST)
    april_b = table.set_index(["asset_id", "period_start"]).loc[("b", SNAPSHOTS[0])]
    assert april_b.water_value_inr_per_mwh == pytest.approx(GAS_COST - 300.0)
    daily = hydro.daily_generation(network, ["a", "b"])
    assert daily.groupby("asset_id").generation_mwh.sum()["a"] == pytest.approx(40.0 + 60.0)


def _source(tmp_path: Path, values: dict[str, float], daily_mwh: float) -> Path:
    source = tmp_path / "annual"
    source.mkdir()
    rows = []
    for (asset, month), value in values.items():
        start = pd.Period(month, "M").start_time
        rows.append({
            "constraint": f"c-{asset}-{month}", "asset_id": asset, "period": "month",
            "period_start": start, "period_end": start + pd.offsets.MonthBegin(1),
            "constraint_kind": "maximum", "target_mwh": 1.0, "generation_mwh": 1.0,
            "dual": -value, "water_value_inr_per_mwh": value, "binding": True,
        })
    pd.DataFrame(rows).to_csv(source / hydro.WATER_VALUE_FILE, index=False)
    days = pd.date_range("2025-04-30", "2025-05-01", freq="D")
    pd.DataFrame([
        {"date": day, "asset_id": asset, "generation_mwh": daily_mwh}
        for asset in ("a", "b") for day in days
    ]).to_csv(source / hydro.DAILY_GENERATION_FILE, index=False)
    return source


def test_water_values_become_turbine_costs_with_allocation_caps(components, tmp_path, monkeypatch):
    monkeypatch.setattr(hydro, "monthly_targets", lambda: _targets("equality"))
    values = {("a", "2025-04"): 4000.0, ("a", "2025-05"): 5000.0,
              ("b", "2025-04"): 100.0, ("b", "2025-05"): 100.0}
    network = _network()
    report = hydro.apply_hydro_energy_policy(network, {
        "hydro": "water_value", "hydro_backstop": "allocation",
        "hydro_value_source": str(_source(tmp_path, values, daily_mwh=240.0)),
    })
    assert len(report) == 4
    costs = network.links_t.marginal_cost["turb_a1"]
    assert costs.tolist() == [4000.0, 4000.0, 5000.0, 5000.0]
    assert network.generators_t.marginal_cost["ror_b"].tolist() == [400.0, 400.0, 400.0, 400.0]
    # Asset "a" has an equality target: its fixed inflow may now spill.
    meta = network.meta[hydro.META_KEY]
    assert meta["spillable_inflows"] == ["inflow"]
    assert "inflow" not in network.generators_t.p_min_pu.columns
    assert network.generators.at["inflow", "marginal_cost"] == pytest.approx(-hydro.SPILL_COST)

    committed = SNAPSHOTS[:3]
    counts = []

    def extra(n, snapshots):
        counts.append(hydro.add_allocation_caps(n, snapshots, committed))

    _solve(network, extra)
    # Two assets x (committed April, committed May, look-ahead May).
    assert counts == [6]
    turbines = network.links_t.p0[["turb_a1", "turb_a2"]].sum(axis=1)
    # Hydro at 4,000 and 5,000 INR/MWh is cheaper than gas: each segment runs
    # to its allocation, 240 MWh a day spread over 24 hours.
    assert turbines.iloc[:2].sum() == pytest.approx(20.0)
    assert turbines.iloc[2] == pytest.approx(10.0)
    assert turbines.iloc[3] == pytest.approx(10.0)


def test_water_value_above_the_price_keeps_the_water(components, tmp_path, monkeypatch):
    monkeypatch.setattr(hydro, "monthly_targets", lambda: _targets())
    values = {("a", "2025-04"): GAS_COST + 1.0, ("a", "2025-05"): GAS_COST + 1.0,
              ("b", "2025-04"): 0.0, ("b", "2025-05"): 0.0}
    network = _network()
    hydro.apply_hydro_energy_policy(network, {
        "hydro": "water_value", "hydro_backstop": "none",
        "hydro_value_source": str(_source(tmp_path, values, daily_mwh=240.0)),
    })
    assert network.meta[hydro.META_KEY]["spillable_inflows"] == []

    def extra(n, snapshots):
        assert hydro.add_allocation_caps(n, snapshots) == 0

    _solve(network, extra)
    assert network.links_t.p0[["turb_a1", "turb_a2"]].abs().sum().sum() == pytest.approx(0.0)


def test_negative_water_values_of_equality_assets_become_zero(components, tmp_path, monkeypatch):
    # Asset "a" has an equality target, so its inflow may spill: a negative
    # annual-LP value (the equality forcing generation) is not passed on.
    # Asset "b" has a maximum and keeps its value.
    monkeypatch.setattr(hydro, "monthly_targets", lambda: _targets("equality"))
    values = {("a", "2025-04"): -2_900_000.0, ("a", "2025-05"): 3000.0,
              ("b", "2025-04"): -50.0, ("b", "2025-05"): 100.0}
    network = _network()
    report = hydro.apply_hydro_energy_policy(network, {
        "hydro": "water_value", "hydro_backstop": "none",
        "hydro_value_source": str(_source(tmp_path, values, daily_mwh=240.0)),
    })
    assert network.links_t.marginal_cost["turb_a1"].tolist() == [0.0, 0.0, 3000.0, 3000.0]
    assert network.generators_t.marginal_cost["ror_b"].tolist() == [250.0, 250.0, 400.0, 400.0]
    rows = report.set_index(["asset_id", "period_start"])
    april = pd.Timestamp("2025-04-01")
    assert rows.loc[("a", april), "annual_lp_water_value_inr_per_mwh"] == -2_900_000.0
    assert rows.loc[("a", april), "water_value_inr_per_mwh"] == 0.0
    assert rows.loc[("b", april), "water_value_inr_per_mwh"] == -50.0


def test_weekly_and_monthly_modes_only_record_the_mode():
    network = _network()
    assert hydro.apply_hydro_energy_policy(network, {"hydro": "monthly"}).empty
    assert network.meta[hydro.META_KEY] == {"mode": "monthly"}
    assert network.links_t.marginal_cost.empty


def test_weekly_water_values_follow_their_weeks(components, tmp_path, monkeypatch):
    monkeypatch.setattr(hydro, "monthly_targets", lambda: _targets())
    source = _source(tmp_path, {("a", "2025-04"): 1.0, ("b", "2025-04"): 1.0}, daily_mwh=1.0)
    # Weeks of 29 April and 1 May (the second starting inside the snapshots).
    rows = []
    for asset, values in {"a": (3000.0, 3500.0), "b": (10.0, 20.0)}.items():
        for (start, end), value in zip([("2025-04-24", "2025-05-01"), ("2025-05-01", "2025-05-08")], values):
            rows.append({"constraint": f"w-{asset}-{start}", "asset_id": asset, "period": "week",
                         "period_start": start, "period_end": end, "constraint_kind": "maximum",
                         "target_mwh": 1.0, "generation_mwh": 1.0, "dual": -value,
                         "water_value_inr_per_mwh": value, "binding": True})
    pd.DataFrame(rows).to_csv(source / hydro.WATER_VALUE_FILE, index=False)
    network = _network()
    hydro.apply_hydro_energy_policy(network, {
        "hydro": "water_value", "hydro_backstop": "none", "hydro_value_source": str(source),
    })
    assert network.meta[hydro.META_KEY]["value_period"] == "week"
    assert network.links_t.marginal_cost["turb_a1"].tolist() == [3000.0, 3000.0, 3500.0, 3500.0]


def test_water_value_needs_a_weekly_or_monthly_annual_source(components, tmp_path, monkeypatch):
    monkeypatch.setattr(hydro, "monthly_targets", lambda: _targets())
    source = _source(tmp_path, {("a", "2025-04"): 1.0, ("b", "2025-04"): 1.0}, daily_mwh=1.0)
    table = pd.read_csv(source / hydro.WATER_VALUE_FILE)
    # April values only: the May snapshots have none.
    with pytest.raises(ValueError, match="has no water value for a"):
        hydro.apply_hydro_energy_policy(_network(), {
            "hydro": "water_value", "hydro_value_source": str(source),
        })
    table.assign(period="day").to_csv(source / hydro.WATER_VALUE_FILE, index=False)
    with pytest.raises(ValueError, match="must hold weekly or monthly water values"):
        hydro.apply_hydro_energy_policy(_network(), {
            "hydro": "water_value", "hydro_value_source": str(source),
        })
    with pytest.raises(ValueError, match="has no hydro_water_values.csv"):
        hydro.apply_hydro_energy_policy(_network(), {
            "hydro": "water_value", "hydro_value_source": str(tmp_path / "missing"),
        })


def test_policy_accepts_hydro_keys_and_keeps_old_fingerprints():
    policy = normalise_policy({"hydro": "Water_Value", "hydro_backstop": "none"})
    assert policy["hydro"] == "water_value" and policy["hydro_backstop"] == "none"
    with pytest.raises(ValueError):
        normalise_policy({"hydro": "daily"})
    released = normalise_policy({"oil_gas": "energy_cap"})
    # Tag as computed before the hydro keys existed.
    legacy = {key: value for key, value in released.items() if key not in hydro_keys()}
    text = json.dumps({"policy": legacy, "costs": {}}, sort_keys=True)
    assert policy_tag(released, {}) == hashlib.sha256(text.encode()).hexdigest()[:16]
    assert policy_tag({**released, "hydro": "monthly"}, {}) != policy_tag(released, {})


def hydro_keys() -> tuple[str, ...]:
    return tuple(key for key in DEFAULT_POLICY if key.startswith("hydro"))


def test_unknown_constraint_kind_is_rejected(components):
    network = _network()
    targets = _targets()
    targets.loc[(pd.Period("2025-04", "M"), "a"), "constraint_kind"] = "minimum"

    def extra(n, snapshots):
        hydro.add_monthly_targets(n, snapshots, targets)

    with pytest.raises(ValueError, match="Unknown CEA hydro target kind"):
        network.optimize(extra_functionality=extra, solver_name="highs")


def test_cascade_inflows_match_the_monthly_targets_in_every_month():
    """The fixed calibration inflows arrive at each day's CEA month rate, so a
    month's inflow equals its CEA energy (monthly targets stay feasible in weeks
    that cross a month end)."""
    targets = hydro.monthly_targets()
    generators = pd.read_csv(ROOT / "model" / "generators.csv", index_col="name")
    profiles = pd.read_csv(ROOT / "model" / "generators-p_max_pu.csv", index_col=0)
    profiles.index = pd.DatetimeIndex(pd.read_csv(ROOT / "model" / "snapshots.csv")["snapshot"])
    for inflow, asset in [("kundah_upper_bhavani_calibration_inflow", "kundah"),
                          ("pykara_calibration_inflow", "pykara")]:
        monthly = (profiles[inflow] * generators.at[inflow, "p_nom"]).groupby(profiles.index.to_period("M")).sum()
        expected = targets.xs(asset, level="asset_id").target_mwh
        pd.testing.assert_series_equal(monthly.reindex(expected.index), expected, check_names=False, rtol=1e-6)
