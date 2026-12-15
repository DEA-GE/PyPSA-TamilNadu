from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pypsa
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import exchange_trading as et  # noqa: E402


SNAPSHOTS = pd.date_range("2025-04-01 00:00", periods=3, freq="h")


def toy_network(metered: bool = True) -> pypsa.Network:
    """Tamil Nadu bus with coal and demand, one gateway with fixed interstate loads."""
    n = pypsa.Network()
    n.set_snapshots(SNAPSHOTS)
    n.add("Carrier", ["coal", "electricity"])
    n.add("Bus", "TN", carrier="AC", x=78.0, y=11.0)
    n.add("Bus", "Kerala", carrier="AC", x=76.0, y=10.0)
    n.add("Generator", "coal", bus="TN", carrier="coal", p_nom=3000.0, marginal_cost=4000.0)
    n.add("Load", "demand", bus="TN", p_set=1500.0)
    n.add("Link", "Kerala-TN", bus0="Kerala", bus1="TN", p_nom=1000.0, efficiency=0.97, marginal_cost=241.81)
    n.add("Link", "TN-Kerala", bus0="TN", bus1="Kerala", p_nom=1000.0, efficiency=0.97, marginal_cost=241.81)
    name = "interstate_metered_correction_import_kerala" if metered else "interstate_resolved_import_kerala"
    n.add("Load", name, bus="Kerala", carrier="electricity", p_set=-300.0)
    return n


def write_inputs(tmp_path: Path, price: list[float], imports: list[float], exports: list[float]) -> dict:
    pd.DataFrame({"timestamp": SNAPSHOTS, "price_inr_per_mwh": price}).to_csv(tmp_path / "price.csv", index=False)
    trades = pd.DataFrame({"snapshot": SNAPSHOTS, "exchange_import_mw": imports, "exchange_export_mw": exports})
    trades["exchange_net_import_mw"] = trades.exchange_import_mw - trades.exchange_export_mw
    trades.to_csv(tmp_path / "trades.csv", index=False)
    pd.DataFrame({"direction": ["import", "export"], "gateway": ["Kerala", "Kerala"],
                  "allocation_share": [1.0, 1.0]}).to_csv(tmp_path / "shares.csv", index=False)
    return et.validate_section({
        "enabled": True, "limit": "headroom",
        "price": str(tmp_path / "price.csv"), "trades": str(tmp_path / "trades.csv"),
        "gateway_shares": str(tmp_path / "shares.csv"), "access_charge_inr_per_mwh": 241.81,
        "import_steps": [[500, 0], [1000, 500]], "export_steps": [[500, 0], [1000, 500]],
    })


def test_apply_adds_market_bus_steps_and_observed_trade_reversal(tmp_path):
    n = toy_network()
    settings = write_inputs(tmp_path, [3000, 3000, 3000], [200, 0, 100], [0, 150, 100])

    result = et.apply_exchange_trading(n, settings)

    assert "IEX" in n.buses.index
    # One-way market links carry the short-term charge, sized to both link directions.
    assert n.links.at["IEX buy via Kerala", "marginal_cost"] == 241.81
    assert n.links.at["IEX sell via Kerala", "bus0"] == "Kerala"
    assert n.links.at["IEX sell via Kerala", "p_nom"] == 2000.0
    # Contracted flows lose their per-MWh charge.
    assert n.links.loc[["Kerala-TN", "TN-Kerala"], "marginal_cost"].tolist() == [0.0, 0.0]
    # Observed trades come out of the fixed schedule at the gateway.
    assert n.loads_t.p_set[et.REVERSAL_PREFIX + "kerala"].tolist() == [200.0, -150.0, 0.0]
    cost = n.generators_t.marginal_cost
    assert cost["exchange_import_2"].tolist() == [3500.0] * 3
    assert cost["exchange_export_2"].tolist() == [2500.0] * 3
    assert n.generators.at["exchange_export_1", "p_max_pu"] == 0.0
    assert list(result.gateways.bus) == ["Kerala"]


