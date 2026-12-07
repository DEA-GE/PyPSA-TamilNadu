"""Direction of Tamil Nadu's exchange trades against the observed trades.

Runs with exchange trading (``scripts/exchange_trading.py``) buy and sell on
the ``IEX`` market bus. This module compares each hour's net purchase with
Tamil Nadu's observed exchange trades (SRPC REA, all exchange markets), and
asks whether the model has more to sell than the real system had:

- **Direction.** In hours when the observed net trade is clearly a purchase or
  a sale (more than ``CLEAR_NET_MW`` either way), whether the model trades the
  same way.
- **Trade limits.** Whether the model buys or sells up to the hour's limit,
  the sum of the exchange steps' bounds (the observed volume under
  ``limit: observed``). A sell limit that binds means the model would have
  sold more; a buy limit that binds, bought more.
- **Capacity left to sell.** Unused output of Tamil Nadu's own coal and diesel
  units whose marginal cost is below what a sale earns (the exchange price of
  the best export step less the access charge): headroom of online units plus,
  under unit commitment, units that are available but off. Gas, bio-power,
  nuclear and hydro are left out because their energy is limited by targets,
  caps or water, and start-up costs are ignored, so units that are off give an
  upper bound. The ``rea_export_reservation__*`` generators (other states'
  shares of central stations) are not Tamil Nadu's to sell.

A model with the flexibility of the real system presses against its sell
limit in hours when Tamil Nadu sold, and against its buy limit when it bought.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .config import CARRIER_COLORS
from .loaders import AnalysisRun
from .price_setting import _dense

IMPORT_CARRIER = "exchange_import"
EXPORT_CARRIER = "exchange_export"
ACCESS_CARRIER = "exchange_access"
REVERSAL_PREFIX = "interstate_exchange_observed_trades_"
RESERVATION_PREFIX = "rea_export_reservation"
TN_KIND_PREFIX = "TN balancing area"
SELLABLE_CARRIERS = ("coal", "diesel")

# Observed net trades within this band are too small to call a direction.
CLEAR_NET_MW = 100.0
# A model trade this close to its limit reaches it; smaller limits are no limit.
LIMIT_TOLERANCE_MW = 1.0
MINIMUM_LIMIT_MW = 10.0
# Sell-limit hours with more than this left to sell are counted in the summary.
LARGE_SURPLUS_MW = 500.0

OBSERVED_COLOR = "#1A1A1A"
MODEL_COLOR = "#1F78B4"
BUY_COLOR = "#D95F02"
SELL_COLOR = "#1B9E77"
OFFLINE_COAL_COLOR = "#A0A0A0"


def _tn_buses(run: AnalysisRun) -> pd.Index:
    """Tamil Nadu's area buses and, with two voltage levels, their 400 kV buses."""
    buses = run.base.buses
    kind = buses.get("kind", pd.Series("", index=buses.index)).astype(str)
    return buses.index[kind.str.startswith(TN_KIND_PREFIX)]


def _sellable(run: AnalysisRun, sale_value: pd.Series) -> pd.DataFrame:
    """Coal and diesel output (MW) left unused although a sale would earn more than it costs."""
    generators = run.base.generators
    own = generators.loc[
        generators.bus.isin(_tn_buses(run))
        & generators.carrier.astype(str).isin(SELLABLE_CARRIERS)
        & ~generators.index.str.startswith(RESERVATION_PREFIX)
    ]
    columns = ("sellable_coal_online_mw", "sellable_coal_offline_mw", "sellable_diesel_mw")
    if own.empty:
        return pd.DataFrame(0.0, index=run.snapshots, columns=list(columns))
    units = own.index
    dispatch = run.frame("generators", "p").reindex(columns=units).fillna(0.0)
    available = _dense(run, "Generator", "p_max_pu", units) * own.p_nom
    committable = own.committable.fillna(False).astype(bool).to_numpy()
    status = run.frame("generators", "status").reindex(columns=units).fillna(1.0)
    status.loc[:, ~committable] = 1.0
    profitable = _dense(run, "Generator", "marginal_cost", units).lt(sale_value, axis=0)
    online = ((status * available - dispatch).clip(lower=0.0) * profitable)
    offline = ((1.0 - status) * available).clip(lower=0.0) * profitable
    coal = own.carrier.astype(str).eq("coal").to_numpy()
    return pd.DataFrame(
        {
            columns[0]: online.loc[:, coal].sum(axis=1),
            columns[1]: offline.loc[:, coal].sum(axis=1),
            columns[2]: online.loc[:, ~coal].sum(axis=1) + offline.loc[:, ~coal].sum(axis=1),
        },
        index=run.snapshots,
    )


