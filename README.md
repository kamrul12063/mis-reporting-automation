# Knitting MIS → Excel Reporting Automation

[![tests](https://github.com/kamrul12063/mis-reporting-automation/actions/workflows/tests.yml/badge.svg)](https://github.com/kamrul12063/mis-reporting-automation/actions/workflows/tests.yml) ![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white) ![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

Python tool that replaced manual copy-paste reporting in a circular-knitting
factory. It pulls order, planning, production and transfer data
from the factory's web-based MIS and produces the daily planning workbooks
used by management and merchandising teams.

> **Data notice:** no URLs, credentials, buyer names or real order numbers
> are in this repository. `--demo` runs the full pipeline on synthetic data.
> [`examples/`](examples) holds two real outputs (knitting balance and order
> fabric balance) with buyers, merchandisers, order numbers and colours
> replaced, and all dates moved by a fixed number of years. Quantities, fabric
> types and days of the month are unchanged, so every result is the same.

![Generated Knitting Balance sheet](docs/demo.png)

## Business problem

The MIS (ASP.NET web app) showed reports only page by page and per buyer. To
answer *"how much fabric is still to be knitted per order?"* planners had to
export 4 different reports for 30+ buyers and combine them in Excel by hand
— roughly 2–3 hours every day, with frequent mistakes.

## What the tool does

| Report | Logic |
|---|---|
| **Knitting Balance** | `DeliveryBalance − (FinishAdjust + TransferBalance)`; finished orders (process loss < 3 %) are subtracted; yarn balance capped at knitting balance; merchandiser assigned per buyer |
| **Order Fabric Balance** | Sums the same fabric across date windows, then puts *body* fabric (largest booking) and 2 secondary fabrics side by side per order & colour |
| **Process Loss** | Flattens nested MIS JSON, computes `(Grey − Finish) / Grey` per order |
| **Secondary Need** | Rib / collar fabric that is missing for the body fabric already sent to dyeing, and how much body fabric is blocked because of it. Per order colour and per buyer |
| **Delivery Slots** | Open knitting balance per shipment month and slot: **1–10, 11–20, 21–end** of the month (kg and number of orders). Orders whose ship date has passed go on a separate *Late* row |

### Delivery slot plan

Planning needs to know *when* the open fabric must be ready, not only how much.
Each order gets a slot from its shipment date (the rule planners used in
Excel: `=IF(DAY(D2)<11,"1 TO 10",IF(DAY(D2)<21,"11 TO 20","21 TO 30"))`), and the
report shows where the load piles up.

On the anonymised file (887 orders, 25 buyers; dates moved, see above), as seen on 1 March 2030:

| Ship month | 1–10 kg | 11–20 kg | 21–end kg | Total kg | Orders |
|---|---:|---:|---:|---:|---:|
| 2030-03 | 18,804 | 99,284 | 77,833 | 195,921 | 54 |
| 2030-04 | 15,339 | 6,812 | 5,407 | 27,558 | 26 |
| 2030-05 | 17,054 | 39,530 | 30,203 | 86,787 | 42 |
| 2030-06 | 17,040 | 20,032 | 51,529 | 88,601 | 56 |
| 2030-07 | 12,359 | 26,739 | 21,942 | 61,040 | 56 |
| 2030-08 | 23,433 | 85,058 | 111,376 | 219,867 | 155 |
| 2030-09 | 210,122 | 294,436 | 239,850 | 744,408 | 386 |
| 2030-10 | 194,892 | 67,795 | 55,529 | 318,216 | 105 |

September stands out: 744 t in 386 orders, 210 t of it due in the first ten
days. That is the kind of peak planning has to start knitting for months ahead.

```bash
cd src
python -m mis_reports delivery-slots --balance-csv ../examples/knitting_balance_anonymised.csv --today 2030-03-01
```

### Secondary fabric needed for dyeing batches

A dyeing batch needs the body fabric **and** its rib or collar in the booked
ratio. Take a 10 t order with 5 % rib: if knitting sends 8 t of body but only
100 kg of rib, dyeing needs 400 kg of rib and cannot start the batch. The body
fabric waits in the dyeing store, takes space that other orders need, and when
the ship date gets close the garments sometimes have to go **by air**.

For every secondary fabric of an order colour:

```
ratio          = secondary booked / body booked
rib needed     = body delivered × ratio
rib short      = rib needed − rib delivered        (shown when ≥ 1 kg)
body waiting   = rib short / ratio                 (body kg that cannot be batched)
```

It is the same check planners did in Excel with conditional formatting
(`=$H5*$J5>$N5`), but now for every order and buyer at once, with the
missing kg and the blocked body kg worked out.

On one anonymised snapshot (618 order colours,
351 orders, 15 buyers, 413 t of body fabric delivered):

| | |
|---|---:|
| Order colours with rib / collar short | **157** (in 116 orders) |
| Rib / collar missing | **18.3 t** |
| Body fabric that cannot be batched because of it | **135 t** (33 % of the body delivered) |
| Two biggest buyers | 11 t of the missing rib and 80 t of the blocked body |

18 t of rib is holding back 135 t of body fabric. Knitting the missing rib
first frees about seven times its own weight in dyeing-store space.

```bash
cd src
python -m mis_reports secondary-need --fabric-csv ../examples/order_fabric_anonymised.csv
```

Technical points:

- Session-based login to the MIS; JSON endpoints called directly (`requests`)
- Long periods split into 90-day windows because the MIS timed out on large ranges
- Retries with back-off, timeouts, safe numeric parsing of messy fields
- Styled Excel output (header, filters, frozen pane, number formats) via `openpyxl`
- Credentials only via environment variables / prompt — never in code
- Business logic kept in pure functions → unit tested without network

## Run it

```bash
pip install -r requirements.txt
cd src
python -m mis_reports all --demo --out ../output/reports.xlsx
cd .. && python -m pytest
```

Live mode (inside the company network): copy `.env.example` to `.env`, set
the values and run `python -m mis_reports knitting-balance --from 2024-01-01`.

## Structure

```
src/mis_reports/
  client.py        HTTP session, login, retries, date windows
  transforms.py    business rules: balances, delivery slots, secondary need (pure functions, tested)
  excel_export.py  formatted Excel output
  demo_data.py     synthetic data generator
  cli.py           command line
tests/             pytest unit tests
examples/          real knitting-balance and order-fabric outputs, anonymised
```

## Impact

- Daily planning report: **3+ hours of manual work per day → a few minutes per run**
- Missing rib / collar found per order before the body fabric piles up in the dyeing store
- One consistent definition of "knitting balance" used by planning, merchandising and management
- Output fed the Power BI dashboards in [manufacturing-kpi-analytics](https://github.com/kamrul12063/manufacturing-kpi-analytics)
