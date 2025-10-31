import os
import requests
from sensitive_info import REDCAP_API_TOKEN, REDCAP_API_URL

# Output configuration
OUTPUT_DIR = "data"
os.makedirs(OUTPUT_DIR, exist_ok=True)
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "cavalthromb_report_1291.csv")

# REDCap API payload for exporting a specific report
payload = {
    'token': REDCAP_API_TOKEN,
    'content': 'report',
    'format': 'csv',
    'report_id': '1291',
    'rawOrLabel': 'raw',
    'rawOrLabelHeaders': 'raw',
    'exportCheckboxLabel': 'false',
    'exportSurveyFields': 'false',
    'exportDataAccessGroups': 'true',
    'returnFormat': 'json',
}

print("Requesting CAVALthromb report (ID 1291) from REDCap...")
response = requests.post(REDCAP_API_URL, data=payload, timeout=120)

if response.status_code == 200:
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write(response.text)
    print(f"Report exported successfully to {OUTPUT_FILE}")
else:
    print("Error exporting report:")
    print(response.text)
