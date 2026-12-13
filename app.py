"""Streamlit dashboard. Every number comes from ccenter.metrics (plain code, no AI)."""

from __future__ import annotations

import os
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from ccenter.__main__ import build_report
from ccenter.data import FILES, DataError, load_book
from ccenter.metrics import (
    follow_ups,
    invoice_rows,
    money,
    money_summary,
    monthly_income,
    open_pipeline,
    pipeline,
    project_rows,
    today_actions,
    win_rate,
)

DATA = Path(os.environ.get("CCENTER_DATA") or Path(__file__).resolve().parent / "data")
DEMO_TODAY = date(2026, 12, 14)

st.set_page_config(page_title="Freelance Command Center", page_icon="🗂️", layout="wide")
st.title("Freelance Command Center")
st.caption("Leads, follow-ups, invoices and project hours in one place. Demo data is fictional.")

with st.sidebar:
    today = st.date_input("Today", DEMO_TODAY, help="The demo data is set around 14 Dec 2026.")
    st.markdown("**Use your own CSV files** (all five, same columns as the demo):")
    uploads = st.file_uploader("CSV files", type="csv", accept_multiple_files=True, label_visibility="collapsed")
    st.caption("Columns: " + "; ".join(f"`{k}.csv`: {', '.join(v)}" for k, v in FILES.items()))


def load():
    if not uploads:
        return load_book(DATA), "demo data"
    folder = Path(tempfile.mkdtemp(prefix="ccenter-"))
    for up in uploads:
        (folder / Path(up.name).name).write_bytes(up.getvalue())
    return load_book(folder), f"{len(uploads)} uploaded file(s)"


try:
    book, source = load()
except DataError as err:
    st.error(f"Data check failed: {len(err.problems)} problem(s). No numbers are shown until they are fixed.")
    st.dataframe(pd.DataFrame({"Problem": err.problems}), hide_index=True, use_container_width=True)
    st.stop()

m = money_summary(book, today)
value, weighted = open_pipeline(book)
rate = win_rate(book)
actions = today_actions(book, today)

c = st.columns(5)
c[0].metric("To do today", len(actions))
c[1].metric("Open pipeline", money(value))
c[2].metric("Win rate", f"{rate}%" if rate is not None else "-")
c[3].metric("Outstanding", money(m.outstanding))
c[4].metric("Overdue", money(m.overdue))
st.caption(f"Weighted pipeline (value x chance of winning): {money(weighted)}. Source: {source}. Data check passed.")

t_today, t_leads, t_money, t_projects, t_report = st.tabs(["Today", "Leads", "Money", "Projects", "Report"])

with t_today:
    if not actions:
        st.success("Nothing to chase today.")
    for a in actions:
        st.checkbox(a, key=a)

with t_leads:
    st.subheader("Follow-ups")
    st.dataframe(pd.DataFrame([{
        "Lead": f.lead.id, "Contact": f.lead.contact, "Business": f.lead.business, "Stage": f.lead.stage,
        "Value (RM)": float(f.lead.value), "State": f.state, "Days": f.days,
        "Next follow-up": f.lead.next_follow_up,
    } for f in follow_ups(book, today)]), hide_index=True, use_container_width=True)
    st.subheader("Pipeline by stage")
    df = pd.DataFrame([{
        "Stage": r.stage, "Leads": r.count, "Value (RM)": float(r.value),
        "Chance": f"{int(r.chance * 100)}%", "Weighted (RM)": float(r.weighted),
    } for r in pipeline(book)])
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.bar_chart(df.set_index("Stage")[["Weighted (RM)"]])

with t_money:
    a, b, cc = st.columns(3)
    a.metric("Billed", money(m.billed))
    b.metric("Received", money(m.received))
    cc.metric("Outstanding", money(m.outstanding))
    st.dataframe(pd.DataFrame([{
        "Invoice": r.invoice.id, "Client": r.client, "Issued": r.invoice.issued, "Due": r.invoice.due,
        "Amount (RM)": float(r.invoice.amount), "Paid (RM)": float(r.paid), "Balance (RM)": float(r.balance),
        "Status": r.status, "Days late": r.days_late,
    } for r in invoice_rows(book, today)]), hide_index=True, use_container_width=True)
    left, right = st.columns(2)
    with left:
        st.markdown("**Overdue by age**")
        st.dataframe(pd.DataFrame({"Age": list(m.ageing), "RM": [float(v) for v in m.ageing.values()]}),
                     hide_index=True, use_container_width=True)
    with right:
        st.markdown("**Cash received by month**")
        inc = monthly_income(book, today)
        if inc:
            st.bar_chart(pd.DataFrame({"Month": list(inc), "RM": [float(v) for v in inc.values()]}).set_index("Month"))

with t_projects:
    st.dataframe(pd.DataFrame([{
        "Project": r.project.id, "Title": r.project.title, "Client": r.project.client, "Status": r.project.status,
        "Due": r.project.due, "Hours": float(r.hours), "Quoted": float(r.project.quoted_hours),
        "Used %": float(r.used_pct), "RM / hour": float(r.rate) if r.rate is not None else None,
        "Flags": ", ".join(r.flags),
    } for r in project_rows(book, today)]), hide_index=True, use_container_width=True)

with t_report:
    text = build_report(book, today)
    st.download_button("Download report (Markdown)", text, file_name=f"command-center-{today}.md")
    st.markdown(text)
