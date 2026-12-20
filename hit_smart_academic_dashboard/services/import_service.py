import io
import os
import re
from datetime import datetime
import pandas as pd
from sqlalchemy import func
from database.models import db, Student, User, Department, Year, Section
from services.student_service import create_student, update_student
from middleware.audit import log_action

TEMPLATE_COLUMNS = [
    'Register Number',
    'Student Name',
    'Department',
    'Year',
    'Section',
    'Semester',
    'Gender',
    'Date of Birth',
    'Email',
    'Mobile Number',
    'Parent Name',
    'Parent Mobile Number',
    'Address',
]

def _clean_cell(val):
    if val is None:
        return ''
    try:
        if pd.isna(val):
            return ''
    except Exception:
        pass
    s = str(val).strip()
    return '' if s.lower() == 'nan' else s

def _parse_dob(val):
    raw = _clean_cell(val)
    if not raw:
        return None
    if isinstance(val, (datetime, pd.Timestamp)):
        return val.strftime('%Y-%m-%d')
    # Strip time component if Excel parsed a date as '2005-08-20 00:00:00'
    raw_date = raw.split(' ')[0].strip()
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%Y/%m/%d', '%m/%d/%Y'):
        try:
            return datetime.strptime(raw_date, fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return None

def _parse_year_num(val):
    raw = _clean_cell(val).upper()
    if not raw:
        return None
    roman_map = {'I': 1, 'II': 2, 'III': 3, 'IV': 4, '1ST': 1, '2ND': 2, '3RD': 3, '4TH': 4}
    for k, v in roman_map.items():
        if raw == k or raw.startswith(k + ' '):
            return v
    try:
        num = int(float(raw))
        return num if 1 <= num <= 4 else None
    except (ValueError, TypeError):
        return None

def _get_col(row, *candidates):
    for cand in candidates:
        if cand in row.index:
            val = _clean_cell(row.get(cand))
            if val != '':
                return val
    return ''

def process_student_import_file(file_path, strict_fields=False):
    """
    Parse uploaded CSV or XLSX/XLS file, validate headers & rows, detect duplicates, and preview import.
    When strict_fields=False (default), keeps backward compatibility for minimal column sheets.
    When strict_fields=True, enforces all 13 mandatory student import fields.
    """
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == '.csv':
            df = pd.read_csv(file_path, dtype=str)
        elif ext in ['.xlsx', '.xls']:
            df = pd.read_excel(file_path)
        else:
            return None, "Unsupported file format. Please upload CSV (.csv) or Excel (.xlsx)."
    except Exception as e:
        return None, f"Failed to read import file: {str(e)}"

    if df.empty:
        return None, "Uploaded file contains no student rows."

    # Standardize column headers
    df.columns = [str(c).strip().lower().replace(' ', '_').replace('.', '').replace('-', '_') for c in df.columns]

    if strict_fields:
        col_groups = {
            'Register Number': ('register_number', 'register_no', 'reg_no'),
            'Student Name': ('student_name', 'name'),
            'Department': ('department', 'dept', 'department_code'),
            'Year': ('year',),
            'Section': ('section', 'sec'),
            'Semester': ('semester', 'sem'),
            'Gender': ('gender',),
            'Date of Birth': ('date_of_birth', 'dob'),
            'Email': ('email', 'official_email'),
            'Mobile Number': ('mobile_number', 'mobile', 'phone'),
            'Parent Name': ('parent_name', 'father_name', 'guardian_name'),
            'Parent Mobile Number': ('parent_mobile_number', 'parent_mobile', 'father_mobile'),
            'Address': ('address', 'communication_address'),
        }
        missing_req = [label for label, aliases in col_groups.items() if not any(a in df.columns for a in aliases)]
    else:
        required_cols = ['register_number', 'student_name', 'department', 'year', 'section']
        missing_req = [col for col in required_cols if col not in df.columns and col.replace('_number', '_no') not in df.columns]

    if missing_req:
        return None, f"Missing required columns in file: {', '.join(missing_req)}"

    valid_records = []
    duplicate_records = []
    invalid_records = []

    dept_lookup = {d.code.upper(): d.id for d in Department.query.all()}
    dept_name_lookup = {d.name.upper(): d.id for d in Department.query.all()}
    year_lookup = {y.year_number: y.id for y in Year.query.all()}
    sec_lookup = {s.section_name.upper(): s.id for s in Section.query.all()}

    existing_students = {s.register_no.upper(): s for s in Student.query.all()}
    existing_usernames = {u.username.upper() for u in User.query.all()}
    seen_in_file = set()

    for idx, row in df.iterrows():
        row_num = int(idx) + 2
        reg_no = _get_col(row, 'register_number', 'register_no', 'reg_no').upper()
        name = _get_col(row, 'student_name', 'name')
        dept_str = _get_col(row, 'department', 'dept', 'department_code').upper()
        year_raw = _get_col(row, 'year')
        sec_str = _get_col(row, 'section', 'sec').upper()
        sem_raw = _get_col(row, 'semester', 'sem')
        gender_raw = _get_col(row, 'gender')
        dob_raw = row.get('date_of_birth') if 'date_of_birth' in row.index else row.get('dob')
        email_raw = _get_col(row, 'email', 'official_email')
        mobile_raw = _get_col(row, 'mobile_number', 'mobile', 'phone', 'whatsapp')
        parent_name = _get_col(row, 'parent_name', 'father_name', 'guardian_name')
        parent_mobile_raw = _get_col(row, 'parent_mobile_number', 'parent_mobile', 'father_mobile')
        address_raw = _get_col(row, 'address', 'communication_address')

        errors = []
        if not reg_no:
            errors.append("Missing Register Number")
        if not name:
            errors.append("Missing Student Name")

        if strict_fields:
            if not dept_str:
                errors.append("Missing Department")
            elif dept_str not in dept_lookup and dept_str not in dept_name_lookup:
                errors.append(f"Unknown Department '{dept_str}'")

            year_num = _parse_year_num(year_raw)
            if year_num is None or year_num not in year_lookup:
                errors.append(f"Invalid Year '{year_raw}' (expected 1-4)")

            if not sec_str or sec_str not in sec_lookup:
                errors.append(f"Invalid Section '{sec_str}' (expected A/B/C/D)")

            try:
                sem_num = int(float(sem_raw))
                if not (1 <= sem_num <= 8):
                    errors.append(f"Invalid Semester '{sem_raw}' (expected 1-8)")
            except (ValueError, TypeError):
                sem_num = None
                errors.append(f"Missing or invalid Semester '{sem_raw}'")

            if not gender_raw or gender_raw.capitalize() not in ('Male', 'Female', 'Other'):
                errors.append(f"Invalid Gender '{gender_raw}' (expected Male/Female/Other)")

            dob_parsed = _parse_dob(dob_raw)
            if not dob_parsed:
                errors.append(f"Invalid Date of Birth '{_clean_cell(dob_raw)}' (use YYYY-MM-DD)")

            if not email_raw or not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email_raw):
                errors.append(f"Invalid Email '{email_raw}'")

            mob_digits = re.sub(r'\D', '', mobile_raw)
            if len(mob_digits) != 10:
                errors.append(f"Invalid 10-digit Mobile Number '{mobile_raw}'")

            if not parent_name:
                errors.append("Missing Parent Name")

            pmob_digits = re.sub(r'\D', '', parent_mobile_raw)
            if len(pmob_digits) != 10:
                errors.append(f"Invalid 10-digit Parent Mobile Number '{parent_mobile_raw}'")

            if not address_raw:
                errors.append("Missing Address")

            if errors:
                invalid_records.append({
                    'row': row_num,
                    'reg_no': reg_no or '—',
                    'name': name or '—',
                    'department': dept_str or '—',
                    'reason': '; '.join(errors),
                    'data': {k: _clean_cell(v) for k, v in row.to_dict().items()}
                })
                continue

            dept_id = dept_lookup.get(dept_str) or dept_name_lookup.get(dept_str)
            year_id = year_lookup[year_num]
            sec_id = sec_lookup[sec_str]
        else:
            if not reg_no or not name:
                invalid_records.append({
                    'row': row_num,
                    'reg_no': reg_no or '—',
                    'name': name or '—',
                    'department': dept_str or '—',
                    'reason': 'Missing Register Number or Name',
                    'data': {k: _clean_cell(v) for k, v in row.to_dict().items()}
                })
                continue

            year_num = _parse_year_num(year_raw) or 2
            dept_id = dept_lookup.get(dept_str, list(dept_lookup.values())[0] if dept_lookup else 1)
            year_id = year_lookup.get(year_num, list(year_lookup.values())[0] if year_lookup else 1)
            sec_id = sec_lookup.get(sec_str, list(sec_lookup.values())[0] if sec_lookup else 1)
            sem_num = int(float(sem_raw)) if sem_raw and sem_raw.replace('.', '', 1).isdigit() else (year_num * 2 - 1)
            gender_raw = gender_raw.capitalize() if gender_raw else 'Male'
            dob_parsed = _parse_dob(dob_raw) or '2005-01-01'
            mob_digits = re.sub(r'\D', '', mobile_raw) if mobile_raw else '9876543210'
            if len(mob_digits) != 10:
                mob_digits = '9876543210'
            pmob_digits = re.sub(r'\D', '', parent_mobile_raw) if parent_mobile_raw else mob_digits

        record_data = {
            'row': row_num,
            'register_no': reg_no,
            'name': name,
            'department_code': dept_str,
            'department_id': dept_id,
            'year_num': year_num,
            'year_id': year_id,
            'section_name': sec_str,
            'section_id': sec_id,
            'semester': sem_num,
            'gender': gender_raw.capitalize(),
            'dob': dob_parsed,
            'email': email_raw or None,
            'mobile': mob_digits,
            'whatsapp': mob_digits,
            'father_name': parent_name or None,
            'father_mobile': pmob_digits or None,
            'comm_street': address_raw or None,
            'comm_city': 'Coimbatore',
            'comm_district': 'Coimbatore',
            'comm_state': 'Tamil Nadu',
            'same_as_comm': 'true'
        }

        if reg_no in existing_students or reg_no in existing_usernames or reg_no in seen_in_file:
            in_db = reg_no in existing_students or reg_no in existing_usernames
            duplicate_records.append({
                'row': row_num,
                'reg_no': reg_no,
                'name': name,
                'department': dept_str,
                'reason': 'Already exists in database' if in_db else 'Duplicate Register Number inside uploaded file',
                'in_db': in_db,
                'existing_student_id': existing_students[reg_no].id if reg_no in existing_students else None,
                'record_data': record_data
            })
            continue

        seen_in_file.add(reg_no)
        valid_records.append(record_data)

    summary = {
        'total_rows': len(df),
        'valid_count': len(valid_records),
        'duplicate_count': len(duplicate_records),
        'invalid_count': len(invalid_records),
        'valid_records': valid_records,
        'duplicate_records': duplicate_records,
        'invalid_records': invalid_records
    }

    return summary, None

