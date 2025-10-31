from __future__ import annotations
import pandas as pd
import streamlit as st

from utils.data import (
    load_report,
    compute_baseline_missing,
    BASELINE_INSTRUMENTS,
    BASELINE_COMPLETE_FIELDS,
    build_redcap_link,
    get_active_site_code,
    hide_default_sidebar_nav,
    build_record_link,
)

st.set_page_config(page_title="Baseline Missing", page_icon="📋", layout="wide")
st.title("Baseline Forms Missing")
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
enrolled_df = res["enrolled_df"]

missing_df = compute_baseline_missing(enrolled_df)

# Convert wide -> long: one row per missing instrument with direct link
long_rows = []
for _, r in missing_df.iterrows():
    rid = r.get("record_id")
    for inst in r.get("missing_list", []) or []:
        link = build_redcap_link(rid, inst) if inst else None
        long_rows.append({
            "record_id": rid,
            "site_code": r.get("site_code"),
            "site": r.get("site"),
            "instrument": inst,
            "resolve": link or None,
            "record": build_record_link(rid) or None,
        })

missing_long = pd.DataFrame(long_rows)

# Apply site filter from URL query parameter e.g., ?site=1
if isinstance(site_code, int) and "site_code" in missing_long.columns:
    try:
        missing_long = missing_long[missing_long['site_code'] == site_code]
        st.info(f"Filtered by site={site_code}")
    except Exception:
        pass

c1, c2 = st.columns([3,1])
with c1:
    st.caption(
        "One row per missing baseline instrument. Resolve links open the specific instrument in REDCap.")
with c2:
    # Export: keep raw record_id and drop helper columns
    export_df = missing_long.drop(columns=[c for c in ["site_code", "record"] if c in missing_long.columns])
    st.download_button(
        "Download CSV",
        data=export_df.to_csv(index=False),
        file_name="baseline_missing.csv",
        mime="text/csv",
    )

# Drop site_code from display; place 'record' after 'record_id'
display_df = missing_long.drop(columns=["site_code"]) if "site_code" in missing_long.columns else missing_long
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

# Optionally show instrument mapping for reference
with st.expander("Instrument mapping"):
    st.write(pd.DataFrame({
        "complete_field": BASELINE_COMPLETE_FIELDS,
        "instrument": BASELINE_INSTRUMENTS,
    }))
