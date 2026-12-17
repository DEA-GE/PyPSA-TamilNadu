"""Size optimised scenario capacities on the rolling operation model (cutting planes).

The annual capacity-expansion LP (one LP over the full year at hourly
resolution) is slow for batteries: on the tn_practice battery scenario
neither HiPO nor IPX solved it in under 9 hours (docs/07-running-the-model.md).
This module sizes the same capacities on the model the scenario is operated
with, the rolling relaxed run, by a trust-region cutting-plane (Benders)
method. It needs only the rolling run with the capacities fixed:

1. Run the rolling operation with the capacities fixed at ``P_k``.
2. For each month ``m`` of the run, take

   - its operating cost ``C_m(P_k)``: PyPSA's opex of all components in the
     month's committed hours (penalties included), plus the transmission flow
     cost and the neighbour pass-through charge the solves add to the
     objective;
   - the value of one more MW at each site, ``v_m,i``. For a battery that is
     built, its revenue per MW at the price of its bus: by LP duality the rent
     on its capacity, minus the derivative of the cost with respect to the
     capacity. For a battery that is not built, what a marginal 1 MW battery
     would earn at that price (a price taker with perfect foresight within
     each week, state of charge cyclic within the week). For a generator, its
     output per MW times its margin over its marginal cost.

3. Each month gives a cut, ``theta_m >= C_m(P_k) - sum_i v_m,i (P_i - P_k,i)``
   (the cost is convex in the capacities as far as the rolling windows are
   independent). The master LP minimises ``sum_i capital_cost_i P_i +
   sum_m theta_m`` over all cuts so far, within a box of half-width
   ``radius`` around the best point found (trust region). Cuts per month
   rather than per year let the model learn that the value of capacity falls
   faster in some months than in others; a battery's state of charge carried
   across a month boundary shifts a little revenue between months.
4. A step that achieves at least 10 % of the reduction the master predicted
   moves the centre there (and doubles the radius if the step hit the box
   and achieved 75 %); otherwise the radius halves. The sizing stops when
   the predicted reduction is below ``tolerance`` times the total cost, or
   the radius falls below ``min_radius``.

At the optimum each built site earns its annualised cost (its weekly values
sum to its capital cost) and an unbuilt site earns less.

The cuts are exact when the rolling windows are independent. In tn_practice
the hydro energy targets, coal floors and caps are weekly, so they nearly
are; the battery state of charge carried from one window to the next, the
look-ahead day and the coal floor shortfall penalty (not in the cost) are
small departures, which the trust region absorbs.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import highspy
import numpy as np
import pandas as pd
import pypsa
from scipy import sparse

from interstate_drawal_limit import PASS_THROUGH_CHARGE_KEY, PASS_THROUGH_KEY, pass_through_charged_mw
from transmission_assumptions import TRANSMISSION_FLOW_COST_PER_MWH

LOGGER = logging.getLogger(__name__)
WEEK = "W-SUN"  # Monday-to-Sunday weeks, as the rolling windows
CUT_PERIOD = "M"  # one cut per month and run


def week_labels(snapshots: Sequence) -> pd.PeriodIndex:
    """Monday-to-Sunday week of each snapshot."""
    return pd.DatetimeIndex(snapshots).to_period(WEEK)


def cut_labels(snapshots: Sequence) -> pd.PeriodIndex:
    """Month of each snapshot: the periods the cuts are made for."""
    return pd.DatetimeIndex(snapshots).to_period(CUT_PERIOD)


def hourly_operating_cost(network: pypsa.Network) -> pd.Series:
    """Objective terms of a solved network per snapshot (currency units).

    PyPSA's opex of all components (marginal, start-up and storage costs,
    penalties included), plus the absolute-flow cost on lines and the
    pass-through charge that the solves add to the objective.
    """
    snapshots = pd.DatetimeIndex(network.snapshots)
    opex = network.statistics.opex(aggregate_time=False)
    cost = opex.sum() if not opex.empty else pd.Series(0.0, index=snapshots)
    cost = pd.Series(cost.to_numpy(dtype=float), index=pd.DatetimeIndex(cost.index)).reindex(snapshots).fillna(0.0)
    if not network.lines.empty and not network.lines_t.p0.empty:
        weights = network.snapshot_weightings.generators.reindex(snapshots)
        cost += TRANSMISSION_FLOW_COST_PER_MWH * network.lines_t.p0.abs().sum(axis=1).mul(weights)
    meta = network.meta or {}
    if meta.get(PASS_THROUGH_KEY) == "charged":
        charge = float(meta.get(PASS_THROUGH_CHARGE_KEY, 0.0))
        weights = network.snapshot_weightings.objective.reindex(snapshots)
        cost += charge * pass_through_charged_mw(network).sum(axis=1).mul(weights)
    return cost


def period_operating_cost(network: pypsa.Network) -> pd.Series:
    """:func:`hourly_operating_cost` summed per cut period (month)."""
    cost = hourly_operating_cost(network)
    return cost.groupby(cut_labels(cost.index)).sum()


def battery_weekly_value(
    prices: pd.Series,
    max_hours: float,
    efficiency_store: float,
    efficiency_dispatch: float,
    standing_loss: float = 0.0,
    marginal_cost: float = 0.0,
    weights: pd.Series | None = None,
) -> pd.Series:
    """Revenue per MW and week of a 1 MW battery trading at ``prices`` (see :func:`battery_hourly_value`)."""
    value = battery_hourly_value(prices, max_hours, efficiency_store, efficiency_dispatch, standing_loss,
                                 marginal_cost, weights)
    return value.groupby(week_labels(value.index)).sum()


def battery_hourly_value(
    prices: pd.Series,
    max_hours: float,
    efficiency_store: float,
    efficiency_dispatch: float,
    standing_loss: float = 0.0,
    marginal_cost: float = 0.0,
    weights: pd.Series | None = None,
) -> pd.Series:
    """Hourly revenue of a 1 MW battery trading at ``prices``.

    Price taker with perfect foresight within each Monday-to-Sunday week; the
    state of charge is cyclic within the week, so the weeks are independent.
    Returns currency per MW in each hour.
    """
    prices = prices.astype(float)
    snapshots = pd.DatetimeIndex(prices.index)
    hours = (pd.Series(1.0, index=snapshots) if weights is None else weights.reindex(snapshots)).to_numpy(float)
    price = prices.to_numpy(float)
    count = len(price)
    weeks = week_labels(snapshots)
    codes = pd.factorize(weeks)[0]
    first = np.r_[True, codes[1:] != codes[:-1]]
    # Previous hour of each hour; the first hour of a week follows the week's last hour.
    previous = np.arange(count) - 1
    starts = np.flatnonzero(first)
    ends = np.r_[starts[1:] - 1, count - 1]
    previous[starts] = ends
    # Columns: charge c (MW), discharge d (MW), energy e (MWh at the end of the hour).
    # Rows: e_t - (1 - loss)^h e_prev - h eta_c c_t + h d_t / eta_d = 0.
    rows = np.arange(count)
    keep = (1.0 - standing_loss) ** hours
    data = np.concatenate([-hours * efficiency_store, hours / efficiency_dispatch, np.ones(count), -keep])
    row_index = np.concatenate([rows, rows, rows, rows])
    col_index = np.concatenate([rows, count + rows, 2 * count + rows, 2 * count + previous])
    matrix = sparse.csc_matrix((data, (row_index, col_index)), shape=(count, 3 * count))
    lp = highspy.HighsLp()
    lp.num_col_ = 3 * count
    lp.num_row_ = count
    # Minimise the cost of charging less the margin on discharging.
    lp.col_cost_ = np.concatenate([hours * price, -hours * (price - marginal_cost), np.zeros(count)])
    lp.col_lower_ = np.zeros(3 * count)
    lp.col_upper_ = np.concatenate([np.ones(2 * count), np.full(count, float(max_hours))])
    lp.row_lower_ = np.zeros(count)
    lp.row_upper_ = np.zeros(count)
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = matrix.indptr
    lp.a_matrix_.index_ = matrix.indices
    lp.a_matrix_.value_ = matrix.data
    solver = highspy.Highs()
    solver.setOptionValue("output_flag", False)
    solver.passModel(lp)
    solver.run()
    if solver.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"Battery price-taker LP not optimal: {solver.modelStatusToString(solver.getModelStatus())}")
    solution = np.asarray(solver.getSolution().col_value)
    charge, discharge = solution[:count], solution[count:2 * count]
    revenue = hours * ((price - marginal_cost) * discharge - price * charge)
    return pd.Series(revenue, index=snapshots)


def generator_hourly_value(
    prices: pd.Series, p_max_pu: pd.Series, marginal_cost: float = 0.0, weights: pd.Series | None = None
) -> pd.Series:
    """Hourly margin per MW of a generator that runs whenever the price exceeds its marginal cost."""
    snapshots = pd.DatetimeIndex(prices.index)
    hours = pd.Series(1.0, index=snapshots) if weights is None else weights.reindex(snapshots)
    return (prices.astype(float) - marginal_cost).clip(lower=0.0) * p_max_pu.reindex(snapshots).astype(float) * hours


@dataclass
class SizingSite:
    """One optimised site: the network component and its bounds."""

    technology: str
    site: str
    component: str  # "StorageUnit" or "Generator"
    name: str  # component name in the network
    bus: str
    capital_cost: float  # currency per MW and year
    lower: float = 0.0
    upper: float = np.inf
    # Technology parameters (max_hours, efficiencies, ...), used when the
    # network has no component for the site (a run without the technology).
    parameters: Mapping = field(default_factory=dict)
    connection_kv: float | None = None


STORAGE_DEFAULTS = {"standing_loss": 0.0, "marginal_cost": 0.0}


BUILT_MW = 1.0  # a site with at least this capacity is valued by its own revenue


def _storage_revenue_per_mw(network: pypsa.Network, name: str, weights: pd.Series) -> pd.Series:
    """Hourly revenue per MW of a built storage unit at the price of its bus."""
    unit = network.storage_units.loc[name]
    price = network.buses_t.marginal_price[unit.bus]
    dynamic = network.storage_units_t
    if name in getattr(dynamic, "p_dispatch", pd.DataFrame()).columns and name in dynamic.p_store.columns:
        dispatch, store = dynamic.p_dispatch[name], dynamic.p_store[name]
    else:
        dispatch, store = dynamic.p[name].clip(lower=0.0), (-dynamic.p[name]).clip(lower=0.0)
    revenue = ((price - float(unit.marginal_cost or 0.0)) * dispatch - price * store) * weights
    return revenue / float(unit.p_nom)


def site_values(network: pypsa.Network, sites: Sequence[SizingSite]) -> pd.DataFrame:
    """Value of one more MW at each site per cut period (columns: site component names).

    A built battery is valued by its own revenue per MW; a battery that is
    not built by a marginal price taker at its bus. A battery the network
    does not contain (a run without the technology, at zero capacity) is
    valued at its site's bus with the site's parameters.
    """
    prices = network.buses_t.marginal_price
    snapshots = pd.DatetimeIndex(network.snapshots)
    weights = network.snapshot_weightings.objective.reindex(snapshots)
    values = {}
    for site in sites:
        if site.component == "StorageUnit":
            present = site.name in network.storage_units.index
            if present and float(network.storage_units.at[site.name, "p_nom"]) >= BUILT_MW:
                hourly = _storage_revenue_per_mw(network, site.name, weights)
            else:
                if present:
                    unit = network.storage_units.loc[site.name]
                    bus, settings = unit.bus, unit
                elif site.connection_kv is None and site.bus in prices:
                    bus, settings = site.bus, {**STORAGE_DEFAULTS, **site.parameters}
                else:
                    raise ValueError(f"{network.name or 'The network'} has no {site.name} and no price at its bus")
                hourly = battery_hourly_value(
                    prices[bus], float(settings["max_hours"]), float(settings["efficiency_store"]),
                    float(settings["efficiency_dispatch"]), float(settings["standing_loss"] or 0.0),
                    float(settings["marginal_cost"] or 0.0), weights,
                )
        elif site.component == "Generator":
            generator = network.generators.loc[site.name]
            p_max_pu = network.get_switchable_as_dense("Generator", "p_max_pu")[site.name]
            hourly = generator_hourly_value(prices[generator.bus], p_max_pu, float(generator.marginal_cost), weights)
        else:
            raise ValueError(f"Cannot size {site.component} {site.name} on the rolling model")
        values[site.name] = hourly.groupby(cut_labels(hourly.index)).sum()
    return pd.DataFrame(values)


@dataclass
class Evaluation:
    """One rolling run at fixed capacities."""

    capacity: np.ndarray  # MW per site
    cost: pd.Series  # operating cost per cut period, currency
    value: pd.DataFrame  # value of one more MW per cut period (currency per MW), one column per site

    def total(self, capital_cost: np.ndarray) -> float:
        return float(capital_cost @ self.capacity + self.cost.sum())


def solve_master(
    evaluations: Sequence[Evaluation],
    capital_cost: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    totals: Sequence[tuple[np.ndarray, float, float]] = (),
) -> tuple[np.ndarray, float]:
    """Cutting-plane master LP: capacities minimising capital cost plus the cut model of operating cost.

    ``totals`` are (site mask, min, max) limits on summed capacities. Returns
    the capacities and the model's total cost.
    """
    periods = evaluations[0].cost.index
    sites, count = len(capital_cost), len(periods)
    # theta_m is measured from the first run's cost, which keeps the cut
    # constants small next to the costs themselves.
    reference = evaluations[0].cost.reindex(periods).to_numpy(float)
    highs = highspy.Highs()
    highs.setOptionValue("output_flag", False)
    inf = highspy.kHighsInf
    highs.addVars(sites + count, np.r_[lower, np.full(count, -inf)], np.r_[upper, np.full(count, inf)])
    highs.changeColsCost(sites + count, np.arange(sites + count, dtype=np.int32), np.r_[capital_cost, np.ones(count)])
    for evaluation in evaluations:
        cost = evaluation.cost.reindex(periods).to_numpy(float) - reference
        value = evaluation.value.reindex(periods).to_numpy(float)
        for period in range(count):
            # theta_m + sum_i v_mi P_i >= C_m + sum_i v_mi P_ki
            index = np.r_[np.arange(sites), sites + period].astype(np.int32)
            coefficients = np.r_[value[period], 1.0]
            highs.addRow(cost[period] + float(value[period] @ evaluation.capacity), inf, len(index), index, coefficients)
    for mask, minimum, maximum in totals:
        index = np.flatnonzero(mask).astype(np.int32)
        highs.addRow(minimum, maximum if np.isfinite(maximum) else inf, len(index), index, np.ones(len(index)))
    highs.run()
    status = highs.getModelStatus()
    if status != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"Sizing master LP not optimal: {highs.modelStatusToString(status)}")
    solution = np.asarray(highs.getSolution().col_value)
    return np.clip(solution[:sites], lower, upper), float(highs.getInfo().objective_function_value) + float(reference.sum())


@dataclass
class SizingResult:
    capacity: np.ndarray
    total_cost: float
    converged: bool
    reason: str
    history: pd.DataFrame
    evaluations: list[Evaluation] = field(default_factory=list)


def size_capacities(
    evaluate: Callable[[np.ndarray, int], Evaluation],
    sites: Sequence[SizingSite],
    start: np.ndarray | None = None,
    first: Evaluation | None = None,
    radius: float = 500.0,
    min_radius: float = 10.0,
    max_radius: float = 4000.0,
    tolerance: float = 1e-5,
    max_iterations: int = 15,
    totals: Sequence[tuple[np.ndarray, float, float]] = (),
    report: Callable[[str], None] = print,
) -> SizingResult:
    """Trust-region cutting-plane sizing (see the module docstring).

    ``evaluate(capacity, iteration)`` runs the operation model with the
    capacities fixed and returns its :class:`Evaluation`. ``first``, if
    given, is an evaluation already made (e.g. the baseline run at zero
    capacity) and is the starting point instead of ``start``. If it lies
    outside the bounds (the baseline below the sites' minimums), its run
    still gives a cut, and the first step, which lands inside the bounds, is
    accepted whatever it costs.
    """
    capital_cost = np.array([site.capital_cost for site in sites], dtype=float)
    lower = np.array([site.lower for site in sites], dtype=float)
    upper = np.array([site.upper for site in sites], dtype=float)
    if first is not None:
        centre = np.asarray(first.capacity, dtype=float)
        evaluations = [first]
    else:
        centre = np.clip(np.zeros(len(sites)) if start is None else np.asarray(start, dtype=float), lower, upper)
        evaluations = [evaluate(centre, 0)]
    centre_cost = evaluations[0].total(capital_cost)
    inside = bool(np.all(centre >= lower - 0.5) and np.all(centre <= upper + 0.5))
    rows = [_history_row(0, sites, centre, centre_cost, np.nan, np.nan, radius, "start", evaluations[0], capital_cost)]
    report(_describe(rows[-1]))
    converged, reason = False, f"stopped after {max_iterations} runs"
    for iteration in range(1, max_iterations):
        anchor = np.clip(centre, lower, upper)
        box_lower = np.maximum(lower, anchor - radius)
        box_upper = np.minimum(upper, anchor + radius)
        candidate, model_cost = solve_master(evaluations, capital_cost, box_lower, box_upper, totals)
        candidate = np.where(candidate < 0.5, 0.0, np.round(candidate, 1))
        candidate = np.clip(candidate, lower, upper)
        predicted = centre_cost - model_cost
        if inside and (predicted <= tolerance * abs(centre_cost) or np.allclose(candidate, centre, atol=0.5)):
            converged, reason = True, f"predicted saving {predicted / 1e6:,.1f} M below tolerance"
            break
        evaluation = evaluate(candidate, iteration)
        evaluations.append(evaluation)
        cost = evaluation.total(capital_cost)
        ratio = (centre_cost - cost) / predicted if predicted > 0 else np.nan
        if not inside:
            # The start lay outside the bounds: the first point inside them is the centre.
            centre, centre_cost, step, inside = candidate, cost, "moved into bounds", True
        elif ratio >= 0.1:
            on_box = np.max(np.abs(candidate - centre)) >= 0.99 * radius
            centre, centre_cost, step = candidate, cost, "moved"
            if ratio >= 0.75 and on_box:
                radius = min(2.0 * radius, max_radius)
        else:
            radius, step = radius / 2.0, "kept"
        rows.append(_history_row(iteration, sites, candidate, cost, predicted, ratio, radius, step, evaluation, capital_cost))
        report(_describe(rows[-1]))
        if radius < min_radius:
            converged, reason = True, f"trust region below {min_radius:g} MW"
            break
    history = pd.DataFrame(rows)
    report(f"Sizing {'converged' if converged else 'stopped'} ({reason}); capacities: "
           + ", ".join(f"{site.site} {value:,.0f} MW" for site, value in zip(sites, centre)))
    return SizingResult(centre, centre_cost, converged, reason, history, evaluations)


def _history_row(iteration, sites, capacity, cost, predicted, ratio, radius, step, evaluation, capital_cost) -> dict:
    annual_value = evaluation.value.sum()
    row = {"iteration": iteration, "step": step, "total_cost": cost, "predicted_saving": predicted,
           "ratio": ratio, "radius_mw": radius, "operating_cost": float(evaluation.cost.sum())}
    for site, value, cap in zip(sites, capacity, capital_cost):
        row[f"{site.site} mw"] = value
        row[f"{site.site} value/cost"] = float(annual_value.get(site.name, np.nan)) / cap if cap else np.nan
    return row


def _describe(row: Mapping) -> str:
    capacities = ", ".join(
        f"{key[:-3]} {value:,.0f}" for key, value in row.items() if key.endswith(" mw") and value > 0.5
    ) or "none"
    ratio = "" if np.isnan(row["ratio"]) else f", achieved/predicted {row['ratio']:.2f}"
    return (f"Sizing run {row['iteration']} ({row['step']}): total cost {row['total_cost'] / 1e9:,.4f} bn{ratio}, "
            f"next radius {row['radius_mw']:,.0f} MW; MW: {capacities}")
