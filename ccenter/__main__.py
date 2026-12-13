"""Command line: python -m ccenter today|report [--data DIR] [--today YYYY-MM-DD]"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .data import DataError, load_book
from .metrics import (
    follow_ups,
    invoice_rows,
    money_summary,
    monthly_income,
    open_pipeline,
    pipeline,
    project_rows,
    today_actions,
    win_rate,
)


def build_report(book, today: date) -> str:
    lines = [f"# Freelance Command Center - {today.isoformat()}", "", "## Today", ""]
    actions = today_actions(book, today)
    lines += [f"- [ ] {a}" for a in actions] or ["- Nothing to chase today."]

    value, weighted = open_pipeline(book)
    rate = win_rate(book)
    lines += ["", "## Pipeline", "",
              f"Open value RM {value}, weighted RM {weighted}, win rate {rate if rate is not None else '-'}%", "",
              "| Stage | Leads | Value (RM) | Chance | Weighted (RM) |", "|---|---:|---:|---:|---:|"]
    for r in pipeline(book):
        lines.append(f"| {r.stage} | {r.count} | {r.value} | {int(r.chance * 100)}% | {r.weighted} |")

    lines += ["", "## Follow-ups", "", "| Lead | Business | State | Days |", "|---|---|---|---:|"]
    for f in follow_ups(book, today):
        lines.append(f"| {f.lead.id} | {f.lead.business} | {f.state} | {f.days} |")

    m = money_summary(book, today)
    lines += ["", "## Money", "",
              f"Billed RM {m.billed}, received RM {m.received}, outstanding RM {m.outstanding}, overdue RM {m.overdue}", "",
              "| Invoice | Client | Amount | Paid | Balance | Status |", "|---|---|---:|---:|---:|---|"]
    for r in invoice_rows(book, today):
        status = f"{r.status} ({r.days_late} days)" if r.days_late else r.status
        lines.append(f"| {r.invoice.id} | {r.client} | {r.invoice.amount} | {r.paid} | {r.balance} | {status} |")
    lines += ["", "Income by month: " + ", ".join(f"{k} RM {v}" for k, v in monthly_income(book, today).items())]

    lines += ["", "## Projects", "", "| Project | Client | Hours | Used | RM/hour | Flags |", "|---|---|---:|---:|---:|---|"]
    for r in project_rows(book, today):
        lines.append(f"| {r.project.id} {r.project.title} | {r.project.client} | {r.hours}/{r.project.quoted_hours} "
                     f"| {r.used_pct}% | {r.rate if r.rate is not None else '-'} | {', '.join(r.flags) or '-'} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ccenter", description=__doc__)
    ap.add_argument("command", choices=["today", "report", "check"])
    ap.add_argument("--data", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--today", default=None, help="YYYY-MM-DD (default: real date)")
    ap.add_argument("--out", default=None, help="file for the report (default: print)")
    args = ap.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()

    try:
        book = load_book(args.data)
    except DataError as err:
        print(f"DATA CHECK FAILED ({len(err.problems)} problems). No numbers shown.", file=sys.stderr)
        for p in err.problems:
            print(f"  - {p}", file=sys.stderr)
        return 2

    if args.command == "check":
        print(f"Data OK: {len(book.leads)} leads, {len(book.projects)} projects, "
              f"{len(book.time_log)} time entries, {len(book.invoices)} invoices, {len(book.payments)} payments")
    elif args.command == "today":
        actions = today_actions(book, today)
        print(f"To do on {today.isoformat()} ({len(actions)}):")
        for a in actions:
            print(f"  [ ] {a}")
    else:
        text = build_report(book, today)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"Report written to {args.out}")
        else:
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
