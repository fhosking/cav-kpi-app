# sensitive_info.py
# Store sensitive information here. Do NOT commit this file to version control.
from pathlib import Path

# Streamlit secrets are only available inside Streamlit runtime. For CLI scripts
# (e.g., send_email.py), fall back to reading .streamlit/secrets.toml via tomllib.
try:
    import streamlit as st  # type: ignore
    _has_streamlit = True
except Exception:  # pragma: no cover
    st = None  # type: ignore
    _has_streamlit = False

_PROJECT_ROOT = Path(__file__).resolve().parent
_LOCAL_SECRETS_PATH = _PROJECT_ROOT / ".streamlit" / "secrets.toml"
_local_secrets: dict | None = None

def _load_local_secrets() -> dict:
    global _local_secrets
    if _local_secrets is not None:
        return _local_secrets
    try:
        import tomllib  # Python 3.11+
        if _LOCAL_SECRETS_PATH.exists():
            with _LOCAL_SECRETS_PATH.open("rb") as f:
                data = tomllib.load(f)
            _local_secrets = data if isinstance(data, dict) else {}
        else:
            _local_secrets = {}
    except Exception:
        _local_secrets = {}
    return _local_secrets

def _get_secret(key: str, default=None):
    if _has_streamlit:
        try:
            val = st.secrets.get(key)  # type: ignore[attr-defined]
            if val is not None:
                return val
        except Exception:
            pass
    # Fallback: local secrets file
    return _load_local_secrets().get(key, default)


REDCAP_API_TOKEN = _get_secret("REDCAP_API_TOKEN")
REDCAP_API_URL = _get_secret("REDCAP_API_URL")
REDCAP_BASE_URL = _get_secret("REDCAP_BASE_URL")
REDCAP_PROJECT_ID = _get_secret("REDCAP_PROJECT_ID")

GMAIL_USER = _get_secret("GMAIL_USER")
GMAIL_APP_PASSWORD = _get_secret("GMAIL_APP_PASSWORD")

# Public app URL base for links in emails (e.g., https://cav-kpi-app-XXXXX.streamlit.app)
STREAMLIT_BASE_URL = _get_secret("STREAMLIT_BASE_URL")

# Cache for DAG mapping fetched from REDCap API
_dag_mapping_cache: dict[str, str] | None = None


def fetch_dag_mapping() -> dict[str, str]:
    """Fetch DAG mapping from REDCap API: unique_group_name -> data_access_group_name.
    
    Returns dict like {'imperial_college_h': 'Imperial', 'christie': 'Christie', ...}
    """
    global _dag_mapping_cache
    if _dag_mapping_cache is not None:
        return _dag_mapping_cache
    
    import requests
    api_url = REDCAP_API_URL
    token = REDCAP_API_TOKEN
    
    if not api_url or not token:
        print("[WARN] REDCAP_API_URL or REDCAP_API_TOKEN not set; cannot fetch DAG mapping")
        _dag_mapping_cache = {}
        return _dag_mapping_cache
    
    try:
        resp = requests.post(
            api_url,
            data={
                'token': token,
                'content': 'dag',
                'format': 'json',
                'returnFormat': 'json',
            },
            timeout=15,
        )
        resp.raise_for_status()
        dags = resp.json()
        # Build mapping: unique_group_name -> data_access_group_name
        _dag_mapping_cache = {
            d['unique_group_name']: d['data_access_group_name']
            for d in dags
            if 'unique_group_name' in d and 'data_access_group_name' in d
        }
        print(f"[DEBUG] Fetched {len(_dag_mapping_cache)} DAGs from REDCap API")
    except Exception as e:
        print(f"[ERROR] Failed to fetch DAG mapping from REDCap: {e}")
        _dag_mapping_cache = {}
    
    return _dag_mapping_cache


# Legacy function for backwards compatibility with existing code
def get_site_mapping() -> dict[int, str]:
    """Return site code->name mapping from secrets, with int keys.
    
    DEPRECATED: Use fetch_dag_mapping() for DAG-based lookups instead.
    This is kept for backwards compatibility with code that uses rar_mdt integer codes.
    """
    smap = _get_secret("SITE_NAME_BY_CODE", {}) or {}
    if not isinstance(smap, dict):
        return {}
    coerced: dict[int, str] = {}
    for k, v in smap.items():
        try:
            coerced[int(str(k))] = v
        except Exception:
            continue
    return coerced


# Expose attributes for existing imports
SITE_NAME_BY_CODE = get_site_mapping()  # Legacy: int -> name
DAG_NAME_MAPPING = None  # Will be populated on first call to fetch_dag_mapping()