def test_observed_limit_fills_steps_in_order_and_enlarges_the_last():
    cap = pd.Series([0.0, 700.0, 2500.0], index=SNAPSHOTS)

    availability, sizes = et.step_availability(cap, [500.0, 1000.0])

    assert sizes == [500.0, 2000.0]
    np.testing.assert_allclose(availability[0], [0.0, 1.0, 1.0])
    np.testing.assert_allclose(availability[1], [0.0, 0.1, 1.0])


def test_model_buys_when_exchange_is_cheap_and_sells_when_dear(tmp_path):
    n = toy_network()
    settings = write_inputs(tmp_path, [1000, 9000, 4000], [0, 0, 0], [0, 0, 0])
    et.apply_exchange_trading(n, settings)

    status, _ = n.optimize(solver_name="highs")

    assert status == "ok"
    imports = n.generators_t.p.filter(like="exchange_import").sum(axis=1)
    exports = n.generators_t.p.filter(like="exchange_export").sum(axis=1)
    # Hour 1: exchange at 1000 + charges is cheaper than coal at 4000 -> import up
    # to the headroom: the 1000 MW link minus the 300 MW fixed import.
    assert imports.iloc[0] == pytest.approx(700.0)
    # Hour 2: exchange at 9000 is dearer than coal -> sell over the TN-Kerala link.
    assert exports.iloc[1] < -900.0
    # Hour 3: at 4000 (coal's cost) there is no trade: a purchase costs
    # (4000 + 241.81) / 0.97 delivered, and reselling the fixed import earns
    # 4000 - 241.81 for 0.97 MWh of coal at 4000 that would replace it.
    assert imports.iloc[2] == pytest.approx(0.0, abs=1e-6)
    assert exports.iloc[2] == pytest.approx(0.0, abs=1e-6)


def test_observed_limit_caps_trades_at_observed_volumes(tmp_path):
    n = toy_network()
    settings = write_inputs(tmp_path, [1000, 9000, 1000], [300, 0, 0], [0, 200, 0])
    settings["limit"] = "observed"
    et.apply_exchange_trading(n, settings)

    n.optimize(solver_name="highs")

    imports = n.generators_t.p.filter(like="exchange_import").sum(axis=1)
    exports = n.generators_t.p.filter(like="exchange_export").sum(axis=1)
    assert imports.tolist() == pytest.approx([300.0, 0.0, 0.0], abs=1e-6)
    assert exports.tolist() == pytest.approx([0.0, -200.0, 0.0], abs=1e-6)


def test_weekly_max_takes_each_weeks_largest_hourly_trade_from_the_whole_file(tmp_path):
    # Saturday 5 April to Tuesday 8 April 2025: the week changes at Monday 00:00.
    hours = pd.date_range("2025-04-05 00:00", "2025-04-08 23:00", freq="h")
    trades = pd.DataFrame({"snapshot": hours, "exchange_import_mw": 100.0, "exchange_export_mw": 50.0})
    trades.loc[hours == "2025-04-05 03:00", "exchange_import_mw"] = 900.0
    trades.loc[hours == "2025-04-08 12:00", "exchange_import_mw"] = 500.0
    trades.loc[hours == "2025-04-06 20:00", "exchange_export_mw"] = 700.0
    trades.loc[hours == "2025-04-07 01:00", "exchange_export_mw"] = 300.0
    trades.to_csv(tmp_path / "trades.csv", index=False)
    # Two Sunday hours and two Monday hours, none of them the weekly peak.
    snapshots = pd.date_range("2025-04-06 22:00", periods=4, freq="h")

    caps = et.weekly_maximum(tmp_path / "trades.csv", snapshots)

    assert caps.exchange_import_mw.tolist() == [900.0, 900.0, 500.0, 500.0]
    assert caps.exchange_export_mw.tolist() == [700.0, 700.0, 300.0, 300.0]


