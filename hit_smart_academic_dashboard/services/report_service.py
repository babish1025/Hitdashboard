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

def get_admin_report_data(report_type, dept_id=None, year_id=None, section_id=None, from_date_str=None, to_date_str=None):
    """
    Build structured tabular data from real database records for all Admin Reports.
    Supported report_type values:
      dept_students, year_students, faculty, account_status,
      daily_attendance, monthly_attendance, low_attendance, announcements
    Returns: (title, columns, rows)
    """
    from collections import defaultdict
    from database.models import Faculty, User, Announcement
    from services.attendance_service import get_student_overall_attendance

    if report_type == 'dept_students':
        title = 'Department-Wise Student Report'
        columns = ['Department Code', 'Department Name', 'Total Students', 'Active Students', 'Discontinued / Inactive', 'Status']
        rows = []
        for d in Department.query.order_by(Department.code.asc()).all():
            studs = Student.query.filter_by(department_id=d.id, is_deleted=False).all()
            if not studs and not d.is_active:
                continue
            active_c = sum(1 for s in studs if not s.is_discontinued)
            inact_c = len(studs) - active_c
            rows.append({
                'Department Code': d.code,
                'Department Name': d.name,
                'Total Students': len(studs),
                'Active Students': active_c,
                'Discontinued / Inactive': inact_c,
                'Status': 'Active' if d.is_active else 'Inactive'
            })
        return title, columns, rows

    elif report_type == 'year_students':
        title = 'Year-Wise Student Report'
        columns = ['Year', 'Department', 'Total Students', 'Active', 'Discontinued', 'Male', 'Female']
        rows = []
        depts = [Department.query.get(int(dept_id))] if dept_id else Department.query.filter_by(is_active=True).all()
        years = Year.query.order_by(Year.year_number.asc()).all()
        for d in [x for x in depts if x]:
            for y in years:
                studs = Student.query.filter_by(department_id=d.id, year_id=y.id, is_deleted=False).all()
                if not studs:
                    continue
                rows.append({
                    'Year': y.year_name,
                    'Department': d.code,
                    'Total Students': len(studs),
                    'Active': sum(1 for s in studs if not s.is_discontinued),
                    'Discontinued': sum(1 for s in studs if s.is_discontinued),
                    'Male': sum(1 for s in studs if (s.gender or '').lower() == 'male'),
                    'Female': sum(1 for s in studs if (s.gender or '').lower() == 'female'),
                })
        return title, columns, rows

    elif report_type == 'faculty':
        title = 'Faculty & HOD Directory Report'
        columns = ['Faculty ID', 'Name', 'Department', 'Designation', 'Role', 'Email', 'Mobile', 'Status']
        q = Faculty.query
        if dept_id:
            q = q.filter_by(department_id=int(dept_id))
        rows = [{
            'Faculty ID': f.faculty_id_code,
            'Name': f.name,
            'Department': f.department.code if f.department else '-',
            'Designation': f.designation,
            'Role': 'HOD' if f.is_hod else 'FACULTY',
            'Email': f.email,
            'Mobile': f.mobile,
            'Status': 'Active' if f.is_active else 'Inactive'
        } for f in q.order_by(Faculty.faculty_id_code.asc()).all()]
        return title, columns, rows

    elif report_type == 'account_status':
        title = 'User Account Status Report'
        columns = ['Username', 'Role', 'Linked Name', 'Status', 'Last Login', 'Created On']
        rows = []
        for u in User.query.order_by(User.id.asc()).all():
            linked = u.faculty_profile.name if u.faculty_profile else (u.student_profile.name if u.student_profile else 'System Admin')
            rows.append({
                'Username': u.username,
                'Role': u.role.name if u.role else '-',
                'Linked Name': linked,
                'Status': 'Active' if u.is_active else 'Inactive',
                'Last Login': u.last_login.strftime('%Y-%m-%d %H:%M') if u.last_login else 'Never',
                'Created On': u.created_at.strftime('%Y-%m-%d') if u.created_at else '-'
            })
        return title, columns, rows

    elif report_type == 'daily_attendance':
        title = 'Daily Attendance Session Report'
        columns = ['Date', 'Department', 'Year', 'Section', 'Subject', 'Total Marked', 'Present (incl. OD)', 'Absent', 'Attendance %']
        q = AttendanceSession.query
        if dept_id:
            q = q.filter_by(department_id=int(dept_id))
        if year_id:
            q = q.filter_by(year_id=int(year_id))
        if section_id:
            q = q.filter_by(section_id=int(section_id))
        if from_date_str:
            q = q.filter(AttendanceSession.date >= datetime.strptime(from_date_str, '%Y-%m-%d').date())
        if to_date_str:
            q = q.filter(AttendanceSession.date <= datetime.strptime(to_date_str, '%Y-%m-%d').date())
        rows = []
        for s in q.order_by(AttendanceSession.date.desc()).all():
            tot = len(s.records)
            prs = sum(1 for r in s.records if r.status in ('PRESENT', 'OD'))
            abs_c = tot - prs
            pct = round((prs / tot) * 100.0, 2) if tot > 0 else 0.0
            rows.append({
                'Date': s.date.strftime('%Y-%m-%d'),
                'Department': s.department.code if s.department else '-',
                'Year': s.year.year_name if s.year else '-',
                'Section': s.section.section_name if s.section else '-',
                'Subject': f"{s.subject.code} - {s.subject.name}" if s.subject else '-',
                'Total Marked': tot,
                'Present (incl. OD)': prs,
                'Absent': abs_c,
                'Attendance %': f"{pct}%"
            })
        return title, columns, rows

    elif report_type == 'monthly_attendance':
        title = 'Monthly Attendance Summary Report'
        columns = ['Month', 'Department', 'Sessions Conducted', 'Total Records', 'Present (incl. OD)', 'Absent', 'Attendance %']
        q = AttendanceSession.query
        if dept_id:
            q = q.filter_by(department_id=int(dept_id))
        if year_id:
            q = q.filter_by(year_id=int(year_id))
        if section_id:
            q = q.filter_by(section_id=int(section_id))
        monthly = defaultdict(lambda: {'sessions': 0, 'total': 0, 'present': 0, 'absent': 0})
        for s in q.order_by(AttendanceSession.date.desc()).all():
            key = (s.date.strftime('%Y-%m'), s.date.strftime('%b %Y'), s.department.code if s.department else '-')
            monthly[key]['sessions'] += 1
            for r in s.records:
                monthly[key]['total'] += 1
                if r.status in ('PRESENT', 'OD'):
                    monthly[key]['present'] += 1
                else:
                    monthly[key]['absent'] += 1
        rows = []
        for (_, m_label, d_code), st in sorted(monthly.items(), reverse=True):
            pct = round((st['present'] / st['total']) * 100.0, 2) if st['total'] > 0 else 0.0
            rows.append({
                'Month': m_label,
                'Department': d_code,
                'Sessions Conducted': st['sessions'],
                'Total Records': st['total'],
                'Present (incl. OD)': st['present'],
                'Absent': st['absent'],
                'Attendance %': f"{pct}%"
            })
        return title, columns, rows

    elif report_type == 'low_attendance':
        title = 'Low Attendance Report (< 75%)'
        columns = ['Register No', 'Student Name', 'Department', 'Year', 'Section', 'Present / Total', 'Attendance %', 'Status']
        q = Student.query.filter_by(is_deleted=False, is_discontinued=False)
        if dept_id:
            q = q.filter_by(department_id=int(dept_id))
        if year_id:
            q = q.filter_by(year_id=int(year_id))
        if section_id:
            q = q.filter_by(section_id=int(section_id))
        rows = []
        for s in q.order_by(Student.register_no.asc()).all():
            att = get_student_overall_attendance(s.id)
            if att['total'] > 0 and att['percentage'] < 75.0:
                rows.append({
                    'Register No': s.register_no,
                    'Student Name': s.name,
                    'Department': s.department.code if s.department else '-',
                    'Year': s.year.year_name if s.year else '-',
                    'Section': s.section.section_name if s.section else '-',
                    'Present / Total': f"{att['present'] + att['od']} / {att['total']}",
                    'Attendance %': f"{att['percentage']}%",
                    'Status': att['status']
                })
        return title, columns, rows

    elif report_type == 'announcements':
        title = 'Announcements Report'
        columns = ['ID', 'Title', 'Category', 'Priority', 'Status', 'Target Role', 'Department', 'Published Date']
        rows = []
        for a in Announcement.query.order_by(Announcement.created_at.desc()).all():
            rows.append({
                'ID': a.id,
                'Title': a.title,
                'Category': a.category,
                'Priority': a.priority,
                'Status': getattr(a, 'status', 'PUBLISHED') or 'PUBLISHED',
                'Target Role': getattr(a, 'target_role', 'ALL') or 'ALL',
                'Department': a.department.code if a.department else 'College-Wide',
                'Published Date': a.created_at.strftime('%Y-%m-%d %H:%M') if a.created_at else '-'
            })
        return title, columns, rows

    return 'Unknown Report', [], []

def export_admin_report(report_type, format_type='csv', dept_id=None, year_id=None, section_id=None, from_date_str=None, to_date_str=None):
    """Export any Admin report to CSV or Excel (.xlsx)."""
    title, columns, rows = get_admin_report_data(
        report_type, dept_id=dept_id, year_id=year_id, section_id=section_id,
        from_date_str=from_date_str, to_date_str=to_date_str
    )
    df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)
    stream = io.BytesIO()
    if format_type.lower() in ('xlsx', 'excel'):
        with pd.ExcelWriter(stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name=title[:30])
        filename = f"hit_report_{report_type}.xlsx"
    else:
        df.to_csv(stream, index=False)
        filename = f"hit_report_{report_type}.csv"
    stream.seek(0)
    return stream, filename
