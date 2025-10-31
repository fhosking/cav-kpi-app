from __future__ import annotations
import pandas as pd
import streamlit as st

from utils.data import (
    load_report,
    CLINICAL_INSTRUMENT_BY_MONTH,
    build_redcap_link,
    get_active_site_code,
    hide_default_sidebar_nav,
    build_record_link,
)

st.set_page_config(page_title="Clinical Follow-ups", page_icon="🏥", layout="wide")
st.title("Clinical Follow-ups Overdue")
hide_default_sidebar_nav()
site_code = get_active_site_code()

# Under-title navigation with explicit query param preservation
suffix = f"?site={site_code}" if isinstance(site_code, int) else ""
st.markdown(
    f"[PROMs Overdue](/PROMs_Overdue{suffix}) · "
    f"[Baseline Missing](/Baseline_Missing{suffix}) · "
    f"[Clinical Follow-ups](/Clinical_Follow-ups{suffix})"
)

res = load_report()
report = res["report"]
enrolled_df = res["enrolled_df"][['record_id','rar_mdt']].copy()

clinical_due = (report.get("follow_ups", {}) or {}).get("clinical_due", [])

# Build DataFrame
rows = []
for item in clinical_due:
    if item.get("completed"):
        continue
    rid = item.get("patient_id")
    month = item.get("month")
    inst = CLINICAL_INSTRUMENT_BY_MONTH.get(month)
    link = build_redcap_link(rid, inst) if inst else None
    rows.append({
        "record_id": rid,
        "site": item.get("site"),
        "month": month,
        "due_date": str(item.get("due_date")),
        "resolve": link or None,
        "record": build_record_link(rid) or None,
    })

df = pd.DataFrame(rows)

# Attach site_code via join to enable filtering
try:
    df = df.merge(enrolled_df, how='left', left_on='record_id', right_on='record_id')
    df.rename(columns={'rar_mdt': 'site_code'}, inplace=True)
except Exception:
    df['site_code'] = None

# Apply site filter from URL query parameter e.g., ?site=1
if isinstance(site_code, int):
    try:
        df = df[df['site_code'] == site_code]
        st.info(f"Filtered by site={site_code}")
    except Exception:
        pass

c1, c2 = st.columns([3,1])
with c1:
    st.caption("Only showing overdue and incomplete items. Links require REDCap login.")
with c2:
    export_df = df.drop(columns=[c for c in ["site_code", "record"] if c in df.columns])
    st.download_button(
        "Download CSV",
        data=export_df.to_csv(index=False),
        file_name="clinical_overdue.csv",
        mime="text/csv",
    )

# Hide site_code from display and place 'record' after 'record_id'
display_df = df.drop(columns=["site_code"]) if "site_code" in df.columns else df
cols = list(display_df.columns)
if "record" in cols and "record_id" in cols:
    cols = ["record_id", "record"] + [c for c in cols if c not in ("record_id", "record")]
    display_df = display_df[cols]

st.dataframe(
    display_df,
    use_container_width=True,
    hide_index=True,
    column_config={
        "record": st.column_config.LinkColumn("ID this record", display_text="ID this record"),
        "resolve": st.column_config.LinkColumn("Resolve", display_text="Fix this issue"),
    },
)
