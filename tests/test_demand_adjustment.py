import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from demand_adjustment import apply_demand_adjustment, validate_section  # noqa: E402
from run_config import ConfigError, load_run_config, run_selection_kwargs  # noqa: E402


def _network(start="2026-02-01", end="2026-03-31 23:00") -> pypsa.Network:
    network = pypsa.Network()
    network.set_snapshots(pd.date_range(start, end, freq="h"))
    network.add("Bus", ["A", "B", "Kerala"])
    hours = np.arange(len(network.snapshots))
    network.add("Load", "a_demand", bus="A", p_set=pd.Series(1000.0 + 100.0 * np.sin(hours / 24), network.snapshots))
    network.add("Load", "b_demand", bus="B", p_set=pd.Series(500.0, network.snapshots))
    network.add("Load", "interstate_resolved_import_kerala", bus="Kerala", p_set=pd.Series(-300.0, network.snapshots))
    return network


def _month_gwh(network, loads, month):
    p = network.loads_t.p_set[loads]
    return float(p[p.index.to_period("M") == pd.Period(month, freq="M")].sum().sum()) / 1e3


def test_scales_only_the_area_demand_of_the_listed_month():
    network = _network()
    feb_before = _month_gwh(network, ["a_demand", "b_demand"], "2026-02")
    march_before = _month_gwh(network, ["a_demand", "b_demand"], "2026-03")
    shape_before = network.loads_t.p_set.loc["2026-03", "a_demand"] / network.loads_t.p_set.loc["2026-03", "a_demand"].mean()

    report = apply_demand_adjustment(network, {"monthly_energy_gwh": {"2026-03": 1.25 * march_before}})

    assert _month_gwh(network, ["a_demand", "b_demand"], "2026-03") == pytest.approx(1.25 * march_before)
    assert _month_gwh(network, ["a_demand", "b_demand"], "2026-02") == pytest.approx(feb_before)
    assert (network.loads_t.p_set["interstate_resolved_import_kerala"] == -300.0).all()
    shape_after = network.loads_t.p_set.loc["2026-03", "a_demand"] / network.loads_t.p_set.loc["2026-03", "a_demand"].mean()
    assert np.allclose(shape_after, shape_before)
    assert report.loc["2026-03", "factor"] == pytest.approx(1.25)
    assert report.loc["2026-03", "built_gwh"] == pytest.approx(march_before)


def test_nothing_listed_keeps_the_demand():
    network = _network()
    before = network.loads_t.p_set.copy()
    assert apply_demand_adjustment(network, {"monthly_energy_gwh": {}}).empty
    assert apply_demand_adjustment(network, None).empty
    pd.testing.assert_frame_equal(network.loads_t.p_set, before)


def test_rejects_bad_settings_and_partial_months():
    with pytest.raises(ValueError, match="not a month"):
        validate_section({"monthly_energy_gwh": {"March": 100}})
    with pytest.raises(ValueError, match="positive energy"):
        validate_section({"monthly_energy_gwh": {"2026-03": -5}})
    with pytest.raises(ValueError, match="unknown key"):
        validate_section({"scale": 1.2})
    with pytest.raises(ValueError, match="does not cover all of 2026-03"):
        apply_demand_adjustment(_network(end="2026-03-15 23:00"), {"monthly_energy_gwh": {"2026-03": 100}})


def test_default_scales_march_2026_and_can_be_switched_off():
    assert run_selection_kwargs(load_run_config(None, ["run.name=demo"]))["demand"] == {
        "monthly_energy_gwh": {"2026-03": 12234.0}
    }
    config = load_run_config(None, ["run.name=demo", "demand.monthly_energy_gwh={}"])
    assert run_selection_kwargs(config)["demand"] == {"monthly_energy_gwh": {}}
    with pytest.raises(ConfigError, match="demand.monthly_energy_gwh"):
        load_run_config(None, ["run.name=demo", 'demand.monthly_energy_gwh={"2026-03": 0}'])
