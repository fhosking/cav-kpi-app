#!/usr/bin/env python3
"""Generate site-level CAVALthromb KPI reports and email them to local PIs.

This script:
- Ensures the main REDCap CSV is up to date (unless --no-download is used)
- Calls the REDCap "userDagMapping" API to get usernames and their DAGs
- Prints the active DAGs grouped by site to the terminal
- For each site/DAG:
  - Filters the main CSV to that site's records (using redcap_data_access_group)
  - Computes KPIs using CAVALthrombKPIParser
  - Renders an HTML and text report using the existing templates
  - Optionally emails the report either to a test address or real recipients

Email behaviour:
- By default, emails are sent ONLY to a test address (feargushj@gmail.com) and
  the subject/body clearly note the intended site/DAG and real recipients
  (derived from REDCap usernames plus a local username\u2192email lookup).
- When run with --real-send, emails are sent to the actual recipients for each
  site.

Expected supporting files:
- data/cavalthromb_report_1291.csv         (main REDCap export used by parser)
- data/username_email_lookup.csv           (optional username -> email mapping)
  Columns (case-insensitive):
    username, email, [notes]

Usage:
    python generate_local_reports.py [--no-download] [--real-send]
"""

import argparse
import csv
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import pandas as pd
import requests

from kpi_parser import CAVALthrombKPIParser
from email_template import generate_html_email, generate_text_email
from send_email import find_previous_archive
from recruitment_chart import save_chart_from_series


def run_data_download() -> bool:
    """Download latest data from REDCap via existing downloader script."""
    print("=== Downloading Latest Data ===")
    try:
        import subprocess

        result = subprocess.run(
            [sys.executable, "download_cavalthromb_data.py"],
            capture_output=True,
            text=True,
            cwd=os.getcwd(),
        )
        if result.returncode == 0:
            print("[SUCCESS] Data download completed successfully")
            if result.stdout:
                print(result.stdout)
            return True
        print("[ERROR] Data download failed")
        if result.stderr:
            print(result.stderr)
        return False
    except Exception as e:  # pragma: no cover
        print(f"[ERROR] Error running data download: {e}")
        return False


