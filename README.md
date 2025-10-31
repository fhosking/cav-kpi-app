# CAVALthromb Weekly KPI Email System

Automated weekly KPI reporting system for CAVALthromb stakeholders, generating enrollment metrics, follow-up tracking, and cohort snapshots from REDCap data.

## Features

- **Enrollment Tracking**: Total enrollments and weekly increments by site
- **Follow-up Management**: PROMs and clinical follow-ups due within 30 days
- **Cohort Analytics**: Demographics, histology, staging, and comorbidities
- **Professional Email**: HTML and text email templates with modern styling
- **Automated Delivery**: Outlook integration for scheduled weekly reports

## Setup

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Sensitive Information
Update `sensitive_info.py` with your REDCap credentials:
```python
REDCAP_API_TOKEN = "your_cavalthromb_token_here"
REDCAP_API_URL = "https://redcap.imperial.ac.uk/api/"
```

### 3. Configure Email Recipients
Edit `send_email.py` and update the `EMAIL_CONFIG` section:
```python
EMAIL_CONFIG = {
    'recipients': [
        'stakeholder1@example.com',
        'stakeholder2@example.com'
    ],
    'cc_recipients': [
        'cc1@example.com'
    ],
    'subject_prefix': 'CAVALthromb Weekly KPI Report',
    'sender_name': 'CAVALthromb Study Team'
}
```

## Usage

### Quick Start
Generate a preview report without sending email:
```bash
python generate_weekly_report.py --preview-only
```

### Full Weekly Report
Download data and send email to stakeholders:
```bash
python generate_weekly_report.py
```

### Command Line Options
- `--no-download`: Skip data download, use existing data file
- `--no-email`: Generate report but don't send email
- `--preview-only`: Generate preview files only

### Individual Components
You can also run components separately:

**Download data only:**
```bash
python download_cavalthromb_data.py
```

**Test KPI parsing:**
```bash
python kpi_parser.py
```

**Generate and send email:**
```bash
python send_email.py
```

## KPI Definitions

### Enrollment Metrics
- **Total Enrolled**: Patients with non-empty `enrolment_timestamp`
- **Weekly Increment**: New enrollments in the last 7 days
- **Site Breakdown**: Enrollment counts by `rar_mdt` (referring MDT)

### Follow-up Tracking
**PROMs (Patient Reported Outcomes):**
- Due at: 2, 3, 6, 12, 24 months from surgery date (`sur_dat`)
- Completion tracked via: `patient_reported_outcomes_m##_complete = 2`

**Clinical Follow-ups:**
- Due at: 6, 12, 18, 24 months from surgery date (`sur_dat`)
- Completion tracked via: `follow_up_f##_complete = 2`

### Cohort Snapshot Variables
- **Demographics**: Age (from `rar_yob`, `rar_mob`), sex (`rar_sex`)
- **Histology**: Primary tumor type (`pre_bio_typ`)
- **Staging**: TNM staging (`his_ttt`, `his_nnn`, `his_mmm`)
- **Treatment**: Management approach (`man_apr`)
- **Performance**: ECOG status (`rar_phy_any_eco`)
- **Comorbidities**: Past medical history checkboxes (`opa_pmh_any___#`)

## File Structure

```
├── download_cavalthromb_data.py    # REDCap data downloader
├── kpi_parser.py                   # KPI calculation engine
├── email_template.py               # HTML/text email generators
├── send_email.py                   # Outlook email sender
├── generate_weekly_report.py       # Main orchestration script
├── sensitive_info.py               # REDCap credentials (ignored)
├── requirements.txt                # Python dependencies
├── data/                          # Downloaded data (ignored)
├── output/                        # Generated previews (ignored)
└── README.md                      # This file
```

## Scheduling

### Windows Task Scheduler
To run weekly reports automatically:

1. Open Task Scheduler
2. Create Basic Task
3. Set trigger: Weekly (choose day/time)
4. Set action: Start a program
   - Program: `python`
   - Arguments: `generate_weekly_report.py`
   - Start in: `C:\path\to\your\project`

### Manual Scheduling
Add to your calendar or reminder system to run weekly.

## Troubleshooting

### Data Download Issues
- Verify `REDCAP_API_TOKEN` is correct for CAVALthromb project
- Check `REDCAP_API_URL` points to correct REDCap instance
- Run `diagnose_redcap.py` to test API connectivity

### Email Sending Issues
- Ensure Outlook is installed and configured
- Check `EMAIL_CONFIG` has valid recipient addresses
- Test with `--preview-only` first to verify report generation

### Missing Data
- Check that report ID 1291 contains expected fields
- Verify field names match those in `kpi_parser.py`
- Review data completeness in REDCap

## Customization

### Adding New KPIs
1. Update `kpi_parser.py` with new calculation methods
2. Modify `email_template.py` to display new metrics
3. Test with preview mode before deploying

### Changing Email Design
- Edit CSS styles in `email_template.py`
- Modify HTML structure as needed
- Use `--preview-only` to test changes

### Different Scheduling
- Modify date calculations in `kpi_parser.py`
- Update week range logic in `email_template.py`

## Support

For questions or feature requests, contact the CAVALthromb study team.

Generated automatically by the CAVALthromb KPI system.
