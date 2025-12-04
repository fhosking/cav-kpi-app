def run_downloader():
    """Invoke the REDCap downloader script to refresh local CSV."""
    script = 'download_cavalthromb_data.py'
    if not os.path.exists(script):
        raise FileNotFoundError(f"Downloader not found: {script}")
    print("=== Downloading Latest Data (REDCap API) ===")
    proc = subprocess.run([sys.executable, script], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr or 'Downloader failed')
    print(proc.stdout.strip() or '[Downloader] Completed')
def archive_csv_copy(csv_path: str, data_dir: str = 'data'):
    """Save a dated copy of the current CSV into data/ for next week's comparison.
    Filename format: IR1CAVALThromb_DATA_YYYY-MM-DD_HHMM.csv
    Only archives on Fridays to keep a clean weekly snapshot cadence.
    """
    if not os.path.exists(csv_path):
        return
    now = datetime.now()
    if now.weekday() != 4:  # 0=Mon ... 4=Fri
        print("[ARCHIVE] Skipping archive (today is not Friday).")
        return
    os.makedirs(data_dir, exist_ok=True)
    ts = now.strftime('%Y-%m-%d_%H%M')
    dest = os.path.join(data_dir, f"IR1CAVALThromb_DATA_{ts}.csv")
    shutil.copyfile(csv_path, dest)
    print(f"[ARCHIVE] Saved Friday snapshot to {dest}")


def find_previous_archive(data_dir: str = 'data') -> str | None:
    """Find the most recent archived CSV strictly older than today.
    Preference: choose Friday snapshots first; if none exist, fallback to any.
    """
    pattern = os.path.join(data_dir, 'IR1CAVALThromb_DATA_*.csv')
    files = glob.glob(pattern)
    if not files:
        return None
    def parse_dt(p: str):
        base = os.path.basename(p)
        # IR1CAVALThromb_DATA_YYYY-MM-DD_HHMM.csv
        try:
            stamp = base.split('IR1CAVALThromb_DATA_')[1].split('.csv')[0]
            return datetime.strptime(stamp, '%Y-%m-%d_%H%M')
        except Exception:
            return None
    today_date = datetime.now().date()
    dated = [(p, parse_dt(p)) for p in files]
    dated = [(p, dt) for p, dt in dated if dt is not None and dt.date() < today_date]
    if not dated:
        return None
    # Prefer Friday archives
    fridays = [(p, dt) for p, dt in dated if dt.weekday() == 4]
    if fridays:
        fridays.sort(key=lambda x: x[1], reverse=True)
        return fridays[0][0]
    # Fallback to any previous archive
    dated.sort(key=lambda x: x[1], reverse=True)
    return dated[0][0]


def build_kpi_summary(csv_path: str) -> dict:
    """Compute summary metrics needed for comparison from a CSV file.
    If the filename follows IR1CAVALThromb_DATA_YYYY-MM-DD_HHMM.csv, use that date
    as the parser's 'today' so expected counts match that week's snapshot.
    """
    # Try to extract timestamp from filename
    today_override = None
    base = os.path.basename(csv_path)
    if base.startswith('IR1CAVALThromb_DATA_') and base.endswith('.csv'):
        try:
            stamp = base.split('IR1CAVALThromb_DATA_')[1].split('.csv')[0]
            dt = datetime.strptime(stamp, '%Y-%m-%d_%H%M')
            today_override = dt.date()
        except Exception:
            today_override = None
    parser = CAVALthrombKPIParser(csv_path, today_override=today_override)
    report = parser.generate_weekly_report()
    proms_total = report['follow_ups']['proms_expected']['total']
    proms_completed = report['follow_ups']['proms_expected']['completed']
    proms_pct = (proms_completed / proms_total * 100) if proms_total > 0 else 0.0
    clinical_total = report['follow_ups']['clinical_expected']['total']
    clinical_completed = report['follow_ups']['clinical_expected']['completed']
    clinical_pct = (clinical_completed / clinical_total * 100) if clinical_total > 0 else 0.0
    baseline = report['baseline_forms']
    return {
        'proms': {'pct': proms_pct, 'completed': proms_completed, 'total': proms_total},
        'clinical': {'pct': clinical_pct, 'completed': clinical_completed, 'total': clinical_total},
        'baseline': {'pct': baseline.get('percentage', 0.0), 'completed': baseline.get('completed_forms', 0), 'total': baseline.get('total_forms', 0)}
    }


