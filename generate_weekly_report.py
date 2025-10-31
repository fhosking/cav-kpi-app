#!/usr/bin/env python3
"""
CAVALthromb Weekly KPI Report Generator

This script:
1. Downloads the latest data from REDCap
2. Parses KPIs and generates email content
3. Sends weekly report to stakeholders
4. Can be scheduled to run automatically

Usage:
    python generate_weekly_report.py [--no-download] [--no-email] [--preview-only]
"""

import argparse
import os
import sys
from datetime import datetime
import subprocess
import webbrowser
from pathlib import Path

# Import our modules
from send_email import generate_weekly_html_report


def run_data_download():
    """Download latest data from REDCap."""
    print("=== Downloading Latest Data ===")
    try:
        # Run the download script
        result = subprocess.run([
            sys.executable, 
            'download_cavalthromb_data.py'
        ], capture_output=True, text=True, cwd=os.getcwd())
        
        if result.returncode == 0:
            print("[SUCCESS] Data download completed successfully")
            print(result.stdout)
            return True
        else:
            print("[ERROR] Data download failed")
            print(result.stderr)
            return False
            
    except Exception as e:
        print(f"[ERROR] Error running data download: {str(e)}")
        return False


def main():
    """Main function to orchestrate weekly report generation."""
    parser = argparse.ArgumentParser(description='Generate CAVALthromb Weekly KPI Report')
    parser.add_argument('--no-download', action='store_true', 
                       help='Skip data download, use existing data file')
    parser.add_argument('--html-only', action='store_true',
                       help='Generate HTML report files only (default behavior)')
    
    args = parser.parse_args()
    
    print("CAVALthromb Weekly KPI Report Generator")
    print("=" * 50)
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Ensure output directory exists
    os.makedirs('output', exist_ok=True)
    
    # Step 1: Download data (unless skipped)
    if not args.no_download:
        if not run_data_download():
            print("Aborting due to data download failure")
            return 1
    else:
        print("=== Skipping Data Download ===")
        # Check if data file exists
        if not os.path.exists('data/cavalthromb_report_1291.csv'):
            print("[ERROR] No existing data file found. Please run without --no-download first.")
            return 1
        print("[INFO] Using existing data file")
    
    # Step 2: Generate HTML report
    print("\n=== Generating KPI Report ===")
    
    result = generate_weekly_html_report(
        csv_path='data/cavalthromb_report_1291.csv',
        output_dir='output'
    )
    
    if result['success']:
        print("✓ Report generation completed successfully")
        
        # Print summary
        kpi_data = result['kpi_data']
        print(f"\n=== Weekly Summary ===")
        print(f"Report Date: {kpi_data['report_date']}")
        print(f"Total Enrolled: {kpi_data['enrollment']['total_enrolled']}")
        print(f"New This Week: {kpi_data['enrollment']['weekly_increment']}")
        print(f"PROMs Due: {kpi_data['follow_ups']['proms_summary']['total_due']} ({kpi_data['follow_ups']['proms_summary']['completed']} completed)")
        print(f"Clinical F/U Due: {kpi_data['follow_ups']['clinical_summary']['total_due']} ({kpi_data['follow_ups']['clinical_summary']['completed']} completed)")
        print(f"Overdue Items: {kpi_data['follow_ups']['proms_summary']['overdue'] + kpi_data['follow_ups']['clinical_summary']['overdue']}")
        
        # Site breakdown
        if kpi_data['enrollment']['site_breakdown']:
            print(f"\nEnrollment by Site:")
            for site, count in kpi_data['enrollment']['site_breakdown'].items():
                print(f"  {site}: {count}")
        
        print(f"\n=== Generated Files ===")
        files = result['files']
        print(f"✓ Latest HTML: {files['latest_html_path']}")
        print(f"✓ Latest Text: {files['latest_text_path']}")
        print(f"✓ Timestamped HTML: {files['html_path']}")
        print(f"✓ Timestamped Text: {files['text_path']}")
        
        # Automatically open the latest HTML report in the default web browser
        try:
            html_abs = Path(files['latest_html_path']).resolve()
            webbrowser.open(html_abs.as_uri())
            print(f"\n[INFO] Opened report in browser: {html_abs}")
        except Exception as e:
            print(f"\n[WARN] Could not open report in browser automatically: {e}")
            print(f"[INFO] Manually open: {files['latest_html_path']}")
        
        print(f"\n💡 Open {files['latest_html_path']} in your browser to view the report")
        
        print(f"\nCompleted at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        return 0
        
    else:
        print(f"✗ Report generation failed: {result['error']}")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
