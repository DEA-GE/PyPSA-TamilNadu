from pathlib import Path
import sys

import pandas as pd
import pypsa
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import interstate_drawal_limit as drawal  # noqa: E402

SNAPSHOTS = pd.date_range("2025-06-30 22:00", periods=4, freq="h")  # June and July


def settings(tmp_path: Path, re_mw: float = 100.0) -> dict:
    capability = tmp_path / "ttc.csv"
    pd.DataFrame({
        "area": ["Tamil Nadu"] * 4 + ["Karnataka"],
        "month": ["2025-06", "2025-06", "2025-07", "2025-07", "2025-07"],
        "latest": [False, True, True, True, True],
        "ttc_mw": [900.0, 1000.0, 1200.0, 1200.0, 50.0],
        "atc_mw": [850.0, 950.0, 1150.0, 1150.0, 40.0],
    }).to_csv(capability, index=False)
    metered = tmp_path / "metered.csv"
    pd.DataFrame({"snapshot": SNAPSHOTS, "interstate_re_mw": re_mw}).to_csv(metered, index=False)
    return {"drawal_limit": "ttc", "transfer_capability": str(capability), "metered_interchange": str(metered)}


def small_network(neighbour_supply: float = 500.0) -> pypsa.Network:
    """One Tamil Nadu area fed by a neighbour with a fixed net supply, one central station and own plants."""
    n = pypsa.Network()
    n.set_snapshots(SNAPSHOTS)
    n.add("Bus", "A", kind="TN balancing area", carrier="AC")
    n.add("Bus", "Neighbour", kind="neighbouring state", carrier="AC")
    n.add("Carrier", ["AC", "coal"])
    n.add("Link", "A–Neighbour (AC tie) ←", bus0="Neighbour", bus1="A", p_nom=5000.0, efficiency=0.97, carrier="AC")
    n.add("Link", "A–Neighbour (AC tie) →", bus0="A", bus1="Neighbour", p_nom=5000.0, efficiency=0.97, carrier="AC")
    n.add("Load", "interstate_import", bus="Neighbour", p_set=-neighbour_supply)
    n.add("Load", "A load", bus="A", p_set=2000.0)
    n.add("Generator", "vallur_tpp__unit_01", bus="A", p_nom=1500.0, marginal_cost=1000.0, carrier="coal")
    n.add("Generator", "tn_own_plant__unit_01", bus="A", p_nom=3000.0, marginal_cost=5000.0, carrier="coal")
    return n


def test_monthly_limit_uses_the_latest_revision_and_fills_missing_months(tmp_path):
    limits = drawal.limit_mw(pd.date_range("2025-06-30 23:00", "2025-09-01", freq="31D"), settings(tmp_path))
    assert limits.tolist() == [1000.0, 1200.0, 1200.0]  # June latest; July; August takes July's


def test_drawal_is_limited_in_every_snapshot(tmp_path):
    n = small_network()
    report = drawal.apply_drawal_limit(n, settings(tmp_path))
    assert report.fixed_drawal_mw.iloc[0] == pytest.approx(500 * 0.97)

    status, _ = n.optimize(solver_name="highs", extra_functionality=drawal.add_drawal_limit, assign_all_duals=True)

    assert status == "ok"
    value = drawal.drawal_mw(n)
    expected = report.limit_mw  # the cheap central station runs up to the limit
    assert value.to_numpy() == pytest.approx(expected.to_numpy())
    central = n.generators_t.p["vallur_tpp__unit_01"]
    assert central.to_numpy() == pytest.approx((expected - 100.0 - 500 * 0.97).to_numpy())
    assert n.generators_t.p["tn_own_plant__unit_01"].gt(0).all()


def test_off_without_settings_or_with_none(tmp_path):
    n = small_network()
    assert drawal.apply_drawal_limit(n, None).empty
    assert drawal.apply_drawal_limit(n, {**settings(tmp_path), "drawal_limit": "none"}).empty
    assert drawal.tag(n) is None


def test_fixed_schedule_above_the_limit_raises(tmp_path):
    with pytest.raises(drawal.DrawalLimitError, match="fixed interstate schedule alone"):
        drawal.apply_drawal_limit(small_network(neighbour_supply=2000.0), settings(tmp_path))


