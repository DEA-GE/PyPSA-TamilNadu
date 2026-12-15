"""Selected-week and peak-week solves impose the CEA hydro station generation, as the rolling runs do."""
import sys
from pathlib import Path

import pandas as pd
import pypsa

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_9ba_selection  # noqa: E402

HOURS = pd.date_range("2025-08-18", periods=9 * 24, freq="h")
RETAINED = HOURS[24:8 * 24]


def _network(mode: str) -> pypsa.Network:
    network = pypsa.Network()
    network.set_snapshots(HOURS)
    network.meta = {"energy_targets": {"hydro": mode}}
    return network


def test_weekly_and_monthly_modes_add_the_cea_month_over_the_retained_days(monkeypatch):
    calls = []
    monkeypatch.setattr(run_9ba_selection, "hydro_monthly_targets", lambda: "targets")
    monkeypatch.setattr(run_9ba_selection, "add_monthly_targets", lambda n, hours, targets: calls.append((hours, targets)))
    monkeypatch.setattr(run_9ba_selection, "add_allocation_caps", lambda *args: calls.append("allocation"))
    for mode in ("weekly", "monthly"):
        run_9ba_selection._add_cea_hydro_targets(_network(mode), HOURS, RETAINED)
    assert len(calls) == 2
    assert all(hours.equals(RETAINED) and targets == "targets" for hours, targets in calls)


def test_water_value_mode_adds_the_allocation_caps(monkeypatch):
    calls = []
    monkeypatch.setattr(run_9ba_selection, "add_monthly_targets", lambda *args: calls.append("monthly"))
    monkeypatch.setattr(
        run_9ba_selection, "add_allocation_caps", lambda n, snapshots, committed: calls.append((snapshots, committed))
    )
    run_9ba_selection._add_cea_hydro_targets(_network("water_value"), HOURS, RETAINED)
    assert len(calls) == 1
    snapshots, committed = calls[0]
    assert snapshots.equals(HOURS) and committed.equals(RETAINED)
