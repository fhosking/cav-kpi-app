import os
from typing import List, Dict, Optional
from datetime import datetime, timedelta

import matplotlib.pyplot as plt
import pandas as pd


def _build_colmap(columns) -> Dict[str, str]:
    """Map lowercase column names to original names for case-insensitive access."""
    return {str(c).strip().lower(): c for c in columns}


def _try_parse_date(value: str, fmts: List[str]) -> Optional[datetime]:
    for fmt in fmts:
        try:
            return datetime.strptime(value, fmt)
        except Exception:
            continue
    return None


def build_cumulative_series_from_csv(csv_path: str, lookback_days: int = 365, debug: bool = False,
                                     enr_col: Optional[str] = None, ts_col: Optional[str] = None) -> List[Dict]:
    """Load REDCap export CSV and return cumulative recruitment series.
    Prefers 'enr_dat' (dd/mm/YYYY); falls back to date part of 'enrolment_timestamp' (dd/mm/YYYY HH:MM).
    Returns a list of dicts: {'date': YYYY-MM-DD, 'daily': int, 'cumulative': int}
    Limited to a lookback window for plotting performance.
    """
    df = pd.read_csv(csv_path)

    colmap = _build_colmap(df.columns)
    # Common variants
    enr_key = None
    if enr_col and enr_col.strip().lower() in colmap:
        enr_key = colmap[enr_col.strip().lower()]
    else:
        for k in ['enr_dat', 'enrolment_date', 'enrol_date', 'enrollment_date']:
            if k in colmap:
                enr_key = colmap[k]
                break
    ts_key = None
    if ts_col and ts_col.strip().lower() in colmap:
        ts_key = colmap[ts_col.strip().lower()]
    else:
        for k in ['enrolment_timestamp', 'enrollment_timestamp']:
            if k in colmap:
                ts_key = colmap[k]
                break

    if debug:
        print("[DEBUG] Columns:")
        print(list(df.columns))
        if enr_key:
            nonnull_enr = df[enr_key].notna().sum()
            print(f"[DEBUG] enr_dat-like column '{enr_key}' non-null count: {nonnull_enr}")
            print("[DEBUG] Sample enr_dat values:")
            print(df[enr_key].dropna().astype(str).head(10).to_list())
        else:
            print("[DEBUG] No enr_dat-like column found")
        if ts_key:
            nonnull_ts = df[ts_key].notna().sum()
            print(f"[DEBUG] enrolment_timestamp-like column '{ts_key}' non-null count: {nonnull_ts}")
            print("[DEBUG] Sample timestamp values:")
            print(df[ts_key].dropna().astype(str).head(10).to_list())
        else:
            print("[DEBUG] No enrolment_timestamp-like column found")

    dates = []
    enr_parsed = 0
    ts_parsed = 0
    for _, row in df.iterrows():
        dt: Optional[datetime] = None
        # enr_dat first
        if enr_key:
            enr = row.get(enr_key)
            if pd.notna(enr) and str(enr).strip():
                s = str(enr).strip()
                dt = _try_parse_date(s, [
                    "%d/%m/%Y",
                    "%Y-%m-%d",
                    "%d-%m-%Y",
                ])
                if dt is not None:
                    enr_parsed += 1
        # fallback to enrolment_timestamp
        if dt is None and ts_key:
            ts = row.get(ts_key)
            if pd.notna(ts) and str(ts).strip():
                s = str(ts).strip()
                dt = _try_parse_date(s, [
                    "%d/%m/%Y %H:%M",
                    "%Y-%m-%d %H:%M:%S",
                    "%Y-%m-%d %H:%M",
                    "%d/%m/%Y",  # sometimes date only
                    "%Y-%m-%d",
                ])
        if dt is not None:
            dates.append(dt.date())

    if debug:
        print(f"[DEBUG] Parsed from enr_dat-like: {enr_parsed}")
        print(f"[DEBUG] Parsed from timestamp-like: {ts_parsed}")

    if not dates:
        if debug:
            print("[DEBUG] No parsable dates collected from enr_dat or enrolment_timestamp.")
        return []

    s = pd.Series(1, index=pd.to_datetime(dates))
    daily = s.resample('D').sum().fillna(0).sort_index()

    today = datetime.now().date()
    start = max(daily.index.min().date(), today - timedelta(days=lookback_days))
    daily = daily[pd.to_datetime(start):]

    cumulative = daily.cumsum()
    series = [
        {
            'date': d.date().isoformat(),
            'daily': int(daily.loc[d] if hasattr(daily, 'loc') else 0),
            'cumulative': int(cumulative.loc[d])
        }
        for d in cumulative.index
    ]
    return series


