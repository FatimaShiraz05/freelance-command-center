"""Load the five CSV files and check them before any number is computed.

Every check here is plain code. If a check fails, the numbers are not shown.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

STAGES = {
    # stage -> chance of winning, used for the weighted pipeline
    "new": Decimal("0.10"),
    "contacted": Decimal("0.25"),
    "proposal": Decimal("0.50"),
    "negotiation": Decimal("0.75"),
    "won": Decimal("1"),
    "lost": Decimal("0"),
}
OPEN_STAGES = ("new", "contacted", "proposal", "negotiation")
PROJECT_STATUSES = {"active", "done", "paused"}

FILES = {
    "leads": ["id", "contact", "business", "source", "stage", "value_myr", "last_contact", "next_follow_up"],
    "projects": ["id", "client", "title", "budget_myr", "quoted_hours", "status", "start", "due"],
    "time_log": ["project_id", "date", "hours", "note"],
    "invoices": ["id", "project_id", "issued", "due", "amount_myr"],
    "payments": ["invoice_id", "date", "amount_myr"],
}


@dataclass
class Lead:
    id: str
    contact: str
    business: str
    source: str
    stage: str
    value: Decimal
    last_contact: date | None
    next_follow_up: date | None


@dataclass
class Project:
    id: str
    client: str
    title: str
    budget: Decimal
    quoted_hours: Decimal
    status: str
    start: date
    due: date


@dataclass
class TimeEntry:
    project_id: str
    day: date
    hours: Decimal
    note: str


@dataclass
class Invoice:
    id: str
    project_id: str
    issued: date
    due: date
    amount: Decimal


@dataclass
class Payment:
    invoice_id: str
    day: date
    amount: Decimal


@dataclass
class Book:
    leads: list[Lead] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    time_log: list[TimeEntry] = field(default_factory=list)
    invoices: list[Invoice] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)


class DataError(Exception):
    """Raised when the CSV files fail the checks. `.problems` lists every problem."""

    def __init__(self, problems: list[str]):
        super().__init__(f"{len(problems)} data problem(s):\n- " + "\n- ".join(problems))
        self.problems = problems


class _Checker:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def add(self, where: str, msg: str) -> None:
        self.problems.append(f"{where}: {msg}")

    def money(self, where: str, raw: str) -> Decimal:
        try:
            value = Decimal(raw.strip())
        except (InvalidOperation, AttributeError):
            self.add(where, f"'{raw}' is not a number")
            return Decimal(0)
        if not value.is_finite():
            self.add(where, f"'{raw}' is not a number")
            return Decimal(0)
        if value < 0:
            self.add(where, f"amount {raw} is negative")
        if value.as_tuple().exponent < -2:
            self.add(where, f"amount {raw} has more than 2 decimals")
        return value

    def number(self, where: str, raw: str, low: Decimal, high: Decimal) -> Decimal:
        try:
            value = Decimal(raw.strip())
        except (InvalidOperation, AttributeError):
            self.add(where, f"'{raw}' is not a number")
            return Decimal(0)
        if not value.is_finite() or not (low < value <= high):
            self.add(where, f"{raw} must be more than {low} and at most {high}")
        return value

    def day(self, where: str, raw: str, required: bool = True) -> date | None:
        raw = (raw or "").strip()
        if not raw:
            if required:
                self.add(where, "date is missing")
            return None
        try:
            return date.fromisoformat(raw)
        except ValueError:
            self.add(where, f"'{raw}' is not a YYYY-MM-DD date")
            return None


def _read(folder: Path, name: str, chk: _Checker) -> list[dict[str, str]]:
    path = folder / f"{name}.csv"
    if not path.exists():
        chk.add(f"{name}.csv", "file is missing")
        return []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in FILES[name] if c not in (reader.fieldnames or [])]
        if missing:
            chk.add(f"{name}.csv", f"missing columns {missing}")
            return []
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


def _unique(rows: list[dict[str, str]], name: str, chk: _Checker) -> None:
    seen: set[str] = set()
    for i, row in enumerate(rows, start=2):
        rid = row["id"]
        if not rid:
            chk.add(f"{name}.csv line {i}", "id is empty")
        elif rid in seen:
            chk.add(f"{name}.csv line {i}", f"id {rid} is used twice")
        seen.add(rid)


def load_book(folder: str | Path) -> Book:
    """Read and check all files. Raises DataError listing every problem found."""
    folder = Path(folder)
    chk = _Checker()
    raw = {name: _read(folder, name, chk) for name in FILES}
    for name in ("leads", "projects", "invoices"):
        _unique(raw[name], name, chk)

    book = Book()
    for i, r in enumerate(raw["leads"], start=2):
        w = f"leads.csv line {i} ({r['id']})"
        stage = r["stage"].lower()
        if stage not in STAGES:
            chk.add(w, f"unknown stage '{r['stage']}' (use one of {', '.join(STAGES)})")
        lead = Lead(
            r["id"], r["contact"], r["business"], r["source"], stage,
            chk.money(w, r["value_myr"]),
            chk.day(w, r["last_contact"], required=False),
            chk.day(w, r["next_follow_up"], required=False),
        )
        if lead.last_contact and lead.next_follow_up and lead.next_follow_up < lead.last_contact:
            chk.add(w, "next follow-up is before the last contact")
        book.leads.append(lead)

    for i, r in enumerate(raw["projects"], start=2):
        w = f"projects.csv line {i} ({r['id']})"
        status = r["status"].lower()
        if status not in PROJECT_STATUSES:
            chk.add(w, f"unknown status '{r['status']}'")
        p = Project(
            r["id"], r["client"], r["title"],
            chk.money(w, r["budget_myr"]),
            chk.number(w, r["quoted_hours"], Decimal(0), Decimal(10000)),
            status,
            chk.day(w, r["start"]) or date.min,
            chk.day(w, r["due"]) or date.min,
        )
        if p.start != date.min and p.due != date.min and p.due < p.start:
            chk.add(w, "due date is before start date")
        book.projects.append(p)
    project_ids = {p.id for p in book.projects}

    for i, r in enumerate(raw["time_log"], start=2):
        w = f"time_log.csv line {i}"
        if r["project_id"] not in project_ids:
            chk.add(w, f"project {r['project_id']} does not exist")
        book.time_log.append(TimeEntry(
            r["project_id"], chk.day(w, r["date"]) or date.min,
            chk.number(w, r["hours"], Decimal(0), Decimal(24)), r["note"],
        ))

    for i, r in enumerate(raw["invoices"], start=2):
        w = f"invoices.csv line {i} ({r['id']})"
        if r["project_id"] not in project_ids:
            chk.add(w, f"project {r['project_id']} does not exist")
        inv = Invoice(
            r["id"], r["project_id"],
            chk.day(w, r["issued"]) or date.min,
            chk.day(w, r["due"]) or date.min,
            chk.money(w, r["amount_myr"]),
        )
        if inv.issued != date.min and inv.due != date.min and inv.due < inv.issued:
            chk.add(w, "due date is before issue date")
        book.invoices.append(inv)
    invoices = {inv.id: inv for inv in book.invoices}

    paid: dict[str, Decimal] = {}
    for i, r in enumerate(raw["payments"], start=2):
        w = f"payments.csv line {i}"
        pay = Payment(r["invoice_id"], chk.day(w, r["date"]) or date.min, chk.money(w, r["amount_myr"]))
        inv = invoices.get(pay.invoice_id)
        if inv is None:
            chk.add(w, f"invoice {pay.invoice_id} does not exist")
        elif pay.day != date.min and inv.issued != date.min and pay.day < inv.issued:
            chk.add(w, f"payment date is before invoice {inv.id} was issued")
        paid[pay.invoice_id] = paid.get(pay.invoice_id, Decimal(0)) + pay.amount
        book.payments.append(pay)
    for inv_id, total in paid.items():
        inv = invoices.get(inv_id)
        if inv is not None and total > inv.amount:
            chk.add("payments.csv", f"invoice {inv_id} is paid {total} but only {inv.amount} was billed")

    if chk.problems:
        raise DataError(chk.problems)
    return book
