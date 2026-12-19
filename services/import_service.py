import io
import os
import re
from datetime import datetime

import pandas as pd

from database.models import db, Student, Department, Year, Section, User
from middleware.audit import log_action
from services.student_service import create_student, update_student


TEMPLATE_COLUMNS = [
    'SNO', 'REG NO', 'STUDENT NAME', 'AADHAR NO', 'STUDENT DOB', 'GENDER',
    'QUOTA', 'BLOOD GROUP', 'COMMUNITY', 'DAY/HOSTELLER', 'WHATSAPP NO',
    'PERSONAL MOBILE NO', 'FATHER NAME', 'FATHER MOBILE NO', 'MOTHER NAME',
    'MOTHER MOBILE NO', 'ADDRESS LINE 1', 'ADDRESS LINE 2', 'ADDRESS LINE 3',
    'ADDRESS LINE 4', 'ADDRESS LINE 5', 'PINCODE', 'DEPARTMENT',
    'ADMISSION YEAR', 'ACADEMIC YEAR', 'YEAR', 'SEMESTER', 'SECTION', 'ATTENDANCE PERCENTAGE', 'CGPA',
]

HEADER_ALIASES = {
    'register_no': ('reg no', 'register number', 'register no', 'register_no', 'reg_no'),
    'name': ('student name', 'name'),
    'aadhaar_no': ('aadhar no', 'aadhaar no', 'aadhaar number'),
    'dob': ('student dob', 'student d o b', 'date of birth', 'dob'),
    'gender': ('gender',),
    'quota': ('quota',),
    'blood_group': ('blood group',),
    'community': ('community',),
    'student_type': ('day/hosteller', 'day/hos', 'day hos', 'residence type', 'student type'),
    'whatsapp': ('whatsapp no', 'whats app no', 'whatsapp'),
    'mobile': ('personal mobile no', 'per no', 'personal no', 'mobile number', 'mobile'),
    'father_name': ('father name',),
    'father_mobile': ('father mobile no', 'father mob no', 'f mob no', 'f mobile no', 'father mobile'),
    'mother_name': ('mother name',),
    'mother_mobile': ('mother mobile no', 'mother mob no', 'm mob no', 'm mobile no', 'mother mobile'),
    'address_line_1': ('address line 1', 'address line no 1'),
    'address_line_2': ('address line 2', 'address line no 2'),
    'address_line_3': ('address line 3', 'address line no 3'),
    'address_line_4': ('address line 4', 'address line no 4'),
    'address_line_5': ('address line 5', 'address line no 5'),
    'pincode': ('pincode', 'pin code'),
    'department': ('department', 'dept', 'department code'),
    'academic_year_label': ('academic year',),
    'admission_year': ('admission year', 'admission batch', 'batch', 'batch year'),
    'year': ('year', 'year of study'),
    'semester': ('semester', 'current semester', 'sem'),
    'section': ('section',),
    'attendance_percentage': ('attendance percentage', 'attendance %', 'attn %', 'attn'),
    'cgpa': ('cgpa',),
}


def _normalized_header(value):
    return re.sub(r'[\s_.-]+', ' ', str(value).strip().lower()).strip()


def _clean(value):
    if value is None:
        return ''
    try:
        if pd.isna(value):
            return ''
    except Exception:
        pass
    return str(value).strip()


def _clean_digits(value):
    raw = _clean(value)
    if re.fullmatch(r'\d+\.0', raw):
        raw = raw[:-2]
    return re.sub(r'\D', '', raw)


