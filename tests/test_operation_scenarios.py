import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_model  # noqa: E402
from run_config import ConfigError, load_run_config, operation_names  # noqa: E402

OPERATIONS = ["cost_optimal", "tn_practice"]
# The settings in which the operation scenarios differ; everything else they
# set is the model characteristics, shared by both.
OPERATION_KEYS = {
    ("outages", "must_run"), ("outages", "on_bar"), ("outages", "energy_floor"), ("outages", "output_cap"),
    ("outages", "off_all_year"),
    ("energy_targets", "hydro"), ("energy_targets", "oil_gas"), ("energy_targets", "bio_power"),
    ("exchange_trading", "limit"), ("exchange_trading", "volume_cap"), ("exchange_trading", "bilateral"),
}


def _settings(name):
    data = yaml.safe_load((ROOT / "config" / "operation" / f"{name}.yaml").read_text(encoding="utf-8"))
    return {(section, key): value for section, values in data.items() for key, value in values.items()}


def test_operation_scenarios_share_the_model_characteristics():
    assert operation_names() == OPERATIONS
    cost, practice = (_settings(name) for name in OPERATIONS)
    assert set(cost) == set(practice)
    differing = {key for key in cost if cost[key] != practice[key]}
    assert differing == OPERATION_KEYS
    assert cost[("outages", "grid")] == cost[("outages", "hydro")] == "actual"


def test_cost_optimal_holds_no_plant_to_observed_operation():
    config = load_run_config(ROOT / "config" / "runs" / "rolling_full_uc.yaml", ["run.operation=cost_optimal"])
    outages = config["outages"]
    assert outages["must_run"] == outages["on_bar"] == outages["energy_floor"] == outages["output_cap"] == []
    assert outages["off_all_year"] == []
    assert config["energy_targets"]["hydro"] == "water_value"
    assert config["energy_targets"]["oil_gas"] == config["energy_targets"]["bio_power"] == "energy_cap"
    trading = config["exchange_trading"]
    assert (trading["limit"], trading["volume_cap"], trading["bilateral"]) == ("weekly_max", "weekly", "dispatchable")


def test_tn_practice_sets_the_coal_practice_of_the_december_tests():
    config = load_run_config(ROOT / "config" / "runs" / "rolling_full_uc.yaml", ["run.operation=tn_practice"])
    outages = config["outages"]
    assert len(outages["must_run"]) == 4 and all("Neyveli" in name for name in outages["must_run"])
    assert outages["on_bar"][:2] == ["Vallur TPP", "Tuticorin Joint Venture"]
    assert outages["on_bar_min_load"] == 0.55
    assert outages["energy_floor"] == outages["output_cap"]
    # Variant 2 (16 Dec 2026): the floored state and private plants are kept on bar too.
    assert outages["on_bar"][2:] == outages["energy_floor"]
    assert outages["off_all_year"] == ["TCP Limited", "Tulsyan NEC Limited", "Tuticorin (P) TPP"]
    assert {"Mettur TPS", "North Chennai TPS", "ITPCL or Cuddalore TPP"} <= set(outages["energy_floor"])
    assert config["energy_targets"]["hydro"] == "weekly"
    assert config["energy_targets"]["oil_gas"] == config["energy_targets"]["bio_power"] == "target"
    trading = config["exchange_trading"]
    assert (trading["limit"], trading["volume_cap"], trading["bilateral"]) == ("observed", "none", "fixed")
    # The run config's own settings still apply.
    assert config["formulation"]["unit_commitment"] == "full"



def test_tn_practice_leaves_no_coal_plant_to_unit_commitment():
    # Every coal and lignite plant is must-run, on bar or off, so each week is an LP.
    import pandas as pd

    config = load_run_config(ROOT / "config" / "runs" / "rolling_relaxed.yaml", ["run.operation=tn_practice"])
    outages = config["outages"]
    plants = set(pd.read_csv(ROOT / outages["auxiliary"])["plant_name"])
    lists = [outages["must_run"], outages["on_bar"], outages["off_all_year"]]
    assert set().union(*lists) == plants
    assert sum(len(names) for names in lists) == len(plants)

@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("path", sorted((ROOT / "config" / "scenarios").glob("*.yaml")))
def test_investment_scenarios_run_on_either_operation_scenario(path, operation):
    # As the workflow's capacity-expansion run loads them (annual LP).
    config = load_run_config(path, [f"run.operation={operation}", "run.mode=annual", "formulation.unit_commitment=none"])
    assert config["run"]["operation"] == operation
    assert config["outages"]["enabled"] and config["exchange_trading"]["enabled"]


def test_a_config_file_cannot_mix_in_another_operation_setting(tmp_path):
    path = tmp_path / "run.yaml"
    path.write_text("run:\n  name: demo\n  operation: cost_optimal\nexchange_trading:\n  limit: observed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="operation scenario cost_optimal"):
        load_run_config(path)
    # Settings the scenario does not own, the same value, and --set are fine.
    path.write_text("run:\n  name: demo\n  operation: cost_optimal\nexchange_trading:\n  limit: weekly_max\n"
                    "solver:\n  threads: 4\n", encoding="utf-8")
    config = load_run_config(path, ["exchange_trading.limit=observed"])
    assert config["exchange_trading"]["limit"] == "observed"
    assert config["solver"]["threads"] == 4


def test_unknown_operation_scenario_is_rejected():
    with pytest.raises(ConfigError, match="no operation scenario 'cheap'"):
        load_run_config(None, ["run.name=t", "run.operation=cheap"])


def test_saved_run_config_repeats_the_run_without_applying_the_scenario_again(tmp_path):
    overrides = ["run.operation=cost_optimal", "exchange_trading.limit=observed"]
    config = load_run_config(ROOT / "config" / "runs" / "rolling_full_uc.yaml", overrides)
    started = datetime.now(timezone.utc)
    text = run_model._save_resolved_config(tmp_path, config, None, overrides, started)
    assert "# Operation scenario: cost_optimal" in text
    repeated = load_run_config(tmp_path / "run_config.yaml")
    assert repeated["run"]["operation"] is None
    assert repeated["exchange_trading"] == config["exchange_trading"]
    assert repeated["outages"] == config["outages"]
    assert repeated["energy_targets"] == config["energy_targets"]