def test_weekly_max_limit_lets_the_price_choose_the_hours(tmp_path):
    n = toy_network()
    # Observed: 300 MW bought in hour 1 and 200 MW sold in hour 2, all in one week.
    settings = write_inputs(tmp_path, [1000, 9000, 1000], [300, 0, 0], [0, 200, 0])
    settings["limit"] = "weekly_max"
    result = et.apply_exchange_trading(n, settings)

    n.optimize(solver_name="highs")

    imports = n.generators_t.p.filter(like="exchange_import").sum(axis=1)
    exports = n.generators_t.p.filter(like="exchange_export").sum(axis=1)
    # The cheap third hour can now buy as much as the week's busiest hour.
    assert imports.tolist() == pytest.approx([300.0, 0.0, 300.0], abs=1e-6)
    assert exports.tolist() == pytest.approx([0.0, -200.0, 0.0], abs=1e-6)
    assert any("weekly maximum" in note for note in result.notes)


def test_disabled_section_changes_nothing(tmp_path):
    n = toy_network()
    settings = write_inputs(tmp_path, [1000] * 3, [0] * 3, [0] * 3)
    settings["enabled"] = False

    assert et.apply_exchange_trading(n, settings) is None
    assert "IEX" not in n.buses.index


def test_transaction_only_basis_is_rejected(tmp_path):
    n = toy_network(metered=False)
    settings = write_inputs(tmp_path, [1000] * 3, [0] * 3, [0] * 3)

    with pytest.raises(et.ExchangeTradingError, match="metered interchange basis"):
        et.apply_exchange_trading(n, settings)


def test_decreasing_adders_are_rejected():
    with pytest.raises(et.ExchangeTradingError, match="must not decrease"):
        et.validate_section({
            "enabled": True, "limit": "headroom", "price": "p.csv", "trades": "t.csv",
            "gateway_shares": "s.csv", "access_charge_inr_per_mwh": 0.0,
            "import_steps": [[500, 1000], [500, 0]], "export_steps": [[500, 0]],
        })


def bilateral_settings(tmp_path: Path, volume: list[float], price: float) -> dict:
    """No exchange trades (observed limit, nothing observed); bilateral imports dispatchable in hours 1-2."""
    settings = write_inputs(tmp_path, [3000] * 3, [0] * 3, [0] * 3)
    pd.DataFrame({"snapshot": SNAPSHOTS, "bilateral_import_mw": volume}).to_csv(tmp_path / "bilateral.csv", index=False)
    pd.DataFrame({"month": ["2025-04"], "trader_peak": [price]}).to_csv(tmp_path / "cerc.csv", index=False)
    return et.validate_section({**settings, "limit": "observed", "import_steps": [[500, 0]], "export_steps": [[500, 0]],
                                "bilateral": "dispatchable", "bilateral_trades": str(tmp_path / "bilateral.csv"),
                                "bilateral_hours": [1, 3], "bilateral_price": str(tmp_path / "cerc.csv")})


def test_dispatchable_bilateral_imports_leave_the_fixed_schedule_in_their_hours(tmp_path):
    n = toy_network()
    settings = bilateral_settings(tmp_path, [400.0, 400.0, 300.0], 9000.0)

    result = et.apply_exchange_trading(n, settings)

    # Hour 0 is outside the bilateral hours: its import stays fixed.
    assert n.loads_t.p_set[et.BILATERAL_REVERSAL_PREFIX + "kerala"].tolist() == [0.0, 400.0, 300.0]
    assert n.generators.at[et.BILATERAL_CARRIER, "p_nom"] == 400.0
    assert n.generators_t.p_max_pu[et.BILATERAL_CARRIER].tolist() == [0.0, 1.0, 0.75]
    assert n.generators_t.marginal_cost[et.BILATERAL_CARRIER].tolist() == [9000.0] * 3
    assert n.links.at["Bilateral buy via Kerala", "marginal_cost"] == 241.81
    assert n.meta[et.GATEWAY_SPLIT_KEY]["bilateral_buy"] == {"Bilateral buy via Kerala": 1.0}
    assert any("bilateral purchases 01-03 h" in note for note in result.notes)


