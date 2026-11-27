from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "data_preparation"))

import prepare_srldc_ict_constraints as ict  # noqa: E402
import prepare_srldc_outages as sor  # noqa: E402


def test_rows_give_element_owner_and_times():
    row = sor.parse_row(
        "41 | 400KV-BIDADI_PG-TUMKUR-2 | KTL | 400KV | LINE | 01-12-25 | 09:40 | 01-12-25 | 18:50 | AMP of Terminal Equi")
    assert row["element"] == "400KV-BIDADI_PG-TUMKUR-2" and row["owner"] == "KTL" and row["element_type"] == "line"
    assert (row["start"], row["end"]) == (pd.Timestamp("2025-12-01 09:40"), pd.Timestamp("2025-12-01 18:50"))
    assert row["reason"] == "AMP of Terminal Equi"


def test_rows_without_revival_or_with_columns_out_of_order():
    open_ = sor.parse_row(
        "572 | 400KV/230KV PULIYANTHOPE-ICT-2 | TANTRANSCO | 400KV/230KV | ICT | 20-02-26 | 08:43 | Monthly Maintenance work")
    assert open_["element_type"] == "ict" and pd.isna(open_["end"])
    swapped = sor.parse_row(
        "12 | 400KV-PALAVADI-RASIPALYAM-4 | 13-06-25TANTRANSCO400KV LINE 12-06-25 23:40 H/T ON VOLTAGE REGULATION08:39")
    assert (swapped["start"], swapped["end"]) == (pd.Timestamp("2025-06-12 23:40"), pd.Timestamp("2025-06-13 08:39"))
    glued = sor.parse_row(
        "9 | 230KV-KUDANKULAM-TTPS | 230KV LINETANTRANSCO TRIPPED ON R-N FAULT16-10-25 05:5116-10-25 16:27")
    assert (glued["start"], glued["end"]) == (pd.Timestamp("2025-10-16 05:51"), pd.Timestamp("2025-10-16 16:27"))
    first = sor.parse_row(
        "o.1 | 400KV/110KV KORATTUR-ICT-1 | TANTRANSCO | 400KV/110KV | ICT | 05-09-25 | 20:23 | 03-03-26 | 20:59 | Opened")
    assert first["element"] == "400KV/110KV KORATTUR-ICT-1" and first["end"] == pd.Timestamp("2026-03-03 20:59")
    assert sor.parse_row("o. | Element Name | OWNER | KV | Date | Time | Date | Revived Time") is None


def test_short_owner_names_must_stand_alone():
    assert sor.row_owner("KPTCL | 220KV | LINE | TRIPPED ON B-N FAULT") == "KPTCL"
    assert sor.row_owner("GREENKO | 400KV/18KV | ICT | Tripped") == "GREENKO"
    assert sor.row_owner("230KV | LINE | PED | shutdown") == "PED"


def test_reports_combine_into_one_row_per_outage():
    common = {"table": "forced", "element_type": "ict", "voltage_kv": 400.0, "owner": "TANTRANSCO"}
    reports = pd.DataFrame([
        {**common, "report_month": "2025-11", "element": "E", "start": pd.Timestamp("2025-11-28 09:46"),
         "end": pd.NaT, "reason": "REF"},
        {**common, "report_month": "2026-02", "element": "E", "start": pd.Timestamp("2025-11-28 09:46"),
         "end": pd.Timestamp("2026-02-02 19:35"), "reason": "REF"},
        {**common, "report_month": "2025-12", "element": "F", "start": pd.Timestamp("2025-12-22 13:10"),
         "end": pd.Timestamp("2025-12-23 07:43"), "reason": "H/T ON VOLTAGE REGULATION"},
    ])
    combined = sor.combine(reports).set_index("element")
    assert combined.loc["E", "end"] == pd.Timestamp("2026-02-02 19:35")
    assert combined.loc["E", "report_months"] == "2025-11 2026-02" and combined.loc["E", "status"] == "revived"
    assert combined.loc["F", "category"] == "regulation"


def test_report_month_from_file_name():
    assert sor.report_month(Path("SR Monthly Grid Report_Apr2025.pdf"), "") == "2025-04"
    assert sor.report_month(Path("SR Monthly Grid Report_September2025.pdf"), "JANUARY 2026") == "2025-09"


def test_ict_constraint_entries_give_shares_by_month():
    section = ("26 400kV/230kV Arasur (2X315 + 2X500 MVA) ICTs High demand Scenario N-1 violated for 2% in FEB-26 ,"
               "6% in MAR-26 Figure-B26 30 400kV/230kV NLC_TS2 (2X250 MVA) ICTs High demand Scenario N-1 violated "
               "for 4% in FEB-26 ,2% in MAR-26 Figure-B30 31 400kV/230kV NNTPS (2 X 500 MVA) ICTs High demand "
               "Scenario N-1 violated for 77% in APR-25 ,35% in MAY- 25 Figure-B31")
    table = ict.parse_section(section, "2025q4")
    assert table.substation.tolist() == ["Arasur", "Arasur", "NLC_TS2", "NLC_TS2", "NNTPS", "NNTPS"]
    assert table.violated_pct.tolist() == [2.0, 6.0, 4.0, 2.0, 77.0, 35.0]
    assert table.month.tolist()[-2:] == ["2025-04", "2025-05"]
    assert table.configuration.iloc[-1] == "2 X 500 MVA"
