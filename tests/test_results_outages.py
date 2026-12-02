from pathlib import Path
import sys

import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from results_analysis.loaders import AnalysisRun  # noqa: E402
from results_analysis.outages import (  # noqa: E402
    generator_outages_monthly, outages, outages_figure, transmission_outages_monthly,
)

HOURS = pd.date_range("2025-04-01", periods=48, freq="h")


def _run(with_outages: bool = True) -> AnalysisRun:
    n = pypsa.Network()
    n.set_snapshots(HOURS)
    for bus in ("A", "B", "A 400kV"):
        n.add("Bus", bus)
    n.add("Generator", "coal_tps__unit_01", bus="A", carrier="coal", p_nom=500.0, p_max_pu=0.9)
    n.add("Generator", "kudankulam__unit_01", bus="A", carrier="nuclear", p_nom=1000.0, p_max_pu=0.93)
    n.add("Generator", "rea_export_reservation__coal_tps", bus="A", carrier="coal", p_nom=100.0)
    n.add("Line", "A–B", bus0="A", bus1="B", x=1.0, s_nom=1000.0, s_max_pu=0.7)
    n.add("Line", "A ICT 400/230+110 kV", bus0="A 400kV", bus1="A", x=1.0, s_nom=800.0, s_max_pu=0.5)
    if with_outages:
        coal = pd.Series(0.9, index=HOURS)
        coal.iloc[:24] = 0.0  # out for the first day
        n.generators_t.p_max_pu["coal_tps__unit_01"] = coal
        n.generators_t.p_max_pu["kudankulam__unit_01"] = 0.93
        line = pd.Series(0.7, index=HOURS)
        line.iloc[10:14] = 0.35  # one of two equal circuits out for 4 hours
        n.lines_t.s_max_pu["A–B"] = line
    return AnalysisRun(result_dir=Path("."), run_type="test", network=n, source_files=(), metadata={})


def test_capacity_out_is_measured_below_base_availability():
    result = outages(_run())
    units = result.generator_units
    assert list(units.index) == ["coal_tps__unit_01"]  # nuclear never below base; reservations left out
    assert units.loc["coal_tps__unit_01", "mean_mw_out"] == pytest.approx(450.0 / 2)
    assert units.loc["coal_tps__unit_01", "full_outage_equivalent_hours"] == pytest.approx(24.0)
    assert generator_outages_monthly(result).loc["2025-04", "coal"] == pytest.approx(225.0)
    line = result.line_table.loc["A–B"]
    assert line.hours_affected == 4 and line.max_share_lost_pct == pytest.approx(50.0)
    assert line.mean_mw_lost == pytest.approx(350.0 * 4 / 48)
    assert transmission_outages_monthly(result).loc["A–B", "2025-04"] == pytest.approx(50.0 * 4 / 48, abs=0.05)
    assert outages_figure(result) is not None


def test_no_outages_gives_none():
    assert outages(_run(with_outages=False)) is None
