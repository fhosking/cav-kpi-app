from __future__ import annotations
import os
import sys
from pathlib import Path
from typing import Dict, List
import pandas as pd
import streamlit as st
import requests

# Ensure parent project directory is on path to import existing modules
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from kpi_parser import CAVALthrombKPIParser  # type: ignore

# Optional: downloader script path
_DOWNLOADER = _PROJECT_ROOT / "download_cavalthromb_data.py"
_DEFAULT_CSV = _PROJECT_ROOT / "data" / "cavalthromb_report_1291.csv"

PROMS_INSTRUMENT_BY_MONTH = {
    0: "patient_reported_outcomes_m00",
    2: "patient_reported_outcomes_m02",
    3: "patient_reported_outcomes_m03",
    6: "patient_reported_outcomes_m06",
    12: "patient_reported_outcomes_m12",
    24: "patient_reported_outcomes_m24",
}

BASELINE_INSTRUMENTS = [
    "enrolment",
    "referral_and_registration",
    "preoperative_investigations",
    "overall_management_approach",
    "surgical_approach",
    "postop_pathology",
    "postoperative_discharge",
]

BASELINE_COMPLETE_FIELDS = [
    "enrolment_complete",
    "referral_and_registration_complete",
    "preoperative_investigations_complete",
    "overall_management_approach_complete",
    "surgical_approach_complete",
    "postop_pathology_complete",
    "postoperative_discharge_complete",
]

CLINICAL_INSTRUMENT_BY_MONTH = {
    6: "follow_up_f06",
    12: "follow_up_f12",
    18: "follow_up_f18",
    24: "follow_up_f24",
}


def _import_sensitive_info():
    try:
        import sensitive_info  # type: ignore
        return sensitive_info
    except Exception:
        return None


