import pandas as pd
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
    assert set(sheets) == {"Knitting Balance", "Delivery Slots", "Order Fabric Balance",
                           "Secondary Need", "Secondary by Buyer", "Process Loss"}
    assert all(len(df) > 0 for df in sheets.values())


def test_delivery_slot_matches_the_excel_rule():
    assert t.delivery_slot(pd.Timestamp("2024-03-01")) == "1-10"
    assert t.delivery_slot(pd.Timestamp("2024-03-10")) == "1-10"
    assert t.delivery_slot(pd.Timestamp("2024-03-11")) == "11-20"
    assert t.delivery_slot(pd.Timestamp("2024-03-20")) == "11-20"
    assert t.delivery_slot(pd.Timestamp("2024-03-21")) == "21-end"
    assert t.delivery_slot(pd.Timestamp("2024-03-31")) == "21-end"
    assert t.delivery_slot(None) == ""


def test_slot_plan_sums_open_balance_and_keeps_late_orders_apart():
    balance = pd.DataFrame([
        {"OrderNo": "A", "ShipEndDate": "05-Apr-2024", "KnittingBalance": 1000.0},
        {"OrderNo": "B", "ShipEndDate": "08-Apr-2024", "KnittingBalance": 500.0},
        {"OrderNo": "C", "ShipEndDate": "25-Apr-2024", "KnittingBalance": 200.0},
        {"OrderNo": "D", "ShipEndDate": "15-May-2024", "KnittingBalance": 0.0},     # nothing left to knit
        {"OrderNo": "E", "ShipEndDate": "20-Mar-2024", "KnittingBalance": 300.0},   # already late
    ])
    plan = t.slot_plan(balance, today="2024-04-01").set_index("ShipMonth")
    assert list(plan.index) == ["Late", "2024-04"]
    apr = plan.loc["2024-04"]
    assert apr["1-10 kg"] == 1500 and apr["1-10 orders"] == 2
    assert apr["11-20 kg"] == 0 and apr["21-end kg"] == 200
    assert apr["Total kg"] == 1700 and apr["Total orders"] == 3
    assert plan.loc["Late", "Total kg"] == 300


def _fabric(body_book, body_bal, sec_book, sec_bal, order="1"):
    return {"Buyer": "B", "OrderNo": order, "Color": "Navy", "BodyFabType": "Fleece",
            "BodyBookQty": body_book, "BodyDlvQty": body_bal,
            "Sec1FabType": "2x2 Rib", "Sec1BookQty": sec_book, "Sec1DlvQty": sec_bal,
            "Sec2FabType": "", "Sec2BookQty": 0, "Sec2DlvQty": 0}


def test_secondary_need_flags_body_sent_without_rib():
    # 10 t order with 5 % rib: 8 t body sent but only 100 kg rib sent
    fabric = pd.DataFrame([_fabric(10000, 2000, 500, 400)])
    need = t.secondary_fabric_need(fabric)
    assert len(need) == 1
    row = need.iloc[0]
    assert row["SecRatioPct"] == 5.0
    assert row["SecNeededKg"] == 400          # 8000 kg body x 5 %
    assert row["SecShortKg"] == 300           # 400 needed - 100 sent
    assert row["BodyWaitingKg"] == 6000       # body that cannot go into a batch


def test_secondary_need_ignores_balanced_and_rib_ahead_orders():
    fabric = pd.DataFrame([
        _fabric(10000, 2000, 500, 100, order="balanced"),   # 400 needed, 400 sent
        _fabric(10000, 10000, 500, 0, order="rib-first"),   # no body sent yet
        _fabric(10000, 2000, 500, 100.5, order="tiny"),     # 0.5 kg short < min_kg
    ])
    assert t.secondary_fabric_need(fabric).empty
    assert t.secondary_need_by_buyer(t.secondary_fabric_need(fabric)).empty


def test_secondary_need_by_buyer_totals():
    fabric = pd.DataFrame([_fabric(10000, 2000, 500, 400, order="1"), _fabric(2000, 0, 200, 200, order="2")])
    summary = t.secondary_need_by_buyer(t.secondary_fabric_need(fabric))
    assert summary.to_dict("records") == [
        {"Buyer": "B", "Order colours": 2, "SecShortKg": 500.0, "BodyWaitingKg": 8000.0}]


def test_body_waiting_is_not_counted_twice_when_both_ribs_are_short():
    row = _fabric(10000, 0, 500, 500)
    row.update(Sec2FabType="Collar", Sec2BookQty=100, Sec2DlvQty=100)
    need = t.secondary_fabric_need(pd.DataFrame([row]))
    assert len(need) == 2
    summary = t.secondary_need_by_buyer(need).iloc[0]
    assert summary["Order colours"] == 1
    assert summary["SecShortKg"] == 600 and summary["BodyWaitingKg"] == 10000
