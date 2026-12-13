# Freelance Command Center

[![tests](https://github.com/FatimaShiraz05/freelance-command-center/actions/workflows/tests.yml/badge.svg)](https://github.com/FatimaShiraz05/freelance-command-center/actions/workflows/tests.yml)

One dashboard for a small freelance business: **who to follow up today, which invoices are late, and which projects are eating more hours than quoted.**
It reads five plain CSV files (easy to keep in Excel or Google Sheets), checks them, and only then shows numbers.

**Live demo:** https://freelance-command-center.streamlit.app

![Dashboard](docs/dashboard.png)

> All leads, clients and amounts in `data/` are **fictional demo data**, set around 14 Dec 2026.

## What it does

| Area | What you get |
|---|---|
| **Today** | A to-do list: late follow-ups, follow-ups due today, open leads with no next step, late invoices, projects at risk |
| **Leads** | Follow-ups (late / today / next 7 days), pipeline by stage, weighted pipeline (value x chance of winning), win rate |
| **Money** | Billed, received, outstanding, overdue; per-invoice status (paid / part-paid / unpaid / overdue); overdue ageing (1-30, 31-60, 61+ days); cash by month |
| **Projects** | Hours logged vs quoted, % used, real RM per hour, flags for 80%+ hours, over hours, past due date |
| **Report** | The same numbers as a Markdown report you can download or send to yourself |

## Checks before any number is shown

The app refuses to show numbers if the data has problems, and lists every problem:

- missing files or columns, empty or repeated ids
- unknown lead stage or project status
- amounts that are not numbers, negative, or have more than 2 decimals
- dates that are not `YYYY-MM-DD`, due dates before start/issue dates, follow-up before last contact
- time entries of 0 or more than 24 hours
- invoices, payments or time entries pointing to a project/invoice that does not exist
- payments dated before the invoice, or **more paid than billed**

Money uses `Decimal` and rounds half-up to the sen (no floating-point surprises).

## Run it

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Command line (no browser needed):

```powershell
python -m ccenter check                          # check the data only
python -m ccenter today --today 2026-12-14       # today's to-do list
python -m ccenter report --today 2026-12-14 --out report.md
```

To use your own data, upload all five CSV files in the sidebar, or point the app to a folder with `CCENTER_DATA=C:\path\to\folder`.

## The CSV files

| File | Columns |
|---|---|
| `leads.csv` | id, contact, business, source, stage (`new`, `contacted`, `proposal`, `negotiation`, `won`, `lost`), value_myr, last_contact, next_follow_up |
| `projects.csv` | id, client, title, budget_myr, quoted_hours, status (`active`, `done`, `paused`), start, due |
| `time_log.csv` | project_id, date, hours, note |
| `invoices.csv` | id, project_id, issued, due, amount_myr |
| `payments.csv` | invoice_id, date, amount_myr |

Chance of winning per stage: new 10%, contacted 25%, proposal 50%, negotiation 75%.

## Tests

```powershell
pip install pytest
python -m pytest -v
```

26 tests. The expected numbers were worked out by hand from the demo data (for example: open pipeline RM 6,100, weighted RM 3,235, outstanding RM 1,200, overdue RM 750).
The app tests run the real Streamlit page headless, including a broken data file where the page must show the problem and no numbers.
GitHub Actions runs ruff and the tests on Python 3.11, 3.12 and 3.13.

Sample output: [docs/sample-report.md](docs/sample-report.md)

## Project layout

```
ccenter/data.py      load + check the CSV files
ccenter/metrics.py   every number (follow-ups, pipeline, invoices, projects, today list)
ccenter/__main__.py  command line + Markdown report
app.py               Streamlit dashboard (shows metrics, computes nothing itself)
data/                fictional demo data
tests/               unit tests + headless app tests
```

Built by Fatima Shiraz.
