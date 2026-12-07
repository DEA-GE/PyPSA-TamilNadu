from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pypsa
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from results_analysis.loaders import AnalysisRun, load_observed_exchange_trades  # noqa: E402
from results_analysis.trade_direction import (  # noqa: E402
    exchange_trades, trade_direction_figure, trade_direction_tables,
)

HOURS = pd.date_range("2025-04-01", periods=4, freq="h")
CHARGE = 241.81
# Hour 0: Tamil Nadu bought 300 MW, the model buys up to its limit.
# Hour 1: it sold 500 MW, the model sells up to its limit at a high price.
# Hour 2: it sold 400 MW, the model buys 200 MW (wrong way).
# Hour 3: it bought 50 MW net, too little to call a direction.
OBSERVED = pd.DataFrame(
    {"exchange_import_mw": [300.0, 0.0, 0.0, 80.0], "exchange_export_mw": [0.0, 500.0, 400.0, 30.0]},
    index=HOURS,
)
PRICE = pd.Series([2_000.0, 5_000.0, 4_000.0, 3_000.0], index=HOURS)


def _run(observed: pd.DataFrame = OBSERVED) -> AnalysisRun:
    n = pypsa.Network()
    n.set_snapshots(HOURS)
    n.add("Bus", "A", kind="TN balancing area")
    n.add("Bus", "A 400kV", kind="TN balancing area (400 kV)")
    n.add("Bus", "Kerala", kind="neighbouring state")
    n.add("Bus", "IEX", kind="power exchange")
    n.add("Link", "IEX buy via Kerala", bus0="IEX", bus1="Kerala", carrier="exchange_access",
          p_nom=5_000.0, marginal_cost=CHARGE)
    n.add("Link", "IEX sell via Kerala", bus0="Kerala", bus1="IEX", carrier="exchange_access",
          p_nom=5_000.0, marginal_cost=CHARGE)
    n.add("Load", "interstate_exchange_observed_trades_kerala", bus="Kerala",
          p_set=observed.exchange_import_mw - observed.exchange_export_mw)
    n.add("Generator", "exchange_import_1", bus="IEX", carrier="exchange_import", p_nom=1_000.0,
          p_max_pu=OBSERVED.exchange_import_mw / 1_000.0, marginal_cost=PRICE)
    n.add("Generator", "exchange_export_1", bus="IEX", carrier="exchange_export", p_nom=1_000.0,
          p_max_pu=0.0, p_min_pu=-OBSERVED.exchange_export_mw / 1_000.0, marginal_cost=PRICE)
    # Online coal at 300 of 450 MW available, an available coal unit that is
    # off, expensive diesel, and another state's reservation.
    n.add("Generator", "coal_a__unit_01", bus="A 400kV", carrier="coal", p_nom=500.0, p_max_pu=0.9,
          marginal_cost=3_000.0, committable=True)
    n.add("Generator", "coal_a__unit_02", bus="A", carrier="coal", p_nom=200.0,
          marginal_cost=3_000.0, committable=True)
    n.add("Generator", "diesel_a", bus="A", carrier="diesel", p_nom=100.0, marginal_cost=9_000.0)
    n.add("Generator", "rea_export_reservation__coal_a", bus="A", carrier="coal", p_nom=100.0,
          marginal_cost=1_000.0)
    p = pd.DataFrame(0.0, index=HOURS, columns=n.generators.index)
    p["exchange_import_1"] = [300.0, 0.0, 200.0, 50.0]
    p["exchange_export_1"] = [0.0, -500.0, 0.0, 0.0]
    p["coal_a__unit_01"] = 300.0
    p["rea_export_reservation__coal_a"] = 100.0
    n.generators_t.p = p
    n.generators_t.status = pd.DataFrame(
        {"coal_a__unit_01": 1.0, "coal_a__unit_02": 0.0}, index=HOURS
    )
    return AnalysisRun(result_dir=Path("."), run_type="test", network=n, source_files=(), metadata={})


def test_direction_limits_and_capacity_left_to_sell():
    trades = exchange_trades(_run(), OBSERVED)
    assert trades.observed_net_buy_mw.tolist() == [300.0, -500.0, -400.0, 50.0]
    assert trades.model_net_buy_mw.tolist() == [300.0, -500.0, 200.0, 50.0]
    assert trades.same_direction.iloc[:3].tolist() == [1.0, 1.0, 0.0]
    assert np.isnan(trades.same_direction.iloc[3])
    assert trades.buy_limit_binds.tolist() == [True, False, False, False]
    assert trades.sell_limit_binds.tolist() == [False, True, False, False]
    assert trades.sale_value_inr_per_mwh.iloc[1] == pytest.approx(5_000.0 - CHARGE)
    # Coal at 3,000 pays only when a sale earns more: hours 1 and 2.
    assert trades.sellable_coal_online_mw.tolist() == [0.0, 150.0, 150.0, 0.0]
    assert trades.sellable_coal_offline_mw.tolist() == [0.0, 200.0, 200.0, 0.0]
    assert trades.sellable_diesel_mw.sum() == 0.0
    assert trades.sellable_mw.iloc[1] == pytest.approx(350.0)

    tables = trade_direction_tables(trades, pd.Series(1.0, index=HOURS))
    summary = tables["exchange_direction_summary"]["value"]
    assert summary["hours_compared"] == 3
    assert summary["same_direction"] == pytest.approx(200.0 / 3)
    assert summary["observed_net_purchase"] == pytest.approx(-0.55)
    assert summary["model_net_purchase"] == pytest.approx(0.05)
    assert summary["buy_limit_binds"] == pytest.approx(25.0)
    assert summary["sellable_when_sell_limit_binds_median"] == pytest.approx(350.0)
    by_hour = tables["exchange_direction_by_hour"]
    assert by_hour.loc[2, "same_direction_pct"] == 0.0
    assert by_hour.loc[1, "sell_limit_binds_pct"] == 100.0
    assert tables["exchange_direction_monthly"].loc["2025-04", "model_sell_gwh"] == pytest.approx(0.5)
    assert trade_direction_figure(tables) is not None


def test_skipped_without_trading_or_with_other_trades():
    run = _run()
    assert exchange_trades(run, None) is None
    other = OBSERVED.assign(exchange_export_mw=OBSERVED.exchange_export_mw + 50.0)
    assert exchange_trades(run, other) is None  # not the trades the run took out
    run.network.remove("Generator", ["exchange_import_1", "exchange_export_1"])
    assert exchange_trades(run, OBSERVED) is None


def test_observed_trades_cover_the_fiscal_year():
    observed = load_observed_exchange_trades()
    assert len(observed) == 8_760
    assert observed.exchange_import_mw.sum() / 1e6 == pytest.approx(5.30, abs=0.01)
    assert observed.exchange_export_mw.sum() / 1e6 == pytest.approx(7.24, abs=0.01)
