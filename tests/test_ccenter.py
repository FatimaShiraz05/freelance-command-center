"""Expected numbers below were worked out by hand from data/*.csv (today = 2026-12-14)."""

import shutil
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from ccenter.__main__ import build_report, main
from ccenter.data import DataError, load_book
from ccenter.metrics import (
    follow_ups,
    invoice_rows,
    money,
    money_summary,
    monthly_income,
    open_pipeline,
    pipeline,
    project_rows,
    rm,
    today_actions,
    win_rate,
)

DATA = Path(__file__).resolve().parent.parent / "data"
TODAY = date(2026, 12, 14)


@pytest.fixture(scope="module")
def book():
    return load_book(DATA)


# ---------- leads ----------

def test_follow_up_order_and_days(book):
    got = [(f.lead.id, f.state, f.days) for f in follow_ups(book, TODAY)]
    assert got == [
        ("L07", "overdue", 9),       # due 5 Dec
        ("L01", "overdue", 2),       # due 12 Dec
        ("L02", "today", 0),
        ("L04", "no next step", 0),
        ("L03", "upcoming", 2),      # due 16 Dec
    ]


def test_closed_leads_never_need_follow_up(book):
    ids = {f.lead.id for f in follow_ups(book, TODAY, horizon_days=365)}
    assert "L05" not in ids and "L06" not in ids


def test_upcoming_outside_horizon_is_hidden(book):
    ids = {f.lead.id for f in follow_ups(book, TODAY, horizon_days=1)}
    assert "L03" not in ids


def test_pipeline_weighted(book):
    rows = {r.stage: r for r in pipeline(book)}
    assert rows["proposal"].count == 2 and rows["proposal"].value == D("2200.00")
    assert rows["proposal"].weighted == D("1100.00")
    assert rows["negotiation"].weighted == D("1875.00")  # 2500 x 75%
    assert rows["contacted"].weighted == D("200.00")     # 800 x 25%
    assert rows["new"].weighted == D("60.00")            # 600 x 10%
    # 1200+800+2500+600+1000 = 6100 ; 600+200+1875+60+500 = 3235
    assert open_pipeline(book) == (D("6100.00"), D("3235.00"))


def test_win_rate(book):
    assert win_rate(book) == D("50.00")  # 1 won, 1 lost


# ---------- money ----------

def test_invoice_status(book):
    rows = {r.invoice.id: r for r in invoice_rows(book, TODAY)}
    assert (rows["I01"].status, rows["I01"].balance) == ("paid", D("0.00"))
    assert (rows["I02"].status, rows["I02"].balance, rows["I02"].days_late) == ("part-paid overdue", D("300.00"), 10)
    assert rows["I03"].status == "paid"
    assert (rows["I04"].status, rows["I04"].days_late) == ("unpaid overdue", 5)
    assert (rows["I05"].status, rows["I05"].days_late) == ("unpaid", 0)  # due 24 Dec
    assert rows["I04"].client == "Glow Skin Studio"


def test_money_summary(book):
    m = money_summary(book, TODAY)
    assert m.billed == D("2650.00")      # 400+600+750+450+450
    assert m.received == D("1450.00")    # 400+300+750
    assert m.outstanding == D("1200.00")
    assert m.overdue == D("750.00")      # I02 300 + I04 450
    assert m.ageing == {"1-30 days": D("750.00"), "31-60 days": D("0.00"), "61+ days": D("0.00")}
    assert m.billed == m.received + m.outstanding


def test_ageing_moves_with_time(book):
    m = money_summary(book, date(2027, 1, 20))
    # I02 47 days late (300), I04 42 days (450), I05 27 days (450)
    assert m.ageing == {"1-30 days": D("450.00"), "31-60 days": D("750.00"), "61+ days": D("0.00")}


def test_monthly_income(book):
    assert monthly_income(book, TODAY) == {"2026-11": D("700.00"), "2026-12": D("750.00")}


def test_future_payments_not_counted(book):
    # On 1 Dec, the 3 Dec payment of I03 has not happened yet.
    assert monthly_income(book, date(2026, 12, 1)) == {"2026-11": D("700.00")}


# ---------- projects ----------

