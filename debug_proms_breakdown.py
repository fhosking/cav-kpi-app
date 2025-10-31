"""
Deep dive: how PROMs Completed is constructed in the current code.

This replicates the logic in kpi_parser.get_follow_ups_due() for PROMs:
- Enrolled definition: enr_dat present AND enr_pid not blank
- Email requirement: enr_ema not blank for any PROM to be expected
- Timepoints: 0 (m00), 2, 3, 6, 12, 24 months
  * m00 anchored to enr_dat (due at enrolment)
  * months > 0 anchored to man_apr_dat (current implementation)
- Months computation for months>0: approximate months = (today - man_apr_dat).days / 30.44

This script prints per-record, per-timepoint rows showing:
- record_id, has_email, enr_dat, man_apr_dat
- month, months_approx, expected?, complete_field, completed?
- reason if not expected (e.g., no email, missing man_apr_dat, threshold not met)

It also prints totals matching the card denominator and numerator:
- proms_expected_total
- proms_expected_completed

Optionally, it also computes calendar-months (REDCap style) for reference.

Usage:
  python debug_proms_breakdown.py [--no-refresh] [--csv data/cavalthromb_report_1291.csv]
"""
import argparse
import os
from datetime import datetime, date
import pandas as pd
import subprocess
import sys


PROM_MONTHS = [0, 2, 3, 6, 12, 24]
PROM_COMPLETE_FIELDS = {
    0: 'patient_reported_outcomes_m00_complete',
    2: 'patient_reported_outcomes_m02_complete',
    3: 'patient_reported_outcomes_m03_complete',
    6: 'patient_reported_outcomes_m06_complete',
    12: 'patient_reported_outcomes_m12_complete',
    24: 'patient_reported_outcomes_m24_complete',
}


def parse_date_any(s: str):
    if pd.isna(s) or str(s).strip() == '':
        return None
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except Exception:
            continue
    return None


def months_approx(from_date: date, to_date: date) -> float | None:
    if not from_date or not to_date:
        return None
    return (to_date - from_date).days / 30.44


def months_calendar(from_date: date, to_date: date) -> int | None:
    if not from_date or not to_date:
        return None
    m = (to_date.year - from_date.year) * 12 + (to_date.month - from_date.month)
    if to_date.day < from_date.day:
        m -= 1
    return m


def load_df(csv_path: str) -> pd.DataFrame:
    return pd.read_csv(csv_path)


def get_colmap(df: pd.DataFrame) -> dict:
    return {str(c).strip().lower(): c for c in df.columns}


def enrolled_df(df: pd.DataFrame) -> pd.DataFrame:
    cm = get_colmap(df)
    enr_dat = cm.get('enr_dat', 'enr_dat')
    enr_pid = cm.get('enr_pid', 'enr_pid')
    mask_enr_dat = df[enr_dat].notna() & (df[enr_dat].astype(str).str.strip() != '')
    mask_enr_pid = df[enr_pid].notna() & (df[enr_pid].astype(str).str.strip() != '')
    return df[mask_enr_dat & mask_enr_pid].copy()


