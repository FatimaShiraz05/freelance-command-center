"""Runs the real Streamlit app headless and checks what it shows."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_dashboard_shows_demo_numbers():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["To do today"] == "9"
    assert metrics["Open pipeline"] == "RM 6,100"
    assert metrics["Win rate"] == "50.00%"
    assert metrics["Outstanding"] == "RM 1,200"
    assert metrics["Overdue"] == "RM 750"
    assert len(at.checkbox) == 9
    assert at.checkbox[0].label.startswith("Follow up Sara (fictional)")


def test_dashboard_moves_with_date():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.date_input[0].set_value(__import__("datetime").date(2026, 12, 25)).run()
    metrics = {m.label: m.value for m in at.metric}
    # on 25 Dec I05 (450, due 24 Dec) is also late: 300 + 450 + 450
    assert metrics["Overdue"] == "RM 1,200"



def test_dashboard_hides_numbers_when_data_is_bad(tmp_path, monkeypatch):
    import shutil

    for f in (Path(APP).parent / "data").glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    with (tmp_path / "payments.csv").open("a", encoding="utf-8") as fh:
        fh.write("I04,2026-12-01,999\n")  # more than the RM 450 billed
    monkeypatch.setenv("CCENTER_DATA", str(tmp_path))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert "Data check failed: 1 problem(s)" in at.error[0].value
    assert len(at.metric) == 0
