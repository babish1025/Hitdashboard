import io
import csv
import pandas as pd
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

from config import Config, get_college_now
from database.models import (
    db, AttendanceSession, AttendanceRecord, Student, Subject,
    Department, Year, Section, AcademicYear
)
from services.attendance_service import VALID_PERIODS, parse_attendance_date, validate_period_number


def generate_attendance_report(
    from_date_str, to_date_str, dept_id=None, year_id=None, section_id=None, format_type='csv'
):
    """
    Generate attendance report for a specified date range, department, year, and section.
    Preserves backward compatibility for range-based exports while supporting CSV, Excel, and PDF.
    """
    from_date = datetime.strptime(from_date_str, '%Y-%m-%d').date()
    to_date = datetime.strptime(to_date_str, '%Y-%m-%d').date()

    query = (
        db.session.query(AttendanceRecord, AttendanceSession, Student, Subject, Department, Year, Section)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .join(Student, AttendanceRecord.student_id == Student.id)
        .join(Subject, AttendanceSession.subject_id == Subject.id)
        .join(Department, AttendanceSession.department_id == Department.id)
        .join(Year, AttendanceSession.year_id == Year.id)
        .join(Section, AttendanceSession.section_id == Section.id)
        .filter(AttendanceSession.date >= from_date, AttendanceSession.date <= to_date)
    )

    if dept_id:
        query = query.filter(AttendanceSession.department_id == int(dept_id))
    if year_id:
        query = query.filter(AttendanceSession.year_id == int(year_id))
    if section_id:
        query = query.filter(AttendanceSession.section_id == int(section_id))

    records = query.order_by(
        AttendanceSession.date.asc(), AttendanceSession.period_number.asc(), Student.register_no.asc()
    ).all()

    report_rows = []
    for rec, sess, stud, sub, dept, yr, sec in records:
        report_rows.append({
            'Date': sess.date.strftime('%d-%m-%Y'),
            'Period': f"P{sess.period_number or 1}",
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

    columns = [
        'Date', 'Period', 'Register Number', 'Student Name', 'Department',
        'Year', 'Section', 'Subject Code', 'Subject Name', 'Attendance Status', 'Remarks'
    ]
    df = pd.DataFrame(report_rows, columns=columns) if report_rows else pd.DataFrame(columns=columns)

    fmt = (format_type or 'csv').lower()
    file_stream = io.BytesIO()
    if fmt in ('excel', 'xlsx'):
        filename = f"attendance_report_{from_date_str}_to_{to_date_str}.xlsx"
        with pd.ExcelWriter(file_stream, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Attendance Report')
    elif fmt == 'pdf':
        filename = f"attendance_report_{from_date_str}_to_{to_date_str}.pdf"
        present_cnt = sum(1 for r in report_rows if r['Attendance Status'] in ['PRESENT', 'OD'])
        absent_cnt = len(report_rows) - present_cnt
        tot = len(report_rows)
        meta = {
            'title': 'Date-Range Attendance Report',
            'date': f"{from_date.strftime('%d-%m-%Y')} to {to_date.strftime('%d-%m-%Y')}",
            'department': report_rows[0]['Department'] if report_rows else 'All Departments',
            'academic_year': '2025-2026',
            'section': report_rows[0]['Section'] if report_rows else 'All',
            'subject': 'All Subjects',
            'period': 'All Periods',
            'generated_at': get_college_now().strftime('%d-%m-%Y %I:%M %p %Z'),
        }
        summary = {
            'total': tot,
            'present': present_cnt,
            'absent': absent_cnt,
            'present_pct': round((present_cnt / tot) * 100.0, 2) if tot > 0 else 0.0,
            'absent_pct': round((absent_cnt / tot) * 100.0, 2) if tot > 0 else 0.0,
        }
        headers = ['Date', 'Period', 'Reg No', 'Student Name', 'Dept', 'Subject', 'Status']
        table_rows = [
            [r['Date'], r['Period'], r['Register Number'], r['Student Name'], r['Department'], r['Subject Code'], r['Attendance Status']]
            for r in report_rows
        ]
        file_stream = _build_pdf_stream(meta, headers, table_rows, summary)
    else:
        filename = f"attendance_report_{from_date_str}_to_{to_date_str}.csv"
        df.to_csv(file_stream, index=False)

    file_stream.seek(0)
    return file_stream, filename


def _resolve_report_metadata(att_date, dept_id, year_id, section_id, subject_id, period_number, report_mode):
    dept_obj = db.session.get(Department, int(dept_id)) if dept_id else None
    year_obj = db.session.get(Year, int(year_id)) if year_id else None
    sec_obj = db.session.get(Section, int(section_id)) if section_id else None
    sub_obj = db.session.get(Subject, int(subject_id)) if subject_id else None
    curr_ay = AcademicYear.query.filter_by(is_current=True).first()

    year_label = year_obj.year_name if year_obj else 'All Years'
    ay_label = f"{curr_ay.year_label} ({year_label})" if curr_ay else year_label

    return {
        'college_name': Config.COLLEGE_NAME,
        'title': (
            'Complete Daily 7-Period Attendance Report'
            if report_mode == 'daily'
            else 'Individual Period Attendance Report'
        ),
        'date': att_date.strftime('%d-%m-%Y'),
        'department': f"{dept_obj.name} ({dept_obj.code})" if dept_obj else 'All Departments',
        'academic_year': ay_label,
        'section': f"Section {sec_obj.section_name}" if sec_obj else 'All Sections',
        'subject': f"{sub_obj.code} - {sub_obj.name}" if sub_obj else 'All Subjects',
        'period': 'All 7 Periods (P1 - P7)' if report_mode == 'daily' else f"Period {period_number or 1}",
        'generated_at': get_college_now().strftime('%d-%m-%Y %I:%M:%S %p %Z'),
    }


def _build_pdf_stream(meta, headers, table_rows, summary):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=24,
        bottomMargin=24
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'HITTitle', parent=styles['Heading1'], fontSize=16, textColor=colors.HexColor('#1E293B'), spaceAfter=4
    )
    subtitle_style = ParagraphStyle(
        'HITSub', parent=styles['Heading2'], fontSize=12, textColor=colors.HexColor('#B45309'), spaceAfter=8
    )
    meta_style = ParagraphStyle(
        'HITMeta', parent=styles['Normal'], fontSize=9, textColor=colors.HexColor('#334155'), leading=13
    )

    elements = [
        Paragraph(Config.COLLEGE_NAME, title_style),
        Paragraph(meta['title'], subtitle_style),
        Paragraph(
            f"<b>Department:</b> {meta['department']} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Academic Year:</b> {meta['academic_year']} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Section:</b> {meta['section']}<br/>"
            f"<b>Subject:</b> {meta['subject']} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Attendance Date:</b> {meta['date']} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Period:</b> {meta['period']}<br/>"
            f"<b>Generated At:</b> {meta['generated_at']}",
            meta_style
        ),
        Spacer(1, 12),
    ]

    data = [headers] + (table_rows if table_rows else [['No attendance records found for selected filters.'] + [''] * (len(headers) - 1)])
    tbl = Table(data, repeatRows=1)
    tbl_style = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E293B')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#FBBF24')),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTSIZE', (0, 1), (-1, -1), 8.5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ])
    tbl.setStyle(tbl_style)
    elements.append(tbl)
    elements.append(Spacer(1, 14))

    sum_data = [
        ['Total Count', 'Total Present', 'Total Absent', 'Present %', 'Absent %'],
        [
            str(summary['total']),
            str(summary['present']),
            str(summary['absent']),
            f"{summary['present_pct']}%",
            f"{summary['absent_pct']}%",
        ]
    ]
    sum_tbl = Table(sum_data)
    sum_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0F172A')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#94A3B8')),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    elements.append(sum_tbl)
    doc.build(elements)
    buf.seek(0)
    return buf