def exchange_trades(run: AnalysisRun, observed: pd.DataFrame | None) -> pd.DataFrame | None:
    """Hourly model and observed exchange trades, limits, direction and capacity left to sell.

    *observed* holds the observed hourly ``exchange_import_mw`` and
    ``exchange_export_mw`` (``load_observed_exchange_trades``). Returns
    ``None`` for runs without exchange trading, without observed trades, or
    whose observed trades differ from those the run took out of its fixed
    interstate schedule (a run with another trades file).
    """
    generators = run.base.generators
    carrier = generators.carrier.astype(str)
    buy_steps = generators.index[carrier.eq(IMPORT_CARRIER)]
    sell_steps = generators.index[carrier.eq(EXPORT_CARRIER)]
    if observed is None or not len(buy_steps) or not len(sell_steps):
        return None
    trades = observed.reindex(run.snapshots)[["exchange_import_mw", "exchange_export_mw"]]
    if trades.isna().any().any():
        print("Trade-direction check skipped: the observed exchange trades do not cover the run", flush=True)
        return None
    observed_net = trades.exchange_import_mw - trades.exchange_export_mw
    loads = run.base.loads.index[run.base.loads.index.str.startswith(REVERSAL_PREFIX)]
    if len(loads):
        taken_out = _dense(run, "Load", "p_set", loads).sum(axis=1)
        gap = float((taken_out - observed_net).abs().max())
        if gap > LIMIT_TOLERANCE_MW:
            print(
                "Trade-direction check skipped: the observed exchange trades differ by up to "
                f"{gap:,.0f} MW from those the run took out of its fixed schedule",
                flush=True,
            )
            return None

    dispatch = run.frame("generators", "p").reindex(columns=buy_steps.append(sell_steps)).fillna(0.0)
    links = run.base.links
    access = links.loc[links.carrier.astype(str).eq(ACCESS_CARRIER), "marginal_cost"]
    charge = float(access.max()) if len(access) else 0.0
    # Export steps buy from Tamil Nadu at the price less their adder: the best
    # step, less the charge on the sell link, is what a sale earns.
    exchange_price = _dense(run, "Generator", "marginal_cost", sell_steps).max(axis=1)

    frame = pd.DataFrame(index=run.snapshots)
    frame["observed_buy_mw"] = trades.exchange_import_mw
    frame["observed_sell_mw"] = trades.exchange_export_mw
    frame["observed_net_buy_mw"] = observed_net
    frame["model_buy_mw"] = dispatch[buy_steps].sum(axis=1)
    frame["model_sell_mw"] = -dispatch[sell_steps].sum(axis=1)
    frame["model_net_buy_mw"] = frame.model_buy_mw - frame.model_sell_mw
    frame["buy_limit_mw"] = (
        _dense(run, "Generator", "p_max_pu", buy_steps) * generators.loc[buy_steps, "p_nom"]
    ).sum(axis=1)
    frame["sell_limit_mw"] = -(
        _dense(run, "Generator", "p_min_pu", sell_steps) * generators.loc[sell_steps, "p_nom"]
    ).sum(axis=1)
    for side in ("buy", "sell"):
        limit = frame[f"{side}_limit_mw"]
        frame[f"{side}_limit_binds"] = limit.gt(MINIMUM_LIMIT_MW) & frame[f"model_{side}_mw"].ge(
            limit - LIMIT_TOLERANCE_MW
        )
    model_net = frame.model_net_buy_mw.where(frame.model_net_buy_mw.abs() > LIMIT_TOLERANCE_MW, 0.0)
    same = np.sign(model_net).eq(np.sign(observed_net)).astype(float)
    frame["same_direction"] = same.where(observed_net.abs() > CLEAR_NET_MW)
    frame["exchange_price_inr_per_mwh"] = exchange_price
    frame["sale_value_inr_per_mwh"] = exchange_price - charge
    sellable = _sellable(run, frame.sale_value_inr_per_mwh)
    frame = frame.join(sellable)
    frame["sellable_mw"] = sellable.sum(axis=1)
    frame.index.name = "snapshot"
    return frame