def run_downloader_if_needed(no_refresh: bool):
    if no_refresh:
        return
    script = 'download_cavalthromb_data.py'
    if not os.path.exists(script):
        print(f"[WARN] Downloader not found: {script}")
        return
    print('=== Downloading Latest Data (REDCap API) ===')
    proc = subprocess.run([sys.executable, script], capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"[WARN] Downloader failed: {proc.stderr.strip()}")
    else:
        print(proc.stdout.strip() or '[Downloader] Completed')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default='data/cavalthromb_report_1291.csv')
    ap.add_argument('--no-refresh', action='store_true')
    args = ap.parse_args()

    run_downloader_if_needed(args.no_refresh)

    df = load_df(args.csv)
    today = date.today()

    cm = get_colmap(df)
    enr_dat_col = cm.get('enr_dat', 'enr_dat')
    enr_pid_col = cm.get('enr_pid', 'enr_pid')
    enr_ema_col = cm.get('enr_ema', 'enr_ema')
    man_apr_dat_col = cm.get('man_apr_dat', 'man_apr_dat')

    edf = enrolled_df(df)

    rows = []
    expected_total = 0
    expected_completed = 0

    for _, r in edf.iterrows():
        rid = r.get('record_id', '')
        has_email = pd.notna(r.get(enr_ema_col)) and str(r.get(enr_ema_col)).strip() != ''
        enr_dt = parse_date_any(r.get(enr_dat_col))
        man_dt = parse_date_any(r.get(man_apr_dat_col))

        # m00 at enrolment
        if has_email and enr_dt:
            expected_total += 1
            cfield = PROM_COMPLETE_FIELDS[0]
            comp_val = 2 if r.get(cfield) == 2 else 0
            if comp_val == 2:
                expected_completed += 1
            rows.append({
                'record_id': rid,
                'month': 0,
                'has_email': has_email,
                'enr_dat': enr_dt,
                'man_apr_dat': man_dt,
                'months_approx': 0.0,
                'months_calendar': 0,
                'expected': True,
                'complete_field': cfield,
                'completed': bool(comp_val == 2),
                'reason': ''
            })
        else:
            rows.append({
                'record_id': rid,
                'month': 0,
                'has_email': has_email,
                'enr_dat': enr_dt,
                'man_apr_dat': man_dt,
                'months_approx': None,
                'months_calendar': None,
                'expected': False,
                'complete_field': PROM_COMPLETE_FIELDS[0],
                'completed': False,
                'reason': 'no email or missing enr_dat'
            })

        # months > 0 based on man_apr_dat and email
        for m in [2, 3, 6, 12, 24]:
            cfield = PROM_COMPLETE_FIELDS[m]
            reason = ''
            exp = False
            comp_val = 2 if r.get(cfield) == 2 else 0
            ma = months_approx(man_dt, today)
            mc = months_calendar(man_dt, today)
            if not has_email:
                reason = 'no email'
            elif not man_dt:
                reason = 'missing man_apr_dat'
            elif ma is None:
                reason = 'missing man_apr_dat'
            elif ma >= m:
                exp = True
            else:
                reason = f"threshold not met ({ma:.2f} < {m})"

            if exp:
                expected_total += 1
                if comp_val == 2:
                    expected_completed += 1
            rows.append({
                'record_id': rid,
                'month': m,
                'has_email': has_email,
                'enr_dat': enr_dt,
                'man_apr_dat': man_dt,
                'months_approx': round(ma, 2) if ma is not None else None,
                'months_calendar': mc,
                'expected': exp,
                'complete_field': cfield,
                'completed': bool(comp_val == 2),
                'reason': reason
            })

    out = pd.DataFrame(rows)

    print('='*80)
    print('PROMs EXPECTATION AND COMPLETION BREAKDOWN (CURRENT LOGIC)')
    print('='*80)
    print(f"Expected Total: {expected_total}")
    print(f"Expected Completed: {expected_completed}")
    pct = (expected_completed/expected_total*100) if expected_total>0 else 0.0
    print(f"Completion %: {pct:.0f}%")

    print('\nPer-record first 30 rows:')
    cols = ['record_id','has_email','enr_dat','man_apr_dat','month','months_approx','months_calendar','expected','complete_field','completed','reason']
    print(out[cols].head(30).to_string(index=False))

    print('\nCounts by month (expected vs completed):')
    for m in PROM_MONTHS:
        sub = out[out['month']==m]
        exp = int(sub['expected'].sum())
        comp = int(((sub['completed']) & (sub['expected'])).sum())
        print(f"  m{m:02d}: {comp} of {exp}")

    print('\nTop reasons for exclusion (for expected=False rows):')
    excl = out[out['expected']==False]['reason'].value_counts().head(10)
    for reason, cnt in excl.items():
        print(f"  {reason}: {cnt}")


if __name__ == '__main__':
    main()
