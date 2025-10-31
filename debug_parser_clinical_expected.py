"""
Debug the clinical_expected set coming out of kpi_parser.get_follow_ups_due().
Print the record_ids counted in clinical_expected (month=6), the man_apr_dat,
calendar months, and completion value so we can reconcile with REDCap (should be 2).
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
    if d1 is None or d2 is None:
        return None
    months = (d2.year - d1.year) * 12 + (d2.month - d1.month)
    if d2.day < d1.day:
        months -= 1
    return months


def main():
    csv_path = 'data/cavalthromb_report_1291.csv'
    parser = CAVALthrombKPIParser(csv_path)
    report = parser.generate_weekly_report()
    fu = report['follow_ups']
    enrolled = parser.get_enrolled_df()

    today = date.today()

    # Identify who parser thinks are clinical expected (month=6)
    total = fu.get('clinical_expected', {}).get('total', 0)
    completed = fu.get('clinical_expected', {}).get('completed', 0)
    print("Parser clinical_expected: total={}, completed={}".format(total, completed))

    rows = []
    for _, r in enrolled.iterrows():
        rid = r.get('record_id', 'Unknown')
        man_apr_dt = parse_date_any(r.get('man_apr_dat'))
        mcal = months_diff_calendar(man_apr_dt, today)
        f06 = r.get('follow_up_f06_complete')
        # Re-evaluate the parser's condition
        parser_trigger = (mcal is not None and mcal >= 6)
        rows.append({
            'record_id': rid,
            'man_apr_dat': man_apr_dt.isoformat() if man_apr_dt else None,
            'months_calendar': mcal,
            'follow_up_f06_complete': f06,
            'parser_trigger': parser_trigger,
        })

    out = pd.DataFrame(rows)
    print("\nRecords counted by parser logic (month>=6):")
    print(out[out['parser_trigger']][['record_id','man_apr_dat','months_calendar','follow_up_f06_complete']].to_string(index=False))

    print("\nCount by parser logic:", int(out['parser_trigger'].sum()))


if __name__ == '__main__':
    main()