def commit_student_import(valid_records):
    """
    Commit valid student records to database safely.
    If an error occurs on a row, catches the exception, rolls back that attempt, and continues cleanly.
    """
    imported_count = 0
    errors = []

    for data in valid_records:
        try:
            student, err = create_student(data)
            if student:
                imported_count += 1
            else:
                errors.append(f"{data.get('register_no')}: {err}")
        except Exception as e:
            db.session.rollback()
            errors.append(f"Error importing {data.get('register_no')}: {str(e)}")

    return imported_count, errors

def commit_student_import_detailed(valid_records, duplicate_records=None, confirm_overwrite=False):
    """
    Transactional commit for Bulk Student Import with optional explicit overwrite confirmation.
    """
    imported_count = 0
    updated_count = 0
    failed_rows = []
    errors = []

    for data in valid_records:
        try:
            student, err = create_student(data)
            if student:
                imported_count += 1
            else:
                errors.append(f"{data.get('register_no')}: {err}")
                failed_rows.append({
                    'row': data.get('row', '-'),
                    'reg_no': data.get('register_no', '-'),
                    'name': data.get('name', '-'),
                    'reason': err
                })
        except Exception as e:
            db.session.rollback()
            msg = f"Transaction rollback for {data.get('register_no')}: {str(e)}"
            errors.append(msg)
            failed_rows.append({
                'row': data.get('row', '-'),
                'reg_no': data.get('register_no', '-'),
                'name': data.get('name', '-'),
                'reason': str(e)
            })

    if confirm_overwrite and duplicate_records:
        for dup in duplicate_records:
            stud_id = dup.get('existing_student_id')
            rec_data = dup.get('record_data')
            if stud_id and rec_data:
                try:
                    ok, msg = update_student(stud_id, rec_data)
                    if ok:
                        updated_count += 1
                    else:
                        errors.append(f"Overwrite {dup.get('reg_no')}: {msg}")
                        failed_rows.append({
                            'row': dup.get('row', '-'),
                            'reg_no': dup.get('reg_no', '-'),
                            'name': dup.get('name', '-'),
                            'reason': msg
                        })
                except Exception as e:
                    db.session.rollback()
                    errors.append(f"Overwrite failed for {dup.get('reg_no')}: {str(e)}")

    skipped_duplicates = 0 if confirm_overwrite else len(duplicate_records or [])
    log_action(
        'BULK_STUDENT_IMPORT',
        f"Bulk import completed: Imported {imported_count}, Updated {updated_count}, Failed {len(failed_rows)}, Duplicates Skipped {skipped_duplicates}"
    )

    return {
        'imported_count': imported_count,
        'updated_count': updated_count,
        'failed_count': len(failed_rows),
        'skipped_duplicates': skipped_duplicates,
        'errors': errors,
        'failed_rows': failed_rows
    }

