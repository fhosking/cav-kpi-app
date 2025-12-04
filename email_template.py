from datetime import datetime, timedelta
from typing import Dict
import html
from sensitive_info import STREAMLIT_BASE_URL


def generate_html_email(kpi_data: Dict) -> str:
    """Generate Outlook-safe HTML for the weekly KPI report using tables and inline styles."""

    enrollment = kpi_data['enrollment']
    follow_ups = kpi_data['follow_ups']
    cohort = kpi_data['cohort_snapshot']
    report_date = kpi_data['report_date']

    # Precompute safe display strings
    age_stats = cohort.get('age_stats', {})
    median_age = age_stats.get('median')
    median_age_str = f"{median_age:.0f}" if median_age is not None else "N/A"
    age_range_str = age_stats.get('range') or 'N/A'

    # Calculate week range (Friday-to-Friday inclusive, assuming script runs on Friday)
    today = datetime.strptime(report_date, '%Y-%m-%d')
    # End of reporting window is today (Friday)
    week_end = today
    # Start is 7 days before end (previous Friday)
    week_start = week_end - timedelta(days=7)
    week_range = f"{week_start.strftime('%d %b')} - {week_end.strftime('%d %b %Y')}"

    # Helper to sanitize labels
    def esc(x):
        return html.escape(str(x))

    # Build enrollment by site rows (if any)
    site_rows = ""
    if enrollment.get('site_breakdown'):
        for site, count in enrollment['site_breakdown'].items():
            percentage = (count / enrollment['total_enrolled'] * 100) if enrollment['total_enrolled'] > 0 else 0
            site_rows += (
                f"<tr>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef;\">{esc(site)}</td>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right;\">{count}</td>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right; color:#6c757d;\">{percentage:.0f}%</td>"
                f"</tr>"
            )

    # Build distributions
    def build_distribution_rows(dist: Dict[str, int], total: int) -> str:
        rows = ""
        for label, count in dist.items():
            pct = (count / total * 100) if total > 0 else 0
            rows += (
                f"<tr>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef;\">{esc(label)}</td>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right;\">{count}</td>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right; color:#6c757d;\">{pct:.0f}%</td>"
                f"</tr>"
            )
        return rows

    hist_rows = build_distribution_rows(cohort.get('histology_distribution', {}), cohort.get('total_patients', 0))
    treat_rows = build_distribution_rows(cohort.get('treatment_distribution', {}), cohort.get('total_patients', 0))

    # Comorbidity rows (only nonzero)
    comorbidity_rows = ""
    for label, count in (cohort.get('comorbidity_counts') or {}).items():
        if count and cohort.get('total_patients', 0) > 0:
            pct = count / cohort['total_patients'] * 100
            comorbidity_rows += (
                f"<tr>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef;\">{esc(label)}</td>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right;\">{count}</td>"
                f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right; color:#6c757d;\">{pct:.0f}%</td>"
                f"</tr>"
            )

    # Sex distribution rows
    sex_rows = ""
    total_patients = cohort.get('total_patients', 0)
    for sex, count in (cohort.get('sex_distribution') or {}).items():
        pct = (count / total_patients * 100) if total_patients > 0 else 0
        sex_rows += (
            f"<tr><td style=\"padding:2px 0 2px 8px; color:#6c757d;\">{esc(sex)}: {count} ({pct:.0f}%)</td></tr>"
        )

    # Metrics
    total_enrolled = enrollment.get('total_enrolled', 0)
    weekly_increment = enrollment.get('weekly_increment', 0)
    # Use expected (all timepoints past threshold) for completion percentages
    proms_expected_total = follow_ups.get('proms_expected', {}).get('total', 0)
    proms_expected_completed = follow_ups.get('proms_expected', {}).get('completed', 0)
    proms_pct = (proms_expected_completed / proms_expected_total * 100) if proms_expected_total > 0 else 0
    clinical_expected_total = follow_ups.get('clinical_expected', {}).get('total', 0)
    clinical_expected_completed = follow_ups.get('clinical_expected', {}).get('completed', 0)
    clinical_pct = (clinical_expected_completed / clinical_expected_total * 100) if clinical_expected_total > 0 else 0
    # Window-limited (next 30 days) summaries used in the Follow-ups section
    proms_due = follow_ups.get('proms_summary', {}).get('total_due', 0)
    proms_completed = follow_ups.get('proms_summary', {}).get('completed', 0)
    clinical_due = follow_ups.get('clinical_summary', {}).get('total_due', 0)
    clinical_completed = follow_ups.get('clinical_summary', {}).get('completed', 0)
    
    baseline_forms = kpi_data.get('baseline_forms', {})
    baseline_pct = baseline_forms.get('percentage', 0)
    # Issues/missing data summary
    issues = kpi_data.get('issues', {})
    missing = issues.get('missing', {})
    email_availability_pct = issues.get('email_availability_pct', 0)

    # Site filter for local reports (appended as ?site=<dag> to Streamlit URLs)
    site_filter = kpi_data.get('site_filter') or ''
    site_query = f'?site={html.escape(site_filter)}' if site_filter else ''

    # Helper to format percentage: "--" if total is 0, otherwise formatted number
    def fmt_pct(pct: float, total: int) -> str:
        return "--" if total == 0 else f"{pct:.0f}"

    # Helper to build "Fix these!" or smiley if 100% or N/A if 0 of 0
    def fix_link_or_smiley(pct: float, total: int, page: str) -> str:
        if total == 0:
            # No items to track; show checkmark indicating no action needed
            return '<div style="margin-top:6px; font-size:16px;">✓</div>'
        if pct >= 100:
            return '<div style="margin-top:6px; font-size:16px;">😊</div>'
        if not STREAMLIT_BASE_URL:
            return ''
        url = f"{html.escape(str(STREAMLIT_BASE_URL).rstrip('/'))}/{page}{site_query}"
        return f'<div style="margin-top:6px;"><a href="{url}" style="font-size:12px; font-weight:normal; text-decoration:underline;">Fix these!</a></div>'

    # HTML (table-based, inline styles)
    
    # Build cumulative recruitment section: prefer chart image if provided
    chart_rel = kpi_data.get('chart_image_rel')
    series = enrollment.get('cumulative_series') or []
    if chart_rel:
        cumulative_section = (
            f"""
          <tr>
            <td style=\"padding:0 20px 20px 20px;\">
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                <tr>
                  <td style=\"background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;\">Cumulative Recruitment</td>
                </tr>
                <tr>
                  <td style=\"padding:10px 14px; text-align:center;\">
                    <img src=\"{esc(chart_rel)}\" alt=\"Cumulative Recruitment\" style=\"max-width:100%; height:auto; border:1px solid #e9ecef;\" />
                  </td>
                </tr>
              </table>
            </td>
          </tr>
            """
        )
    elif series:
        tail = series[-30:]
        max_cum = max((pt.get('cumulative', 0) for pt in tail), default=0) or 1
        bars_rows = ""
        for pt in tail:
            date_label = esc(pt.get('date', ''))
            cum = int(pt.get('cumulative', 0))
            width_pct = min(100, int((cum / max_cum) * 100))
            bars_rows += (
                f"<tr>"
                f"<td style=\"padding:6px 8px; font-size:12px; color:#6c757d; white-space:nowrap;\">{date_label}</td>"
                f"<td style=\"padding:6px 8px; width:100%;\">"
                f"  <div style=\"background-color:#e9ecef; height:10px;\">"
                f"    <div style=\"background-color:#007bff; height:10px; width:{width_pct}%;\"></div>"
                f"  </div>"
                f"</td>"
                f"<td style=\"padding:6px 8px; font-size:12px; color:#2c3e50; text-align:right; white-space:nowrap;\">{cum}</td>"
                f"</tr>"
            )
        cumulative_section = (
            f"""
          <tr>
            <td style=\"padding:0 20px 20px 20px;\">
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                <tr>
                  <td style=\"background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;\">Cumulative Recruitment (Last 30 Days)</td>
                </tr>
                <tr>
                  <td style=\"padding:10px 14px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\">
                      {bars_rows}
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
            """
        )
    else:
        cumulative_section = ""

    # Build PROMs due (not completed) list rows (using window-limited proms_due list)
    proms_due_items = [p for p in (follow_ups.get('proms_due') or []) if not p.get('completed')]
    proms_list_rows = ""
    for item in proms_due_items:
        rid = esc(item.get('patient_id', 'Unknown'))
        due_date = item.get('due_date', '')
        due_str = esc(str(due_date))
        month = item.get('month', '')
        month_str = esc(str(month))
        proms_list_rows += (
            f"<tr>"
            f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef;\">{rid}</td>"
            f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef;\">{due_str}</td>"
            f"<td style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; text-align:right; color:#6c757d;\">{month_str}m</td>"
            f"</tr>"
        )

    # Local/per-site reports: swap out some global-only sections for placeholders
    is_local = bool(kpi_data.get('is_local'))

    if is_local:
        centres_section_html = (
            """
          <tr>
            <td style=\"padding:0 20px 20px 20px;\">
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                <tr>
                  <td style=\"background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;\">Placeholder Section 1</td>
                </tr>
                <tr>
                  <td style=\"padding:10px 14px; color:#6c757d; font-size:13px;\">This section will be added in a future version of this report.</td>
                </tr>
              </table>
            </td>
          </tr>
            """
        )
        proms_section_html = (
            """
          <tr>
            <td style=\"padding:0 20px 20px 20px;\">
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                <tr>
                  <td style=\"background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;\">Placeholder Section 2</td>
                </tr>
                <tr>
                  <td style=\"padding:10px 14px; color:#6c757d; font-size:13px;\">This section will be added in a future version of this report.</td>
                </tr>
              </table>
            </td>
          </tr>
            """
        )
    else:
        centres_section_html = (
            f"""
          <tr>
            <td style=\"padding:0 20px 20px 20px;\">
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                <tr>
                  <td style=\"background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;\">Centres Breakdown</td>
                </tr>
                <tr>
                  <td style=\"padding:10px 14px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\">\n"
            f"                      <tr>\n"
            f"                        <th align=\"left\" style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;\">Site</th>\n"
            f"                        <th align=\"right\" style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;\">Count</th>\n"
            f"                        <th align=\"right\" style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;\">% of total</th>\n"
            f"                      </tr>\n"
            f"                      {site_rows if site_rows else '<tr><td colspan=\"3\" style=\"padding:6px 8px; color:#6c757d;\">No site data</td></tr>'}\n"
            f"                    </table>\n"
            f"                  </td>\n"
            f"                </tr>\n"
            f"              </table>\n"
            f"            </td>\n"
            f"          </tr>\n"
            f"            """
        )
        proms_section_html = (
            f"""
          <tr>
            <td style=\"padding:0 20px 20px 20px;\">
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\"> 
                <tr>
                  <td style=\"background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;\">PROMs Due (Not Completed)</td>
                </tr>
                <tr>
                  <td style=\"padding:10px 14px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\"> \n"
            f"                      <tr>\n"
            f"                        <th align=\"left\" style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;\">Record ID</th>\n"
            f"                        <th align=\"left\" style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;\">Due Date</th>\n"
            f"                        <th align=\"right\" style=\"padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;\">Month</th>\n"
            f"                      </tr>\n"
            f"                      {proms_list_rows if proms_list_rows else '<tr><td colspan=\"3\" style=\"padding:6px 8px; color:#6c757d;\">None due in the current window</td></tr>'}\n"
            f"                    </table>\n"
                  f"                  </td>\n"
                  f"                </tr>\n"
                  f"              </table>\n"
                  f"            </td>\n"
                  f"          </tr>\n"
                  f"            """
        )

    html_out = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset=\"UTF-8\">
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">
  <title>CAVALthromb Weekly KPI Report</title>
