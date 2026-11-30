import pytest

from mis_reports import transforms as t
from mis_reports.client import date_windows
from mis_reports.cli import build_reports
from mis_reports.demo_data import build
from datetime import date


def test_safe_float_handles_mis_values():
    assert t.safe_float("") == 0.0
    assert t.safe_float(None) == 0.0
    assert t.safe_float("12.5") == 12.5
    assert t.safe_float("-3", clip_negative=True) == 0.0


def test_order_fabric_balance_picks_body_fabric_and_sums_windows():
    rows = [
        {"Buyer": "B", "OrderNo": "1", "Color": "Black", "FabType": "Rib", "BookQty": "100", "DlvQty": "10"},
        {"Buyer": "B", "OrderNo": "1", "Color": "Black", "FabType": "SJ", "BookQty": "900", "DlvQty": "50"},
        {"Buyer": "B", "OrderNo": "1", "Color": "Black", "FabType": "SJ", "BookQty": "100", "DlvQty": ""},
    ]
    df = t.order_fabric_balance(rows)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["BodyFabType"] == "SJ" and row["BodyBookQty"] == 1000
    assert row["Sec1FabType"] == "Rib" and row["Sec2FabType"] == ""


def test_knitting_balance_formula_and_yarn_cap():
    orders = [{"Buyer": "Buyer A", "OrderNo": "X", "BudgetDate": "01-Jan-2024", "ShipEndDate": "01-Mar-2024"}]
    planning = [{"OrderNo": "X", "BookQty": 1000, "DlvQty": 500, "YarnQty": 900}]
    monthly = {"lHead": ["OrderNo", "GreyQty", "processLoss"], "lDetail": [["X", 50, 1.5], ["X", 30, 2], ["X", 99, 8]]}
    transfers = [{"OrderTo": "X", "BalQty": 20}]
    df = t.knitting_balance(orders, planning, t.finish_adjustments(monthly), transfers, {"buyer a": "Team"})
    row = df.iloc[0]
    assert row["FinishAdjust"] == 80          # only rows with loss < 3 %
    assert row["KnittingBalance"] == 400      # 500 - (80 + 20)
    assert row["YarnBalance"] == 400          # capped at knitting balance
    assert row["Merchandiser"] == "Team"


def test_process_loss_percentage():
    df = t.process_loss([[{"GreyQty": 1000, "FinishQty": 900}], [{"GreyQty": 0, "FinishQty": 0}]])
    assert df["LossPct"].iloc[0] == pytest.approx(10.0)
    assert df["LossPct"].isna().iloc[1]


def test_date_windows_cover_period_without_gaps():
    windows = list(date_windows(date(2024, 1, 1), date(2024, 12, 31), days=90))
    assert windows[0][1] == date(2024, 12, 31)
    assert windows[-1][0] == date(2024, 1, 1)
    for (s1, _), (_, e2) in zip(windows, windows[1:]):
        assert (s1 - e2).days == 1


def test_demo_pipeline_builds_all_sheets():
    sheets = build_reports(build(), "all")
    assert set(sheets) == {"Knitting Balance", "Order Fabric Balance", "Process Loss"}
    assert all(len(df) > 0 for df in sheets.values())