def build_comparisons(curr: dict, prev: dict) -> dict:
    """Return WoW deltas and direction for proms, clinical, baseline."""
    def comp(c, p):
        delta = c['pct'] - p['pct']
        direction = 'up' if delta > 0 else ('down' if delta < 0 else 'flat')
        return {
            'current': c,
            'previous': p,
            'delta_pct': delta,
            'direction': direction
        }
    return {
        'proms': comp(curr['proms'], prev['proms']),
        'clinical': comp(curr['clinical'], prev['clinical']),
        'baseline': comp(curr['baseline'], prev['baseline'])
    }
import os
import hashlib
from datetime import datetime, timedelta
import csv
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
import re
from kpi_parser import CAVALthrombKPIParser
from email_template import generate_html_email, generate_text_email
from recruitment_chart import save_chart_from_series
import shutil
import glob
import subprocess
import sys


def load_recipients_from_csv(csv_path: str) -> list:
    """Load recipients from a CSV file with at least an 'email' column."""
    recipients = []
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"Recipients CSV not found: {csv_path}")
    # Use utf-8-sig to gracefully handle BOM in Windows-edited CSVs
    with open(csv_path, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Be forgiving about header casing
            email = (row.get('email') or row.get('Email') or row.get('EMAIL') or '').strip()
            name = (row.get('name') or row.get('Name') or row.get('NAME') or '').strip()
            if email:
                recipients.append({'email': email, 'name': name})
    if not recipients:
        raise ValueError("No recipients found in CSV (need an 'email' column)")
    return recipients


def generate_inline_html(kpi_data: dict, html_content: str, inline_image_path: str | None) -> str:
    """If a chart image is present, swap its src to cid for inline embedding."""
    if not inline_image_path:
        return html_content
    chart_rel = kpi_data.get('chart_image_rel')
    if not chart_rel:
        return html_content
    html = html_content
    # Replace src with cid
    html = html.replace(f'src="{chart_rel}"', f'src="cid:{chart_rel}"')
    # Ensure width="600" is present on the chart IMG
    html = html.replace(f'src="cid:{chart_rel}"', f'width="600" src="cid:{chart_rel}"', 1)
    # Ensure display:block is in the IMG style (for Outlook rendering)
    html = html.replace('style="max-width:100%; height:auto; border:1px solid #e9ecef;"',
                        'style="display:block; max-width:100%; height:auto; border:1px solid #e9ecef;"')
    # Prefix main title with emoji
    html = html.replace('>CAVALthromb Weekly KPI Report<', '>🏇 CAVALthromb Weekly KPI Report<')
    # Inject week-over-week notes under metric titles if comparisons available
    comps = kpi_data.get('comparisons') or {}
    def build_note(section_key: str) -> str:
        c = comps.get(section_key)
        if not c:
            return ''
        prev = c.get('previous') or {}
        pct = prev.get('pct', 0.0)
        comp = prev.get('completed', 0)
        tot = prev.get('total', 0)
        direction = c.get('direction', 'flat')
        sym = '▲' if direction == 'up' else ('▼' if direction == 'down' else '–')
        color = '#155724' if direction == 'up' else ('#721c24' if direction == 'down' else '#6c757d')
        pct_str = "--" if tot == 0 else f"{pct:.0f}"
        return f"<div style=\"font-size:12px; color:{color};\">Last week: {pct_str}% {comp} of {tot} {sym}</div>"
    # Reorder lines: show 'This week: X of Y' first, then 'Last week: ...'
    # Build current strings from kpi_data
    proms_cur_c = (kpi_data.get('follow_ups') or {}).get('proms_expected', {}).get('completed', 0)
    proms_cur_t = (kpi_data.get('follow_ups') or {}).get('proms_expected', {}).get('total', 0)
    clinical_cur_c = (kpi_data.get('follow_ups') or {}).get('clinical_expected', {}).get('completed', 0)
    clinical_cur_t = (kpi_data.get('follow_ups') or {}).get('clinical_expected', {}).get('total', 0)
    base_cur_c = (kpi_data.get('baseline_forms') or {}).get('completed_forms', 0)
    base_cur_t = (kpi_data.get('baseline_forms') or {}).get('total_forms', 0)

    # Replace the existing current lines to include 'This week:' and append last-week note after them
    html = html.replace(f">{proms_cur_c} of {proms_cur_t}</div>", f">This week: {proms_cur_c} of {proms_cur_t}</div>{build_note('proms')}")
    # Remove legacy Shiny "Fix these!" injection; links are now embedded in the template using STREAMLIT_BASE_URL
    html = html.replace(f">{clinical_cur_c} of {clinical_cur_t}</div>", f">This week: {clinical_cur_c} of {clinical_cur_t}</div>{build_note('clinical')}")
    html = html.replace(f">{base_cur_c} of {base_cur_t}</div>", f">This week: {base_cur_c} of {base_cur_t}</div>{build_note('baseline')}")
    # Post-process Issues section labels: remove bracketed field refs
    html = html.replace('NHS Number (encrypted) (enr_pid)', 'NHS Number (encrypted)')
    html = html.replace('Enrolment date (enr_dat)', 'Enrolment date')
    html = html.replace('Participant email (enr_ema)', 'Participant email')
    html = html.replace('Site name (rar_mdt)', 'Site name')
    # Remove Surgery date row entirely (not needed at this time)
    html = re.sub(r"<tr><td[^>]*>Surgery date \(sur_dat\)</td><td[^>]*>[^<]*</td></tr>", "", html)
    return html


def send_report_via_gmail(subject: str, html_content: str, recipients_csv: str, inline_image_path: str | None = None):
    """Send the HTML report via Gmail SMTP. Credentials are read from sensitive_info.py.
    - recipients_csv: CSV with header 'email' (and optional 'name')
    - inline_image_path: path to a PNG to embed inline with cid matching its basename
    """
    try:
        import sensitive_info  # should define GMAIL_USER and GMAIL_APP_PASSWORD
        gmail_user = sensitive_info.GMAIL_USER
        gmail_pass = sensitive_info.GMAIL_APP_PASSWORD
    except Exception as e:
        raise RuntimeError("Missing or invalid sensitive_info.py (GMAIL_USER, GMAIL_APP_PASSWORD)") from e

    recipients = load_recipients_from_csv(recipients_csv)

    # Send via Gmail SMTP (build a fresh message per recipient)
    with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
        server.login(gmail_user, gmail_pass)
        for r in recipients:
            to_email = r['email']
            # Build message
            msg = MIMEMultipart('related')
            msg['Subject'] = subject
            msg['From'] = gmail_user
            msg['To'] = to_email

            alt = MIMEMultipart('alternative')
            # Plain text fallback (very basic)
            alt.attach(MIMEText("Weekly KPI report attached in HTML.", 'plain', 'utf-8'))
            # HTML body
            alt.attach(MIMEText(html_content, 'html', 'utf-8'))
            msg.attach(alt)

            # Inline chart image
            if inline_image_path and os.path.exists(inline_image_path):
                with open(inline_image_path, 'rb') as f:
                    img = MIMEImage(f.read(), _subtype='png')
                    cid = os.path.basename(inline_image_path)
                    img.add_header('Content-ID', f'<{cid}>')
                    img.add_header('Content-Disposition', 'inline', filename=cid)
                    msg.attach(img)

            server.sendmail(gmail_user, [to_email], msg.as_string())



# Report configuration
REPORT_CONFIG = {
    'subject_prefix': '[Draft] 🏇 CAVALthromb Weekly KPI Report',
    'output_dir': 'output',
    'html_filename': 'weekly_kpi_report.html',
    'text_filename': 'weekly_kpi_report.txt'
}


def save_html_report(html_content: str, text_content: str, subject: str, 
                    output_dir: str = 'output') -> dict:
    """Save HTML and text reports to files."""
    try:
        # Ensure output directory exists
        os.makedirs(output_dir, exist_ok=True)
        
        # Generate filenames with timestamp
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        html_filename = f"kpi_report_{timestamp}.html"
        text_filename = f"kpi_report_{timestamp}.txt"
        
        # Also save as latest versions
        latest_html = REPORT_CONFIG['html_filename']
        latest_text = REPORT_CONFIG['text_filename']
        
        # Save timestamped HTML file
        html_path = os.path.join(output_dir, html_filename)
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        # Save latest HTML file
        latest_html_path = os.path.join(output_dir, latest_html)
        with open(latest_html_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        # Save timestamped text file
        text_path = os.path.join(output_dir, text_filename)
        with open(text_path, 'w', encoding='utf-8') as f:
            f.write(text_content)
        
        # Save latest text file
        latest_text_path = os.path.join(output_dir, latest_text)
        with open(latest_text_path, 'w', encoding='utf-8') as f:
            f.write(text_content)
        
        print(f"Reports saved successfully:")
        print(f"  HTML: {html_path}")
        print(f"  Text: {text_path}")
        print(f"  Latest HTML: {latest_html_path}")
        print(f"  Latest Text: {latest_text_path}")
        
        return {
            'success': True,
            'html_path': html_path,
            'text_path': text_path,
            'latest_html_path': latest_html_path,
            'latest_text_path': latest_text_path
        }
        
    except Exception as e:
        print(f"Error saving reports: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def generate_weekly_html_report(csv_path: str = 'data/cavalthromb_report_1291.csv',
                               output_dir: str = 'output') -> dict:
    """Generate KPI report and save as HTML files."""
    
    try:
        # Refresh REDCap data first (default behavior)
        try:
            run_downloader()
        except Exception as e:
            print(f"[WARN] Download step failed: {e}")
        
        # Show details of the current CSV being used
        try:
            if os.path.exists(csv_path):
                mtime = datetime.fromtimestamp(os.path.getmtime(csv_path)).strftime('%Y-%m-%d %H:%M:%S')
                size_kb = os.path.getsize(csv_path) / 1024.0
                print(f"[DATA] Current CSV: {csv_path} | mtime={mtime} | size={size_kb:.1f} KB")
            else:
                print(f"[DATA][WARN] CSV not found at expected path: {csv_path}")
        except Exception as e:
            print(f"[DATA][WARN] Could not stat CSV: {e}")

        # Generate KPI data
        print("Parsing CAVALthromb data...")
        parser = CAVALthrombKPIParser(csv_path)
        kpi_data = parser.generate_weekly_report()
        # Diagnostics: print PROMs expected numerator/denominator for verification
        try:
            pe = (kpi_data.get('follow_ups') or {}).get('proms_expected') or {}
            print(f"[DIAG] PROMs Expected: {pe.get('completed', 0)} of {pe.get('total', 0)} ({(pe.get('completed',0)/pe.get('total',1)*100):.0f}% if total>0)")
        except Exception:
            pass
        # Archive a copy of the CSV for next week's comparison
        try:
            archive_csv_copy(csv_path)
        except Exception as e:
            print(f"[WARN] Could not archive CSV: {e}")
        
        # Attach last week's comparison metrics if an archive exists
        try:
            prev_path = find_previous_archive()
            if prev_path:
                # Log datasets being compared
                try:
                    base = os.path.basename(prev_path)
                    stamp = base.split('IR1CAVALThromb_DATA_')[1].split('.csv')[0]
                    prev_dt = datetime.strptime(stamp, '%Y-%m-%d_%H%M')
                    print(f"[COMPARE] Current CSV: {csv_path}")
                    print(f"[COMPARE] Previous CSV: {prev_path} (as-of {prev_dt.strftime('%Y-%m-%d %H:%M')})")
                except Exception:
                    print(f"[COMPARE] Current CSV: {csv_path}")
                    print(f"[COMPARE] Previous CSV: {prev_path}")
                # Print quick file hashes and line counts to verify differences
                try:
                    def sha256(p: str) -> str:
                        h = hashlib.sha256()
                        with open(p, 'rb') as f:
                            for chunk in iter(lambda: f.read(8192), b''):
                                h.update(chunk)
                        return h.hexdigest()[:16]
                    def line_count(p: str) -> int:
                        with open(p, 'r', encoding='utf-8') as f:
                            return max(0, sum(1 for _ in f) - 1)
                    cur_hash, cur_lines = sha256(csv_path), line_count(csv_path)
                    prev_hash, prev_lines = sha256(prev_path), line_count(prev_path)
                    print(f"[COMPARE] Current sha256={cur_hash} lines={cur_lines} | Previous sha256={prev_hash} lines={prev_lines}")
                except Exception as e:
                    print(f"[COMPARE][WARN] Could not compute file hashes/lines: {e}")
                prev = build_kpi_summary(prev_path)
                curr = build_kpi_summary(csv_path)
                # Print summary numbers to verify week-to-week values
                try:
                    print(f"[COMPARE][CUR]    PROMs: {curr['proms']} | Clinical: {curr['clinical']} | Baseline: {curr['baseline']}")
                    print(f"[COMPARE][PREV]   PROMs: {prev['proms']} | Clinical: {prev['clinical']} | Baseline: {prev['baseline']}")
                except Exception:
                    pass
                kpi_data['comparisons'] = build_comparisons(curr, prev)
            else:
                print("[COMPARE] No previous archive found. Skipping week-over-week comparison.")
                # List any existing archives to aid debugging
                try:
                    print(f"[COMPARE] Available archives: {sorted([p for p in glob.glob(os.path.join('data','IR1CAVALThromb_DATA_*.csv'))])}")
                except Exception:
                    pass
                kpi_data['comparisons'] = {}
        except Exception as e:
            print(f"[WARN] Could not compute week-over-week comparisons: {e}")
        
        # Optionally build cumulative chart image
        chart_rel = None
        series = (kpi_data.get('enrollment') or {}).get('cumulative_series') or []
        if series:
            try:
                print(f"[INFO] Generating recruitment chart from {len(series)} data points...")
                os.makedirs(output_dir, exist_ok=True)
                chart_rel = 'recruitment_cumulative.png'
                chart_path = os.path.join(output_dir, chart_rel)
                save_chart_from_series(series, chart_path, title="Cumulative Recruitment")
                # Provide relative path for HTML in same output folder
                kpi_data['chart_image_rel'] = chart_rel
                print(f"[SUCCESS] Chart saved to {chart_path}")
            except Exception as e:
                print(f"[WARN] Could not generate chart image: {e}")
                import traceback
                traceback.print_exc()
        else:
            print("[WARN] No cumulative series data available for chart generation")

        # Generate report content
        print("Generating HTML and text reports...")
        html_content = generate_html_email(kpi_data)
        text_content = generate_text_email(kpi_data)
        
        # Create subject line with date
        today = datetime.now()
        # Subject: use today's date instead of week range
        subject = f"{REPORT_CONFIG['subject_prefix']} - {today.strftime('%d %b %Y')}"
        
        # Save report files
        save_result = save_html_report(
            html_content=html_content,
            text_content=text_content,
            subject=subject,
            output_dir=output_dir
        )
        
        if save_result['success']:
            print("Weekly KPI report files generated successfully!")
        else:
            print(f"Failed to save report files: {save_result['error']}")
        
        return {
            'success': save_result['success'],
            'kpi_data': kpi_data,
            'subject': subject,
            'files': save_result if save_result['success'] else None,
            'error': save_result.get('error')
        }
        
    except Exception as e:
        print(f"Error generating report: {str(e)}")
        return {
            'success': False,
            'error': str(e)
        }


def main():
    """Main function to generate weekly HTML report."""
    
    # Ensure output directory exists
    os.makedirs('output', exist_ok=True)
    
    # Check if data file exists
    csv_path = 'data/cavalthromb_report_1291.csv'
    if not os.path.exists(csv_path):
        print(f"Data file not found: {csv_path}")
        print("Please run download_cavalthromb_data.py first to fetch the latest data")
        return
    
    # Generate report
    result = generate_weekly_html_report(
        csv_path=csv_path,
        output_dir='output'
    )
    
    if result['success']:
        print("\n=== Report Summary ===")
        kpi_data = result['kpi_data']
        print(f"Report Date: {kpi_data['report_date']}")
        print(f"Total Enrolled: {kpi_data['enrollment']['total_enrolled']}")
        print(f"Weekly Increment: {kpi_data['enrollment']['weekly_increment']}")
        print(f"PROMs Due: {kpi_data['follow_ups']['proms_summary']['total_due']}")
        print(f"Clinical F/U Due: {kpi_data['follow_ups']['clinical_summary']['total_due']}")
        print(f"Cohort Size: {kpi_data['cohort_snapshot']['total_patients']}")
        
        # Site breakdown
        if kpi_data['enrollment']['site_breakdown']:
            print(f"\nEnrollment by Site:")
            for site, count in kpi_data['enrollment']['site_breakdown'].items():
                print(f"  {site}: {count}")
        
        print(f"\n=== Generated Files ===")
        files = result['files']
        print(f"Latest HTML: {files['latest_html_path']}")
        print(f"Latest Text: {files['latest_text_path']}")
        print(f"Timestamped HTML: {files['html_path']}")
        print(f"Timestamped Text: {files['text_path']}")
        
        # Send the report via Gmail using recipients CSV
        try:
            recipients_csv = 'recipients.csv'  # local CSV with 'email' column (and optional 'name')
            inline_image_path = None
            chart_rel = result['kpi_data'].get('chart_image_rel')
            if chart_rel:
                # image is saved in the same output directory
                inline_image_path = os.path.join(REPORT_CONFIG['output_dir'], chart_rel)
            # Re-generate HTML body from kpi_data for emailing
            html_body = generate_html_email(kpi_data)
            send_report_via_gmail(
                subject=result['subject'],
                html_content=generate_inline_html(result['kpi_data'], html_body, inline_image_path),
                recipients_csv=recipients_csv,
                inline_image_path=inline_image_path
            )
            print("[EMAIL] Report sent via Gmail to recipients in recipients.csv")
        except Exception as e:
            print(f"[EMAIL][WARN] Could not send email: {e}")

    else:
        print(f"Report generation failed: {result['error']}")


if __name__ == "__main__":
    main()