</head>
<body style=\"margin:0; padding:0; background-color:#f5f5f5; font-family: Arial, sans-serif;\">
  <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"background-color:#f5f5f5;\">
    <tr>
      <td align=\"center\" style=\"padding:20px;\">
        <table role=\"presentation\" width=\"600\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"width:600px; background-color:#ffffff; border:1px solid #e9ecef;\">
          <tr>
            <td style=\"padding:24px; background-color:#2c3e50; color:#ffffff; text-align:center;\">
              <h1 style=\"margin:0; font-size:22px; font-weight:600;\">CAVALthromb Weekly KPI Report</h1>
              <p style=\"margin:8px 0 0 0; font-size:14px;\">Week of {esc(week_range)} • Generated {esc(today.strftime('%d %B %Y'))}</p>
            </td>
          </tr>

          <tr>
            <td style=\"padding:20px;\">
              <!-- Metrics cards as 2x2 table -->
              <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\">
                <tr>
                  <td width=\"50%\" style=\"padding:8px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                      <tr><td style=\"padding:16px; text-align:center;\">
                        <div style=\"font-size:28px; font-weight:bold; color:#2c3e50;\">{total_enrolled}</div>
                        <div style=\"font-size:12px; color:#6c757d;\">Total Enrolled</div>
                        <div style=\"font-size:12px; color:#155724;\">+{weekly_increment} this week</div>
                      </td></tr>
                    </table>
                  </td>
                  <td width=\"50%\" style=\"padding:8px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                      <tr><td style=\"padding:16px; text-align:center;\">
                        <div style='font-size:28px; font-weight:bold; color:#2c3e50;'>{fmt_pct(proms_pct, proms_expected_total)}%</div>
                        <div style=\"font-size:12px; color:#6c757d;\">PROMs Completed</div>
                        <div style=\"font-size:12px; color:#155724;\">{proms_expected_completed} of {proms_expected_total}</div>
                        {fix_link_or_smiley(proms_pct, proms_expected_total, 'PROMs_Overdue')}
                      </td></tr>
                    </table>
                  </td>
                </tr>
                <tr>
                  <td width=\"50%\" style=\"padding:8px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                      <tr><td style=\"padding:16px; text-align:center;\">
                        <div style='font-size:28px; font-weight:bold; color:#2c3e50;'>{fmt_pct(clinical_pct, clinical_expected_total)}%</div>
                        <div style=\"font-size:12px; color:#6c757d;\">Clinical F/U Completed</div>
                        <div style=\"font-size:12px; color:#155724;\">{clinical_expected_completed} of {clinical_expected_total}</div>
                        {fix_link_or_smiley(clinical_pct, clinical_expected_total, 'Clinical_Follow-ups')}
                      </td></tr>
                    </table>
                  </td>
                  <td width=\"50%\" style=\"padding:8px;\">
                    <table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" style=\"border:1px solid #e9ecef;\">
                      <tr><td style=\"padding:16px; text-align:center;\">
                        <div style='font-size:28px; font-weight:bold; color:#2c3e50;'>{fmt_pct(baseline_pct, baseline_forms.get('total_forms', 0))}%</div>
                        <div style=\"font-size:12px; color:#6c757d;\">Baseline Forms Complete</div>
                        <div style=\"font-size:12px; color:#155724;\">{baseline_forms.get('completed_forms', 0)} of {baseline_forms.get('total_forms', 0)}</div>
                        {fix_link_or_smiley(baseline_pct, baseline_forms.get('total_forms', 0), 'Baseline_Missing')}
                      </td></tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Cumulative recruitment -->
          {cumulative_section}

          <!-- Centres Breakdown -->
          {centres_section_html}

          <!-- PROMs Due (Not Completed) -->
          {proms_section_html}

          <!-- Cohort snapshot -->
          {'' if cohort.get('total_patients', 0) == 0 else f'''
          <tr>
            <td style="padding:0 20px 20px 20px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border:1px solid #e9ecef;">
                <tr>
                  <td colspan="3" style="background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;">Cohort Snapshot ({cohort['total_patients']} patients)</td>
                </tr>
                <tr>
                  <td width="33.33%" valign="top" style="padding:14px; border-right:1px solid #e9ecef;">
                    <div style="font-weight:600; margin-bottom:8px;">Demographics</div>
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                      <tr><td style="padding:4px 0;"><strong>Median Age:</strong> {median_age_str} years</td></tr>
                      <tr><td style="padding:4px 0;"><strong>Age Range:</strong> {esc(age_range_str)}</td></tr>
                      <tr><td style="padding:8px 0 4px 0; color:#6c757d; font-size:12px;"><strong>Sex Distribution</strong></td></tr>
                      {sex_rows if sex_rows else '<tr><td style="padding:2px 0 2px 8px; color:#6c757d;">No data</td></tr>'}
                    </table>
                  </td>
                  <td width="33.33%" valign="top" style="padding:14px; border-right:1px solid #e9ecef;">
                    <div style="font-weight:600; margin-bottom:8px;">Histology</div>
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                      {hist_rows if hist_rows else '<tr><td style="padding:4px 0; color:#6c757d;">No data</td></tr>'}
                    </table>
                  </td>
                  <td width="33.33%" valign="top" style="padding:14px;">
                    <div style="font-weight:600; margin-bottom:8px;">Treatment & Comorbidities</div>
                    <div style="font-weight:600; margin:6px 0 4px 0; font-size:12px; color:#6c757d;">Treatment Approach</div>
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                      {treat_rows if treat_rows else '<tr><td style="padding:4px 0; color:#6c757d;">No data</td></tr>'}
                    </table>
                    <div style="font-weight:600; margin:10px 0 4px 0; font-size:12px; color:#6c757d;">Key Comorbidities</div>
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                      {comorbidity_rows if comorbidity_rows else '<tr><td style="padding:4px 0; color:#6c757d;">No data</td></tr>'}
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          '''}

          <!-- Issues -->
          <tr>
            <td style="padding:0 20px 20px 20px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border:1px solid #e9ecef;">
                <tr>
                  <td style="background-color:#f8f9fa; padding:14px; font-weight:600; color:#2c3e50;">Issues (Missing Key Fields)</td>
                </tr>
                <tr>
                  <td style="padding:10px 14px;">
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                      <tr>
                        <th align="left" style="padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;">Field</th>
                        <th align="right" style="padding:6px 8px; border-bottom:1px solid #e9ecef; background-color:#f8f9fa;">Missing</th>
                      </tr>
                      <tr><td style="padding:6px 8px; border-bottom:1px solid #e9ecef;">NHS Number (encrypted) (enr_pid)</td><td align="right" style="padding:6px 8px; border-bottom:1px solid #e9ecef;">{missing.get('enr_pid', 0)}</td></tr>
                      <tr><td style="padding:6px 8px; border-bottom:1px solid #e9ecef;">Enrolment date (enr_dat)</td><td align="right" style="padding:6px 8px; border-bottom:1px solid #e9ecef;">{missing.get('enr_dat', 0)}</td></tr>
                      <tr><td style="padding:6px 8px; border-bottom:1px solid #e9ecef;">Participant email (enr_ema)</td><td align="right" style="padding:6px 8px; border-bottom:1px solid #e9ecef;">{missing.get('enr_ema', 0)}</td></tr>
                      <tr><td style="padding:6px 8px; border-bottom:1px solid #e9ecef;">Site name (rar_mdt)</td><td align="right" style="padding:6px 8px; border-bottom:1px solid #e9ecef;">{missing.get('rar_mdt', 0)}</td></tr>
                      <tr><td style="padding:6px 8px; border-bottom:1px solid #e9ecef;">Surgery date (sur_dat)</td><td align="right" style="padding:6px 8px; border-bottom:1px solid #e9ecef;">{missing.get('sur_dat', 0)}</td></tr>
                    </table>
                    <div style="margin-top:10px; color:#6c757d;">Email availability: <strong>{email_availability_pct:.0f}%</strong> of all records</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style=\"padding:16px 20px 24px 20px; background-color:#f8f9fa; color:#6c757d; text-align:center; font-size:12px;\">
              <div><strong style=\"color:#2c3e50;\">CAVALthromb Study Team</strong></div>
              <div style=\"margin-top:6px;\">Questions or suggestions for additional features? Please send your feedback to help improve these reports.</div>
              <div style=\"margin-top:8px;\">Report generated automatically on {esc(today.strftime('%d %B %Y at %H:%M'))}</div>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return html_out