def test_project_hours_rate_and_flags(book):
    rows = {r.project.id: r for r in project_rows(book, TODAY)}
    assert (rows["P01"].hours, rows["P01"].used_pct, rows["P01"].rate) == (D(18), D("90.00"), D("83.33"))
    assert rows["P01"].flags == ["80%+ hours used"]
    assert (rows["P02"].hours, rows["P02"].used_pct, rows["P02"].rate) == (D(15), D("125.00"), D("60.00"))
    assert rows["P02"].flags == ["over quoted hours", "4 days past due date"]
    assert rows["P03"].flags == []  # done projects are not flagged
    assert rows["P04"].rate == D("80.00")


def test_money_format_keeps_sen():
    assert money(D("6100.00")) == "RM 6,100"
    assert money(D("300.5")) == "RM 300.50"
    assert money(D("1234.005")) == "RM 1,234.01"


def test_rounding_is_half_up():
    assert rm(D("0.125")) == D("0.13")
    assert rm(D("2.675")) == D("2.68")


def test_today_actions_count(book):
    actions = today_actions(book, TODAY)
    assert len(actions) == 9
    assert actions[0].startswith("Follow up Sara (fictional) at Sara Bakes (9 days late")


def test_report_has_every_section(book):
    text = build_report(book, TODAY)
    for heading in ("## Today", "## Pipeline", "## Follow-ups", "## Money", "## Projects"):
        assert heading in text
    assert "overdue RM 750.00" in text


def test_demo_data_is_marked_fictional(book):
    assert all("(fictional)" in lead.contact for lead in book.leads)


# ---------- data checks ----------

@pytest.fixture
def copy(tmp_path):
    for f in DATA.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def _append(path: Path, line: str) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def _problems(folder) -> list[str]:
    with pytest.raises(DataError) as err:
        load_book(folder)
    return err.value.problems


def test_overpayment_is_caught(copy):
    _append(copy / "payments.csv", "I01,2026-11-20,0.01")
    assert any("I01 is paid 400.01 but only 400 was billed" in p for p in _problems(copy))


def test_unknown_references_are_caught(copy):
    _append(copy / "payments.csv", "I99,2026-12-01,10")
    _append(copy / "invoices.csv", "I06,P99,2026-12-01,2026-12-15,100")
    _append(copy / "time_log.csv", "P42,2026-12-01,2,typo")
    probs = " | ".join(_problems(copy))
    assert "invoice I99 does not exist" in probs
    assert "project P99 does not exist" in probs
    assert "project P42 does not exist" in probs


def test_bad_values_are_caught(copy):
    _append(copy / "leads.csv", "L08,X (fictional),X,Email,maybe,abc,2026-13-01,")
    _append(copy / "invoices.csv", "I01,P01,2026-12-10,2026-12-01,-5")
    _append(copy / "time_log.csv", "P01,2026-12-13,25,too long")
    probs = " | ".join(_problems(copy))
    assert "unknown stage 'maybe'" in probs
    assert "'abc' is not a number" in probs
    assert "'2026-13-01' is not a YYYY-MM-DD date" in probs
    assert "id I01 is used twice" in probs
    assert "due date is before issue date" in probs
    assert "amount -5 is negative" in probs
    assert "25 must be more than 0 and at most 24" in probs


def test_too_many_decimals_and_early_payment(copy):
    _append(copy / "payments.csv", "I05,2026-12-01,10.005")
    probs = " | ".join(_problems(copy))
    assert "more than 2 decimals" in probs
    assert "payment date is before invoice I05 was issued" in probs


def test_missing_file_and_column(copy):
    (copy / "payments.csv").unlink()
    (copy / "leads.csv").write_text("id,contact\nL01,A\n", encoding="utf-8")
    probs = " | ".join(_problems(copy))
    assert "payments.csv: file is missing" in probs
    assert "leads.csv: missing columns" in probs


def test_cli_refuses_bad_data(copy, capsys):
    _append(copy / "payments.csv", "I01,2026-11-20,1")
    assert main(["today", "--data", str(copy), "--today", "2026-12-14"]) == 2
    assert "DATA CHECK FAILED" in capsys.readouterr().err


def test_cli_today_and_report(tmp_path, capsys):
    assert main(["today", "--today", "2026-12-14"]) == 0
    assert "To do on 2026-12-14 (9):" in capsys.readouterr().out
    out = tmp_path / "r.md"
    assert main(["report", "--today", "2026-12-14", "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Freelance Command Center - 2026-12-14")
