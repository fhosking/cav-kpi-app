"""
Debug script to diagnose follow-up calculation issues.
Run this to see what surgery dates exist and why follow-ups aren't being counted.
"""
import pandas as pd
from datetime import datetime, timedelta
from kpi_parser import CAVALthrombKPIParser


def debug_followups():
    """Detailed debugging of follow-up calculations."""
    csv_path = 'data/cavalthromb_report_1291.csv'
    
    print("="*80)
    print("FOLLOW-UP CALCULATION DEBUG")
    print("="*80)
    
    df = pd.read_csv(csv_path)
    today = datetime.now().date()
    
    # Check enrolled patients
    enrolled = df[df['enrolment_timestamp'].notna() & (df['enrolment_timestamp'] != "")]
    print(f"\nTotal enrolled patients: {len(enrolled)}")
    
    # Check for sur_dat column
    if 'sur_dat' not in df.columns:
        print("\n[ERROR] 'sur_dat' column not found in CSV!")
        print(f"Available columns: {list(df.columns)}")
        return
    
    # Check surgery dates
    print(f"\nSurgery date (sur_dat) column exists: Yes")
    sur_dat_count = enrolled['sur_dat'].notna().sum()
    print(f"Patients with non-null sur_dat: {sur_dat_count}")
    
    if sur_dat_count > 0:
        print(f"\nSample sur_dat values:")
        print(enrolled['sur_dat'].dropna().head(10).to_list())
    
    # Detailed analysis of each patient
    print(f"\n{'='*80}")
    print("PATIENT-BY-PATIENT ANALYSIS")
    print(f"{'='*80}")
    
    proms_months = [2, 3, 6, 12, 24]
    clinical_months = [6, 12, 18, 24]
    thirty_days_ahead = today + timedelta(days=30)
    
    for idx, (_, row) in enumerate(enrolled.iterrows(), 1):
        record_id = row.get('record_id', 'Unknown')
        sur_dat = row.get('sur_dat')
        
        print(f"\n--- Patient {idx}: {record_id} ---")
        print(f"  sur_dat: {sur_dat}")
        
        if pd.isna(sur_dat) or str(sur_dat).strip() == "":
            print(f"  [SKIP] No surgery date")
            continue
        
        # Try to parse surgery date
        try:
            surgery_dt = datetime.strptime(str(sur_dat).strip(), "%d/%m/%Y")
            print(f"  Parsed surgery date: {surgery_dt.date()}")
        except Exception as e:
            print(f"  [ERROR] Could not parse sur_dat: {e}")
            continue
        
        # Calculate months since surgery
        diff = datetime.now() - surgery_dt
        months_since = diff.days / 30.44
        print(f"  Months since surgery: {months_since:.1f}")
        
        # Check PROMs
        print(f"\n  PROMs Follow-ups:")
        for month in proms_months:
            target_date = surgery_dt + timedelta(days=month * 30.44)
            due_in_days = (target_date.date() - today).days
            within_window = target_date.date() <= thirty_days_ahead
            past_due = months_since >= month
            
            complete_field = f'patient_reported_outcomes_m{month:02d}_complete'
            is_complete = row.get(complete_field) == 2
            
            status = "✓" if is_complete else "✗"
            window_status = "IN WINDOW" if within_window else "OUT OF WINDOW"
            due_status = "PAST DUE" if past_due else "NOT DUE YET"
            
            print(f"    {month}m: {status} | Due: {target_date.date()} ({due_in_days:+d} days) | {due_status} | {window_status}")
        
        # Check Clinical
        print(f"\n  Clinical Follow-ups:")
        for month in clinical_months:
            target_date = surgery_dt + timedelta(days=month * 30.44)
            due_in_days = (target_date.date() - today).days
            within_window = target_date.date() <= thirty_days_ahead
            past_due = months_since >= month
            
            complete_field = f'follow_up_f{month:02d}_complete'
            is_complete = row.get(complete_field) == 2
            
            status = "✓" if is_complete else "✗"
            window_status = "IN WINDOW" if within_window else "OUT OF WINDOW"
            due_status = "PAST DUE" if past_due else "NOT DUE YET"
            
            print(f"    {month}m: {status} | Due: {target_date.date()} ({due_in_days:+d} days) | {due_status} | {window_status}")
    
    # Run actual parser
    print(f"\n{'='*80}")
    print("ACTUAL PARSER RESULTS")
    print(f"{'='*80}")
    
    parser = CAVALthrombKPIParser(csv_path)
    report = parser.generate_weekly_report()
    
    follow_ups = report['follow_ups']
    print(f"\nPROMs Summary:")
    print(f"  Total due: {follow_ups['proms_summary']['total_due']}")
    print(f"  Completed: {follow_ups['proms_summary']['completed']}")
    print(f"  Overdue: {follow_ups['proms_summary']['overdue']}")
    
    print(f"\nClinical Summary:")
    print(f"  Total due: {follow_ups['clinical_summary']['total_due']}")
    print(f"  Completed: {follow_ups['clinical_summary']['completed']}")
    print(f"  Overdue: {follow_ups['clinical_summary']['overdue']}")
    
    print(f"\n{'='*80}")
    print("KEY INSIGHT")
    print(f"{'='*80}")
    print(f"Current logic: Only counts follow-ups that are:")
    print(f"  1. Past the target month from surgery (months_since >= month)")
    print(f"  2. Due date is within next 30 days (target_date <= {thirty_days_ahead})")
    print(f"\nIf you expect different numbers, the issue is likely:")
    print(f"  - Surgery dates are too old (all follow-ups already passed)")
    print(f"  - Surgery dates are too recent (follow-ups not due yet)")
    print(f"  - The 30-day window is too restrictive")


if __name__ == "__main__":
    debug_followups()
