"""All the numbers on the dashboard. Money is Decimal, rounded half-up to sen."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .data import OPEN_STAGES, STAGES, Book, Invoice, Lead, Project

CENT = Decimal("0.01")
HOURS_WARNING = Decimal("0.80")  # warn when 80% of the quoted hours are used


def rm(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money(value: Decimal) -> str:
    """RM 6,100 for whole ringgit, RM 6,100.50 otherwise (sen are never hidden)."""
    value = rm(value)
    return f"RM {value:,.0f}" if value == value.to_integral_value() else f"RM {value:,.2f}"


# ---------- leads ----------

@dataclass
class FollowUp:
    lead: Lead
    state: str  # "overdue", "today", "upcoming", "no next step"
    days: int   # days late (overdue), 0 (today), days left (upcoming)


def follow_ups(book: Book, today: date, horizon_days: int = 7) -> list[FollowUp]:
    """Open leads that need a message: late first, then today, then the next `horizon_days`."""
    out: list[FollowUp] = []
    for lead in book.leads:
        if lead.stage not in OPEN_STAGES:
            continue
        if lead.next_follow_up is None:
            out.append(FollowUp(lead, "no next step", 0))
            continue
        gap = (lead.next_follow_up - today).days
        if gap < 0:
            out.append(FollowUp(lead, "overdue", -gap))
        elif gap == 0:
            out.append(FollowUp(lead, "today", 0))
        elif gap <= horizon_days:
            out.append(FollowUp(lead, "upcoming", gap))
    order = {"overdue": 0, "today": 1, "no next step": 2, "upcoming": 3}
    out.sort(key=lambda f: (order[f.state], -f.days if f.state == "overdue" else f.days, f.lead.id))
    return out


@dataclass
class StageRow:
    stage: str
    count: int
    value: Decimal
    chance: Decimal
    weighted: Decimal


def pipeline(book: Book) -> list[StageRow]:
    rows = []
    for stage, chance in STAGES.items():
        leads = [lead for lead in book.leads if lead.stage == stage]
        value = sum((lead.value for lead in leads), Decimal(0))
        rows.append(StageRow(stage, len(leads), rm(value), chance, rm(value * chance)))
    return rows


def open_pipeline(book: Book) -> tuple[Decimal, Decimal]:
    """(open value, weighted open value) over the open stages only."""
    rows = [r for r in pipeline(book) if r.stage in OPEN_STAGES]
    return rm(sum((r.value for r in rows), Decimal(0))), rm(sum((r.weighted for r in rows), Decimal(0)))


def win_rate(book: Book) -> Decimal | None:
    """Won / (won + lost) as a percent; None when nothing is closed yet."""
    won = sum(1 for lead in book.leads if lead.stage == "won")
    lost = sum(1 for lead in book.leads if lead.stage == "lost")
    if won + lost == 0:
        return None
    return rm(Decimal(won * 100) / Decimal(won + lost))


# ---------- money ----------

@dataclass
class InvoiceRow:
    invoice: Invoice
    client: str
    paid: Decimal
    balance: Decimal
    status: str      # "paid", "part-paid", "unpaid", plus " overdue" when late
    days_late: int


def invoice_rows(book: Book, today: date) -> list[InvoiceRow]:
    clients = {p.id: p.client for p in book.projects}
    paid: dict[str, Decimal] = defaultdict(Decimal)
    for pay in book.payments:
        if pay.day <= today:
            paid[pay.invoice_id] += pay.amount
    rows = []
    for inv in book.invoices:
        got = paid[inv.id]
        balance = inv.amount - got
        if balance == 0:
            status = "paid"
        elif got > 0:
            status = "part-paid"
        else:
            status = "unpaid"
        late = (today - inv.due).days if balance > 0 and today > inv.due else 0
        if late:
            status += " overdue"
        rows.append(InvoiceRow(inv, clients.get(inv.project_id, "?"), rm(got), rm(balance), status, late))
    return rows


@dataclass
class MoneySummary:
    billed: Decimal
    received: Decimal
    outstanding: Decimal
    overdue: Decimal
    ageing: dict[str, Decimal]  # overdue balance by days late


AGE_BUCKETS = (("1-30 days", 1, 30), ("31-60 days", 31, 60), ("61+ days", 61, 10**6))


def money_summary(book: Book, today: date) -> MoneySummary:
    rows = invoice_rows(book, today)
    ageing = {name: Decimal(0) for name, _, _ in AGE_BUCKETS}
    for r in rows:
        for name, low, high in AGE_BUCKETS:
            if r.days_late and low <= r.days_late <= high:
                ageing[name] += r.balance
    return MoneySummary(
        billed=rm(sum((r.invoice.amount for r in rows), Decimal(0))),
        received=rm(sum((r.paid for r in rows), Decimal(0))),
        outstanding=rm(sum((r.balance for r in rows), Decimal(0))),
        overdue=rm(sum((r.balance for r in rows if r.days_late), Decimal(0))),
        ageing={k: rm(v) for k, v in ageing.items()},
    )


def monthly_income(book: Book, today: date) -> dict[str, Decimal]:
    """Cash received per month (YYYY-MM), oldest first."""
    months: dict[str, Decimal] = defaultdict(Decimal)
    for pay in book.payments:
        if pay.day <= today:
            months[pay.day.strftime("%Y-%m")] += pay.amount
    return {k: rm(months[k]) for k in sorted(months)}


# ---------- projects ----------

@dataclass
class ProjectRow:
    project: Project
    hours: Decimal
    used_pct: Decimal
    rate: Decimal | None  # budget / hours logged, MYR per hour
    flags: list[str]


def project_rows(book: Book, today: date) -> list[ProjectRow]:
    hours: dict[str, Decimal] = defaultdict(Decimal)
    for t in book.time_log:
        if t.day <= today:
            hours[t.project_id] += t.hours
    rows = []
    for p in book.projects:
        h = hours[p.id]
        used = rm(h * 100 / p.quoted_hours) if p.quoted_hours else Decimal(0)
        rate = rm(p.budget / h) if h else None
        flags = []
        if p.status == "active":
            if h > p.quoted_hours:
                flags.append("over quoted hours")
            elif h >= p.quoted_hours * HOURS_WARNING:
                flags.append("80%+ hours used")
            if today > p.due:
                flags.append(f"{(today - p.due).days} days past due date")
        rows.append(ProjectRow(p, h, used, rate, flags))
    return rows


# ---------- the "today" list ----------

def today_actions(book: Book, today: date) -> list[str]:
    """Plain-text to-do list for the day, built only from the numbers above."""
    actions = []
    for f in follow_ups(book, today):
        lead = f.lead
        if f.state == "overdue":
            actions.append(f"Follow up {lead.contact} at {lead.business} ({f.days} days late, RM {lead.value} {lead.stage})")
        elif f.state == "today":
            actions.append(f"Follow up {lead.contact} at {lead.business} (due today, RM {lead.value} {lead.stage})")
        elif f.state == "no next step":
            actions.append(f"Set a follow-up date for {lead.contact} at {lead.business} ({lead.stage})")
    for r in invoice_rows(book, today):
        if r.days_late:
            actions.append(f"Chase invoice {r.invoice.id} from {r.client}: RM {r.balance} is {r.days_late} days late")
    for r in project_rows(book, today):
        for flag in r.flags:
            actions.append(f"Project {r.project.id} {r.project.title} ({r.project.client}): {flag}")
    return actions