def save_chart_from_series(series: List[Dict], output_path: str, title: str = "Cumulative Recruitment") -> str:
    """Render and save a cumulative recruitment chart from a series list.
    Returns the absolute path to the saved image.
    """
    if not series:
        raise ValueError("Series is empty; cannot render chart.")

    dates = [datetime.fromisoformat(pt['date']) for pt in series]
    cumulative = [pt['cumulative'] for pt in series]

    # Prepend origin point (day before first date, cumulative=0) so chart starts at 0
    if dates:
        from datetime import timedelta
        origin_date = dates[0] - timedelta(days=1)
        dates.insert(0, origin_date)
        cumulative.insert(0, 0)

    # Ensure x-axis terminates at today's date by extending the last point if needed
    today_dt = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if dates and dates[-1].date() < today_dt.date():
        dates.append(today_dt)
        cumulative.append(cumulative[-1])

    # Aim for ~600px wide natural size (Outlook respects natural width more than CSS)
    # 6 inches * 100 dpi = 600px
    plt.figure(figsize=(6, 3))
    plt.plot(dates, cumulative, color="#007bff", linewidth=2)
    plt.fill_between(dates, cumulative, color="#007bff", alpha=0.1)
    plt.title(title, fontsize=12)
    plt.xlabel("Date", fontsize=10)
    plt.ylabel("Cumulative", fontsize=10)
    plt.grid(True, linestyle='--', alpha=0.3)
    
    # Format x-axis as "MMM YY"
    from matplotlib.dates import DateFormatter
    from matplotlib.ticker import MaxNLocator
    ax = plt.gca()
    ax.xaxis.set_major_formatter(DateFormatter("%b %y"))
    # Use integer ticks on Y axis (recruitment counts are whole numbers)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    plt.gcf().autofmt_xdate()  # Rotate labels for readability
    # Lock x-limits to start and today to avoid Outlook expanding due to image scaling
    try:
        ax.set_xlim(dates[0], dates[-1])
    except Exception:
        pass
    
    plt.tight_layout()

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=100, bbox_inches='tight')
    plt.close()
    return os.path.abspath(output_path)


def main():
    """Dev entrypoint: build series from CSV and display the chart window."""
    import argparse

    parser = argparse.ArgumentParser(description="Cumulative Recruitment Chart Dev Runner")
    parser.add_argument('--csv', default='data/cavalthromb_report_1291.csv', help='Path to CSV export')
    parser.add_argument('--days', type=int, default=365, help='Lookback window in days')
    parser.add_argument('--out', default='output/recruitment_cumulative.png', help='Path to save chart image')
    parser.add_argument('--debug', action='store_true', help='Print debug information about date fields')
    args = parser.parse_args()

    series = build_cumulative_series_from_csv(args.csv, args.days, debug=args.debug)
    if not series:
        print("No dates found to plot. Ensure enr_dat or enrolment_timestamp fields exist.")
        return

    img_path = save_chart_from_series(series, args.out)
    print(f"Saved chart to {img_path}")

    # Show interactive window for rapid development
    plt.show()


if __name__ == "__main__":
    main()
