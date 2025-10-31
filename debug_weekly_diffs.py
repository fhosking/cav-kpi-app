"""
Compare week-over-week form completion differences between the current CSV and
last week's archived CSV in data/ (IR1CAVALThromb_DATA_YYYY-MM-DD_HHMM.csv).

Focus areas:
- Baseline forms completion fields
- PROMs completion fields (m00/m02/m03/m06/m12/m24)
- Clinical follow-up completion fields (currently F06 primary)

Outputs:
- Which records changed per field (prev -> curr)
- Summaries of improvements (incomplete->complete) and regressions (complete->not)

Usage:
  python debug_weekly_diffs.py [--current data/cavalthromb_report_1291.csv] [--previous <path-to-archive>]
If --previous is omitted, the script finds the latest archive older than today.
"""
import argparse
import os
import glob
from datetime import datetime
import pandas as pd
import subprocess
import sys


BASELINE_FORMS = [
    'enrolment_complete',
    'referral_and_registration_complete',
    'preoperative_investigations_complete',
    'overall_management_approach_complete',
    'surgical_approach_complete',
    'postop_pathology_complete',
    'postoperative_discharge_complete',
]

PROM_FORMS = [
    'patient_reported_outcomes_m00_complete',
    'patient_reported_outcomes_m02_complete',
    'patient_reported_outcomes_m03_complete',
    'patient_reported_outcomes_m06_complete',
    'patient_reported_outcomes_m12_complete',
    'patient_reported_outcomes_m24_complete',
]

CLINICAL_FORMS = [
    'follow_up_f06_complete',
    'follow_up_f12_complete',
    'follow_up_f18_complete',
    'follow_up_f24_complete',
]

ALL_FIELDS = BASELINE_FORMS + PROM_FORMS + CLINICAL_FORMS


def find_previous_archive(data_dir: str = 'data') -> str | None:
    pattern = os.path.join(data_dir, 'IR1CAVALThromb_DATA_*.csv')
    files = glob.glob(pattern)
    if not files:
        return None
    def parse_dt(p: str):
        base = os.path.basename(p)
        try:
            stamp = base.split('IR1CAVALThromb_DATA_')[1].split('.csv')[0]
            return datetime.strptime(stamp, '%Y-%m-%d_%H%M')
        except Exception:
            return None
    today = datetime.now().date()
    dated = [(p, parse_dt(p)) for p in files]
    dated = [(p, dt) for p, dt in dated if dt is not None and dt.date() < today]
    if not dated:
        return None
    dated.sort(key=lambda x: x[1], reverse=True)
    return dated[0][0]