def generate_import_template(format_type='csv'):
    """Generate downloadable Excel (.xlsx) or CSV (.csv) student bulk import template."""
    sample_row = {
        'Register Number': '25CSE101',
        'Student Name': 'Kavya S',
        'Department': 'CSE',
        'Year': 2,
        'Section': 'A',
        'Semester': 3,
        'Gender': 'Female',
        'Date of Birth': '2005-06-15',
        'Email': 'kavya25cse101@hit.edu.in',
        'Mobile Number': '9876501234',
        'Parent Name': 'Suresh K',
        'Parent Mobile Number': '9876501235',
        'Address': '14 Gandhi Nagar, Pollachi Main Road, Coimbatore',
    }
    df = pd.DataFrame([sample_row], columns=TEMPLATE_COLUMNS)
    stream = io.BytesIO()
    if format_type.lower() in ('xlsx', 'excel'):
        with pd.ExcelWriter(stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Student Import Template')
        filename = 'hit_student_bulk_import_template.xlsx'
    else:
        df.to_csv(stream, index=False)
        filename = 'hit_student_bulk_import_template.csv'
    stream.seek(0)
    return stream, filename

def generate_import_error_report(invalid_records, duplicate_records, failed_rows=None, format_type='csv'):
    """Generate downloadable CSV or Excel error report for failed/invalid/duplicate records."""
    rows = []
    for item in (invalid_records or []):
        rows.append({
            'Row Number': item.get('row', ''),
            'Register Number': item.get('reg_no', ''),
            'Student Name': item.get('name', ''),
            'Category': 'Validation Error',
            'Details': item.get('reason', '')
        })
    for item in (duplicate_records or []):
        rows.append({
            'Row Number': item.get('row', ''),
            'Register Number': item.get('reg_no', ''),
            'Student Name': item.get('name', ''),
            'Category': 'Duplicate Record',
            'Details': item.get('reason', '')
        })
    for item in (failed_rows or []):
        rows.append({
            'Row Number': item.get('row', ''),
            'Register Number': item.get('reg_no', ''),
            'Student Name': item.get('name', ''),
            'Category': 'Database Save Error',
            'Details': item.get('reason', '')
        })

    df = pd.DataFrame(rows, columns=['Row Number', 'Register Number', 'Student Name', 'Category', 'Details'])
    stream = io.BytesIO()
    if format_type.lower() in ('xlsx', 'excel'):
        with pd.ExcelWriter(stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Import Error Report')
        filename = 'hit_student_import_error_report.xlsx'
    else:
        df.to_csv(stream, index=False)
        filename = 'hit_student_import_error_report.csv'
    stream.seek(0)
    return stream, filename