@pytest.mark.parametrize("coal_cost, bought", [(4000.0, [0.0, 0.0, 0.0]), (12000.0, [0.0, 400.0, 300.0])])
def test_model_buys_bilateral_power_only_when_it_needs_it_at_the_contract_price(tmp_path, coal_cost, bought):
    n = toy_network()
    n.generators.at["coal", "marginal_cost"] = coal_cost
    et.apply_exchange_trading(n, bilateral_settings(tmp_path, [400.0, 400.0, 300.0], 9000.0))

    status, _ = n.optimize(solver_name="highs")

    assert status == "ok"
    assert n.generators_t.p[et.BILATERAL_CARRIER].tolist() == pytest.approx(bought, abs=1e-6)


def test_bilateral_defaults_keep_the_schedule_fixed(tmp_path):
    n = toy_network()
    settings = write_inputs(tmp_path, [3000] * 3, [0] * 3, [0] * 3)

    et.apply_exchange_trading(n, settings)

    assert settings["bilateral"] == "fixed"
    assert et.BILATERAL_BUS not in n.buses.index
    with pytest.raises(et.ExchangeTradingError, match="bilateral_hours"):
        et.validate_section({**settings, "bilateral_hours": [18, 25]})


def volume_network(tmp_path, volume_cap: str, buffer_mw: float | None = None) -> pypsa.Network:
    """Sunday 6 to Tuesday 8 April 2025: 10 MW bought and 5 MW sold every observed hour; exchange cheap except Monday."""
    hours = pd.date_range("2025-04-06 00:00", "2025-04-08 23:00", freq="h")
    n = pypsa.Network()
    n.set_snapshots(hours)
    n.add("Carrier", ["coal", "electricity"])
    n.add("Bus", "TN", carrier="AC", x=78.0, y=11.0)
    n.add("Bus", "Kerala", carrier="AC", x=76.0, y=10.0)
    n.add("Generator", "coal", bus="TN", carrier="coal", p_nom=3000.0, marginal_cost=4000.0)
    n.add("Load", "demand", bus="TN", p_set=1500.0)
    n.add("Link", "Kerala-TN", bus0="Kerala", bus1="TN", p_nom=1000.0, efficiency=0.97)
    n.add("Link", "TN-Kerala", bus0="TN", bus1="Kerala", p_nom=1000.0, efficiency=0.97)
    n.add("Load", "interstate_metered_correction_import_kerala", bus="Kerala", carrier="electricity", p_set=-300.0)
    price = np.where(hours.dayofweek == 0, 9000.0, 1000.0)
    pd.DataFrame({"timestamp": hours, "price_inr_per_mwh": price}).to_csv(tmp_path / "price.csv", index=False)
    trades = pd.DataFrame({"snapshot": hours, "exchange_import_mw": 10.0, "exchange_export_mw": 5.0})
    trades["exchange_net_import_mw"] = trades.exchange_import_mw - trades.exchange_export_mw
    trades.to_csv(tmp_path / "trades.csv", index=False)
    pd.DataFrame({"direction": ["import", "export"], "gateway": ["Kerala", "Kerala"],
                  "allocation_share": [1.0, 1.0]}).to_csv(tmp_path / "shares.csv", index=False)
    if buffer_mw is not None:
        add_offshore(n, buffer_mw)
    et.apply_exchange_trading(n, et.validate_section({
        "enabled": True, "limit": "headroom", "volume_cap": volume_cap,
        "export_buffer": ["offshore_wind"] if buffer_mw is not None else [],
        "price": str(tmp_path / "price.csv"), "trades": str(tmp_path / "trades.csv"),
        "gateway_shares": str(tmp_path / "shares.csv"), "access_charge_inr_per_mwh": 241.81,
        "import_steps": [[30000, 0]], "export_steps": [[30000, 0]],
    }))
    return n


