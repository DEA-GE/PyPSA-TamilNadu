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