def test_settings_are_validated():
    with pytest.raises(drawal.DrawalLimitError, match="Unknown interstate keys"):
        drawal.validate_section({"limit": "ttc"})
    with pytest.raises(drawal.DrawalLimitError, match="drawal_limit"):
        drawal.validate_section({"drawal_limit": "rm"})
    assert drawal.validate_section({})["pass_through"] == "allowed"
    assert drawal.validate_section({"pass_through": "Blocked"})["pass_through"] == "blocked"
    with pytest.raises(drawal.DrawalLimitError, match="pass_through"):
        drawal.validate_section({"pass_through": "limited"})


def two_area_network(internal_mw: float, scheduled_supply: float = 0.0, market: bool = False) -> pypsa.Network:
    """Areas A (cheap plant) and B (demand, dear plant) joined by an internal link, and
    one neighbour N tied to both; optionally an exchange bus feeding N."""
    n = pypsa.Network()
    n.set_snapshots(SNAPSHOTS)
    n.add("Carrier", ["AC", "coal"])
    for bus, kind in (("A", "TN balancing area"), ("B", "TN balancing area"), ("N", "neighbouring state")):
        n.add("Bus", bus, kind=kind, carrier="AC")
    n.add("Link", "A–B", bus0="A", bus1="B", p_nom=internal_mw, p_min_pu=-1.0, carrier="AC")
    for area in ("A", "B"):
        n.add("Link", f"{area}–N (AC tie) →", bus0=area, bus1="N", p_nom=5000.0, efficiency=0.97, carrier="AC")
        n.add("Link", f"{area}–N (AC tie) ←", bus0="N", bus1=area, p_nom=5000.0, efficiency=0.97, carrier="AC")
    if scheduled_supply:
        n.add("Load", "interstate_import_n", bus="N", p_set=-scheduled_supply)
    if market:
        n.add("Bus", "IEX", kind="power exchange", carrier="AC")
        n.add("Generator", "exchange_import_1", bus="IEX", p_nom=5000.0, marginal_cost=50.0, carrier="coal")
        n.add("Link", "IEX buy via N", bus0="IEX", bus1="N", p_nom=5000.0, carrier="AC")
    n.add("Generator", "cheap", bus="A", p_nom=3000.0, marginal_cost=100.0, carrier="coal")
    n.add("Generator", "dear", bus="B", p_nom=3000.0, marginal_cost=5000.0, carrier="coal")
    n.add("Load", "B load", bus="B", p_set=1000.0)
    return n


def solve(n: pypsa.Network, pass_through: str, charge: float = 1000.0) -> float:
    drawal.apply_drawal_limit(n, {"drawal_limit": "none", "pass_through": pass_through,
                                  "pass_through_charge_inr_per_mwh": charge})
    status, _ = n.optimize(solver_name="highs", extra_functionality=drawal.add_drawal_limit)
    assert status == "ok"
    return float(n.objective)


def test_blocked_neighbour_no_longer_bypasses_the_internal_link():
    free = two_area_network(internal_mw=100.0)
    solve(free, "allowed")
    # The cheap plant reaches B through the neighbour: about 900 MW pass through N.
    assert drawal.pass_through_mw(free)["N"].min() > 800.0
    blocked = two_area_network(internal_mw=100.0)
    solve(blocked, "blocked")
    assert drawal.tag(blocked) == "no-pass-through"
    assert drawal.pass_through_mw(blocked)["N"].max() == pytest.approx(0.0, abs=1e-6)
    # Without a schedule the neighbour carries nothing, so B's own plant covers what the link cannot.
    assert blocked.generators_t.p["dear"].to_numpy() == pytest.approx([900.0] * len(SNAPSHOTS))