@pytest.mark.parametrize("volume_cap, periods, bought, sold", [
    # Each day's own volume (240 MWh bought, 120 sold): buys on the cheap days, sells on the dear Monday.
    ("daily", None, [240.0, 0.0, 240.0], [0.0, 120.0, 0.0]),
    # Monday-to-Sunday weeks: Sunday alone, then Monday and Tuesday together.
    ("weekly", None, [240.0, 0.0, 480.0], [0.0, 240.0, 0.0]),
    # A rolling window: Sunday and Monday committed, Tuesday the look-ahead day with its own day's volume.
    ("weekly", "window", [480.0, 0.0, 240.0], [0.0, 240.0, 0.0]),
])
def test_volume_cap_periods(tmp_path, volume_cap, periods, bought, sold):
    n = volume_network(tmp_path, volume_cap)
    committed = n.snapshots[n.snapshots < "2025-04-08"]

    def hook(network, snapshots):
        et.add_exchange_volume_caps(network, snapshots, [committed] if periods == "window" else None)

    status, _ = n.optimize(solver_name="highs", extra_functionality=hook)

    assert status == "ok"
    assert n.meta[et.VOLUME_CAP_META]["period"] == volume_cap
    imports = n.generators_t.p.filter(like="exchange_import").sum(axis=1)
    exports = -n.generators_t.p.filter(like="exchange_export").sum(axis=1)
    assert imports.groupby(imports.index.normalize()).sum().tolist() == pytest.approx(bought, abs=1e-6)
    assert exports.groupby(exports.index.normalize()).sum().tolist() == pytest.approx(sold, abs=1e-6)


def test_volume_cap_choices_are_checked(tmp_path):
    settings = write_inputs(tmp_path, [1000] * 3, [0] * 3, [0] * 3)

    assert settings["volume_cap"] == "none"
    with pytest.raises(et.ExchangeTradingError, match="volume_cap"):
        et.validate_section({**settings, "volume_cap": "monthly"})


def add_offshore(n: pypsa.Network, available: list[float] | float) -> None:
    n.add("Carrier", "offshore_wind")
    pu = pd.Series(available, index=n.snapshots) / 400.0 if isinstance(available, list) else available / 400.0
    n.add("Generator", "offshore_wind block2", bus="TN", carrier="offshore_wind", p_nom=400.0, p_max_pu=pu)


def test_export_buffer_raises_each_hours_sale_cap_by_the_plants_available_output(tmp_path):
    n = toy_network()
    add_offshore(n, [100.0, 300.0, 0.0])
    settings = write_inputs(tmp_path, [9000, 9000, 9000], [0, 0, 0], [200, 0, 50])
    settings = et.validate_section({**settings, "limit": "observed", "export_buffer": ["offshore_wind"]})

    result = et.apply_exchange_trading(n, settings)
    n.optimize(solver_name="highs")

    # Exchange dearer than coal: sales go up to the observed sale plus the farm's available MW.
    exports = -n.generators_t.p.filter(like="exchange_export").sum(axis=1)
    assert exports.tolist() == pytest.approx([300.0, 300.0, 50.0], abs=1e-6)
    assert n.meta[et.EXPORT_BUFFER_KEY] == ["offshore_wind"]
    assert any("export buffer (offshore_wind)" in note for note in result.notes)


def test_export_buffer_adds_the_plants_daily_energy_to_the_volume_cap(tmp_path):
    without = volume_network(tmp_path, "daily").meta[et.VOLUME_CAP_META]["daily_mwh"]["export"]
    with_buffer = volume_network(tmp_path, "daily", buffer_mw=20.0).meta[et.VOLUME_CAP_META]["daily_mwh"]["export"]

    # 5 MW observed sales every hour (120 MWh a day) plus 20 MW available offshore (480 MWh).
    assert without["2025-04-07"] == pytest.approx(120.0)
    assert with_buffer["2025-04-07"] == pytest.approx(600.0)


def test_export_buffer_needs_generators_of_its_carriers(tmp_path):
    n = toy_network()
    settings = write_inputs(tmp_path, [3000] * 3, [0] * 3, [0] * 3)

    with pytest.raises(et.ExchangeTradingError, match="no generators of carrier"):
        et.apply_exchange_trading(n, {**settings, "limit": "observed", "export_buffer": ["offshore_wind"]})
    with pytest.raises(et.ExchangeTradingError, match="export_buffer"):
        et.validate_section({**settings, "export_buffer": "offshore_wind"})