def _build_excel_stream(meta, headers, table_rows, summary):
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance Report"

    header_lines = [
        [Config.COLLEGE_NAME],
        [meta['title']],
        [f"Department: {meta['department']}", f"Academic Year: {meta['academic_year']}", f"Section: {meta['section']}"],
        [f"Subject: {meta['subject']}", f"Attendance Date: {meta['date']}", f"Period: {meta['period']}"],
        [f"Generated At: {meta['generated_at']}"],
        [],
    ]
    for idx, line in enumerate(header_lines, start=1):
        ws.append(line)
        if idx in (1, 2):
            ws.cell(row=idx, column=1).font = Font(bold=True, size=13 if idx == 1 else 11)

    header_row_idx = len(header_lines) + 1
    ws.append(headers)
    fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    h_font = Font(bold=True, color="FBBF24")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row_idx, column=col_idx)
        cell.fill = fill
        cell.font = h_font
        cell.alignment = Alignment(horizontal="center")

    for r in table_rows:
        ws.append(r)

    ws.append([])
    ws.append(["Summary", "Total Count", "Total Present", "Total Absent", "Present %", "Absent %"])
    ws.append([
        "Totals",
        summary['total'],
        summary['present'],
        summary['absent'],
        f"{summary['present_pct']}%",
        f"{summary['absent_pct']}%"
    ])

    for col in ws.columns:
        max_len = max((len(str(c.value or '')) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 12), 40)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _build_csv_stream(meta, headers, table_rows, summary):
    text_buf = io.StringIO()
    writer = csv.writer(text_buf)
    writer.writerow(["College", Config.COLLEGE_NAME])
    writer.writerow(["Report", meta['title']])
    writer.writerow(["Department", meta['department'], "Academic Year", meta['academic_year'], "Section", meta['section']])
    writer.writerow(["Subject", meta['subject'], "Attendance Date", meta['date'], "Period", meta['period']])
    writer.writerow(["Generated At", meta['generated_at']])
    writer.writerow([])
    writer.writerow(headers)
    for row in table_rows:
        writer.writerow(row)
    writer.writerow([])
    writer.writerow(["Total Count", summary['total'], "Total Present", summary['present'], "Total Absent", summary['absent'], "Present %", f"{summary['present_pct']}%", "Absent %", f"{summary['absent_pct']}%"])

    out = io.BytesIO(text_buf.getvalue().encode('utf-8-sig'))
    out.seek(0)
    return out