def _parse_date(value):
    raw = _clean(value)
    if not raw:
        return None
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.strftime('%Y-%m-%d')
    raw = raw.split(' ')[0].replace('.', '-')
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%Y/%m/%d', '%m/%d/%Y'):
        try:
            return datetime.strptime(raw, fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return None


def _parse_float(value, field_name, minimum, maximum):
    raw = _clean(value)
    if not raw:
        return None, None
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None, f"Invalid {field_name} '{raw}'"
    if number < minimum or number > maximum:
        return None, f"{field_name} must be between {minimum:g} and {maximum:g}"
    return number, None


def _get_mapped(row, normalized_columns, field, mappings=None):
    if mappings:
        source = mappings.get(field)
        if source:
            source_norm = _normalized_header(source)
            if source_norm in normalized_columns:
                return _clean(row.iloc[list(normalized_columns).index(source_norm)])
    for alias in HEADER_ALIASES.get(field, ()):
        if alias in normalized_columns:
            return _clean(row.iloc[list(normalized_columns).index(alias)])
    return ''


def process_student_import_file(file_path, strict_fields=False, mappings=None, academic_defaults=None):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == '.csv':
            df = pd.read_csv(file_path, dtype=str)
        elif ext in ('.xlsx', '.xls'):
            df = pd.read_excel(file_path, dtype=str)
        else:
            return None, "Unsupported file format. Please upload CSV or XLSX."
    except Exception as exc:
        return None, f"Failed to read import file: {exc}"

    if df.empty:
        return None, "Uploaded file contains no student rows."

    df.columns = [_normalized_header(column) for column in df.columns]
    normalized_columns = list(df.columns)
    mappings = mappings or {}
    mapped_columns = {
        _normalized_header(source)
        for source in mappings.values()
        if str(source).strip()
    }
    recognized = set(normalized_columns) | mapped_columns
    has_register = any(alias in recognized for alias in HEADER_ALIASES['register_no'])
    has_name = any(alias in recognized for alias in HEADER_ALIASES['name'])
    missing_required = []
    if not has_register:
        missing_required.append('register_number')
    if not has_name:
        missing_required.append('student_name')
    if missing_required:
        return None, f"Missing required columns in file: {', '.join(missing_required)}"

    depts = Department.query.all()
    dept_lookup = {d.code.upper(): d for d in depts}
    dept_lookup.update({d.name.upper(): d for d in depts})
    year_lookup = {str(y.year_number): y for y in Year.query.all()}
    sec_lookup = {s.section_name.upper(): s for s in Section.query.all()}
    existing_students = {s.register_no.upper(): s for s in Student.query.all()}
    existing_users = {u.username.upper() for u in User.query.all()}
    seen_in_file = set()
    academic_defaults = academic_defaults or {}

    valid_records, duplicate_records, invalid_records = [], [], []
    for idx, row in df.iterrows():
        row_number = idx + 2
        data = {
            field: _get_mapped(row, normalized_columns, field, mappings)
            for field in HEADER_ALIASES
        }
        errors = []

        reg_no = data['register_no'].strip().upper()
        name = data['name'].strip()
        if not reg_no:
            errors.append('Missing Register Number')
        if not name:
            errors.append('Missing Student Name')

        aadhaar = _clean_digits(data['aadhaar_no'])
        if data['aadhaar_no'] and len(aadhaar) != 12:
            errors.append('Aadhaar number must contain exactly 12 digits')

        dob = _parse_date(data['dob'])
        if data['dob'] and not dob:
            errors.append("Invalid Date of Birth (use YYYY-MM-DD or DD-MM-YYYY)")

        gender = data['gender'].strip().title()
        gender = {'M': 'Male', 'F': 'Female'}.get(gender.upper(), gender)
        if gender and gender not in ('Male', 'Female', 'Other'):
            errors.append("Invalid Gender (use Male, Female or Other)")

        residence = data['student_type'].strip().lower()
        if residence:
            if residence in ('hosteller', 'hostel', 'hostel resident', 'hostel student'):
                student_type = 'Hosteller'
            elif residence in ('day scholar', 'dayscholar', 'day', 'day-scholar', 'dayscholar student'):
                student_type = 'Day Scholar'
            else:
                errors.append("Invalid Residence Type (use Hosteller or Day Scholar)")
                student_type = None
        else:
            student_type = None

        for field, label in (('whatsapp', 'WhatsApp'), ('mobile', 'Personal Mobile'),
                             ('father_mobile', 'Father Mobile'), ('mother_mobile', 'Mother Mobile')):
            raw = data[field]
            digits = _clean_digits(raw)
            if raw and len(digits) != 10:
                errors.append(f'{label} number must contain exactly 10 digits')

        pincode = _clean_digits(data['pincode'])
        if data['pincode'] and len(pincode) != 6:
            errors.append('PIN code must contain exactly 6 digits')

        attendance, attendance_error = _parse_float(
            data['attendance_percentage'], 'Attendance Percentage', 0, 100
        )
        if attendance_error:
            errors.append(attendance_error)
        cgpa, cgpa_error = _parse_float(data['cgpa'], 'CGPA', 0, 10)
        if cgpa_error:
            errors.append(cgpa_error)

        admission_year = None
        admission_year_raw = _clean(data['admission_year'])
        if admission_year_raw:
            try:
                admission_year_number = float(admission_year_raw)
                if not admission_year_number.is_integer() or not 1900 <= admission_year_number <= 2100:
                    raise ValueError
                admission_year = int(admission_year_number)
            except (TypeError, ValueError):
                errors.append('Admission Year must be a four-digit year between 1900 and 2100')

        semester = None
        semester_raw = _clean(data['semester'])
        if semester_raw:
            try:
                semester_number = float(semester_raw)
                if not semester_number.is_integer() or int(semester_number) not in range(1, 9):
                    raise ValueError
                semester = int(semester_number)
            except (TypeError, ValueError):
                errors.append('Semester must be a whole number from 1 to 8')

        dept_raw = data['department'] or str(academic_defaults.get('department', '')).strip()
        department = dept_lookup.get(dept_raw.upper()) if dept_raw else None
        if not department:
            errors.append(f"Invalid or missing Department '{dept_raw}'")

        year_raw = data['year'] or str(academic_defaults.get('year', '')).strip()
        year_match = re.match(r'^(\d)', year_raw)
        year_number = year_match.group(1) if year_match else ''
        year = year_lookup.get(year_number)
        if not year:
            errors.append(f"Invalid or missing Year '{year_raw}'")

        section_raw = data['section'] or str(academic_defaults.get('section', '')).strip()
        section = sec_lookup.get(section_raw.upper()) if section_raw else None
        if not section:
            errors.append(f"Invalid or missing Section '{section_raw}'")

        record = {
            'row': row_number,
            'register_no': reg_no,
            'name': name,
            'aadhaar_no': aadhaar or '',
            'dob': dob or '',
            'gender': gender or '',
            'quota': data['quota'] or '',
            'blood_group': data['blood_group'] or '',
            'community': data['community'] or '',
            'student_type': student_type or '',
            'whatsapp': _clean_digits(data['whatsapp']) or '',
            'mobile': _clean_digits(data['mobile']) or '',
            'father_name': data['father_name'] or '',
            'father_mobile': _clean_digits(data['father_mobile']) or '',
            'mother_name': data['mother_name'] or '',
            'mother_mobile': _clean_digits(data['mother_mobile']) or '',
            'address_line_1': data['address_line_1'] or '',
            'address_line_2': data['address_line_2'] or '',
            'address_line_3': data['address_line_3'] or '',
            'address_line_4': data['address_line_4'] or '',
            'address_line_5': data['address_line_5'] or '',
            'comm_pincode': pincode or '',
            'comm_door': '',
            'comm_street': '',
            'comm_area': '',
            'comm_city': '',
            'comm_district': '',
            'comm_state': '',
            'same_as_comm': 'false',
            'department_id': department.id if department else None,
            'department_code': department.code if department else dept_raw,
            'year_id': year.id if year else None,
            'year_num': int(year_number) if year_number else None,
            'section_id': section.id if section else None,
            'section_name': section.section_name if section else section_raw,
            'admission_year': admission_year,
            'semester': semester,
            'academic_year_label': data['academic_year_label'] or None,
            'attendance_percentage': attendance,
            'cgpa': cgpa,
        }

        if errors:
            invalid_records.append({
                'row': row_number, 'reg_no': reg_no or '—', 'name': name or '—',
                'reason': '; '.join(errors), 'data': row.to_dict(),
            })
            continue
        if reg_no in existing_students or reg_no in existing_users or reg_no in seen_in_file:
            duplicate_records.append({
                'row': row_number, 'reg_no': reg_no, 'name': name,
                'reason': 'Duplicate Register Number',
                'existing_student_id': existing_students[reg_no].id if reg_no in existing_students else None,
                'record_data': record,
            })
            continue
        seen_in_file.add(reg_no)
        valid_records.append(record)

    summary = {
        'total_rows': len(df),
        'valid_count': len(valid_records),
        'duplicate_count': len(duplicate_records),
        'invalid_count': len(invalid_records),
        'valid_records': valid_records,
        'duplicate_records': duplicate_records,
        'invalid_records': invalid_records,
    }
    return summary, None


def commit_student_import(valid_records):
    imported_count, errors = 0, []
    for data in valid_records:
        try:
            student, error = create_student(data)
            if student:
                imported_count += 1
            else:
                errors.append(f"{data.get('register_no')}: {error}")
        except Exception as exc:
            db.session.rollback()
            errors.append(f"{data.get('register_no')}: {type(exc).__name__}")
    return imported_count, errors


def commit_student_import_detailed(valid_records, duplicate_records=None, confirm_overwrite=False):
    imported_count, updated_count = 0, 0
    failed_rows, errors = [], []
    for data in valid_records:
        try:
            student, error = create_student(data)
            if student:
                imported_count += 1
            else:
                failed_rows.append({
                    'row': data.get('row', '-'), 'reg_no': data.get('register_no', '-'),
                    'name': data.get('name', '-'), 'reason': error,
                })
        except Exception as exc:
            db.session.rollback()
            failed_rows.append({
                'row': data.get('row', '-'), 'reg_no': data.get('register_no', '-'),
                'name': data.get('name', '-'), 'reason': type(exc).__name__,
            })

    if confirm_overwrite:
        for duplicate in duplicate_records or []:
            student_id = duplicate.get('existing_student_id')
            record = duplicate.get('record_data')
            if student_id and record:
                try:
                    success, error = update_student(student_id, record)
                    if success:
                        updated_count += 1
                    else:
                        failed_rows.append({
                            'row': duplicate.get('row', '-'), 'reg_no': duplicate.get('reg_no', '-'),
                            'name': duplicate.get('name', '-'), 'reason': error,
                        })
                except Exception:
                    db.session.rollback()

    skipped_duplicates = len(duplicate_records or []) if not confirm_overwrite else 0
    log_action(
        'BULK_STUDENT_IMPORT',
        f"Imported {imported_count}, updated {updated_count}, failed {len(failed_rows)}, skipped {skipped_duplicates}",
    )
    return {
        'imported_count': imported_count,
        'updated_count': updated_count,
        'failed_count': len(failed_rows),
        'skipped_duplicates': skipped_duplicates,
        'errors': errors,
        'failed_rows': failed_rows,
    }


def generate_import_template(format_type='csv'):
    sample_row = {
        'SNO': 1,
        'REG NO': '25CSE101',
        'STUDENT NAME': 'Kavya S',
        'AADHAR NO': '123456789012',
        'STUDENT DOB': '2005-06-15',
        'GENDER': 'Female',
        'QUOTA': 'Government',
        'BLOOD GROUP': 'B+',
        'COMMUNITY': 'BC',
        'DAY/HOSTELLER': 'Day Scholar',
        'WHATSAPP NO': '9876501234',
        'PERSONAL MOBILE NO': '9876501234',
        'FATHER NAME': 'Suresh K',
        'FATHER MOBILE NO': '9876501235',
        'MOTHER NAME': 'Lakshmi S',
        'MOTHER MOBILE NO': '9876501236',
        'ADDRESS LINE 1': '14 Gandhi Nagar',
        'ADDRESS LINE 2': 'Pollachi Main Road',
        'ADDRESS LINE 3': 'Coimbatore',
        'ADDRESS LINE 4': '',
        'ADDRESS LINE 5': '',
        'PINCODE': '641032',
        'DEPARTMENT': 'CSE',
        'ADMISSION YEAR': 2025,
        'ACADEMIC YEAR': '2025-2026',
        'YEAR': 2,
        'SEMESTER': 3,
        'SECTION': 'A',
        'ATTENDANCE PERCENTAGE': 91.5,
        'CGPA': 8.25,
    }
    df = pd.DataFrame([sample_row], columns=TEMPLATE_COLUMNS)
    stream = io.BytesIO()
    if format_type.lower() in ('xlsx', 'excel'):
        with pd.ExcelWriter(stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Student Import')
            sheet = writer.sheets['Student Import']
            from openpyxl.styles import Alignment, Font, PatternFill
            for cell in sheet[1]:
                cell.fill = PatternFill('solid', fgColor='D4AF37')
                cell.font = Font(bold=True, color='000000')
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            sheet.freeze_panes = 'A2'
            sheet.auto_filter.ref = sheet.dimensions
            for column_cells in sheet.columns:
                length = max(len(str(cell.value or '')) for cell in column_cells)
                sheet.column_dimensions[column_cells[0].column_letter].width = min(max(length + 2, 12), 30)
        filename = 'hit_student_bulk_import_template.xlsx'
    else:
        df.to_csv(stream, index=False)
        filename = 'hit_student_bulk_import_template.csv'
    stream.seek(0)
    return stream, filename


def _sanitize_export_text(value):
    text = _clean(value)
    return ("'" + text) if text.startswith(('=', '+', '-', '@')) else text


def generate_import_error_report(invalid_records, duplicate_records, failed_rows=None, format_type='csv'):
    rows = []
    for category, items in (
        ('Validation Error', invalid_records or []),
        ('Duplicate Record', duplicate_records or []),
        ('Database Save Error', failed_rows or []),
    ):
        for item in items:
            for sensitive in ('aadhaar', 'aadhaar_no'):
                item.get('data', {}).pop(sensitive, None)
            rows.append({
                'Row Number': item.get('row', ''),
                'Register Number': _sanitize_export_text(item.get('reg_no', '')),
                'Student Name': _sanitize_export_text(item.get('name', '')),
                'Category': category,
                'Details': _sanitize_export_text(item.get('reason', '')),
            })
    df = pd.DataFrame(rows, columns=['Row Number', 'Register Number', 'Student Name', 'Category', 'Details'])
    stream = io.BytesIO()
    if format_type.lower() in ('xlsx', 'excel'):
        with pd.ExcelWriter(stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Import Errors')
        filename = 'hit_student_import_error_report.xlsx'
    else:
        df.to_csv(stream, index=False)
        filename = 'hit_student_import_error_report.csv'
    stream.seek(0)
    return stream, filename