def load_df(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    # normalize record id column
    rid_col = 'record_id' if 'record_id' in df.columns else None
    if rid_col is None:
        # Try case-insensitive
        for c in df.columns:
            if str(c).lower() == 'record_id':
                rid_col = c
                break
    if rid_col is None:
        raise RuntimeError('record_id column not found in CSV')
    df = df.copy()
    df['_rid'] = df[rid_col].astype(str)
    return df


def norm_complete(val) -> int:
    try:
        v = int(val)
        return 2 if v == 2 else 0
    except Exception:
        return 0


def compare_field(prev: pd.DataFrame, curr: pd.DataFrame, field: str):
    p = prev.set_index('_rid')
    c = curr.set_index('_rid')
    # Consider only records present in BOTH weeks
    rids = sorted(set(p.index) & set(c.index), key=lambda x: (len(x), x))
    changes = []
    improved = 0
    regressed = 0
    for rid in rids:
        pv = norm_complete(p.loc[rid][field]) if (rid in p.index and field in p.columns) else 0
        cv = norm_complete(c.loc[rid][field]) if (rid in c.index and field in c.columns) else 0
        if pv != cv:
            changes.append({'record_id': rid, 'prev': pv, 'curr': cv, 'transition': f'{pv}->{cv}'})
            if pv == 0 and cv == 2:
                improved += 1
            elif pv == 2 and cv == 0:
                regressed += 1
    return changes, improved, regressed


def get_col(df: pd.DataFrame, name: str) -> str | None:
    if name in df.columns:
        return name
    for c in df.columns:
        if str(c).strip().lower() == name:
            return c
    return None


def enrolled_ids(df: pd.DataFrame) -> set[str]:
    """Follow the enrolled definition: enr_dat present AND enr_pid not blank."""
    enr_dat_col = get_col(df, 'enr_dat')
    enr_pid_col = get_col(df, 'enr_pid')
    if enr_dat_col is None or enr_pid_col is None:
        return set()
    mask_enr_dat = df[enr_dat_col].notna() & (df[enr_dat_col].astype(str).str.strip() != '')
    mask_enr_pid = df[enr_pid_col].notna() & (df[enr_pid_col].astype(str).str.strip() != '')
    return set(df.loc[mask_enr_dat & mask_enr_pid, '_rid'].astype(str))


def exclusion_reasons(df: pd.DataFrame, rids: set[str]) -> dict[str, list[str]]:
    """For the given ids, report which enrollment conditions failed."""
    reasons = {}
    enr_dat_col = get_col(df, 'enr_dat')
    enr_pid_col = get_col(df, 'enr_pid')
    for rid in rids:
        row = df[df['_rid'] == rid]
        if row.empty:
            continue
        r = []
        if enr_dat_col:
            v = str(row.iloc[0].get(enr_dat_col, '')).strip()
            if v == '' or pd.isna(row.iloc[0].get(enr_dat_col)):
                r.append('missing enr_dat')
        else:
            r.append('enr_dat col missing')
        if enr_pid_col:
            v = str(row.iloc[0].get(enr_pid_col, '')).strip()
            if v == '' or pd.isna(row.iloc[0].get(enr_pid_col)):
                r.append('missing enr_pid')
        else:
            r.append('enr_pid col missing')
        reasons[rid] = r or ['unknown']
    return reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--current', default='data/cavalthromb_report_1291.csv')
    ap.add_argument('--previous', default='')
    ap.add_argument('--no-refresh', action='store_true', help='Do not refresh REDCap API before running')
    args = ap.parse_args()

    # Refresh data by default
    if not args.no_refresh:
        script = 'download_cavalthromb_data.py'
        if os.path.exists(script):
            print('=== Downloading Latest Data (REDCap API) ===')
            proc = subprocess.run([sys.executable, script], capture_output=True, text=True)
            if proc.returncode != 0:
                print(f"[WARN] Downloader failed: {proc.stderr.strip()}")
            else:
                print(proc.stdout.strip() or '[Downloader] Completed')
        else:
            print(f"[WARN] Downloader not found: {script}")

    current_path = args.current
    previous_path = args.previous or find_previous_archive()

    if not os.path.exists(current_path):
        print(f'[ERR] Current CSV not found: {current_path}')
        return
    if not previous_path or not os.path.exists(previous_path):
        print('[WARN] Previous archive not found. Provide --previous or ensure data/ archive exists.')
        print('Tip: run send_email.py once to create an archive in data/.')
        return

    print('='*80)
    print('WEEK-OVER-WEEK FORM COMPLETION DIFFS')
    print('='*80)
    print(f'Current:  {current_path}')
    print(f'Previous: {previous_path}')

    prev = load_df(previous_path)
    curr = load_df(current_path)

    # Enrollment membership diagnostics
    prev_enrolled = enrolled_ids(prev)
    curr_enrolled = enrolled_ids(curr)
    dropped = sorted(prev_enrolled - curr_enrolled)
    added = sorted(curr_enrolled - prev_enrolled)
    if dropped:
        print(f"\nEnrolled last week but not this week ({len(dropped)}): {', '.join(dropped[:25])}{' ...' if len(dropped)>25 else ''}")
        dr = exclusion_reasons(curr, set(dropped))
        for rid in dropped[:10]:
            print(f"  - {rid}: {', '.join(dr.get(rid, []))}")
    if added:
        print(f"Enrolled this week but not last ({len(added)}): {', '.join(added[:25])}{' ...' if len(added)>25 else ''}")

    sections = [
        ('Baseline Forms', BASELINE_FORMS),
        ('PROMs', PROM_FORMS),
        ('Clinical', CLINICAL_FORMS),
    ]

    for title, fields in sections:
        print('\n' + title.upper())
        print('-'*len(title))
        total_improved = 0
        total_regressed = 0
        for f in fields:
            if f not in prev.columns and f not in curr.columns:
                continue
            changes, improved, regressed = compare_field(prev, curr, f)
            total_improved += improved
            total_regressed += regressed
            if changes:
                print(f'  {f}: {len(changes)} changes (improved {improved}, regressed {regressed})')
                # show a few examples
                head = changes[:10]
                for ch in head:
                    pv = '2' if ch['prev']==2 else '0/blank'
                    cv = '2' if ch['curr']==2 else '0/blank'
                    print(f"     - ID {ch['record_id']}: {pv} -> {cv}")
        print(f'  Summary: improved {total_improved}, regressed {total_regressed}')

    # Baseline denominator check
    prev_base_total = len(prev_enrolled) * len(BASELINE_FORMS)
    curr_base_total = len(curr_enrolled) * len(BASELINE_FORMS)
    print(f"\nBaseline denominator last week: {prev_base_total} ({len(prev_enrolled)} patients x {len(BASELINE_FORMS)} forms)")
    print(f"Baseline denominator this week: {curr_base_total} ({len(curr_enrolled)} patients x {len(BASELINE_FORMS)} forms)")

    # Also list new records present in current but not in previous, and vice versa
    prev_ids = set(prev['_rid'].astype(str))
    curr_ids = set(curr['_rid'].astype(str))
    new_ids = sorted(curr_ids - prev_ids)
    gone_ids = sorted(prev_ids - curr_ids)
    if new_ids:
        print(f"\nNew records this week ({len(new_ids)}): {', '.join(new_ids[:20])}{' ...' if len(new_ids)>20 else ''}")
    if gone_ids:
        print(f"Records missing this week ({len(gone_ids)}): {', '.join(gone_ids[:20])}{' ...' if len(gone_ids)>20 else ''}")


if __name__ == '__main__':
    main()
