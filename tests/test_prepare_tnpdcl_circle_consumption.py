from pathlib import Path
import sys

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "data_preparation"))

import prepare_tnpdcl_circle_consumption as circles  # noqa: E402

# Table 22 as pdftotext -layout prints it: one circle whose agricultural
# numbers sit on their own line, and one whose LT row repeats the sub-total's
# "0  billed  -billed 0%" pattern.
TABLE_LINES = [
    "  Table 22: Division wise T&D losses, Collection Efficiency and AT&C losses for FY 2024-25",
    "                               Residential               394627             578.20   0       389.56          0.00",
    "                               Agricultural                                    -1399.49 0%  0.00      0.00    0.00%",
    "                                                         66570              393.92",
    "                                                                                          0.00",
    "26  PERAMBALUR               Commercial/Industrial-LT 120100            538.95   0       349.71 -1399.49 0%   0.00",
    "                             Others                    74650            224.66           181.77      1468.71",
    "Sub-total                                              582772 1481.17            0       1399.49 -1399.49 0% 1.0 1.0 97% 3%",
    "                             Residential               598724           949.99           587.83         0.00",
    "                             Agricultural              57747            278.12           0.00           0.00",
    "21  MADURAI                  Commercial/Industrial-LT  88774            386.84   0       273.33 -1456.96 0%   0.00",
    "Sub-total                                              801683 1875.64            0       1456.96 -1456.96 0% 1.0 1.0 97% 3%",
]


def test_subtotals_and_agricultural_rows_are_read_across_split_lines(monkeypatch):
    monkeypatch.setattr(circles, "CIRCLE_AREAS", [(440, "Perambalur", "Trichy"), (452, "Madurai", "Madurai")])

    rows = circles.parse_circle_rows(TABLE_LINES)

    assert rows[["connections", "billed_mu", "agri_connections", "agri_connected_load_mw"]].values.tolist() == [
        [582772, 1399.49, 66570, 393.92],
        [801683, 1456.96, 57747, 278.12],
    ]


def test_every_circle_has_a_model_area():
    areas = {area for _, _, area in circles.CIRCLE_AREAS}
    assert len(circles.CIRCLE_AREAS) == 45
    assert areas == {
        "Chennai North", "Chennai South", "Coimbatore", "Erode", "Madurai",
        "Tirunelveli", "Trichy", "Vellore", "Villupuram",
    }


def test_agricultural_supply_follows_connected_load_and_shares_sum_to_one(monkeypatch):
    frame = pd.DataFrame(
        {
            "circle": ["a", "b", "c"],
            "balancing_area": ["X", "X", "Y"],
            "connections": [10, 20, 30],
            "connected_load_mw": [1.0, 2.0, 3.0],
            "billed_mu": [100.0, 50.0, 50.0],
            "agri_connections": [1, 1, 2],
            "agri_connected_load_mw": [0.0, 1.0, 3.0],
        }
    )
    monkeypatch.setattr(circles, "check_totals", lambda _: None)
    monkeypatch.setattr(circles, "AGRI_AND_HUT_MU", 200.0)

    areas = circles.area_consumption(frame).set_index("balancing_area")

    assert areas.loc["X", "agri_hut_mu"] == pytest.approx(50.0)
    assert areas.loc["Y", "consumption_mu"] == pytest.approx(200.0)
    assert areas["consumption_share"].sum() == pytest.approx(1.0)


def test_committed_circle_table_matches_the_report_totals():
    circles.check_totals(pd.read_csv(circles.CIRCLES))
