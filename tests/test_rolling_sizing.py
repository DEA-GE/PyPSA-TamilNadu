import sys
from pathlib import Path

import highspy  # noqa: F401  before pandas
import numpy as np
import pandas as pd
import pypsa
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from rolling_sizing import (  # noqa: E402
    Evaluation,
    SizingSite,
    battery_weekly_value,
    generator_hourly_value,
    hourly_operating_cost,
    site_values,
    size_capacities,
    week_labels,
)
from transmission_assumptions import add_transmission_flow_cost  # noqa: E402

MONDAY = "2025-04-07"


def _daily_prices(days: int, low: float = 10.0, high: float = 110.0, other: float = 50.0) -> pd.Series:
    index = pd.date_range(MONDAY, periods=24 * days, freq="h")
    price = pd.Series(other, index=index)
    price[index.hour.isin([0, 1])] = low
    price[index.hour.isin([18, 19])] = high
    return price


def test_battery_value_is_one_daily_cycle_of_the_spread():
    value = battery_weekly_value(_daily_prices(14), max_hours=2, efficiency_store=1.0, efficiency_dispatch=1.0)
    # 2 MWh bought at 10 and sold at 110 each day: 200 a day, 1,400 a week.
    assert len(value) == 2
    assert np.allclose(value.to_numpy(), 1400.0)


def test_battery_value_with_losses_and_cyclic_weeks():
    price = _daily_prices(7)
    lossless = battery_weekly_value(price, 2, 1.0, 1.0).iloc[0]
    lossy = battery_weekly_value(price, 2, 0.9, 0.9).iloc[0]
    assert 0 < lossy < lossless
    # Two hours at 10 store 1.8 MWh; topping up to the 2 MWh limit at 50 pays,
    # since the 2 MWh stored give 1.8 MWh at 110: 198 - 20 - 0.2 / 0.9 * 50 a day.
    assert np.isclose(lossy, 7 * (1.8 * 110 - 20 - 0.2 / 0.9 * 50), rtol=1e-6)
    # Energy cannot move between weeks: a week of cheap hours followed by a week of dear
    # hours earns nothing, since each week's state of charge is cyclic.
    flat = pd.Series(np.r_[np.full(168, 10.0), np.full(168, 100.0)], index=pd.date_range(MONDAY, periods=336, freq="h"))
    assert np.allclose(battery_weekly_value(flat, 2, 1.0, 1.0).to_numpy(), 0.0)


def test_generator_value_is_output_times_margin():
    price = pd.Series([0.0, 100.0, 300.0], index=pd.date_range(MONDAY, periods=3, freq="h"))
    p_max_pu = pd.Series([1.0, 0.5, 0.2], index=price.index)
    value = generator_hourly_value(price, p_max_pu, marginal_cost=50.0)
    assert np.isclose(value.sum(), 0.5 * 50 + 0.2 * 250)


def test_weeks_run_monday_to_sunday():
    labels = week_labels(pd.date_range("2025-04-01", periods=24 * 10, freq="h"))  # Tuesday start
    assert labels.nunique() == 2
    assert str(labels[0].start_time.date()) == "2025-03-31"


def test_hourly_operating_cost_matches_the_objective():
    n = pypsa.Network()
    n.set_snapshots(pd.date_range(MONDAY, periods=6, freq="h"))
    n.add("Bus", ["a", "b"], v_nom=230)
    n.add("Line", "ab", bus0="a", bus1="b", x=0.1, r=0.01, s_nom=500)
    n.add("Generator", "cheap", bus="a", p_nom=300, marginal_cost=100)
    n.add("Generator", "dear", bus="b", p_nom=300, marginal_cost=500)
    n.add("Load", "load", bus="b", p_set=[100, 200, 400, 250, 150, 50])
    n.optimize(solver_name="highs", extra_functionality=lambda net, snapshots: add_transmission_flow_cost(net, snapshots),
               solver_options={"output_flag": False})
    cost = hourly_operating_cost(n)
    assert np.isclose(cost.sum(), n.objective, rtol=1e-6)


def _synthetic_evaluate(b: np.ndarray, k: np.ndarray, weeks: int = 4):
    """Weekly cost a - b P + k P^2 / 2 per site, summed; its derivative gives the values."""
    index = week_labels(pd.date_range(MONDAY, periods=24 * 7 * weeks, freq="h")).unique()
    calls = []

    def evaluate(capacity: np.ndarray, iteration: int) -> Evaluation:
        calls.append(capacity.copy())
        cost = pd.Series(1e6 - (b * capacity - 0.5 * k * capacity**2).sum() / weeks, index=index)
        value = pd.DataFrame({f"s{i}": np.full(weeks, max(b[i] - k[i] * capacity[i], 0.0) / weeks) for i in range(len(b))},
                             index=index)
        return Evaluation(capacity.copy(), cost, value)

    return evaluate, calls


def test_sizing_finds_where_value_equals_cost():
    b = np.array([5000.0, 3000.0, 1000.0])  # value of the first MW per year
    k = np.array([2.0, 1.0, 1.0])  # value falls by k per MW built
    capex = 2000.0
    sites = [SizingSite("battery", f"s{i}", "StorageUnit", f"s{i}", "bus", capex) for i in range(3)]
    evaluate, calls = _synthetic_evaluate(b, k)
    result = size_capacities(evaluate, sites, radius=300, min_radius=0.5, tolerance=1e-9, max_iterations=40,
                             report=lambda text: None)
    expected = np.maximum((b - capex) / k, 0.0)  # 1500, 1000, 0
    assert np.allclose(result.capacity, expected, atol=2.0)
    assert result.converged
    assert len(calls) < 40


