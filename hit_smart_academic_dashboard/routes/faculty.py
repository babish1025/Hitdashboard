from flask import Blueprint, render_template, session, redirect, url_for, flash, request
from database.models import db, Faculty, Student, AttendanceSession, AttendanceRecord, Subject, Mark, Timetable, Department, Year, Section
from middleware.rbac import login_required, role_required, check_department_access
from services.attendance_service import record_daily_attendance, get_class_attendance_summary, get_student_subject_attendance
from services.marks_service import save_student_mark
from middleware.audit import log_action

faculty_bp = Blueprint('faculty', __name__, url_prefix='/faculty')

@faculty_bp.route('/dashboard')
@login_required
@role_required('FACULTY')
def dashboard():
    faculty_id = session.get('faculty_id')
    user_dept_id = session.get('department_id')

    faculty_obj = Faculty.query.get(faculty_id) if faculty_id else None
    if not faculty_obj:
        # Fallback query by user_id
        faculty_obj = Faculty.query.filter_by(user_id=session.get('user_id')).first()

    total_students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False, is_discontinued=False).count() if user_dept_id else Student.query.filter_by(is_deleted=False, is_discontinued=False).count()
    my_subjects = Subject.query.filter_by(department_id=user_dept_id).all() if user_dept_id else []

    recent_sessions = AttendanceSession.query.filter_by(department_id=user_dept_id).order_by(AttendanceSession.created_at.desc()).limit(5).all() if user_dept_id else []
    from services.announcement_service import get_visible_announcements
    announcements = get_visible_announcements('FACULTY', user_dept_id, limit=8)

    return render_template(
        'faculty/dashboard.html',
        faculty=faculty_obj,
        total_students=total_students,
        subjects=my_subjects,
        recent_sessions=recent_sessions,
        announcements=announcements
    )

@faculty_bp.route('/attendance', methods=['GET', 'POST'])
@login_required
@role_required('FACULTY')
def attendance():
    faculty_id = session.get('faculty_id')
    user_dept_id = session.get('department_id')

    dept_id = request.args.get('department_id', type=int) or user_dept_id or 1
    year_id = request.args.get('year_id', type=int) or 2
    section_id = request.args.get('section_id', type=int) or 1
    subject_id = request.args.get('subject_id', type=int) or 1
    date_str = request.args.get('date') or request.form.get('date') or '2026-08-20'

    if request.method == 'POST':
        date_str = request.form.get('date', '2026-08-20')
        dept_id = int(request.form.get('department_id', dept_id))
        year_id = int(request.form.get('year_id', year_id))
        section_id = int(request.form.get('section_id', section_id))
        subject_id = int(request.form.get('subject_id', subject_id))
        fac_id = faculty_id or 1

        records_dict = {}
        for key, val in request.form.items():
            if key.startswith('status_'):
                student_id = int(key.split('_')[1])
                records_dict[student_id] = val

        session_obj, err = record_daily_attendance(date_str, dept_id, year_id, section_id, subject_id, fac_id, records_dict)
        if err:
            flash(err, 'danger')
        else:
            flash(f'Attendance recorded successfully for session #{session_obj.id}.', 'success')
            return redirect(url_for('faculty.attendance_history'))

    students_list = Student.query.filter_by(
        department_id=dept_id, year_id=year_id, section_id=section_id, is_deleted=False, is_discontinued=False
    ).order_by(Student.register_no.asc()).all()

    departments_list = Department.query.all()
    years_list = Year.query.all()
    sections_list = Section.query.all()
    subjects_list = Subject.query.filter_by(department_id=dept_id).all() if dept_id else Subject.query.all()

    return render_template(
        'faculty/attendance.html',
        students=students_list,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        sel_dept=dept_id,
        sel_year=year_id,
        sel_sec=section_id,
        sel_sub=subject_id,
        date_str=date_str
    )

@faculty_bp.route('/attendance/history')
@login_required
@role_required('FACULTY')
def attendance_history():
    user_dept_id = session.get('department_id')
    sessions = AttendanceSession.query.filter_by(department_id=user_dept_id).order_by(AttendanceSession.date.desc()).all() if user_dept_id else AttendanceSession.query.order_by(AttendanceSession.date.desc()).all()

    history_data = []
    for s in sessions:
        total_rec = len(s.records)
        pres_count = sum(1 for r in s.records if r.status == 'PRESENT')
        abs_count = sum(1 for r in s.records if r.status == 'ABSENT')
        pct = round((pres_count / total_rec) * 100, 2) if total_rec > 0 else 100.0

        history_data.append({
            'id': s.id,
            'date': s.date,
            'department': s.department,
            'year': s.year,
            'section': s.section,
            'subject': s.subject,
            'faculty': s.faculty,
            'records': s.records,
            'present_count': pres_count,
            'absent_count': abs_count,
            'pct': pct
        })

    return render_template('faculty/attendance_history.html', sessions=history_data)

