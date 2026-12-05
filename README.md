# Knitting MIS → Excel Reporting Automation

[![tests](https://github.com/kamrul12063/mis-reporting-automation/actions/workflows/tests.yml/badge.svg)](https://github.com/kamrul12063/mis-reporting-automation/actions/workflows/tests.yml) ![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white) ![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

Python tool that replaced manual copy-paste reporting in a circular-knitting
factory (2021–present). It pulls order, planning, production and transfer data
from the factory's web-based MIS and produces the daily planning workbooks
used by management and merchandising teams.

> **Data notice:** no URLs, credentials, buyer names or real order numbers
> are in this repository. `--demo` runs the full pipeline on synthetic data.
> [`examples/`](examples) holds one real knitting-balance output from 2024 with
> buyers, merchandisers and order numbers replaced (quantities and dates are real).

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
| **Delivery Slots** | Open knitting balance per shipment month and slot: **1–10, 11–20, 21–end** of the month (kg and number of orders). Orders whose ship date has passed go on a separate *Late* row |

### Delivery slot plan

Planning needs to know *when* the open fabric must be ready, not only how much.
Each order gets a slot from its shipment date (the rule planners used in
Excel: `=IF(DAY(D2)<11,"1 TO 10",IF(DAY(D2)<21,"11 TO 20","21 TO 30"))`), and the
report shows where the load piles up.

On the anonymised 2024 file (887 orders, 25 buyers), as seen on 1 March 2024:

| Ship month | 1–10 kg | 11–20 kg | 21–end kg | Total kg | Orders |
|---|---:|---:|---:|---:|---:|
| 2024-03 | 18,804 | 99,284 | 77,833 | 195,921 | 54 |
| 2024-04 | 15,339 | 6,812 | 5,407 | 27,558 | 26 |
| 2024-05 | 17,054 | 39,530 | 30,203 | 86,787 | 42 |
| 2024-06 | 17,040 | 20,032 | 51,529 | 88,601 | 56 |
| 2024-07 | 12,359 | 26,739 | 21,942 | 61,040 | 56 |
| 2024-08 | 23,433 | 85,058 | 111,376 | 219,867 | 155 |
| 2024-09 | 210,122 | 294,436 | 239,850 | 744,408 | 386 |
| 2024-10 | 194,892 | 67,795 | 55,529 | 318,216 | 105 |

September stands out: 744 t in 386 orders, 210 t of it due in the first ten
days. That is the kind of peak planning has to start knitting for months ahead.

```bash
cd src
python -m mis_reports delivery-slots --balance-csv ../examples/knitting_balance_2024_anonymised.csv --today 2024-03-01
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
  transforms.py    business rules incl. delivery slots (pure functions, tested)
  excel_export.py  formatted Excel output
  demo_data.py     synthetic data generator
  cli.py           command line
tests/             pytest unit tests
examples/          one real knitting-balance output, anonymised
```

## Impact

- Daily planning report: **3+ hours of manual work per day → a few minutes per run**
- One consistent definition of "knitting balance" used by planning, merchandising and management
- Output fed the Power BI dashboards in [manufacturing-kpi-analytics](https://github.com/kamrul12063/manufacturing-kpi-analytics)