def generate_text_email(kpi_data: Dict) -> str:
    """Generate plain text version of the email for fallback."""
    enrollment = kpi_data['enrollment']
    follow_ups = kpi_data['follow_ups']
    cohort = kpi_data['cohort_snapshot']
    report_date = kpi_data['report_date']
    
    # Precompute safe display strings
    age_stats = cohort.get('age_stats', {})
    median_age = age_stats.get('median')
    median_age_str = f"{median_age:.0f}" if median_age is not None else "N/A"
    age_range_str = age_stats.get('range') or 'N/A'
    
    today = datetime.strptime(report_date, '%Y-%m-%d')
    week_start = today - timedelta(days=today.weekday())
    week_end = week_start + timedelta(days=6)
    week_range = f"{week_start.strftime('%d %b')} - {week_end.strftime('%d %b %Y')}"
    
    baseline_forms_text = kpi_data.get('baseline_forms', {})
    proms_pct_text = (follow_ups['proms_summary']['completed'] / follow_ups['proms_summary']['total_due'] * 100) if follow_ups['proms_summary']['total_due'] > 0 else 0
    clinical_pct_text = (follow_ups['clinical_summary']['completed'] / follow_ups['clinical_summary']['total_due'] * 100) if follow_ups['clinical_summary']['total_due'] > 0 else 0
    
    text = f"""
[Draft] CAVALthromb Key Performance Indicators
Week of {week_range} • Generated {today.strftime('%d %B %Y')}

=== KEY METRICS ===
Total Enrolled: {enrollment['total_enrolled']} (+{enrollment['weekly_increment']} this week)
PROMs Completed: {proms_pct_text:.0f}% ({follow_ups['proms_summary']['completed']} of {follow_ups['proms_summary']['total_due']})
Clinical F/U Completed: {clinical_pct_text:.0f}% ({follow_ups['clinical_summary']['completed']} of {follow_ups['clinical_summary']['total_due']})
Baseline Forms Complete: {baseline_forms_text.get('percentage', 0):.0f}% ({baseline_forms_text.get('completed_forms', 0)} of {baseline_forms_text.get('total_forms', 0)})

=== ENROLLMENT BY SITE ===
"""
    
    for site, count in enrollment['site_breakdown'].items():
        percentage = (count / enrollment['total_enrolled'] * 100) if enrollment['total_enrolled'] > 0 else 0
        text += f"{site}: {count} ({percentage:.1f}%)\n"
    
    text += f"""
=== FOLLOW-UPS (Next 30 Days) ===
Patient Reported Outcomes (PROMs):
  - Total Due: {follow_ups['proms_summary']['total_due']}
  - Completed: {follow_ups['proms_summary']['completed']}
  - Outstanding: {follow_ups['proms_summary']['total_due'] - follow_ups['proms_summary']['completed']}
  - Overdue: {follow_ups['proms_summary']['overdue']}

Clinical Follow-ups:
  - Total Due: {follow_ups['clinical_summary']['total_due']}
  - Completed: {follow_ups['clinical_summary']['completed']}
  - Outstanding: {follow_ups['clinical_summary']['total_due'] - follow_ups['clinical_summary']['completed']}
  - Overdue: {follow_ups['clinical_summary']['overdue']}

=== COHORT SNAPSHOT ({cohort['total_patients']} patients) ===
Demographics:
  - Median Age: {median_age_str} years
  - Age Range: {age_range_str}
"""
    
    for sex, count in cohort['sex_distribution'].items():
        percentage = (count / cohort['total_patients'] * 100) if cohort['total_patients'] > 0 else 0
        text += f"  - {sex}: {count} ({percentage:.1f}%)\n"
    
    text += "\nHistology:\n"
    for histology, count in cohort['histology_distribution'].items():
        percentage = (count / cohort['total_patients'] * 100) if cohort['total_patients'] > 0 else 0
        text += f"  - {histology}: {count} ({percentage:.1f}%)\n"
    
    text += "\nTreatment Approach:\n"
    for treatment, count in cohort['treatment_distribution'].items():
        percentage = (count / cohort['total_patients'] * 100) if cohort['total_patients'] > 0 else 0
        text += f"  - {treatment}: {count} ({percentage:.1f}%)\n"
    
    text += "\nKey Comorbidities:\n"
    for comorbidity, count in cohort['comorbidity_counts'].items():
        if count > 0:
            percentage = (count / cohort['total_patients'] * 100) if cohort['total_patients'] > 0 else 0
            text += f"  - {comorbidity}: {count} ({percentage:.1f}%)\n"
    
    text += f"""
---
CAVALthromb Study Team
Questions or suggestions for additional features? Please send your feedback to help us improve these reports.

Report generated automatically on {today.strftime('%d %B %Y at %H:%M')}
"""
    
    return text