def _weighted_mean(values: pd.Series, weights: pd.Series) -> float:
    valid = values.notna()
    total = weights[valid].sum()
    return float((values[valid] * weights[valid]).sum() / total) if total > 0 else np.nan


def _group(trades: pd.DataFrame, weights: pd.Series, key: pd.Index, energy: bool) -> pd.DataFrame:
    rows = {}
    for label, part in trades.groupby(key):
        w = weights.loc[part.index]
        row = {}
        if energy:
            for column in ("observed_buy", "observed_sell", "observed_net_buy",
                           "model_buy", "model_sell", "model_net_buy"):
                row[f"{column}_gwh"] = float((part[f"{column}_mw"] * w).sum() / 1_000.0)
        else:
            row["observed_net_buy_mw"] = _weighted_mean(part.observed_net_buy_mw, w)
            row["model_net_buy_mw"] = _weighted_mean(part.model_net_buy_mw, w)
        clear = part.same_direction.notna()
        row["hours_compared"] = float(w[clear].sum())
        row["same_direction_pct"] = 100.0 * _weighted_mean(part.same_direction, w)
        row["buy_limit_binds_pct"] = 100.0 * _weighted_mean(part.buy_limit_binds.astype(float), w)
        row["sell_limit_binds_pct"] = 100.0 * _weighted_mean(part.sell_limit_binds.astype(float), w)
        row["sellable_mw_median"] = float(part.sellable_mw.median())
        row["sellable_mw_mean"] = _weighted_mean(part.sellable_mw, w)
        if not energy:
            for column in ("sellable_coal_online_mw", "sellable_coal_offline_mw", "sellable_diesel_mw"):
                row[f"{column.removesuffix('_mw')}_mw_mean"] = _weighted_mean(part[column], w)
            row["exchange_price_inr_per_mwh"] = _weighted_mean(part.exchange_price_inr_per_mwh, w)
        rows[label] = row
    return pd.DataFrame.from_dict(rows, orient="index")


def trade_direction_tables(
    trades: pd.DataFrame, weights: pd.Series, monthly: bool = True
) -> dict[str, pd.DataFrame]:
    """Summary, hour-of-day and (optionally) monthly tables of the trade-direction check."""
    weights = weights.reindex(trades.index).fillna(1.0)
    by_hour = _group(trades, weights, trades.index.hour, energy=False)
    by_hour.index.name = "hour"
    tables = {"exchange_trades_hourly": trades, "exchange_direction_by_hour": by_hour}
    if monthly:
        by_month = _group(trades, weights, trades.index.to_period("M").astype(str), energy=True)
        by_month.index.name = "month"
        tables["exchange_direction_monthly"] = by_month

    def energy(column: str) -> float:
        return float((trades[column] * weights).sum() / 1_000.0)

    clear = trades.same_direction.notna()
    sell_binds = trades.loc[trades.sell_limit_binds]
    rows = [
        ("hours_compared", float(weights[clear].sum()),
         f"hours with an observed net trade above {CLEAR_NET_MW:.0f} MW either way"),
        ("same_direction", 100.0 * _weighted_mean(trades.same_direction, weights),
         "% of hours compared"),
        ("observed_purchases", energy("observed_buy_mw"), "GWh"),
        ("observed_sales", energy("observed_sell_mw"), "GWh"),
        ("observed_net_purchase", energy("observed_net_buy_mw"), "GWh"),
        ("model_purchases", energy("model_buy_mw"), "GWh"),
        ("model_sales", energy("model_sell_mw"), "GWh"),
        ("model_net_purchase", energy("model_net_buy_mw"), "GWh"),
        ("mean_absolute_net_trade_error",
         _weighted_mean((trades.model_net_buy_mw - trades.observed_net_buy_mw).abs(), weights), "MW"),
        ("buy_limit_binds", 100.0 * _weighted_mean(trades.buy_limit_binds.astype(float), weights),
         "% of hours"),
        ("sell_limit_binds", 100.0 * _weighted_mean(trades.sell_limit_binds.astype(float), weights),
         "% of hours"),
        ("sellable_when_sell_limit_binds_median",
         float(sell_binds.sellable_mw.median()) if len(sell_binds) else np.nan,
         "MW of coal and diesel left that a sale would pay for"),
        ("sell_limit_hours_with_large_surplus",
         100.0 * float(sell_binds.sellable_mw.gt(LARGE_SURPLUS_MW).mean()) if len(sell_binds) else np.nan,
         f"% of sell-limit hours with more than {LARGE_SURPLUS_MW:.0f} MW left to sell"),
    ]
    tables["exchange_direction_summary"] = pd.DataFrame(
        rows, columns=["metric", "value", "unit"]
    ).set_index("metric")
    return tables


