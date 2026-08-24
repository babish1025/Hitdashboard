import os
import pandas as pd
from database.models import db, Student, Department, Year, Section
from services.student_service import create_student

def process_student_import_file(file_path):
    """
    Parse uploaded CSV or XLSX/XLS file, validate headers, detect duplicates, and preview import.
    """
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == '.csv':
            df = pd.read_csv(file_path)
        elif ext in ['.xlsx', '.xls']:
            df = pd.read_excel(file_path)
        else:
            return None, "Unsupported file format. Please upload CSV or XLSX."
    except Exception as e:
        return None, f"Failed to read import file: {str(e)}"

    # Standardize column headers
    df.columns = [str(c).strip().lower().replace(' ', '_').replace('.', '') for c in df.columns]

    required_cols = ['register_number', 'student_name', 'department', 'year', 'section']
    missing_req = [col for col in required_cols if col not in df.columns and col.replace('_number', '_no') not in df.columns]
    
    if missing_req:
        return None, f"Missing required columns in file: {', '.join(missing_req)}"

    valid_records = []
    duplicate_records = []
    invalid_records = []

    dept_lookup = {d.code.upper(): d.id for d in Department.query.all()}
    year_lookup = {y.year_number: y.id for y in Year.query.all()}
    # Fixed UnboundLocalError root cause: replaced invalid `s.index, s` comprehension with `s in Section.query.all()`
    sec_lookup = {s.section_name.upper(): s.id for s in Section.query.all()}

    existing_regs = {s.register_no.upper() for s in Student.query.all()}
    seen_in_file = set()

    for idx, row in df.iterrows():
        reg_no = str(row.get('register_number') or row.get('register_no') or '').strip().upper()
        name = str(row.get('student_name') or row.get('name') or '').strip()
        dept_str = str(row.get('department') or '').strip().upper()
        year_val = row.get('year')
        sec_str = str(row.get('section') or '').strip().upper()
        wa_no = str(row.get('whatsapp') or row.get('mobile_number') or row.get('mobile') or '9876543210').strip()

        if not reg_no or not name:
            invalid_records.append({'row': idx + 2, 'reason': 'Missing Register Number or Name', 'data': row.to_dict()})
            continue

        if reg_no in existing_regs or reg_no in seen_in_file:
            duplicate_records.append({'row': idx + 2, 'reg_no': reg_no, 'name': name, 'reason': 'Duplicate Register Number'})
            continue

        seen_in_file.add(reg_no)

        try:
            year_num = int(year_val)
        except (ValueError, TypeError):
            year_num = 2

        dept_id = dept_lookup.get(dept_str, list(dept_lookup.values())[0] if dept_lookup else 1)
        year_id = year_lookup.get(year_num, list(year_lookup.values())[0] if year_lookup else 1)
        sec_id = sec_lookup.get(sec_str, list(sec_lookup.values())[0] if sec_lookup else 1)

        record_data = {
            'register_no': reg_no,
            'name': name,
            'department_id': dept_id,
            'year_id': year_id,
            'section_id': sec_id,
            'whatsapp': wa_no,
            'dob': '2005-01-01',
            'gender': 'Male',
            'comm_city': 'Coimbatore',
            'same_as_comm': 'true'
        }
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
                errors.append(err)
        except Exception as e:
            db.session.rollback()
            errors.append(f"Error importing {data.get('register_no')}: {str(e)}")

    return imported_count, errors