@faculty_bp.route('/analytics')
@login_required
@role_required('FACULTY')
def analytics():
    user_dept_id = session.get('department_id')
    summary = get_class_attendance_summary(user_dept_id)

    total_students = len(summary)
    avg_class_att = round(sum(s['stat']['percentage'] for s in summary) / total_students, 2) if total_students > 0 else 100.0
    low_att_count = sum(1 for s in summary if s['stat']['status'] in ['WARNING', 'CRITICAL'])

    return render_template(
        'faculty/analytics.html',
        att_summary=summary,
        total_students=total_students,
        avg_class_att=avg_class_att,
        low_att_count=low_att_count
    )

@faculty_bp.route('/students')
@login_required
@role_required('FACULTY')
def students():
    user_dept_id = session.get('department_id')
    students_list = Student.query.filter_by(department_id=user_dept_id, is_deleted=False).all() if user_dept_id else Student.query.filter_by(is_deleted=False).all()

    years_list = Year.query.all()
    sections_list = Section.query.all()

    return render_template('faculty/students.html', students=students_list, years=years_list, sections=sections_list)

@faculty_bp.route('/timetable')
@login_required
@role_required('FACULTY')
def timetable():
    faculty_id = session.get('faculty_id')
    user_dept_id = session.get('department_id')
    
    my_timetable = Timetable.query.filter_by(faculty_id=faculty_id).all() if faculty_id else []
    dept_timetables = Timetable.query.filter_by(department_id=user_dept_id).all() if user_dept_id else []

    return render_template(
        'faculty/timetable.html',
        my_timetable=my_timetable,
        dept_timetables=dept_timetables
    )

@faculty_bp.route('/marks', methods=['GET', 'POST'])
@login_required
@role_required('FACULTY')
def marks():
    user_dept_id = session.get('department_id') or 1
    sel_dept = request.args.get('department_id', type=int) or user_dept_id
    sel_year = request.args.get('year_id', type=int) or 2
    sel_sec = request.args.get('section_id', type=int) or 1
    sel_sub = request.args.get('subject_id', type=int) or 1

    if request.method == 'POST':
        exam_type = request.form.get('exam_type', 'IA1')
        max_marks = float(request.form.get('max_marks', 100))
        sub_id = request.form.get('subject_id') or sel_sub
        
        # Check single student POST or bulk class POST
        single_stud_id = request.form.get('student_id')
        single_mark_val = request.form.get('marks_obtained')

        if single_stud_id and single_mark_val is not None and str(single_mark_val).strip() != '':
            success, msg = save_student_mark(single_stud_id, sub_id, exam_type, single_mark_val, max_marks)
            flash(msg, 'success' if success else 'danger')
        else:
            saved_count = 0
            for key, val in request.form.items():
                if key.startswith('mark_') and val is not None and str(val).strip() != '':
                    try:
                        st_id = int(key.split('_')[1])
                        m_val = float(val)
                        if m_val <= max_marks:
                            save_student_mark(st_id, sub_id, exam_type, m_val, max_marks)
                            saved_count += 1
                        else:
                            flash(f'Mark {m_val} exceeds maximum allowed ({max_marks}) and was skipped.', 'warning')
                    except (ValueError, TypeError, IndexError):
                        continue
            if saved_count > 0:
                flash(f'Marks recorded successfully for {saved_count} student(s).', 'success')
            else:
                flash('No valid marks entered.', 'info')

    departments_list = Department.query.all()
    years_list = Year.query.all()
    sections_list = Section.query.all()
    subjects_list = Subject.query.filter_by(department_id=sel_dept).all() if sel_dept else Subject.query.all()
    students_list = Student.query.filter_by(department_id=sel_dept, year_id=sel_year, section_id=sel_sec, is_deleted=False, is_discontinued=False).all()

    return render_template(
        'faculty/marks.html',
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        students=students_list,
        sel_dept=sel_dept,
        sel_year=sel_year,
        sel_sec=sel_sec,
        sel_sub=sel_sub
    )

@faculty_bp.route('/profile')
@login_required
@role_required('FACULTY', 'HOD')
def profile():
    faculty_id = session.get('faculty_id')
    faculty_obj = Faculty.query.get(faculty_id) if faculty_id else None
    if not faculty_obj:
        faculty_obj = Faculty.query.filter_by(user_id=session.get('user_id')).first()
    if not faculty_obj:
        flash('Faculty profile record not found.', 'danger')
        return redirect(url_for('faculty.dashboard'))

    assigned_subjects = Subject.query.filter_by(department_id=faculty_obj.department_id).all()
    return render_template('faculty/profile.html', faculty=faculty_obj, subjects=assigned_subjects)

@faculty_bp.route('/gps')
@login_required
@role_required('FACULTY', 'HOD')
def gps():
    from services.location_service import get_college_location
    loc = get_college_location()
    return render_template('common/college_gps.html', location=loc)
