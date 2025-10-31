# sensitive_info.py
# Store sensitive information here. Do NOT commit this file to version control.
import streamlit as st

REDCAP_API_TOKEN = st.secrets.get("REDCAP_API_TOKEN")
REDCAP_API_URL = st.secrets.get("REDCAP_API_URL")
REDCAP_BASE_URL = st.secrets.get("REDCAP_BASE_URL")
REDCAP_PROJECT_ID = st.secrets.get("REDCAP_PROJECT_ID")

GMAIL_USER = st.secrets.get("GMAIL_USER")
GMAIL_APP_PASSWORD = st.secrets.get("GMAIL_APP_PASSWORD")

# Coerce SITE_NAME_BY_CODE keys to int
_site_map = st.secrets.get("SITE_NAME_BY_CODE", {}) or {}
SITE_NAME_BY_CODE = {int(k): v for k, v in _site_map.items()}