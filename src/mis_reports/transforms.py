"""Pure data transformations used by the reports.

Everything in this module works on plain Python lists/dicts and pandas
DataFrames, so it can be unit-tested without network access.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Iterable, Mapping

import pandas as pd


def safe_float(value, *, clip_negative: bool = False) -> float:
    """Convert MIS values ('', None, '12.5', 12) to float without crashing."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(number, 0.0) if clip_negative else number


def safe_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


# ---------------------------------------------------------------------------
# 1) Order-wise fabric balance: body fabric vs. secondary fabrics
# ---------------------------------------------------------------------------
def order_fabric_balance(records: Iterable[Mapping]) -> pd.DataFrame:
    """Build one row per (buyer, order, colour) with body + 2 secondary fabrics.

    The MIS returns one line per fabric type and date window. A garment order
    usually has one *body* fabric (largest booked quantity) and up to two
    secondary fabrics (rib, collar, ...). Planners need them side by side.
    """
    totals: dict[tuple, dict] = defaultdict(lambda: {"BookQty": 0.0, "DlvQty": 0.0})
    for r in records:
        key = (r["Buyer"], r["OrderNo"], r["Color"], r["FabType"])
        totals[key]["BookQty"] += safe_float(r.get("BookQty"))
        totals[key]["DlvQty"] += safe_float(r.get("DlvQty"))

    per_order: dict[tuple, list] = defaultdict(list)
    for (buyer, order_no, color, fab_type), qty in totals.items():
        per_order[(buyer, order_no, color)].append((qty["BookQty"], fab_type, qty["DlvQty"]))

    rows = []
    for (buyer, order_no, color), fabrics in per_order.items():
        fabrics.sort(key=lambda f: f[0], reverse=True)
        fabrics = (fabrics + [(0.0, "", 0.0)] * 3)[:3]
        row = {"Buyer": buyer, "OrderNo": order_no, "Color": color}
        for label, (book, fab, dlv) in zip(("Body", "Sec1", "Sec2"), fabrics):
            row[f"{label}FabType"] = fab
            row[f"{label}BookQty"] = round(book, 2)
            row[f"{label}DlvQty"] = round(dlv, 2)
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["Buyer", "OrderNo", "Color"], ignore_index=True)


# ---------------------------------------------------------------------------
# 2) Knitting balance: what still has to be knitted per order
# ---------------------------------------------------------------------------
def finish_adjustments(monthly_report: Mapping, loss_threshold: float = 3.0) -> dict[str, float]:
    """Grey quantity per order whose process loss is below the threshold.

    The monthly MIS report comes as {'lHead': [...], 'lDetail': [[...], ...]}.
    Orders with very low process loss are already finished and must be
    subtracted from the remaining knitting balance.
    """
    head = monthly_report["lHead"]
    result: dict[str, Decimal] = defaultdict(Decimal)
    for row in monthly_report["lDetail"]:
        record = dict(zip(head, row))
        if safe_decimal(record.get("processLoss", 0)) < Decimal(str(loss_threshold)):
            result[record["OrderNo"]] += safe_decimal(record.get("GreyQty", 0))
    return {k: float(v) for k, v in result.items()}


def knitting_balance(
    orders: Iterable[Mapping],
    planning: Iterable[Mapping],
    finish_adjust: Mapping[str, float],
    transfers: Iterable[Mapping],
    merchandiser_by_buyer: Mapping[str, str],
    default_merchandiser: str = "Fabric Sales",
) -> pd.DataFrame:
    """Combine four MIS reports into one knitting-balance table.

    KnittingBalance = DeliveryBalance - (FinishAdjust + TransferBalance)
    YarnBalance is capped at the knitting balance (you never need more yarn
    than what is still to be knitted).
    """
    plan = {p["OrderNo"]: p for p in planning}
    transfer = {t["OrderTo"]: safe_float(t.get("BalQty")) for t in transfers}
    merch = {k.lower(): v for k, v in merchandiser_by_buyer.items()}

    rows = []
    for order in orders:
        no = order["OrderNo"]
        p = plan.get(no, {})
        delivery_balance = safe_float(p.get("DlvQty"), clip_negative=True)
        finish = finish_adjust.get(no, 0.0)
        trans = transfer.get(no, 0.0)
        knit_balance = delivery_balance - (finish + trans)
        yarn_balance = min(safe_float(p.get("YarnQty"), clip_negative=True), knit_balance)
        rows.append(
            {
                "Buyer": order["Buyer"],
                "Merchandiser": merch.get(order["Buyer"].lower(), default_merchandiser),
                "OrderNo": no,
                "BudgetDate": pd.to_datetime(order.get("BudgetDate"), dayfirst=True, errors="coerce"),
                "ShipEndDate": pd.to_datetime(order.get("ShipEndDate"), dayfirst=True, errors="coerce"),
                "BookingQty": safe_float(p.get("BookQty"), clip_negative=True),
                "DeliveryBalance": delivery_balance,
                "FinishAdjust": finish,
                "TransferBalance": trans,
                "KnittingBalance": round(knit_balance, 2),
                "YarnBalance": round(yarn_balance, 2),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 3) Process loss
# ---------------------------------------------------------------------------
def process_loss(records: Iterable) -> pd.DataFrame:
    """Flatten the nested process-loss response and compute loss %.

    Loss % = (Grey - Finish) / Grey * 100
    """
    flat = []
    for item in records:
        flat.extend(item if isinstance(item, list) else [item])
    df = pd.DataFrame(flat)
    if df.empty:
        return df
    for col in ("GreyQty", "FinishQty"):
        df[col] = df[col].map(safe_float)
    df["LossPct"] = ((df["GreyQty"] - df["FinishQty"]) / df["GreyQty"].where(df["GreyQty"] > 0) * 100).round(2)
    return df
