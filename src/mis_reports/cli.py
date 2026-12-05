"""Command line entry point.

    python -m mis_reports all --demo            # synthetic data, no network
    python -m mis_reports knitting-balance      # live MIS (needs .env)
    python -m mis_reports delivery-slots --balance-csv examples/knitting_balance_2024_anonymised.csv
    python -m mis_reports secondary-need --fabric-csv examples/order_fabric_anonymised.csv
"""
from __future__ import annotations

import argparse
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from . import transforms as t
from .excel_export import write_report


def load_live(start: date, end: date) -> dict:
    from .client import MisClient, date_windows, mis_date
    from .config import Settings

    settings = Settings.from_env()
    client = MisClient(settings)
    client.login()
    ep = settings.endpoints
    orders = client.post_json(ep["order_list"], {"DateF": mis_date(start), "DateT": mis_date(end)})

    balance, planning = [], []
    for buyer in sorted({o["Buyer"] for o in orders}):
        for w_start, w_end in date_windows(start, end):
            rows = client.post_json(ep["order_balance"], {"DateF": mis_date(w_start), "DateT": mis_date(w_end), "BuyerName": buyer})
            balance.extend(rows)
            # in the MIS, 'DelvQty' on this report is the open yarn quantity
            planning.extend({"OrderNo": r["OrderNo"], "BookQty": r["BookQty"], "DlvQty": r["DlvQty"], "YarnQty": r.get("DelvQty")} for r in rows)
    return {
        "orders": orders,
        "order_balance": balance,
        "planning": planning,
        "monthly_report": client.post_json(ep["monthly_report"], {"Fromdate": mis_date(start), "ToDate": mis_date(end), "RptType": "Order Info"}),
        "transfers": client.post_json(ep["transfer_report"], {"DateF": mis_date(start), "DateT": mis_date(end)}),
        "process_loss": client.post_json(ep["process_loss"], {"DateF": mis_date(start), "DateT": mis_date(end)}),
        "merchandisers": settings.merchandiser_map(),
    }


def secondary_sheets(fabric: pd.DataFrame) -> dict:
    need = t.secondary_fabric_need(fabric)
    return {"Secondary Need": need, "Secondary by Buyer": t.secondary_need_by_buyer(need)}


def build_reports(data: dict, which: str) -> dict:
    sheets = {}
    if which in ("knitting-balance", "delivery-slots", "all"):
        balance = t.add_slots(t.knitting_balance(
            data["orders"], data["planning"], t.finish_adjustments(data["monthly_report"]),
            data["transfers"], data["merchandisers"],
        ))
        if which != "delivery-slots":
            sheets["Knitting Balance"] = balance
        if which in ("delivery-slots", "all"):
            sheets["Delivery Slots"] = t.slot_plan(balance, today=data.get("today"))
    if which in ("order-fabric", "secondary-need", "all"):
        fabric = t.order_fabric_balance(data["order_balance"])
        if which != "secondary-need":
            sheets["Order Fabric Balance"] = fabric
        if which in ("secondary-need", "all"):
            sheets.update(secondary_sheets(fabric))
    if which in ("process-loss", "all"):
        sheets["Process Loss"] = t.process_loss(data["process_loss"])
    return sheets


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="mis_reports", description="Knitting MIS -> Excel reports")
    parser.add_argument("report", choices=["knitting-balance", "delivery-slots", "order-fabric", "secondary-need", "process-loss", "all"])
    parser.add_argument("--balance-csv", type=Path, help="delivery-slots from a saved knitting-balance CSV (no network)")
    parser.add_argument("--fabric-csv", type=Path, help="secondary-need from a saved order-fabric CSV (no network)")
    parser.add_argument("--today", type=date.fromisoformat, help="date that counts as today for late orders")
    parser.add_argument("--demo", action="store_true", help="use synthetic data (no network)")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--to", dest="end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--out", type=Path, default=Path("output/reports.xlsx"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.balance_csv:
        if args.report != "delivery-slots":
            parser.error("--balance-csv only works with the delivery-slots report")
        balance = t.add_slots(pd.read_csv(args.balance_csv, parse_dates=["BudgetDate", "ShipEndDate"]))
        sheets = {"Knitting Balance": balance, "Delivery Slots": t.slot_plan(balance, today=args.today)}
    elif args.fabric_csv:
        if args.report != "secondary-need":
            parser.error("--fabric-csv only works with the secondary-need report")
        fabric = pd.read_csv(args.fabric_csv, keep_default_na=False)
        sheets = {"Order Fabric Balance": fabric, **secondary_sheets(fabric)}
    else:
        if args.demo:
            from .demo_data import build
            data = build()
        else:
            data = load_live(args.start, args.end)
        if args.today:
            data["today"] = args.today
        sheets = build_reports(data, args.report)
    path = write_report(sheets, args.out)
    for name, df in sheets.items():
        logging.info("%-22s %5d rows", name, len(df))
    logging.info("Saved %s", path)


if __name__ == "__main__":
    main()