def test_sizing_respects_totals():
    b = np.array([5000.0, 3000.0])
    k = np.array([2.0, 1.0])
    sites = [SizingSite("battery", f"s{i}", "StorageUnit", f"s{i}", "bus", 2000.0) for i in range(2)]
    evaluate, _ = _synthetic_evaluate(b, k)
    result = size_capacities(evaluate, sites, radius=300, min_radius=0.5, tolerance=1e-9, max_iterations=40,
                             totals=[(np.array([True, True]), 0.0, 1000.0)], report=lambda text: None)
    assert result.capacity.sum() <= 1000.0 + 1e-6
    # At the limit the marginal values are equal: 5000 - 2 P0 = 3000 - P1, P0 + P1 = 1000.
    assert np.allclose(result.capacity, [1000.0, 0.0], atol=5.0) or np.isclose(
        5000 - 2 * result.capacity[0], 3000 - result.capacity[1], atol=10.0
    )



def test_sizing_from_a_zero_run_below_the_minimums():
    # The baseline (no batteries) lies below the sites' minimums. The first step
    # moves inside the bounds even though it costs more; then the sizing goes on.
    b = np.array([5000.0, 1000.0])
    k = np.array([2.0, 1.0])
    capex = 2000.0
    sites = [SizingSite("battery", "s0", "StorageUnit", "s0", "bus", capex, lower=100.0),
             SizingSite("battery", "s1", "StorageUnit", "s1", "bus", capex, lower=200.0)]
    evaluate, calls = _synthetic_evaluate(b, k)
    first = evaluate(np.zeros(2), 0)
    calls.clear()
    result = size_capacities(evaluate, sites, first=first, radius=300, min_radius=0.5, tolerance=1e-9,
                             max_iterations=40, report=lambda text: None)
    # s0 is worth building to (5000 - 2000) / 2 = 1500 MW; s1 never pays, so it stays at its minimum.
    assert np.allclose(result.capacity, [1500.0, 200.0], atol=2.0)
    assert result.converged
    assert result.history["step"].iloc[1] == "moved into bounds"

def _battery_network(p_nom: float) -> pypsa.Network:
    n = pypsa.Network()
    n.set_snapshots(pd.date_range(MONDAY, periods=48, freq="h"))
    n.add("Bus", "a")
    n.add("Generator", "base", bus="a", p_nom=100, marginal_cost=10)
    n.add("Generator", "peak", bus="a", p_nom=100, marginal_cost=110)
    load = np.where(n.snapshots.hour.isin([18, 19]), 150.0, 50.0)
    n.add("Load", "load", bus="a", p_set=load)
    n.add("StorageUnit", "battery a", bus="a", p_nom=p_nom, max_hours=2, efficiency_store=1.0,
          efficiency_dispatch=1.0, cyclic_state_of_charge=True)
    n.optimize(solver_name="highs", solver_options={"output_flag": False})
    return n


def test_site_values_use_own_revenue_when_built_and_a_price_taker_when_not():
    site = SizingSite("battery", "a", "StorageUnit", "battery a", "a", 1000.0,
                      parameters={"max_hours": 2, "efficiency_store": 1.0, "efficiency_dispatch": 1.0})
    # Not built: a marginal MW buys at 10 and sells at 110, 2 MWh a day.
    unbuilt = site_values(_battery_network(0.0), [site])
    assert unbuilt["battery a"].sum() == pytest.approx(2 * 2 * 100.0)
    # Built at 10 MW the prices stay the same (the peak plant still sets 110), so the
    # revenue per MW equals the price taker's.
    built = site_values(_battery_network(10.0), [site])
    assert built["battery a"].sum() == pytest.approx(2 * 2 * 100.0, rel=1e-6)
    # A network without the battery is valued at the site's bus with its parameters.
    plain = _battery_network(0.0)
    plain.remove("StorageUnit", "battery a")
    assert site_values(plain, [site])["battery a"].sum() == pytest.approx(400.0)


def test_sizing_runs_take_the_mode_of_the_last_override(tmp_path):
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts" / "workflow" / "size_capacities_rolling.py"
    spec = importlib.util.spec_from_file_location("size_capacities_rolling", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    scenario = tmp_path / "scenario.yaml"
    scenario.write_text("run:\n  mode: rolling\n", encoding="utf-8")
    assert cli._trial_mode(scenario, []) == "rolling"
    assert cli._trial_mode(scenario, ["run.mode=annual", "solver.lp_method=hipo"]) == "annual"
    assert cli._trial_mode(scenario, ["run.mode=annual", "run.mode = rolling"]) == "rolling"
    output = tmp_path / "run"
    output.mkdir()
    (output / "run_config.yaml").write_text("run:\n  mode: rolling\n", encoding="utf-8")
    summary = tmp_path / "operation.yaml"
    summary.write_text(f"output_dir: {output.as_posix()}\n", encoding="utf-8")
    assert cli._run_mode(summary) == "rolling"
