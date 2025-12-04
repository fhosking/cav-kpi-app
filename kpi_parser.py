import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
import re
import sys


class CAVALthrombKPIParser:
    """Parse CAVALthromb data and generate KPIs for weekly stakeholder email."""
    
    def __init__(self, csv_path: str, today_override=None):
        """Initialize parser with CSV data.
        today_override: optional date/datetime to fix 'today' for historical snapshots.
        """
        self.df = pd.read_csv(csv_path)
        if today_override is not None:
            if hasattr(today_override, 'date'):
                self.today = today_override.date()
            else:
                self.today = today_override
        else:
            self.today = datetime.now().date()
        # Build case-insensitive column map for convenience
        self.colmap = {str(c).strip().lower(): c for c in self.df.columns}
        
        # Resolve site mapping with multiple fallbacks to handle CLI/Streamlit differences
        smap: Dict | None = None
        # 1) Preferred: sensitive_info.get_site_mapping()
        try:
            from sensitive_info import get_site_mapping  # type: ignore
            smap = get_site_mapping()
            if not isinstance(smap, dict) or not smap:
                smap = None
        except Exception:
            smap = None
        # 2) Fallback: sensitive_info._get_secret('SITE_NAME_BY_CODE')
        if smap is None:
            try:
                import sensitive_info  # type: ignore
                getter = getattr(sensitive_info, '_get_secret', None)
                tmp = getter('SITE_NAME_BY_CODE') if callable(getter) else {}
                smap = tmp if isinstance(tmp, dict) and tmp else None
            except Exception:
                smap = None
        # 3) Final fallback: read local .streamlit/secrets.toml directly
        if smap is None:
            try:
                from pathlib import Path as _Path
                import tomllib as _toml
                _root = _Path(__file__).resolve().parent
                _secrets_path = _root / '.streamlit' / 'secrets.toml'
                if _secrets_path.exists():
                    with _secrets_path.open('rb') as f:
                        data = _toml.load(f)
                    tmp = data.get('SITE_NAME_BY_CODE', {}) if isinstance(data, dict) else {}
                    smap = tmp if isinstance(tmp, dict) and tmp else None
            except Exception:
                smap = None

        self.site_mapping: Dict[int, str] = {int(k): v for k, v in (smap.items() if isinstance(smap, dict) else [])}
        # Debug diagnostics for site mapping
        try:
            print("[DEBUG] SITE_NAME_BY_CODE (resolved mapping):", smap)
            print("[DEBUG] site_mapping (int keys):", sorted(self.site_mapping.keys()))
        except Exception:
            pass

        # Validate site codes: blanks map to 'Unknown'; non-blank numeric codes must be mapped
        site_col = self.colmap.get('rar_mdt', 'rar_mdt')
        if site_col in self.df.columns:
            unique_vals = self.df[site_col].dropna().astype(str).str.strip()
            unique_vals = unique_vals[unique_vals != ''].unique()
            try:
                print("[DEBUG] unique non-blank site codes in data:", list(unique_vals))
            except Exception:
                pass
            for raw in unique_vals:
                try:
                    code = int(float(raw)) if '.' in raw else int(raw)
                except Exception:
                    print(f"[ERROR] Non-numeric site code encountered: '{raw}'", file=sys.stderr)
                    raise SystemExit(1)
                if code not in self.site_mapping:
                    print(f"[ERROR] Unmapped site code: {code}. Define SITE_NAME_BY_CODE in sensitive_info.py.", file=sys.stderr)
                    raise SystemExit(1)
        
        # Histology mapping
        self.histology_mapping = {
            1: "Clear cell carcinoma",
            2: "Papillary renal cell carcinoma", 
            3: "Other",
            9: "Not known"
        }
        
        # Treatment mapping
        self.treatment_mapping = {
            1: "Proceed to surgery",
            2: "Systemic treatment with or without surgery",
            4: "Cytoreductive surgery", 
            3: "Proceed to best supportive care"
        }
        
        # TNM stage mappings
        self.t_stage_mapping = {1: "T3a", 2: "T3b", 3: "T3c", 4: "T4"}
        self.n_stage_mapping = {0: "N0", 1: "N1"}
        self.m_stage_mapping = {0: "M0", 1: "M1"}
        
    def parse_timestamp(self, timestamp_str: str) -> datetime:
        """Parse timestamp string to datetime object."""
        if pd.isna(timestamp_str) or timestamp_str == "":
            return None
        try:
            return datetime.strptime(timestamp_str, "%d/%m/%Y %H:%M")
        except:
            return None
    
    def calculate_months_from_surgery(self, surgery_date: str, reference_date: datetime = None) -> float:
        """Calculate months between surgery date and reference date."""
        if pd.isna(surgery_date) or surgery_date == "":
            return None
        
        if reference_date is None:
            reference_date = datetime.now()
            
        # Try multiple date formats
        for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
            try:
                surgery_dt = datetime.strptime(str(surgery_date).strip(), fmt)
                diff = reference_date - surgery_dt
                return diff.days / 30.44  # Average days per month
            except:
                continue
        return None
    
    def get_enrollment_metrics(self) -> Dict:
        """Calculate enrollment totals and weekly increment.
        Enrolled is defined as: enr_dat exists AND enr_pid is not blank.
        """
        enrolled = self.get_enrolled_df()
        total_enrolled = len(enrolled)
        
        # Calculate weekly increment (last 7 days)
        week_ago = self.today - timedelta(days=7)
        weekly_enrolled = 0
        # Diagnostics: compare counts with and without enr_pid filter
        try:
            enr_dat_col = self.colmap.get('enr_dat', 'enr_dat')
            df = self.df
            # rows with enr_dat present within last 7 days (regardless of enr_pid)
            recent_mask = df[enr_dat_col].notna() & (df[enr_dat_col].astype(str).str.strip() != '')
            recent_dates = []
            for v in df.loc[recent_mask, enr_dat_col].astype(str):
                dt = None
                for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                    try:
                        dt = datetime.strptime(v.strip(), fmt)
                        break
                    except Exception:
                        continue
                if dt is not None and dt.date() > week_ago:
                    recent_dates.append(dt.date())
            print(f"[ENROLLED][DEBUG] enr_dat within last 7 days (any): {len(recent_dates)}")
            # recent within enrolled (with enr_pid present)
            enrolled_recent = 0
            for _, row in enrolled.iterrows():
                dt = None
                for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                    try:
                        dt = datetime.strptime(str(row.get('enr_dat')).strip(), fmt)
                        break
                    except Exception:
                        continue
                if dt and dt.date() > week_ago:
                    enrolled_recent += 1
            print(f"[ENROLLED][DEBUG] enr_dat within last 7 days (with enr_pid filter): {enrolled_recent}")
        except Exception:
            pass
        
        # Weekly increment based on enr_dat (not timestamp)
        for _, row in enrolled.iterrows():
            dt = None
            for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                try:
                    dt = datetime.strptime(str(row.get('enr_dat')).strip(), fmt)
                    break
                except Exception:
                    continue
            if dt and dt.date() > week_ago:
                weekly_enrolled += 1
        
        # Site breakdown (include Unknown for blanks only)
        site_breakdown = {}
        unknown_count = 0
        if 'rar_mdt' in enrolled.columns:
            for _, row in enrolled.iterrows():
                raw = row.get('rar_mdt')
                if pd.isna(raw) or str(raw).strip() == '':
                    unknown_count += 1
                    continue
                try:
                    code = int(float(raw)) if isinstance(raw, float) else int(raw)
                except Exception:
                    print(f"[ERROR] Non-numeric site code encountered: '{raw}'", file=sys.stderr)
                    raise SystemExit(1)
                name = self.site_mapping.get(code)
                if name:
                    site_breakdown[name] = site_breakdown.get(name, 0) + 1
                else:
                    print(f"[ERROR] Unmapped site code: {code}. Define SITE_NAME_BY_CODE in sensitive_info.py.", file=sys.stderr)
                    raise SystemExit(1)
        
        return {
            'total_enrolled': total_enrolled,
            'weekly_increment': weekly_enrolled,
            'site_breakdown': site_breakdown
        }

    def get_cumulative_recruitment(self) -> List[Dict]:
        """Build a cumulative recruitment time series from 'enr_dat' (format dd/mm/YYYY). Returns last 180 days daily series.
        If 'enr_dat' is missing, fall back to date part of 'enrolment_timestamp'."""
        
        # Find enr_dat-like column
        enr_key = None
        for k in ['enr_dat', 'enrolment_date', 'enrol_date', 'enrollment_date']:
            if k in self.colmap:
                enr_key = self.colmap[k]
                break
        # Find timestamp-like column (fallback)
        ts_key = None
        for k in ['enrolment_timestamp', 'enrollment_timestamp']:
            if k in self.colmap:
                ts_key = self.colmap[k]
                break

        enrolled = self.get_enrolled_df()
        dates: List[datetime.date] = []
        
        def try_parse(val_str: str, formats: List[str]):
            for fmt in formats:
                try:
                    return datetime.strptime(val_str, fmt)
                except:
                    continue
            return None
        
        # Prefer enr_dat (date), else derive from enrolment_timestamp
        for _, row in enrolled.iterrows():
            dt = None
            # Try enr_dat first
            if enr_key:
                enr = row.get(enr_key)
                if pd.notna(enr) and str(enr).strip():
                    s = str(enr).strip()
                    dt = try_parse(s, ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"])
            # Fallback to timestamp
            if dt is None and ts_key:
                ts = row.get(ts_key)
                if pd.notna(ts) and str(ts).strip():
                    s = str(ts).strip()
                    dt = try_parse(s, ["%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y", "%Y-%m-%d"])
            
            if dt is not None:
                dates.append(dt.date())

        if not dates:
            return []

        # Aggregate counts per day
        s = pd.Series(1, index=pd.to_datetime(dates))
        daily = s.resample('D').sum().fillna(0).sort_index()

        # Do not limit the series; keep full history for consistency with total enrolled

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
    
    def get_follow_ups_due(self) -> Dict:
        """Calculate follow-ups due within 30 days."""
        enrolled = self.get_enrolled_df()
        
        proms_due = []
        clinical_due = []
        # Expected (all timepoints that should have occurred by today, regardless of next 30-day window)
        proms_expected_total = 0
        proms_expected_completed = 0
        clinical_expected_total = 0
        clinical_expected_completed = 0
        thirty_days_ahead = self.today + timedelta(days=30)
        
        # PROMs follow-ups: 0, 2, 3, 6, 12, 24 months (m00 due at enrolment if email provided)
        proms_months = [0, 2, 3, 6, 12, 24]
        proms_complete_fields = {
            0: 'patient_reported_outcomes_m00_complete',
            2: 'patient_reported_outcomes_m02_complete',
            3: 'patient_reported_outcomes_m03_complete', 
            6: 'patient_reported_outcomes_m06_complete',
            12: 'patient_reported_outcomes_m12_complete',
            24: 'patient_reported_outcomes_m24_complete'
        }
        
        # Clinical follow-ups: for now only F06 (6 months)
        clinical_months = [6]
        clinical_complete_fields = {
            6: 'follow_up_f06_complete',
            # Future: extend for 12, 18, 24 if needed using calendar-month logic
        }
        
        man_apr_dat_col = self.colmap.get('man_apr_dat', 'man_apr_dat')

        def months_diff_calendar(d1, d2) -> int:
            """Full calendar months between two dates, REDCap 'M' semantics."""
            if d1 is None or d2 is None:
                return None
            d1d = d1 if not hasattr(d1, 'date') else d1.date()
            d2d = d2 if not hasattr(d2, 'day') else d2
            months = (d2d.year - d1d.year) * 12 + (d2d.month - d1d.month)
            if d2d.day < d1d.day:
                months -= 1
            return months
        for _, row in enrolled.iterrows():
            # PROMs require email provided
            enr_ema_col = self.colmap.get('enr_ema', 'enr_ema')
            has_email = pd.notna(row.get(enr_ema_col)) and str(row.get(enr_ema_col)).strip() != ''

            # Always consider m00 at enrolment if email exists
            if has_email:
                enr_dat_val = row.get(self.colmap.get('enr_dat', 'enr_dat'))
                if pd.notna(enr_dat_val) and str(enr_dat_val).strip() != '':
                    # parse enr_dat
                    enr_dt = None
                    for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                        try:
                            enr_dt = datetime.strptime(str(enr_dat_val).strip(), fmt)
                            break
                        except:
                            continue
                    if enr_dt is not None:
                        # m00 expected
                        proms_expected_total += 1
                        if row.get(proms_complete_fields.get(0)) == 2:
                            proms_expected_completed += 1
                        # overdue if enrolment date <= today and not completed
                        if enr_dt.date() <= self.today and row.get(proms_complete_fields.get(0)) != 2:
                            proms_due.append({
                                'patient_id': row.get('record_id', 'Unknown'),
                                'site': self.site_mapping.get(row.get('rar_mdt'), 'Unknown'),
                                'month': 0,
                                'due_date': enr_dt.date(),
                                'completed': False,
                                'overdue': True
                            })

            # Now handle months > 0; require man_apr_dat
            if pd.isna(row.get(man_apr_dat_col, '')) or str(row.get(man_apr_dat_col)).strip() == "":
                # No surgery/management date; cannot assess months > 0
                continue
                
            # Check PROMs based on man_apr_dat
            for month in proms_months:
                months_since_surgery = self.calculate_months_from_surgery(row.get(man_apr_dat_col))
                if month == 0:
                    # handled above with enrolment date
                    continue
                if months_since_surgery is not None and months_since_surgery >= month and has_email:
                    # Count expected
                    proms_expected_total += 1
                    complete_field = proms_complete_fields.get(month)
                    if complete_field and row.get(complete_field) == 2:
                        proms_expected_completed += 1
                    # Parse management approach date with multiple formats
                    surgery_dt = None
                    for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                        try:
                            surgery_dt = datetime.strptime(str(row.get(man_apr_dat_col)).strip(), fmt)
                            break
                        except:
                            continue
                    if surgery_dt is None:
                        continue
                    
                    # Overdue if target_date <= today (email required)
                    target_date = surgery_dt + timedelta(days=month * 30.44)
                    if target_date.date() <= self.today:
                        complete_field = proms_complete_fields.get(month)
                        is_complete = complete_field and row.get(complete_field) == 2
                        
                        proms_due.append({
                            'patient_id': row.get('record_id', 'Unknown'),
                            'site': (lambda v: ('Unknown' if pd.isna(v) or str(v).strip()=='' else self.site_mapping[int(float(v)) if isinstance(v, float) else int(v)]))(row.get('rar_mdt')),
                            'month': month,
                            'due_date': target_date.date(),
                            'completed': is_complete,
                            'overdue': target_date.date() < self.today
                        })
            
            # Check Clinical follow-ups (calendar-month logic from man_apr_dat)
            # Parse man_apr_dat once into a date
            man_dt = None
            raw = row.get(man_apr_dat_col)
            if pd.notna(raw) and str(raw).strip() != '':
                for fmt in ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"]:
                    try:
                        man_dt = datetime.strptime(str(raw).strip(), fmt).date()
                        break
                    except:
                        continue
            
            m_cal = months_diff_calendar(man_dt, self.today) if man_dt else None
            
            for month in clinical_months:
                if m_cal is not None and m_cal >= month:
                    # Count expected
                    clinical_expected_total += 1
                    complete_field = clinical_complete_fields.get(month)
                    if complete_field and row.get(complete_field) == 2:
                        clinical_expected_completed += 1
                    
                    # Compute due date stamp using man_dt + month*30.44 days
                    target_date = man_dt + timedelta(days=month * 30.44)
                    if target_date <= self.today:
                        is_complete = complete_field and row.get(complete_field) == 2
                        
                        clinical_due.append({
                            'patient_id': row.get('record_id', 'Unknown'),
                            'site': (lambda v: ('Unknown' if pd.isna(v) or str(v).strip()=='' else self.site_mapping[int(float(v)) if isinstance(v, float) else int(v)]))(row.get('rar_mdt')),
                            'month': month,
                            'due_date': target_date,
                            'completed': is_complete,
                            'overdue': target_date < self.today
                        })
        
        # Keep only latest overdue incomplete PROM per record
        latest_overdue: Dict[str, Dict] = {}
        for item in proms_due:
            if item.get('completed'):
                continue
            rid = str(item.get('patient_id', 'Unknown'))
            if rid not in latest_overdue:
                latest_overdue[rid] = item
            else:
                if item.get('due_date') and latest_overdue[rid].get('due_date') and item['due_date'] > latest_overdue[rid]['due_date']:
                    latest_overdue[rid] = item

        return {
            'proms_due': list(latest_overdue.values()),
            'clinical_due': clinical_due,
            'proms_summary': {
                'total_due': len(latest_overdue),
                'completed': 0,
                'overdue': len(latest_overdue)
            },
            'clinical_summary': {
                'total_due': len(clinical_due),
                'completed': len([c for c in clinical_due if c['completed']]),
                'overdue': len([c for c in clinical_due if c['overdue'] and not c['completed']])
            },
            'proms_expected': {
                'total': proms_expected_total,
                'completed': proms_expected_completed
            },
            'clinical_expected': {
                'total': clinical_expected_total,
                'completed': clinical_expected_completed
            }
        }
    
    def get_cohort_snapshot(self) -> Dict:
        """Generate cohort demographic and clinical snapshot."""
        enrolled = self.get_enrolled_df()
        
        if len(enrolled) == 0:
            return {'error': 'No enrolled patients found'}
        
        # Age calculation
        ages = []
        for _, row in enrolled.iterrows():
            if pd.notna(row.get('rar_yob')) and pd.notna(row.get('rar_mob')):
                try:
                    birth_year = int(row['rar_yob'])
                    birth_month = int(row['rar_mob'])
                    age = self.today.year - birth_year
                    if self.today.month < birth_month:
                        age -= 1
                    ages.append(age)
                except:
                    continue
        
        # Sex distribution
        sex_counts = enrolled['rar_sex'].value_counts().to_dict()
        sex_distribution = {
            'Male': sex_counts.get(1, 0),
            'Female': sex_counts.get(2, 0)
        }
        
        # Site distribution (include Unknown for blanks only)
        site_distribution = {}
        unknown_count = 0
        if 'rar_mdt' in enrolled.columns:
            for _, row in enrolled.iterrows():
                raw = row.get('rar_mdt')
                if pd.isna(raw) or str(raw).strip() == '':
                    unknown_count += 1
                    continue
                try:
                    code = int(float(raw)) if isinstance(raw, float) else int(raw)
                except Exception:
                    print(f"[ERROR] Non-numeric site code encountered: '{raw}'", file=sys.stderr)
                    raise SystemExit(1)
                name = self.site_mapping.get(code)
                if name:
                    site_distribution[name] = site_distribution.get(name, 0) + 1
                else:
                    print(f"[ERROR] Unmapped site code: {code}. Define SITE_NAME_BY_CODE in sensitive_info.py.", file=sys.stderr)
                    raise SystemExit(1)
        
        # Histology distribution
        histology_distribution = {}
        for hist_id, hist_name in self.histology_mapping.items():
            count = len(enrolled[enrolled['pre_bio_typ'] == hist_id])
            if count > 0:
                histology_distribution[hist_name] = count
        
        # Stage distribution (combined TNM)
        stage_distribution = {}
        for _, row in enrolled.iterrows():
            t_stage = self.t_stage_mapping.get(row.get('his_ttt'), '')
            n_stage = self.n_stage_mapping.get(row.get('his_nnn'), '')
            m_stage = self.m_stage_mapping.get(row.get('his_mmm'), '')
            
            if t_stage or n_stage or m_stage:
                combined_stage = f"{t_stage}{n_stage}{m_stage}".replace('', '')
                if combined_stage:
                    stage_distribution[combined_stage] = stage_distribution.get(combined_stage, 0) + 1
        
        # Treatment approach
        treatment_distribution = {}
        for treat_id, treat_name in self.treatment_mapping.items():
            count = len(enrolled[enrolled['man_apr'] == treat_id])
            if count > 0:
                treatment_distribution[treat_name] = count
        
        # ECOG Performance Status
        ecog_distribution = enrolled['rar_phy_any_eco'].value_counts().to_dict()
        
        # Comorbidities
        comorbidity_counts = {
            'Type 2 Diabetes': len(enrolled[enrolled['opa_pmh_any___1'] == 1]),
            'Hypertension': len(enrolled[enrolled['opa_pmh_any___2'] == 1]),
            'Atrial Fibrillation': len(enrolled[enrolled['opa_pmh_any___3'] == 1]),
            'Ischaemic Heart Disease': len(enrolled[enrolled['opa_pmh_any___4'] == 1]),
            'Stroke (CVA)': len(enrolled[enrolled['opa_pmh_any___5'] == 1])
        }
        
        return {
            'total_patients': len(enrolled),
            'age_stats': {
                'median': np.median(ages) if ages else None,
                'mean': np.mean(ages) if ages else None,
                'range': f"{min(ages)}-{max(ages)}" if ages else None
            },
            'sex_distribution': sex_distribution,
            'site_distribution': site_distribution,
            'histology_distribution': histology_distribution,
            'stage_distribution': stage_distribution,
            'treatment_distribution': treatment_distribution,
            'ecog_distribution': ecog_distribution,
            'comorbidity_counts': comorbidity_counts
        }
    
    def get_baseline_forms_completeness(self) -> Dict:
        """Calculate baseline forms completion percentage across enrolled patients.
        Baseline forms: enrolment, referral_and_registration, preoperative_investigations,
        overall_management_approach, surgical_approach, postop_pathology, postoperative_discharge."""
        enrolled = self.get_enrolled_df()
        
        if len(enrolled) == 0:
            return {'percentage': 0, 'completed_forms': 0, 'total_forms': 0}
        
        baseline_forms = [
            'enrolment_complete',
            'referral_and_registration_complete',
            'preoperative_investigations_complete',
            'overall_management_approach_complete',
            'surgical_approach_complete',
            'postop_pathology_complete',
            'postoperative_discharge_complete'
        ]
        
        total_forms = len(enrolled) * len(baseline_forms)
        completed_forms = 0
        
        for _, row in enrolled.iterrows():
            for form in baseline_forms:
                if row.get(form) == 2:
                    completed_forms += 1
        
        percentage = (completed_forms / total_forms * 100) if total_forms > 0 else 0
        
        return {
            'percentage': percentage,
            'completed_forms': completed_forms,
            'total_forms': total_forms
        }
    
    def generate_weekly_report(self) -> Dict:
        """Generate complete weekly KPI report."""
        return {
            'report_date': self.today.strftime('%Y-%m-%d'),
            'enrollment': {
                **self.get_enrollment_metrics(),
                'cumulative_series': self.get_cumulative_recruitment()
            },
            'follow_ups': self.get_follow_ups_due(),
            'cohort_snapshot': self.get_cohort_snapshot(),
            'baseline_forms': self.get_baseline_forms_completeness(),
            'issues': self.get_issues()
        }

    # Helper: enrolled definition and issues
    def get_enrolled_df(self) -> pd.DataFrame:
        """Return dataframe filtered to enrolled: enr_dat present AND enr_pid not blank."""
        enr_dat_col = self.colmap.get('enr_dat', 'enr_dat')
        enr_pid_col = self.colmap.get('enr_pid', 'enr_pid')
        df = self.df.copy()
        mask_enr_dat = df[enr_dat_col].notna() & (df[enr_dat_col].astype(str).str.strip() != '')
        mask_enr_pid = df[enr_pid_col].notna() & (df[enr_pid_col].astype(str).str.strip() != '')
        try:
            total = len(df)
            c_enr_dat = int(mask_enr_dat.sum())
            c_enr_pid = int(mask_enr_pid.sum())
            c_both = int((mask_enr_dat & mask_enr_pid).sum())
            print(f"[ENROLLED][DEBUG] total={total} enr_dat_present={c_enr_dat} enr_pid_present={c_enr_pid} both={c_both}")
        except Exception:
            pass
        return df[mask_enr_dat & mask_enr_pid]

    def get_issues(self) -> Dict:
        """Return counts for missing key fields across ALL records, and email availability %.
        Fields:
          - enr_pid missing
          - enr_dat missing
          - enr_ema missing (also return percentage available of all records)
          - rar_mdt missing
          - sur_dat missing
        """
        df = self.df
        total_records = len(df)
        def missing_count(colname: str) -> int:
            col = self.colmap.get(colname, colname)
            if col not in df.columns:
                return total_records  # if column missing entirely, treat as all missing
            return int((df[col].isna() | (df[col].astype(str).str.strip() == '')).sum())

        miss_enr_pid = missing_count('enr_pid')
        miss_enr_dat = missing_count('enr_dat')
        miss_enr_ema = missing_count('enr_ema')
        miss_rar_mdt = missing_count('rar_mdt')
        miss_sur_dat = missing_count('sur_dat')
        miss_man_apr_dat = missing_count('man_apr_dat')

        emails_available = total_records - miss_enr_ema
        email_pct_available = (emails_available / total_records * 100) if total_records > 0 else 0.0

        return {
            'total_records': total_records,
            'missing': {
                'enr_pid': miss_enr_pid,
                'enr_dat': miss_enr_dat,
                'enr_ema': miss_enr_ema,
                'rar_mdt': miss_rar_mdt,
                'sur_dat': miss_sur_dat,
                'man_apr_dat': miss_man_apr_dat,
            },
            'email_availability_pct': email_pct_available
        }


def main():
    """Test the KPI parser with current data."""
    parser = CAVALthrombKPIParser('data/cavalthromb_report_1291.csv')
    report = parser.generate_weekly_report()
    
    print("=== CAVALthromb Weekly KPI Report ===")
    print(f"Report Date: {report['report_date']}")
    print(f"\nEnrollment:")
    print(f"  Total Enrolled: {report['enrollment']['total_enrolled']}")
    print(f"  Weekly Increment: {report['enrollment']['weekly_increment']}")
    print(f"  Site Breakdown: {report['enrollment']['site_breakdown']}")
    
    print(f"\nFollow-ups:")
    print(f"  PROMs Due: {report['follow_ups']['proms_summary']['total_due']}")
    print(f"  PROMs Completed: {report['follow_ups']['proms_summary']['completed']}")
    print(f"  PROMs Overdue: {report['follow_ups']['proms_summary']['overdue']}")
    print(f"  Clinical Due: {report['follow_ups']['clinical_summary']['total_due']}")
    print(f"  Clinical Completed: {report['follow_ups']['clinical_summary']['completed']}")
    print(f"  Clinical Overdue: {report['follow_ups']['clinical_summary']['overdue']}")
    
    print(f"\nCohort Snapshot:")
    snapshot = report['cohort_snapshot']
    print(f"  Total Patients: {snapshot['total_patients']}")
    print(f"  Age (median): {snapshot['age_stats']['median']}")
    print(f"  Sex Distribution: {snapshot['sex_distribution']}")
    print(f"  Histology: {snapshot['histology_distribution']}")


if __name__ == "__main__":
    main()