def test_blocked_exchange_cannot_carry_power_between_neighbours(tmp_path):
    import exchange_trading as et

    def network() -> pypsa.Network:
        n = pypsa.Network()
        n.set_snapshots(SNAPSHOTS)
        n.add("Carrier", ["AC", "coal", "electricity"])
        for bus, kind in (("A", "TN balancing area"), ("B", "TN balancing area"),
                          ("N1", "neighbouring state"), ("N2", "neighbouring state")):
            n.add("Bus", bus, kind=kind, carrier="AC")
        n.add("Link", "A–B", bus0="A", bus1="B", p_nom=100.0, p_min_pu=-1.0, carrier="AC")
        for area, neighbour in (("A", "N1"), ("B", "N2")):
            n.add("Link", f"{area}–{neighbour} (AC tie) →", bus0=area, bus1=neighbour, p_nom=5000.0, efficiency=0.97, carrier="AC")
            n.add("Link", f"{area}–{neighbour} (AC tie) ←", bus0=neighbour, bus1=area, p_nom=5000.0, efficiency=0.97, carrier="AC")
            n.add("Load", f"interstate_metered_correction_import_{neighbour.lower()}", bus=neighbour,
                  carrier="electricity", p_set=0.0)
        n.add("Generator", "cheap", bus="A", p_nom=3000.0, marginal_cost=100.0, carrier="coal")
        n.add("Generator", "dear", bus="B", p_nom=3000.0, marginal_cost=5000.0, carrier="coal")
        n.add("Load", "B load", bus="B", p_set=1000.0)
        return n

    pd.DataFrame({"timestamp": SNAPSHOTS, "price_inr_per_mwh": 3000.0}).to_csv(tmp_path / "price.csv", index=False)
    pd.DataFrame({"snapshot": SNAPSHOTS, "exchange_import_mw": 0.0, "exchange_export_mw": 0.0,
                  "exchange_net_import_mw": 0.0}).to_csv(tmp_path / "trades.csv", index=False)
    pd.DataFrame({"direction": ["import", "import", "export", "export"], "gateway": ["N1", "N2", "N1", "N2"],
                  "allocation_share": [0.5, 0.5, 0.5, 0.5]}).to_csv(tmp_path / "shares.csv", index=False)
    trading = et.validate_section({
        "enabled": True, "limit": "observed", "price": str(tmp_path / "price.csv"),
        "trades": str(tmp_path / "trades.csv"), "gateway_shares": str(tmp_path / "shares.csv"),
        "access_charge_inr_per_mwh": 241.81, "import_steps": [[30000, 0]], "export_steps": [[30000, 0]],
    })
    relayed = {}
    for setting in ("allowed", "blocked"):
        n = network()
        et.apply_exchange_trading(n, trading)
        solve(n, setting)
        flows = n.links_t.p0
        relayed[setting] = pd.concat([flows.filter(like="IEX sell via").sum(axis=1),
                                      flows.filter(like="IEX buy via").sum(axis=1)], axis=1).min(axis=1)
        if setting == "blocked":
            assert n.generators_t.p["dear"].to_numpy() == pytest.approx([900.0] * len(SNAPSHOTS))
    # With free market links the cheap plant reaches B by selling at N1 and buying at N2, with no trade at all.
    assert relayed["allowed"].min() > 800.0
    assert relayed["blocked"].max() == pytest.approx(0.0, abs=1e-6)


def test_blocked_neighbour_still_delivers_its_schedule_and_purchases():
    # With a strong internal link nothing needs to pass through N: both settings give the same cost.
    costs = {}
    for setting in ("allowed", "blocked"):
        n = two_area_network(internal_mw=5000.0, scheduled_supply=300.0, market=True)
        costs[setting] = solve(n, setting)
        into_tn = n.links_t.p0[["A–N (AC tie) ←", "B–N (AC tie) ←"]].sum(axis=1)
        bought = n.links_t.p0["IEX buy via N"]
        assert (into_tn <= 300.0 + bought + 1e-6).all()
        assert bought.min() > 600.0  # the 50 INR/MWh exchange supplies B
    assert costs["blocked"] == pytest.approx(costs["allowed"])


def test_charged_pass_through_runs_only_when_it_pays_for_the_charge():
    # Bypassing the 100 MW link saves 5000 - 100/0.97^2 per MWh at B: a 1,000 charge still pays,
    # a 6,000 charge does not.
    cheap = two_area_network(internal_mw=100.0)
    solve(cheap, "charged", charge=1000.0)
    assert drawal.tag(cheap) == "pass-through-1000"
    assert drawal.pass_through_mw(cheap)["N"].min() > 800.0
    dear = two_area_network(internal_mw=100.0)
    solve(dear, "charged", charge=6000.0)
    assert drawal.pass_through_mw(dear)["N"].max() == pytest.approx(0.0, abs=1e-6)
    with pytest.raises(drawal.DrawalLimitError, match="charge"):
        drawal.validate_section({"pass_through": "charged", "pass_through_charge_inr_per_mwh": -1})


def test_charged_flow_of_a_solved_network_prices_to_the_objective():
    # The flow pass_through_charged_mw reads back is what the solve paid the charge on.
    n = two_area_network(internal_mw=100.0, scheduled_supply=200.0)
    objective = solve(n, "charged", charge=1000.0)
    charged = drawal.pass_through_charged_mw(n)["N"]
    assert charged.min() > 500.0
    fuel = float((n.generators_t.p * n.generators.marginal_cost).sum().sum())
    assert fuel + 1000.0 * charged.sum() == pytest.approx(objective, rel=1e-6)
