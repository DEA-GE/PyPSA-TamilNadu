from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_9ba_model import AGRICULTURE_RESERVOIR_DATA, flow_over_model_day  # noqa: E402


def test_model_day_takes_the_flow_reported_with_the_next_reading():
    dates = pd.date_range("2025-04-01", periods=4, freq="D")
    daily = pd.Series([10.0, 20.0, 30.0, 40.0], index=dates)
    aligned = flow_over_model_day(daily.drop(dates[2]))
    # 1 April takes 2 April's flow; 2 April's next reading is missing, so it
    # keeps its own; the last date keeps its own.
    assert aligned.tolist() == [20.0, 20.0, 40.0]


def test_next_day_flows_close_the_measured_water_balance():
    raw = pd.read_csv(AGRICULTURE_RESERVOIR_DATA, parse_dates=["date"])
    for reservoir in ["METTUR", "Periyar", "Parambikulam", "Sholayar", "Papanasam (TN EB Dam)"]:
        data = raw.loc[raw.reservoir.eq(reservoir)].set_index("date").sort_index()
        verified = data.quality_flag.eq("verified")
        both = verified & verified.shift(-1, fill_value=False)
        change = data.current_storage_mcft.shift(-1) - data.current_storage_mcft
        net = (data.current_inflow_cusec - data.current_outflow_cusec) * 0.0864
        same_day = (change - net)[both].abs().median()
        next_day = (change - flow_over_model_day(net))[both].abs().median()
        assert next_day < same_day, reservoir


def test_storage_is_reread_from_the_level_between_adjacent_readings():
    from scrape_tn_reservoirs import storage_from_level

    table = pd.DataFrame({
        "date": ["2026-02-06", "2026-02-07", "2026-02-08"],
        "reservoir": "Sholayar",
        "current_level_ft": [73.52, 71.23, 68.41],
        "current_storage_mcft": [1389.0, 824.0, 1244.0],
        "quality_flag": "verified",
    })
    repaired = storage_from_level(table, "Sholayar", "2026-02-07")
    assert repaired.current_storage_mcft.tolist() == [1389.0, 1324.0, 1244.0]
    assert repaired.quality_flag.iloc[1] == "corrected_storage_from_level"
    # Absent dates are left alone.
    assert storage_from_level(table, "Sholayar", "2026-03-01").equals(table)


def _model_frame(name: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(ROOT / "model" / name, **kwargs)


def test_measured_reservoirs_need_little_balancing_water():
    """Readings, inflow and outlet capacity of the built model nearly balance.

    Balancing water is needed when storage rises more than the inflow (with no
    release) or falls less than inflow minus the full outlet capacity. Same-day
    flows needed 69 GWh in and 7 GWh out; what is left is the interpolated
    Mettur flood of 10-12 October and the Mettur flood of 29 July.
    """
    links = _model_frame("links.csv", index_col=0)
    stores = _model_frame("stores.csv", index_col=0)
    generators = _model_frame("generators.csv", index_col=0)
    p_max = _model_frame("generators-p_max_pu.csv", index_col=0)
    p_max.index = pd.to_datetime(_model_frame("snapshots.csv")["snapshot"])
    soc = _model_frame("hydro_observed_soc.csv", parse_dates=["date"])
    added = removed = 0.0
    for store in ["Mettur_reservoir", "Periyar_reservoir", "Parambikulam", "Sholayar", "Papanasam_reservoir"]:
        bus = stores.at[store, "bus"]
        outlet = links.loc[links.bus0.eq(bus), "p_nom"].sum() * 24.0
        inflow_unit = generators.index[generators.bus.eq(bus) & generators.carrier.eq("water_inflow")][0]
        inflow = (p_max[inflow_unit] * generators.at[inflow_unit, "p_nom"]).resample("D").sum()
        level = soc.loc[soc.pypsa_component.eq(store)].set_index("date").soc_mwh.sort_index()
        change = (level.shift(-1) - level).dropna()
        inflow = inflow.reindex(change.index)
        added += float((change - inflow).clip(lower=0.0).sum())
        removed += float((inflow - change - outlet).clip(lower=0.0).sum())
    assert added < 10_000.0
    assert removed < 2_000.0