def hide_default_sidebar_nav():
    """Hide Streamlit's default multipage sidebar nav to use a custom one."""
    st.markdown(
        """
        <style>
        [data-testid="stSidebarNav"] { display: none !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar(site_code: int | None):
    """Render a custom sidebar nav that preserves the site query parameter.
    Uses st.page_link to ensure correct routing and to preserve current query params.
    """
    st.sidebar.markdown("**Navigation**")
    # Omit Home per request; preserve query params via use_query_params=True
    st.sidebar.page_link("pages/1_PROMs Overdue.py", label="PROMs Overdue")
    st.sidebar.page_link("pages/2_Baseline Missing.py", label="Baseline Missing")
    st.sidebar.page_link("pages/3_Clinical Follow-ups.py", label="Clinical Follow-ups")


@st.cache_data(ttl=3600)
def get_redcap_version() -> str | None:
    """Query REDCap API for version string using REDCAP_API_TOKEN.
    Returns e.g. '15.7.6' or None on failure.
    """
    si = _import_sensitive_info()
    if not si:
        return None
    base = getattr(si, "REDCAP_BASE_URL", None)
    token = getattr(si, "REDCAP_API_TOKEN", None)
    if not base or not token:
        return None
    api_url = str(base).rstrip("/") + "/api/"
    try:
        resp = requests.post(api_url, data={"token": token, "content": "version"}, timeout=8)
        if resp.status_code == 200:
            ver = (resp.text or "").strip()
            # basic validation: digits and dots
            if ver and all(part.isdigit() for part in ver.split(".")):
                return ver
        return None
    except Exception:
        return None


def build_redcap_link(record_id: str | int, instrument: str) -> str | None:
    si = _import_sensitive_info()
    if not si:
        return None
    base = getattr(si, "REDCAP_BASE_URL", None)
    pid = getattr(si, "REDCAP_PROJECT_ID", None)
    if not base or not pid:
        return None
    base = str(base).rstrip("/")
    ver = get_redcap_version()
    vseg = f"redcap_v{ver}" if ver else "redcap_vXX.X"
    return f"{base}/{vseg}/DataEntry/index.php?pid={pid}&id={record_id}&page={instrument}"


def build_record_link(record_id: str | int) -> str | None:
    """Build a link to the enrolment instrument anchored to enr_pid, optionally including event_id.
    Uses REDCap version detection and base/pid from sensitive_info.
    """
    si = _import_sensitive_info()
    if not si:
        return None
    base = getattr(si, "REDCAP_BASE_URL", None)
    pid = getattr(si, "REDCAP_PROJECT_ID", None)
    event_id = getattr(si, "REDCAP_EVENT_ID", None)
    anchor = getattr(si, "REDCAP_ENROLMENT_ANCHOR", "#enr_pid-tr")
    if not base or not pid:
        return None
    base = str(base).rstrip("/")
    ver = get_redcap_version()
    vseg = f"redcap_v{ver}" if ver else "redcap_vXX.X"
    ev = f"&event_id={event_id}" if event_id else ""
    return f"{base}/{vseg}/DataEntry/index.php?pid={pid}&id={record_id}{ev}&page=enrolment{anchor}"


def load_report(csv_path: str | Path | None = None) -> Dict:
    # Always perform a fresh REDCap pull before loading data
    try_run_downloader()
    csv_path = str(_DEFAULT_CSV)
    # Guard: ensure downloader actually created the CSV
    if not Path(csv_path).exists():
        st.error("Live REDCap pull failed. data/cavalthromb_report_1291.csv was not created. Check Secrets and network access.")
        st.stop()
    parser = CAVALthrombKPIParser(csv_path)
    report = parser.generate_weekly_report()
    # expose parser + enrolled df for advanced views
    return {
        "report": report,
        "parser_df": parser.df,
        "enrolled_df": parser.get_enrolled_df(),
    }


def compute_baseline_missing(enrolled_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    si = _import_sensitive_info()
    site_map = getattr(si, "SITE_NAME_BY_CODE", {}) if si else {}
    for _, row in enrolled_df.iterrows():
        missing: List[str] = []
        for field, instrument in zip(BASELINE_COMPLETE_FIELDS, BASELINE_INSTRUMENTS):
            val = row.get(field)
            if val != 2:
                missing.append(instrument)
        if missing:
            raw_site = row.get("rar_mdt", None)
            # Blank/None -> Unknown, else must be present in mapping
            if pd.isna(raw_site) or str(raw_site).strip() == "":
                site_name = "Unknown"
            else:
                try:
                    code = int(float(raw_site)) if isinstance(raw_site, float) else int(raw_site)
                except Exception:
                    print(f"[ERROR] Non-numeric site code encountered: '{raw_site}'", file=sys.stderr)
                    raise SystemExit(1)
                if code not in {int(k): v for k, v in site_map.items()}:
                    print(f"[ERROR] Unmapped site code: {code}. Define SITE_NAME_BY_CODE in sensitive_info.py.", file=sys.stderr)
                    raise SystemExit(1)
                site_name = site_map.get(code)
            rows.append({
                "record_id": row.get("record_id", "Unknown"),
                # Include DAG for filtering and site name for display
                "dag": row.get("redcap_data_access_group", None),
                "site_code": row.get("rar_mdt", None),
                "site": site_name,
                "missing_instruments": ", ".join(missing),
                "missing_list": missing,
            })
    return pd.DataFrame(rows)


def try_run_downloader() -> str:
    if not _DOWNLOADER.exists():
        return "Downloader script not found; skipped."
    # Avoid hard failure on hosts without REDCap creds.
    import subprocess
    import sys as _sys
    proc = subprocess.run([_sys.executable, str(_DOWNLOADER)], capture_output=True, text=True)
    if proc.returncode != 0:
        return f"Downloader failed: {proc.stderr.strip() or 'unknown error'}"
    return proc.stdout.strip() or "Downloaded latest data."


def get_active_site_filter() -> str | None:
    """Preserve and return the active site filter (DAG) across pages via query params and session_state.
    - If URL has ?site=<dag>, store in session and return the DAG string.
    - Else if session has site_filter, set URL param and return it.
    - Else return None.
    """
    qp = st.query_params
    param = qp.get('site') if hasattr(qp, 'get') else None
    if param is not None:
        dag = str(param).strip()
        if dag:
            st.session_state['site_filter'] = dag
            return dag
    # No query param: use session if present
    dag = st.session_state.get('site_filter')
    if isinstance(dag, str) and dag:
        try:
            st.query_params = {**dict(st.query_params), 'site': dag}
        except Exception:
            pass
        return dag
    return None


# Legacy alias for backwards compatibility
def get_active_site_code() -> str | None:
    """Deprecated: use get_active_site_filter() instead."""
    return get_active_site_filter()
