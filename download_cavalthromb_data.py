from pathlib import Path
import sys
import requests
from sensitive_info import REDCAP_API_TOKEN, REDCAP_API_URL

# Output configuration
ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "data"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE = OUTPUT_DIR / "cavalthromb_report_1291.csv"


def main() -> int:
    if not REDCAP_API_URL or not REDCAP_API_TOKEN:
        print("Downloader error: missing REDCap URL or token (check secrets).", file=sys.stderr)
        return 1

    payload = {
        "token": REDCAP_API_TOKEN,
        "content": "report",
        "format": "csv",
        "report_id": "1291",
        "rawOrLabel": "raw",
        "rawOrLabelHeaders": "raw",
        "exportCheckboxLabel": "false",
        "exportSurveyFields": "false",
        "exportDataAccessGroups": "true",
        "returnFormat": "json",
    }

    try:
        print("Requesting CAVALthromb report (ID 1291) from REDCap...")
        resp = requests.post(REDCAP_API_URL, data=payload, timeout=120)
    except Exception as e:
        print(f"Downloader error: request failed: {e}", file=sys.stderr)
        return 1

    if resp.status_code != 200:
        print("Downloader error: non-200 response from REDCap", file=sys.stderr)
        print(resp.text[:2000], file=sys.stderr)
        return 1

    text = resp.text or ""
    lines = text.splitlines() or [""]
    if "," not in lines[0]:
        print("Downloader error: response does not look like CSV", file=sys.stderr)
        print(text[:2000], file=sys.stderr)
        return 1

    try:
        OUTPUT_FILE.write_text(text, encoding="utf-8")
    except Exception as e:
        print(f"Downloader error: failed to write CSV: {e}", file=sys.stderr)
        return 1

    print(f"Report exported successfully to {OUTPUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