def trade_direction_figure(tables: dict[str, pd.DataFrame]):
    """Average-day net purchase, direction, binding limits and capacity left to sell."""
    by_hour = tables["exchange_direction_by_hour"]
    summary = tables["exchange_direction_summary"]["value"]
    hours = by_hour.index.to_numpy()
    figure, axes = plt.subplots(2, 2, figsize=(14, 8.5), sharex=True)
    for axis in axes.ravel():
        axis.grid(axis="y", alpha=0.2)
        axis.spines[["top", "right"]].set_visible(False)

    axis = axes[0, 0]
    axis.axhline(0.0, color="#BDBDBD", linewidth=1.0)
    axis.plot(hours, by_hour.observed_net_buy_mw, color=OBSERVED_COLOR, linewidth=2.0, label="Observed")
    axis.plot(hours, by_hour.model_net_buy_mw, color=MODEL_COLOR, linewidth=2.0, label="Model")
    axis.set_ylabel("MW (positive: purchase)")
    axis.set_title("Mean net exchange purchase")
    axis.legend(frameon=False, fontsize=9)

    axis = axes[0, 1]
    axis.bar(hours, by_hour.same_direction_pct, width=0.8, color=MODEL_COLOR)
    axis.set_ylim(0.0, 100.0)
    axis.set_ylabel(f"% of hours with |observed net| > {CLEAR_NET_MW:.0f} MW")
    axis.set_title(f"Model trades the observed way ({summary['same_direction']:.0f}% over the run)")

    axis = axes[1, 0]
    axis.bar(hours - 0.2, by_hour.buy_limit_binds_pct, width=0.4, color=BUY_COLOR, label="Buy limit")
    axis.bar(hours + 0.2, by_hour.sell_limit_binds_pct, width=0.4, color=SELL_COLOR, label="Sell limit")
    axis.set_ylim(0.0, 100.0)
    axis.set_ylabel("% of hours")
    axis.set_title("Model trades up to its limit")
    axis.legend(frameon=False, fontsize=9)

    axis = axes[1, 1]
    bottom = np.zeros(len(hours))
    for column, label, color in (
        ("sellable_coal_online_mw_mean", "Coal, online headroom", CARRIER_COLORS["coal"]),
        ("sellable_coal_offline_mw_mean", "Coal, available but off", OFFLINE_COAL_COLOR),
        ("sellable_diesel_mw_mean", "Diesel", CARRIER_COLORS["diesel"]),
    ):
        values = by_hour[column].to_numpy()
        axis.bar(hours, values, bottom=bottom, width=0.8, color=color, label=label)
        bottom += values
    axis.set_ylabel("MW, mean")
    axis.set_title("Coal and diesel left that a sale would pay for")
    axis.legend(frameon=False, fontsize=9)

    for axis in axes[1]:
        axis.set_xlabel("Hour of day")
        axis.set_xticks(range(0, 24, 3))
    figure.tight_layout()
    return figure
