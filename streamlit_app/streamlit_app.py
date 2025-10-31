from __future__ import annotations
import os
from pathlib import Path
import streamlit as st

from utils.data import load_report, try_run_downloader, get_active_site_code, hide_default_sidebar_nav, render_sidebar

ROOT = Path(__file__).resolve().parents[1]
DATA_CSV = ROOT / "data" / "cavalthromb_report_1291.csv"

st.set_page_config(page_title="CAVALthromb To-Do", page_icon="✅", layout="wide")

st.title("CAVALthromb To-Do Dashboard")
hide_default_sidebar_nav()

# File info (retain informational caption only)
from datetime import datetime
if DATA_CSV.exists():
    ts = DATA_CSV.stat().st_mtime
    st.caption(f"Data file: data/cavalthromb_report_1291.csv (modified {datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M')})")
else:
    st.caption("Data file missing: data/cavalthromb_report_1291.csv")

# Load data (after potential live pull)
res = load_report(DATA_CSV if DATA_CSV.exists() else None)
report = res["report"]
site_code = get_active_site_code()
render_sidebar(site_code)

# KPIs
k1, k3, k4, k5 = st.columns(4)
with k1:
    st.metric("Total Enrolled", report["enrollment"].get("total_enrolled", 0))
with k3:
    pe = (report.get("follow_ups", {}).get("proms_expected", {}))
    completed = pe.get('completed', 0)
    total = pe.get('total', 0)
    st.page_link(
        "pages/1_PROMs Overdue.py",
        label=f"PROMs completion  {completed}/{total}",
    )
with k4:
    ce = (report.get("follow_ups", {}).get("clinical_expected", {}))
    c_completed = ce.get('completed', 0)
    c_total = ce.get('total', 0)
    st.page_link(
        "pages/3_Clinical Follow-ups.py",
        label=f"Clinical completion  {c_completed}/{c_total}",
    )
with k5:
    base = report.get("baseline_forms", {})
    b_completed = int(base.get('completed_forms', 0))
    b_total = int(base.get('total_forms', 0))
    st.page_link(
        "pages/2_Baseline Missing.py",
        label=f"Baseline forms  {b_completed}/{b_total}",
    )

st.divider()

# Preserve query parameter note
st.caption("Use the metric links above to navigate; site filter is preserved.")