def generate_date_attendance_report(
    att_date_str, dept_id=None, year_id=None, section_id=None,
    subject_id=None, period_number=None, report_mode='period', format_type='pdf'
):
    """
    Generate single-period or complete 7-period daily attendance report for a date.
    Formats supported: pdf, excel (xlsx), csv.
    """
    parsed_date, date_err = parse_attendance_date(att_date_str)
    if date_err:
        raise ValueError(date_err)

    mode = (report_mode or 'period').lower()
    if mode not in ('period', 'daily'):
        mode = 'period'

    p_num = None
    if mode == 'period' and period_number:
        p_num, p_err = validate_period_number(period_number)
        if p_err:
            raise ValueError(p_err)

    meta = _resolve_report_metadata(parsed_date, dept_id, year_id, section_id, subject_id, p_num, mode)

    sess_query = AttendanceSession.query.filter_by(date=parsed_date)
    if dept_id:
        sess_query = sess_query.filter_by(department_id=int(dept_id))
    if year_id:
        sess_query = sess_query.filter_by(year_id=int(year_id))
    if section_id:
        sess_query = sess_query.filter_by(section_id=int(section_id))
    if subject_id:
        sess_query = sess_query.filter_by(subject_id=int(subject_id))
    if mode == 'period' and p_num:
        sess_query = sess_query.filter_by(period_number=p_num)

    sessions = sess_query.order_by(AttendanceSession.period_number.asc(), AttendanceSession.id.asc()).all()
    sess_ids = [s.id for s in sessions]

    records_by_sess_stud = {}
    if sess_ids:
        for rec in AttendanceRecord.query.filter(AttendanceRecord.session_id.in_(sess_ids)).all():
            records_by_sess_stud[(rec.session_id, rec.student_id)] = rec.status

    if mode == 'daily':
        # Complete daily report containing all 7 periods per student in scope
        st_query = Student.query.filter_by(is_deleted=False, is_discontinued=False)
        if dept_id:
            st_query = st_query.filter_by(department_id=int(dept_id))
        if year_id:
            st_query = st_query.filter_by(year_id=int(year_id))
        if section_id:
            st_query = st_query.filter_by(section_id=int(section_id))
        students = st_query.order_by(Student.register_no.asc()).all()

        # Map (student_id, period_number) -> status
        stud_period_status = {}
        for sess in sessions:
            p = sess.period_number or 1
            for stud in students:
                st_val = records_by_sess_stud.get((sess.id, stud.id))
                if st_val:
                    stud_period_status[(stud.id, p)] = st_val

        headers = [
            'Register Number', 'Student Name',
            'P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'P7',
            'Present', 'Absent', 'Present %', 'Absent %'
        ]
        table_rows = []
        tot_present_cells = 0
        tot_absent_cells = 0
        for stud in students:
            p_cells = []
            s_pres = 0
            s_abs = 0
            for p in VALID_PERIODS:
                val = stud_period_status.get((stud.id, p), '-')
                if val in ('PRESENT', 'OD'):
                    p_cells.append('P' if val == 'PRESENT' else 'OD')
                    s_pres += 1
                    tot_present_cells += 1
                elif val == 'ABSENT':
                    p_cells.append('A')
                    s_abs += 1
                    tot_absent_cells += 1
                else:
                    p_cells.append('-')
            s_rec_cnt = s_pres + s_abs
            s_pres_pct = round((s_pres / s_rec_cnt) * 100.0, 2) if s_rec_cnt > 0 else 0.0
            s_abs_pct = round((s_abs / s_rec_cnt) * 100.0, 2) if s_rec_cnt > 0 else 0.0
            table_rows.append([
                stud.register_no, stud.name, *p_cells,
                s_pres, s_abs, f"{s_pres_pct}%", f"{s_abs_pct}%"
            ])

        tot_recorded = tot_present_cells + tot_absent_cells
        summary = {
            'total': len(students),
            'present': tot_present_cells,
            'absent': tot_absent_cells,
            'present_pct': round((tot_present_cells / tot_recorded) * 100.0, 2) if tot_recorded > 0 else 0.0,
            'absent_pct': round((tot_absent_cells / tot_recorded) * 100.0, 2) if tot_recorded > 0 else 0.0,
        }
        prefix = f"daily_7period_attendance_{parsed_date.strftime('%Y-%m-%d')}"
    else:
        headers = [
            'Register Number', 'Student Name', 'Department', 'Year',
            'Section', 'Subject', 'Period', 'Attendance Status'
        ]
        table_rows = []
        tot_pres = 0
        tot_abs = 0
        for sess in sessions:
            dept = sess.department
            yr = sess.year
            sec = sess.section
            sub = sess.subject
            recs = (
                db.session.query(AttendanceRecord, Student)
                .join(Student, AttendanceRecord.student_id == Student.id)
                .filter(AttendanceRecord.session_id == sess.id)
                .order_by(Student.register_no.asc())
                .all()
            )
            for rec, stud in recs:
                if rec.status in ('PRESENT', 'OD'):
                    tot_pres += 1
                else:
                    tot_abs += 1
                table_rows.append([
                    stud.register_no,
                    stud.name,
                    dept.code if dept else '',
                    yr.year_name if yr else '',
                    sec.section_name if sec else '',
                    f"{sub.code} - {sub.name}" if sub else '',
                    f"Period {sess.period_number or 1}",
                    rec.status,
                ])
        tot = tot_pres + tot_abs
        summary = {
            'total': tot,
            'present': tot_pres,
            'absent': tot_abs,
            'present_pct': round((tot_pres / tot) * 100.0, 2) if tot > 0 else 0.0,
            'absent_pct': round((tot_abs / tot) * 100.0, 2) if tot > 0 else 0.0,
        }
        prefix = f"period_{p_num or 'all'}_attendance_{parsed_date.strftime('%Y-%m-%d')}"

    fmt = (format_type or 'pdf').lower()
    if fmt == 'pdf':
        return _build_pdf_stream(meta, headers, table_rows, summary), f"{prefix}.pdf"
    if fmt in ('excel', 'xlsx'):
        return _build_excel_stream(meta, headers, table_rows, summary), f"{prefix}.xlsx"
    return _build_csv_stream(meta, headers, table_rows, summary), f"{prefix}.csv"
