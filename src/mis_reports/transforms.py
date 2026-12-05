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


# ---------------------------------------------------------------------------
# 4) Delivery slots: when the open knitting balance has to ship
# ---------------------------------------------------------------------------
SLOTS = ("1-10", "11-20", "21-end")


def delivery_slot(ship_date) -> str:
    """Which third of the month the order ships in: 1-10, 11-20 or 21-end.

    Same rule the planners used in Excel:
    =IF(DAY(D2)<11,"1 TO 10",IF(DAY(D2)<21,"11 TO 20","21 TO 30"))
    """
    if ship_date is None or pd.isna(ship_date):
        return ""
    day = pd.Timestamp(ship_date).day
    return SLOTS[0] if day <= 10 else SLOTS[1] if day <= 20 else SLOTS[2]


def add_slots(balance: pd.DataFrame) -> pd.DataFrame:
    """Add ShipMonth (YYYY-MM) and Slot columns to a knitting-balance table."""
    out = balance.copy()
    ship = pd.to_datetime(out["ShipEndDate"], dayfirst=True, errors="coerce")
    out["ShipMonth"] = ship.dt.strftime("%Y-%m")
    out["Slot"] = ship.map(delivery_slot)
    return out


def slot_plan(balance: pd.DataFrame, today=None, min_kg: float = 1.0) -> pd.DataFrame:
    """Open knitting balance per ship month and slot (kg and number of orders).

    Only orders that still have at least `min_kg` to knit are counted. Orders
    whose ship date is already past are shown on a separate "Late" row, so
    the planner sees them first instead of mixed into old months.
    """
    df = add_slots(balance)
    df = df[(df["KnittingBalance"] >= min_kg) & (df["Slot"] != "")]
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    late = pd.to_datetime(df["ShipEndDate"], dayfirst=True) < today
    df = df.assign(ShipMonth=df["ShipMonth"].where(~late, "Late"))

    kg = df.pivot_table(index="ShipMonth", columns="Slot", values="KnittingBalance", aggfunc="sum", fill_value=0)
    n = df.pivot_table(index="ShipMonth", columns="Slot", values="OrderNo", aggfunc="count", fill_value=0)
    kg = kg.reindex(columns=list(SLOTS), fill_value=0)
    n = n.reindex(columns=list(SLOTS), fill_value=0)
    plan = pd.DataFrame(index=kg.index)
    for slot in SLOTS:
        plan[f"{slot} kg"] = kg[slot].round(0)
        plan[f"{slot} orders"] = n[slot].astype(int)
    plan["Total kg"] = kg.sum(axis=1).round(0)
    plan["Total orders"] = n.sum(axis=1).astype(int)
    order = ["Late"] + sorted(m for m in plan.index if m != "Late")
    return plan.reindex([m for m in order if m in plan.index]).reset_index()


# ---------------------------------------------------------------------------
# 6) Secondary fabric needed for dyeing batches
# ---------------------------------------------------------------------------
def secondary_fabric_need(fabric: pd.DataFrame, min_kg: float = 1.0) -> pd.DataFrame:
    """Rib / collar fabric that is missing for the body fabric already delivered.

    A dyeing batch needs the body fabric *and* its secondary fabrics in the
    booked ratio. When knitting sends the body but not the rib, the dyeing
    unit cannot start the batch and the body fabric sits in the store.

    Input is the `order_fabric_balance` table, where `*DlvQty` is the
    quantity that is still to be delivered (delivery balance). For every
    secondary fabric:

        ratio        = SecBookQty / BodyBookQty
        body sent    = BodyBookQty - BodyDlvQty
        sec needed   = body sent * ratio
        sec sent     = SecBookQty - SecDlvQty
        short        = sec needed - sec sent        (only rows >= min_kg)
        body waiting = short / ratio                (body kg that cannot be batched)

    Same rule as the planners' Excel check `=$H5*$J5>$N5`.
    """
    rows = []
    for r in fabric.itertuples(index=False):
        body_book = float(r.BodyBookQty)
        body_sent = max(body_book - float(r.BodyDlvQty), 0.0)
        if body_book <= 0 or body_sent <= 0:
            continue
        for slot in ("Sec1", "Sec2"):
            sec_book = float(getattr(r, f"{slot}BookQty"))
            if sec_book <= 0:
                continue
            ratio = sec_book / body_book
            sec_sent = max(sec_book - float(getattr(r, f"{slot}DlvQty")), 0.0)
            needed = body_sent * ratio
            short = needed - sec_sent
            if short < min_kg:
                continue
            rows.append({
                "Buyer": r.Buyer, "OrderNo": r.OrderNo, "Color": r.Color,
                "BodyFabType": r.BodyFabType, "BodyBookQty": round(body_book, 1),
                "BodySentKg": round(body_sent, 1),
                "SecFabType": getattr(r, f"{slot}FabType"), "SecRatioPct": round(ratio * 100, 1),
                "SecNeededKg": round(needed, 1), "SecSentKg": round(sec_sent, 1),
                "SecShortKg": round(short, 1), "BodyWaitingKg": round(short / ratio, 1),
            })
    cols = ["Buyer", "OrderNo", "Color", "BodyFabType", "BodyBookQty", "BodySentKg", "SecFabType",
            "SecRatioPct", "SecNeededKg", "SecSentKg", "SecShortKg", "BodyWaitingKg"]
    return pd.DataFrame(rows, columns=cols).sort_values("SecShortKg", ascending=False, ignore_index=True)


def secondary_need_by_buyer(need: pd.DataFrame) -> pd.DataFrame:
    """Totals per buyer: how much rib is missing and how much body is blocked.

    When both secondary fabrics of one order colour are short, the body that
    waits is the larger of the two, not the sum.
    """
    cols = ["Buyer", "Order colours", "SecShortKg", "BodyWaitingKg"]
    if need.empty:
        return pd.DataFrame(columns=cols)
    per_colour = need.groupby(["Buyer", "OrderNo", "Color"]).agg(
        SecShortKg=("SecShortKg", "sum"), BodyWaitingKg=("BodyWaitingKg", "max"))
    out = per_colour.groupby("Buyer").agg(**{
        "Order colours": ("SecShortKg", "size"),
        "SecShortKg": ("SecShortKg", "sum"),
        "BodyWaitingKg": ("BodyWaitingKg", "sum"),
    })
    return out.round(0).sort_values("SecShortKg", ascending=False).reset_index()[cols]
