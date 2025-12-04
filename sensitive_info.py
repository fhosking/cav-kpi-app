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

# Coerce SITE_NAME_BY_CODE keys to int (robust to malformed secrets)
def get_site_mapping() -> dict[int, str]:
    """Return site code->name mapping from secrets, with int keys. Safe for CLI and Streamlit."""
    # Debug: show where we're reading secrets from and whether file exists
    try:
        print("[DEBUG] sensitive_info: local secrets path:", _LOCAL_SECRETS_PATH, "exists=", _LOCAL_SECRETS_PATH.exists())
    except Exception:
        pass
    smap = _get_secret("SITE_NAME_BY_CODE", {}) or {}
    try:
        # Print shallow info to avoid leaking values
        print("[DEBUG] sensitive_info: SITE_NAME_BY_CODE type:", type(smap), "len=", (len(smap) if isinstance(smap, dict) else 'n/a'))
    except Exception:
        pass
    if not isinstance(smap, dict):
        return {}
    coerced: dict[int, str] = {}
    for k, v in smap.items():
        try:
            coerced[int(str(k))] = v
        except Exception:
            continue
    return coerced

# Expose attribute for existing imports; compute at import-time
SITE_NAME_BY_CODE = get_site_mapping()