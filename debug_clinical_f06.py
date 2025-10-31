"""
Debug script: compare clinical F06 availability between REDCap logic and current Python logic.

REDCap trigger provided:
  datediff([man_apr_dat], 'today', 'M', true) >= 6

Python (current) trigger in kpi_parser:
  (today - man_apr_dat).days / 30.44 >= 6

This script prints per-record diagnostics and summary counts to reconcile differences.
"""
import pandas as pd
from datetime import datetime, date
from kpi_parser import CAVALthrombKPIParser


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


def months_diff_calendar(d1: date, d2: date) -> int:
    """Full calendar months from d1 to d2, subtract 1 if day-of-month not reached.
    Equivalent to REDCap datediff with 'M' semantics.
    """
    if d1 is None or d2 is None:
        return None
    months = (d2.year - d1.year) * 12 + (d2.month - d1.month)
    if d2.day < d1.day:
        months -= 1
    return months


def main():
    csv_path = 'data/cavalthromb_report_1291.csv'
    today = date.today()

    df = pd.read_csv(csv_path)
    col = lambda name: name if name in df.columns else name  # passthrough

    # Build enrolled set (unified): enr_dat present and enr_pid not blank
    enr_dat_col = 'enr_dat'
    enr_pid_col = 'enr_pid'
    enrolled_mask = (
        df.get(enr_dat_col).notna() & (df.get(enr_dat_col).astype(str).str.strip() != '') &
        df.get(enr_pid_col).notna() & (df.get(enr_pid_col).astype(str).str.strip() != '')
    ) if (enr_dat_col in df.columns and enr_pid_col in df.columns) else pd.Series([True] * len(df))

    man_apr_dat_col = 'man_apr_dat'
    f06_col = 'follow_up_f06_complete'

    print("=" * 80)
    print("CLINICAL F06 AVAILABILITY DEBUG")
    print("=" * 80)

    rows = []
    for _, r in df[enrolled_mask].iterrows():
        rid = r.get('record_id', 'Unknown')
        man_apr_dt = parse_date_any(r.get(man_apr_dat_col))
        m_30 = None
        m_cal = None
        if man_apr_dt:
            delta_days = (today - man_apr_dt).days
            m_30 = delta_days / 30.44
            m_cal = months_diff_calendar(man_apr_dt, today)
        redcap_trigger = (m_cal is not None and m_cal >= 6)
        python_trigger = (m_30 is not None and m_30 >= 6)
        f06_val = r.get(f06_col)
        rows.append({
            'record_id': rid,
            'man_apr_dat': man_apr_dt.isoformat() if man_apr_dt else None,
            'months_30.44': round(m_30, 2) if m_30 is not None else None,
            'months_calendar': m_cal,
            'REDCap_trigger': redcap_trigger,
            'Python_trigger': python_trigger,
            'follow_up_f06_complete': f06_val,
        })

    out = pd.DataFrame(rows)

    print("\nSample (first 12 rows):")
    print(out.head(12).to_string(index=False))

    redcap_count = int(out['REDCap_trigger'].sum())
    python_count = int(out['Python_trigger'].sum())

    print("\nSummary counts:")
    print(f"  REDCap trigger (months_calendar >= 6): {redcap_count}")
    print(f"  Python trigger ((today - date)/30.44 >= 6): {python_count}")

    if redcap_count != python_count:
        print("\n[DIFF] Records with differing triggers:")
        diff = out[out['REDCap_trigger'] != out['Python_trigger']]
        if not diff.empty:
            print(diff[['record_id','man_apr_dat','months_30.44','months_calendar','REDCap_trigger','Python_trigger']].to_string(index=False))
        else:
            print("None")

    print("\nRecords REDCap would count (trigger true):")
    print(out[out['REDCap_trigger']][['record_id','man_apr_dat','months_calendar','follow_up_f06_complete']].to_string(index=False))

    print("\nRecords Python currently counts (trigger true):")
    print(out[out['Python_trigger']][['record_id','man_apr_dat','months_30.44','follow_up_f06_complete']].to_string(index=False))

    print("\nNote: If REDCap shows 2 and Python shows 6, adopting calendar-months logic in code will reconcile.")


if __name__ == '__main__':
    main()
