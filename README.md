# Knitting MIS → Excel Reporting Automation

[![tests](https://github.com/kamrul12063/mis-reporting-automation/actions/workflows/tests.yml/badge.svg)](https://github.com/kamrul12063/mis-reporting-automation/actions/workflows/tests.yml) ![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white) ![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

Python tool that replaced manual copy-paste reporting in a circular-knitting
factory (2021–present). It pulls order, planning, production and transfer data
from the factory's web-based MIS and produces the daily planning workbooks
used by management and merchandising teams.

> **Data notice:** this public version contains **no company data**. Buyer
> names, order numbers, URLs and credentials were removed. `--demo` runs the
> full pipeline on synthetic data with the same structure as the real system.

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
  transforms.py    business rules (pure functions, tested)
  excel_export.py  formatted Excel output
  demo_data.py     synthetic data generator
  cli.py           command line
tests/             pytest unit tests
```

## Impact

- Daily planning report: **3+ hours of manual work per day → a few minutes per run**
- One consistent definition of "knitting balance" used by planning, merchandising and management
- Output fed the Power BI dashboards in [manufacturing-kpi-analytics](https://github.com/kamrul12063/manufacturing-kpi-analytics)
