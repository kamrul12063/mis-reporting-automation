"""Synthetic MIS responses with the same shape as the real ones.

No real buyers, orders or quantities are used here.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

BUYERS = ["Buyer A", "Buyer B", "Buyer C", "Buyer D", "Buyer E"]
FABRICS = ["Single Jersey", "1x1 Rib", "2x1 Lycra Rib", "Fleece", "Pique", "Interlock"]
COLORS = ["Black", "Navy", "White", "Grey Mel", "Red"]
MERCHANDISERS = {"Buyer A": "Team North", "Buyer B": "Team North", "Buyer C": "Team South", "Buyer D": "Team South"}


def build(seed: int = 7, n_orders: int = 40) -> dict:
    rng = random.Random(seed)
    today = date(2024, 9, 30)
    orders, balance_lines, planning, monthly_rows, transfers = [], [], [], [], []

    for i in range(n_orders):
        buyer = rng.choice(BUYERS)
        order_no = f"ORD-{24000 + i}"
        budget = today - timedelta(days=rng.randint(10, 200))
        orders.append(
            {
                "Buyer": buyer,
                "OrderNo": order_no,
                "BudgetDate": budget.strftime("%d-%b-%Y"),
                "ShipEndDate": (budget + timedelta(days=rng.randint(45, 90))).strftime("%d-%b-%Y"),
            }
        )
        book_total = 0.0
        for color in rng.sample(COLORS, rng.randint(1, 3)):
            for fab in rng.sample(FABRICS, rng.randint(1, 3)):
                book = round(rng.uniform(200, 6000), 1)
                book_total += book
                # the MIS returns the same fabric in several date windows
                for share in (0.6, 0.4):
                    balance_lines.append(
                        {"Buyer": buyer, "OrderNo": order_no, "Color": color, "FabType": fab,
                         "BookQty": str(round(book * share, 1)), "DlvQty": str(round(book * share * rng.uniform(0, 1), 1))}
                    )
        dlv_balance = round(book_total * rng.uniform(0.1, 0.9), 1)
        planning.append({"Buyer": buyer, "OrderNo": order_no, "BookQty": book_total,
                         "DlvQty": dlv_balance, "YarnQty": round(dlv_balance * rng.uniform(0.5, 1.3), 1)})
        if rng.random() < 0.3:
            monthly_rows.append([buyer, order_no, round(rng.uniform(50, 400), 1), round(rng.uniform(0, 6), 2)])
        if rng.random() < 0.2:
            transfers.append({"OrderFrom": f"ORD-{23000 + i}", "OrderTo": order_no, "BalQty": round(rng.uniform(20, 300), 1)})

    process_loss = [[
        {"Buyer": o["Buyer"], "OrderNo": o["OrderNo"], "FabType": rng.choice(FABRICS),
         "GreyQty": (g := round(rng.uniform(500, 5000), 1)), "FinishQty": round(g * rng.uniform(0.86, 0.99), 1)}
    ] for o in orders]

    return {
        "orders": orders,
        "order_balance": balance_lines,
        "planning": planning,
        "monthly_report": {"lHead": ["BuyerName", "OrderNo", "GreyQty", "processLoss"], "lDetail": monthly_rows},
        "transfers": transfers,
        "process_loss": process_loss,
        "merchandisers": MERCHANDISERS,
        "today": today,
    }
