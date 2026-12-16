"""Weekly copies of extendable capacities: an exact reformulation of the LP."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import highspy  # noqa: F401  (before pandas, as in the run scripts)
import numpy as np
import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from capacity_periods import COPY_COST, split_capacity_by_period  # noqa: E402

DAYS = 20


def _network() -> pypsa.Network:
    """Two buses, a line, cheap day / dear night supply, extendable PV and batteries."""
    n = pypsa.Network()
    hours = 24 * DAYS
    n.set_snapshots(pd.date_range("2025-04-01", periods=hours, freq="h"))
    h = np.arange(hours)
    n.add("Carrier", ["AC", "solar", "battery", "gas"])
    n.add("Bus", ["b", "c"], carrier="AC")
    n.add("Load", "l", bus="b", p_set=100 + 50 * np.sin(h / 24 * 2 * np.pi))
    n.add("Load", "l2", bus="c", p_set=80 + 30 * np.cos(h / 24 * 2 * np.pi))
    n.add("Line", "bc", bus0="b", bus1="c", x=0.1, r=0.01, s_nom=60)
    n.add("Generator", "g", bus="b", carrier="gas", p_nom=300,
          marginal_cost=np.where(h % 24 < 12, 10.0, 50.0))
    n.add("Generator", "peak", bus="c", carrier="gas", p_nom=300, marginal_cost=120)
    n.add("Generator", "pv", bus="c", carrier="solar", p_nom_extendable=True, capital_cost=300,
          p_max_pu=np.clip(np.sin((h % 24 - 6) / 12 * np.pi), 0, None), p_nom_max=500)
    n.add("StorageUnit", ["s", "s2"], bus=["b", "c"], carrier="battery", p_nom_extendable=True,
          capital_cost=[150.0, 160.0], max_hours=2, efficiency_store=0.9, efficiency_dispatch=0.9,
          cyclic_state_of_charge=True, p_nom_min=[0.0, 5.0])
    return n


def _solve(split: bool) -> tuple[pypsa.Network, dict]:
    n = _network()
    counts: dict = {}

    def extra(network, snapshots):
        if split:
            counts.update(split_capacity_by_period(network))

    logging.disable(logging.INFO)
    try:
        status, condition = n.optimize(
            solver_name="highs", extra_functionality=extra, include_objective_constant=False,
            solver_options={"output_flag": False},
        )
    finally:
        logging.disable(logging.NOTSET)
    assert (status, condition) == ("ok", "optimal")
    return n, counts


def test_split_keeps_the_optimum_and_the_capacities():
    plain, _ = _solve(split=False)
    split, counts = _solve(split=True)
    # The copies' token cost is all that changes the objective.
    copies_cost = sum(float((COPY_COST * split.model.variables[v].solution).sum())
                      for v in ("storageunit_capacity_by_period", "generator_capacity_by_period"))
    assert 0 < copies_cost < 1e-4 * plain.objective
    assert split.objective - copies_cost == pytest.approx(plain.objective, rel=1e-9)
    pd.testing.assert_series_equal(split.storage_units.p_nom_opt, plain.storage_units.p_nom_opt, rtol=1e-6)
    assert split.generators.p_nom_opt["pv"] == pytest.approx(plain.generators.p_nom_opt["pv"], rel=1e-6)
    # Upper limits only: discharge, charge and state of charge; output for PV.
    assert counts == {"Generator": 1, "StorageUnit": 3}


def test_capacity_column_shrinks_to_one_entry_per_week():
    n, _ = _solve(split=True)
    m = n.model
    copies = m.variables["storageunit_capacity_by_period"]
    weeks = pd.DatetimeIndex(n.snapshots).to_period("W").nunique()
    assert copies.shape == (2, weeks)
    capacity = m.variables["StorageUnit-p_nom"].labels.values
    # The capacity keeps a nonzero coefficient only in its weekly links and its bounds.
    for name in m.constraints:
        data = m.constraints[name].lhs.data
        hit = np.isin(data["vars"].values, capacity) & (data["coeffs"].values != 0)
        if hit.any():
            assert name in {"storageunit_capacity_by_period_link", "StorageUnit-ext-p_nom-lower"}, name
    # Each copy stays within the capacity it stands for.
    sol = copies.solution.values
    assert (sol <= n.storage_units.p_nom_opt.to_numpy()[:, None] + 1e-6).all()


def _column_counts(lp) -> np.ndarray:
    a = lp.a_matrix_
    start, index = np.array(a.start_), np.array(a.index_)
    if a.format_ == highspy.MatrixFormat.kColwise:
        return np.diff(start)
    return np.bincount(index, minlength=lp.num_col_)


def test_presolve_keeps_the_copies():
    week_entries = 3 * 168 + 1  # three hourly limits a week, plus the link
    for split, longest in [(False, 3 * 24 * DAYS), (True, week_entries)]:
        n = _network()
        m = n.optimize.create_model(include_objective_constant=False)
        if split:
            split_capacity_by_period(n)
        h = m.to_highspy()
        h.setOptionValue("output_flag", False)
        h.presolve()
        assert _column_counts(h.getPresolvedLp()).max() == longest, split


def test_nothing_to_split_without_extendable_assets():
    n = _network()
    n.storage_units.p_nom_extendable = False
    n.storage_units.p_nom = 50.0
    n.generators.p_nom_extendable = False
    n.generators.loc["pv", "p_nom"] = 100.0
    seen: dict = {}

    def extra(network, snapshots):
        seen.update(split_capacity_by_period(network))

    logging.disable(logging.INFO)
    try:
        n.optimize(solver_name="highs", extra_functionality=extra, include_objective_constant=False,
                   solver_options={"output_flag": False})
    finally:
        logging.disable(logging.NOTSET)
    assert seen == {}