def fetch_user_dag_mapping() -> List[Dict[str, str]]:
    """Call REDCap userDagMapping API and return a list of {username, redcap_data_access_group} dicts."""
    try:
        import sensitive_info  # type: ignore
    except Exception as e:  # pragma: no cover
        raise RuntimeError("sensitive_info.py with REDCAP_API_TOKEN/URL is required") from e

    token = getattr(sensitive_info, "REDCAP_API_TOKEN", None)
    api_url = getattr(sensitive_info, "REDCAP_API_URL", None)
    if not token or not api_url:
        raise RuntimeError("REDCAP_API_TOKEN and REDCAP_API_URL must be set in secrets/sensitive_info.py")

    payload = {
        "token": token,
        "content": "userDagMapping",
        "format": "json",
        "returnFormat": "json",
    }
    print("=== Fetching REDCap user DAG mappings ===")
    resp = requests.post(api_url, data=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        raise RuntimeError(f"Unexpected userDagMapping response type: {type(data)}")
    return data


def group_users_by_dag(mapping: List[Dict[str, str]]) -> Dict[str, List[str]]:
    grouped: Dict[str, List[str]] = defaultdict(list)
    for row in mapping:
        dag = (row.get("redcap_data_access_group") or "").strip()
        username = (row.get("username") or "").strip()
        if not dag or not username:
            continue
        grouped[dag].append(username)
    return grouped


def print_dag_summary(grouped: Dict[str, List[str]]) -> None:
    print("\n=== Active REDCap DAGs (userDagMapping) ===")
    if not grouped:
        print("[WARN] No DAGs returned from userDagMapping.")
        return
    for dag in sorted(grouped.keys()):
        users = sorted(grouped[dag])
        print(f"- DAG: {dag} ({len(users)} users)")
        for u in users:
            print(f"    - {u}")


def load_username_email_lookup(path: str = "data/username_email_lookup.csv") -> Dict[str, str]:
    """Load optional username->email mappings from CSV.

    CSV columns (case-insensitive): username, email, [notes]
    """
    lookup: Dict[str, str] = {}
    if not os.path.exists(path):
        print(f"[LOOKUP][INFO] username_email_lookup not found at {path}; will rely on usernames that already look like emails.")
        return lookup

    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            u = (row.get("username")
                 or row.get("Username")
                 or row.get("USERNAME")
                 or "").strip()
            e = (row.get("email")
                 or row.get("Email")
                 or row.get("EMAIL")
                 or "").strip()
            if not u or not e:
                continue
            lookup[u] = e
    return lookup


def resolve_site_emails_from_dag_users(grouped_users: Dict[str, List[str]],
                                       username_lookup: Dict[str, str]) -> Dict[str, List[str]]:
    """Turn DAG->usernames into DAG->email list using username_email_lookup.

    Rules:
    - If username already looks like an email (contains '@'), use it directly.
    - Otherwise, look up in username_lookup.
    - If still not found, abort with a clear error listing missing usernames.
    """
    missing: List[str] = []
    dag_emails: Dict[str, List[str]] = {}

    for dag, users in grouped_users.items():
        emails: List[str] = []
        for u in users:
            if "@" in u:
                emails.append(u)
            else:
                mapped = username_lookup.get(u)
                if mapped:
                    emails.append(mapped)
                else:
                    missing.append(u)
        # de-duplicate while preserving order
        seen = set()
        unique_emails = []
        for e in emails:
            if e not in seen:
                seen.add(e)
                unique_emails.append(e)
        dag_emails[dag] = unique_emails

    if missing:
        uniq_missing = sorted(set(missing))
        msg = (
            "The following REDCap usernames do not look like email addresses "
            "and have no mapping in data/username_email_lookup.csv:\n  - "
            + "\n  - ".join(uniq_missing)
            + "\nPlease add them to data/username_email_lookup.csv (username,email,notes) "
              "and re-run generate_local_reports.py."
        )
        raise SystemExit(msg)

    return dag_emails


def send_site_report(subject: str,
                     html_content: str,
                     text_content: str,
                     dag: str,
                     intended_emails: List[str],
                     send_real: bool,
                     chart_image_path: str | None = None) -> None:
    """Send a site-level report via Gmail, either to test or real recipients.

    - When send_real is False, the email goes only to feargushj@gmail.com and
      the intended recipients are mentioned in the body.
    - When send_real is True, the email goes to all intended_recipients.
    """
    try:
        import smtplib
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        import sensitive_info  # type: ignore
    except Exception as e:  # pragma: no cover
        raise RuntimeError("Email sending requires smtplib and sensitive_info with GMAIL_USER/GMAIL_APP_PASSWORD") from e

    gmail_user = getattr(sensitive_info, "GMAIL_USER", None)
    gmail_pass = getattr(sensitive_info, "GMAIL_APP_PASSWORD", None)
    if not gmail_user or not gmail_pass:
        raise RuntimeError("GMAIL_USER and GMAIL_APP_PASSWORD must be set in secrets/sensitive_info.py")

    if not intended_emails:
        print(f"[EMAIL][WARN] No intended recipients resolved for DAG '{dag}'. Skipping send.")
        return

    if send_real:
        to_list = intended_emails
        subject_final = subject
        preface = f"This is an automated local KPI report for DAG '{dag}'.\n\n"
    else:
        # Test mode: send only to Feargus, clearly label intended targets
        to_list = ["feargushj@gmail.com"]
        intended = ", ".join(sorted(set(intended_emails)))
        subject_final = f"[TEST] {subject} (DAG={dag}, intended={intended})"
        preface = (
            f"TEST MODE: This local KPI report is intended for DAG '{dag}'.\n"
            f"Intended recipients: {intended or 'NONE CONFIGURED'}.\n\n"
        )

    # Build and send
    msg = MIMEMultipart("related")  # Use 'related' to support inline images
    msg["Subject"] = subject_final
    msg["From"] = gmail_user
    msg["To"] = ", ".join(to_list)

    # Create alternative part for text/html
    msg_alt = MIMEMultipart("alternative")
    msg.attach(msg_alt)

    text_body = preface + (text_content or "")
    html_body = html_content or ""
    # Prepend preface to HTML
    html_body = f"<p>{preface.replace(chr(10), '<br>')}</p>" + html_body

    # If we have a chart image, replace src with cid and attach inline
    if chart_image_path and os.path.exists(chart_image_path):
        chart_filename = os.path.basename(chart_image_path)
        # Replace src="filename.png" with src="cid:filename.png"
        html_body = html_body.replace(f'src="{chart_filename}"', f'src="cid:{chart_filename}"')
        # Also add width="600" for Outlook
        html_body = html_body.replace(f'src="cid:{chart_filename}"', f'width="600" src="cid:{chart_filename}"', 1)

    msg_alt.attach(MIMEText(text_body, "plain", "utf-8"))
    msg_alt.attach(MIMEText(html_body, "html", "utf-8"))

    # Attach inline image if present
    if chart_image_path and os.path.exists(chart_image_path):
        from email.mime.image import MIMEImage
        chart_filename = os.path.basename(chart_image_path)
        with open(chart_image_path, "rb") as img_file:
            img = MIMEImage(img_file.read())
            img.add_header("Content-ID", f"<{chart_filename}>")
            img.add_header("Content-Disposition", "inline", filename=chart_filename)
            msg.attach(img)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(gmail_user, gmail_pass)
        server.sendmail(gmail_user, to_list, msg.as_string())

    mode = "REAL" if send_real else "TEST"
    print(f"[EMAIL][{mode}] Sent site report for DAG '{dag}' to: {', '.join(to_list)}")


def _inject_wow_notes(kpi_data: Dict, html_content: str) -> str:
    """Inject week-over-week comparison notes into the HTML report.

    This mirrors the logic in send_email.generate_inline_html but is
    standalone for use by local reports.
    """
    comps = kpi_data.get("comparisons") or {}
    if not comps:
        return html_content

    def build_note(section_key: str) -> str:
        c = comps.get(section_key)
        if not c:
            return ""
        prev = c.get("previous") or {}
        pct = prev.get("pct", 0.0)
        comp = prev.get("completed", 0)
        tot = prev.get("total", 0)
        direction = c.get("direction", "flat")
        sym = "▲" if direction == "up" else ("▼" if direction == "down" else "–")
        color = "#155724" if direction == "up" else ("#721c24" if direction == "down" else "#6c757d")
        pct_str = "--" if tot == 0 else f"{pct:.0f}"
        return f'<div style="font-size:12px; color:{color};">Last week: {pct_str}% {comp} of {tot} {sym}</div>'

    # Extract current values from kpi_data
    proms_cur_c = (kpi_data.get("follow_ups") or {}).get("proms_expected", {}).get("completed", 0)
    proms_cur_t = (kpi_data.get("follow_ups") or {}).get("proms_expected", {}).get("total", 0)
    clinical_cur_c = (kpi_data.get("follow_ups") or {}).get("clinical_expected", {}).get("completed", 0)
    clinical_cur_t = (kpi_data.get("follow_ups") or {}).get("clinical_expected", {}).get("total", 0)
    base_cur_c = (kpi_data.get("baseline_forms") or {}).get("completed_forms", 0)
    base_cur_t = (kpi_data.get("baseline_forms") or {}).get("total_forms", 0)

    html = html_content
    # Replace existing "X of Y" lines with "This week: X of Y" and append last-week note
    html = html.replace(
        f">{proms_cur_c} of {proms_cur_t}</div>",
        f">This week: {proms_cur_c} of {proms_cur_t}</div>{build_note('proms')}"
    )
    html = html.replace(
        f">{clinical_cur_c} of {clinical_cur_t}</div>",
        f">This week: {clinical_cur_c} of {clinical_cur_t}</div>{build_note('clinical')}"
    )
    html = html.replace(
        f">{base_cur_c} of {base_cur_t}</div>",
        f">This week: {base_cur_c} of {base_cur_t}</div>{build_note('baseline')}"
    )
    return html


def generate_site_reports(csv_path: str,
                          output_dir: str,
                          send_real: bool) -> int:
    """Generate per-site KPI reports and optionally email them.

    Returns number of sites processed.
    """
    # Load main CSV once
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"Data file not found: {csv_path}")

    df = pd.read_csv(csv_path)
    if "redcap_data_access_group" not in df.columns:
        raise RuntimeError("CSV is missing 'redcap_data_access_group' column; cannot build site-level reports.")

    # Fetch user->DAG mapping and group by DAG
    dag_mapping = fetch_user_dag_mapping()
    grouped = group_users_by_dag(dag_mapping)
    print_dag_summary(grouped)

    # Resolve actual email addresses per DAG from usernames + optional lookup
    username_lookup = load_username_email_lookup()
    dag_emails = resolve_site_emails_from_dag_users(grouped, username_lookup)

    os.makedirs(output_dir, exist_ok=True)
    today_str = datetime.now().strftime("%d %b %Y")

    sites_processed = 0
    for dag in sorted(grouped.keys()):
        site_df = df[df["redcap_data_access_group"] == dag]
        if site_df.empty:
            print(f"[SITE] DAG '{dag}' has no records in the current CSV. Skipping.")
            continue

        sites_processed += 1
        print(f"\n=== Generating local report for DAG '{dag}' ({len(site_df)} records) ===")

        # Persist a filtered CSV for this site (useful for debugging)
        site_csv = os.path.join("data", f"cavalthromb_report_1291_{dag}.csv")
        try:
            site_df.to_csv(site_csv, index=False)
            print(f"[SITE] Wrote filtered CSV for DAG '{dag}' to {site_csv}")
        except Exception as e:
            print(f"[SITE][WARN] Could not write filtered CSV for DAG '{dag}': {e}")

        # Run KPI parser on the site-specific CSV
        parser = CAVALthrombKPIParser(site_csv)
        kpi_data = parser.generate_weekly_report()
        # Mark as local report so the template can adjust sections
        kpi_data["is_local"] = True

        # Use DAG string for URL filtering - Streamlit app now expects DAG string
        kpi_data["site_filter"] = dag  # used by email_template for ?site= param

        # Attach site-level week-over-week comparisons, using the same
        # archived file logic as the global report but filtered to this DAG.
        try:
            prev_path = find_previous_archive()
        except Exception as e:
            print(f"[WOW][{dag}] find_previous_archive raised: {e}")
            prev_path = None

        if prev_path:
            print(f"[WOW][{dag}] Previous archive found: {prev_path}")
            try:
                prev_df = pd.read_csv(prev_path)
                if "redcap_data_access_group" in prev_df.columns:
                    prev_site_df = prev_df[prev_df["redcap_data_access_group"] == dag]
                else:
                    prev_site_df = pd.DataFrame([])

                print(f"[WOW][{dag}] Rows in previous archive for this DAG: {len(prev_site_df)}")
                if not prev_site_df.empty:
                    # Persist a temporary filtered previous CSV for this DAG
                    prev_site_csv = os.path.join("data", f"prev_IR1CAVALThromb_{dag}.csv")
                    prev_site_df.to_csv(prev_site_csv, index=False)

                    # Derive today_override from archive filename stamp if present
                    today_override = None
                    base = os.path.basename(prev_path)
                    if base.startswith("IR1CAVALThromb_DATA_") and base.endswith(".csv"):
                        try:
                            stamp = base.split("IR1CAVALThromb_DATA_")[1].split(".csv")[0]
                            dt = datetime.strptime(stamp, "%Y-%m-%d_%H%M")
                            today_override = dt.date()
                        except Exception:
                            today_override = None

                    prev_parser = CAVALthrombKPIParser(prev_site_csv, today_override=today_override)
                    prev_report = prev_parser.generate_weekly_report()

                    def _summary_from_kpi(report: Dict) -> Dict:
                        fu = report.get("follow_ups") or {}
                        baseline = report.get("baseline_forms") or {}
                        proms_total = fu.get("proms_expected", {}).get("total", 0)
                        proms_completed = fu.get("proms_expected", {}).get("completed", 0)
                        proms_pct = (proms_completed / proms_total * 100) if proms_total > 0 else 0.0
                        clinical_total = fu.get("clinical_expected", {}).get("total", 0)
                        clinical_completed = fu.get("clinical_expected", {}).get("completed", 0)
                        clinical_pct = (clinical_completed / clinical_total * 100) if clinical_total > 0 else 0.0
                        return {
                            "proms": {
                                "pct": proms_pct,
                                "completed": proms_completed,
                                "total": proms_total,
                            },
                            "clinical": {
                                "pct": clinical_pct,
                                "completed": clinical_completed,
                                "total": clinical_total,
                            },
                            "baseline": {
                                "pct": baseline.get("percentage", 0.0),
                                "completed": baseline.get("completed_forms", 0),
                                "total": baseline.get("total_forms", 0),
                            },
                        }

                    cur_summary = _summary_from_kpi(kpi_data)
                    prev_summary = _summary_from_kpi(prev_report)

                    def _comp(c: Dict, p: Dict) -> Dict:
                        delta = c["pct"] - p["pct"]
                        direction = "up" if delta > 0 else ("down" if delta < 0 else "flat")
                        return {
                            "current": c,
                            "previous": p,
                            "delta_pct": delta,
                            "direction": direction,
                        }

                    kpi_data["comparisons"] = {
                        "proms": _comp(cur_summary["proms"], prev_summary["proms"]),
                        "clinical": _comp(cur_summary["clinical"], prev_summary["clinical"]),
                        "baseline": _comp(cur_summary["baseline"], prev_summary["baseline"]),
                    }
                    print(f"[WOW][{dag}] Comparisons computed successfully:")
                    print(f"[WOW][{dag}]   CUR:  PROMs={cur_summary['proms']} | Clinical={cur_summary['clinical']} | Baseline={cur_summary['baseline']}")
                    print(f"[WOW][{dag}]   PREV: PROMs={prev_summary['proms']} | Clinical={prev_summary['clinical']} | Baseline={prev_summary['baseline']}")
                else:
                    # No rows for this DAG in the previous archive; skip WoW
                    print(f"[WOW][{dag}] No rows for this DAG in previous archive; skipping WoW.")
                    kpi_data["comparisons"] = {}
            except Exception as e:
                # If anything goes wrong, do not fail local report generation
                print(f"[WOW][{dag}] Exception during WoW computation: {e}")
                kpi_data["comparisons"] = {}

        # Generate site-specific recruitment chart (from first case to today)
        enrollment_data = kpi_data.get("enrollment") or {}
        series = enrollment_data.get("cumulative_series") or []
        print(f"[CHART][{dag}] enrollment keys: {list(enrollment_data.keys())}")
        print(f"[CHART][{dag}] cumulative_series length: {len(series)}")
        chart_path = None  # Track for email attachment
        if series:
            print(f"[CHART][{dag}] First 3 series points: {series[:3]}")
            try:
                chart_filename = f"recruitment_{dag}.png"
                chart_dir = os.path.join(output_dir, "local_reports")
                os.makedirs(chart_dir, exist_ok=True)
                chart_path = os.path.join(chart_dir, chart_filename)
                save_chart_from_series(series, chart_path, title=f"Cumulative Recruitment - {dag}")
                kpi_data["chart_image_rel"] = chart_filename
                print(f"[CHART][{dag}] Generated recruitment chart: {chart_path}")
            except Exception as e:
                import traceback
                print(f"[CHART][{dag}][ERROR] Could not generate recruitment chart: {e}")
                traceback.print_exc()
                chart_path = None
        else:
            print(f"[CHART][{dag}] No cumulative series data; skipping chart.")

        # Render HTML and text using existing templates
        html_content = generate_html_email(kpi_data)
        text_content = generate_text_email(kpi_data)

        # Post-process HTML to inject WoW comparison notes (similar to send_email.generate_inline_html)
        html_content = _inject_wow_notes(kpi_data, html_content)

        # Save per-site report files
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        html_filename = f"local_kpi_{dag}_{ts}.html"
        text_filename = f"local_kpi_{dag}_{ts}.txt"
        dag_output_dir = os.path.join(output_dir, "local_reports")
        os.makedirs(dag_output_dir, exist_ok=True)
        html_path = os.path.join(dag_output_dir, html_filename)
        text_path = os.path.join(dag_output_dir, text_filename)
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)
        with open(text_path, "w", encoding="utf-8") as f:
            f.write(text_content)
        print(f"[SITE] Saved HTML: {html_path}")
        print(f"[SITE] Saved Text: {text_path}")

        # Email this site's report
        intended = dag_emails.get(dag, [])
        subject = f"CAVALthromb Local KPI Report - DAG '{dag}' - {today_str}"
        try:
            send_site_report(
                subject=subject,
                html_content=html_content,
                text_content=text_content,
                dag=dag,
                intended_emails=intended,
                send_real=send_real,
                chart_image_path=chart_path,
            )
        except Exception as e:
            print(f"[EMAIL][WARN] Could not send site report for DAG '{dag}': {e}")

    print(f"\nProcessed {sites_processed} DAG(s) with local reports.")
    return sites_processed


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate per-site CAVALthromb KPI reports")
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="Skip data download, use existing data file",
    )
    parser.add_argument(
        "--real-send",
        action="store_true",
        help="Send emails to real site recipients instead of test address",
    )
    args = parser.parse_args()

    print("CAVALthromb Local Site KPI Report Generator")
    print("=" * 60)
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # Ensure base folders exist
    os.makedirs("data", exist_ok=True)
    os.makedirs("output", exist_ok=True)

    # Step 1: Download data (unless skipped)
    csv_path = "data/cavalthromb_report_1291.csv"
    if not args.no_download:
        if not run_data_download():
            print("Aborting due to data download failure")
            return 1
    else:
        print("=== Skipping Data Download ===")
        if not os.path.exists(csv_path):
            print("[ERROR] No existing data file found. Please run without --no-download first.")
            return 1
        print("[INFO] Using existing data file")

    # Step 2: Generate per-site reports and email them
    try:
        generate_site_reports(
            csv_path=csv_path,
            output_dir="output",
            send_real=bool(args.real_send),
        )
    except Exception as e:
        print(f"[ERROR] Failed to generate local site reports: {e}")
        return 1

    print(f"Completed at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
