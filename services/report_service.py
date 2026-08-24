import os
import io
import pandas as pd
from datetime import datetime
from database.models import db, AttendanceSession, AttendanceRecord, Student, Subject, Department, Year, Section

def generate_attendance_report(from_date_str, to_date_str, dept_id=None, year_id=None, section_id=None, format_type='csv'):
    """
    Generate attendance report for a specified date range, department, year, and section.
    Returns: BytesIO file stream and filename.
    """
    from_date = datetime.strptime(from_date_str, '%Y-%m-%d').date()
    to_date = datetime.strptime(to_date_str, '%Y-%m-%d').date()

    query = db.session.query(AttendanceRecord, AttendanceSession, Student, Subject, Department, Year, Section)\
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
        .join(Student, AttendanceRecord.student_id == Student.id)\
        .join(Subject, AttendanceSession.subject_id == Subject.id)\
        .join(Department, AttendanceSession.department_id == Department.id)\
        .join(Year, AttendanceSession.year_id == Year.id)\
        .join(Section, AttendanceSession.section_id == Section.id)\
        .filter(AttendanceSession.date >= from_date, AttendanceSession.date <= to_date)

    if dept_id:
        query = query.filter(AttendanceSession.department_id == int(dept_id))
    if year_id:
        query = query.filter(AttendanceSession.year_id == int(year_id))
    if section_id:
        query = query.filter(AttendanceSession.section_id == int(section_id))

    records = query.all()

    report_rows = []
    for rec, sess, stud, sub, dept, yr, sec in records:
        report_rows.append({
            'Date': sess.date.strftime('%Y-%m-%d'),
            'Register Number': stud.register_no,
            'Student Name': stud.name,
            'Department': dept.code,
            'Year': yr.year_name,
            'Section': sec.section_name,
            'Subject Code': sub.code,
            'Subject Name': sub.name,
            'Attendance Status': rec.status,
            'Remarks': rec.remarks or ''
        })

    df = pd.DataFrame(report_rows)
    if df.empty:
        df = pd.DataFrame(columns=['Date', 'Register Number', 'Student Name', 'Department', 'Year', 'Section', 'Subject Code', 'Subject Name', 'Attendance Status', 'Remarks'])

    file_stream = io.BytesIO()
    if format_type.lower() == 'excel' or format_type.lower() == 'xlsx':
        filename = f"attendance_report_{from_date_str}_to_{to_date_str}.xlsx"
        with pd.ExcelWriter(file_stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Attendance Report')
    else:
        filename = f"attendance_report_{from_date_str}_to_{to_date_str}.csv"
        df.to_csv(file_stream, index=False)

    file_stream.seek(0)
    return file_stream, filename
