"""
Debug consistency between Total Enrolled, Centres Breakdown, and Cumulative Recruitment.
Ensures all use the unified enrolled definition: enr_dat present AND enr_pid not blank.
"""
from kpi_parser import CAVALthrombKPIParser


def main():
    csv_path = 'data/cavalthromb_report_1291.csv'
    parser = CAVALthrombKPIParser(csv_path)
    report = parser.generate_weekly_report()

    enrollment = report['enrollment']
    total = enrollment['total_enrolled']
    weekly = enrollment['weekly_increment']
    site = enrollment['site_breakdown']
    series = enrollment['cumulative_series']

    print('=' * 80)
    print('ENROLLMENT CONSISTENCY DEBUG')
    print('=' * 80)
    print(f"Total Enrolled (unified): {total}")
    print(f"Weekly Increment: {weekly}")

    # Centres breakdown sum
    site_sum = sum(site.values()) if site else 0
    print(f"Centres Breakdown sum: {site_sum}")
    if total != site_sum:
        print("[WARN] Centres breakdown does not sum to Total Enrolled")
        print(f"Breakdown: {site}")

    # Cumulative series last value
    cum_last = series[-1]['cumulative'] if series else 0
    print(f"Cumulative series last value: {cum_last}")
    if total != cum_last:
        print("[WARN] Cumulative last value differs from Total Enrolled")

    # Extra checks: unknown site count presence
    if site and 'Unknown' in site:
        print(f"Unknown site count present: {site['Unknown']}")

    print('\nChecks:')
    print(f" - Total == Site sum? {'OK' if total == site_sum else 'MISMATCH'}")
    print(f" - Total == Cumulative last? {'OK' if total == cum_last else 'MISMATCH'}")


if __name__ == '__main__':
    main()
