from flask import Blueprint, render_template, session, redirect, url_for, flash, request, abort
from config import get_college_today
from database.models import (
    db, Faculty, Student, AttendanceSession, AttendanceRecord,
    Subject, Mark, Timetable, Department, Year, Section, AcademicYear, FacultySubjectAssignment
)
from middleware.rbac import login_required, role_required, check_department_access
from services.attendance_service import (
    record_daily_attendance, get_class_attendance_summary, get_student_subject_attendance,
    authorize_attendance_access, get_faculty_authorized_subjects,
    get_existing_attendance_session, get_session_stats, update_session_attendance,
    get_live_attendance_stats, get_attendance_audit_history,
    VALID_PERIODS, PERIOD_LABELS, is_sunday, parse_attendance_date
)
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
    if faculty_obj and not user_dept_id:
        user_dept_id = faculty_obj.department_id

    total_students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False, is_discontinued=False).count() if user_dept_id else Student.query.filter_by(is_deleted=False, is_discontinued=False).count()
    my_subjects = get_faculty_authorized_subjects(faculty_obj) if faculty_obj else []

    recent_sessions = AttendanceSession.query.filter_by(department_id=user_dept_id).order_by(AttendanceSession.created_at.desc()).limit(5).all() if user_dept_id else []
    live_att_stats = get_live_attendance_stats(dept_id=user_dept_id)

    return render_template(
        'faculty/dashboard.html',
        faculty=faculty_obj,
        total_students=total_students,
        subjects=my_subjects,
        recent_sessions=recent_sessions,
        live_att_stats=live_att_stats
    )

@faculty_bp.route('/attendance', methods=['GET', 'POST'])
@login_required
@role_required('FACULTY')
def attendance():
    faculty_id = session.get('faculty_id')
    faculty_obj = Faculty.query.get(faculty_id) if faculty_id else Faculty.query.filter_by(user_id=session.get('user_id')).first()
    if not faculty_obj:
        flash('Faculty profile not found.', 'danger')
        return redirect(url_for('faculty.dashboard'))

    assigned_dept_id = faculty_obj.department_id
    req_dept_id = request.args.get('department_id', type=int) or request.form.get('department_id', type=int)
    if req_dept_id and req_dept_id != assigned_dept_id:
        abort(403)
    dept_id = assigned_dept_id

    departments_list = Department.query.filter_by(id=assigned_dept_id).all()
    years_list = Year.query.order_by(Year.year_number.asc()).all()
    sections_list = Section.query.order_by(Section.section_name.asc()).all()
    academic_years = AcademicYear.query.order_by(AcademicYear.id.desc()).all()
    subjects_list = get_faculty_authorized_subjects(faculty_obj)

    default_year = years_list[1].id if len(years_list) > 1 else (years_list[0].id if years_list else 1)
    default_sec = sections_list[0].id if sections_list else 1
    default_sub = subjects_list[0].id if subjects_list else 1
    default_ay = next((ay.id for ay in academic_years if ay.is_current), academic_years[0].id if academic_years else None)

    year_id = request.args.get('year_id', type=int) or request.form.get('year_id', type=int) or default_year
    section_id = request.args.get('section_id', type=int) or request.form.get('section_id', type=int) or default_sec
    subject_id = request.args.get('subject_id', type=int) or request.form.get('subject_id', type=int) or default_sub
    period_number = request.args.get('period_number', type=int) or request.form.get('period_number', type=int) or 1
    academic_year_id = request.args.get('academic_year_id', type=int) or request.form.get('academic_year_id', type=int) or default_ay
    semester = request.args.get('semester', type=int) or request.form.get('semester', type=int)
    search_query = (request.args.get('search') or '').strip()

    today_local = get_college_today()
    date_str = request.args.get('date') or request.form.get('date') or today_local.strftime('%Y-%m-%d')

    # Strict authorization check for selected subject & class
    allowed, auth_err = authorize_attendance_access(
        session.get('role'), faculty_obj, dept_id,
        year_id=year_id, section_id=section_id, subject_id=subject_id
    )
    if not allowed:
        if request.method == 'POST':
            abort(403)
        flash(auth_err, 'danger')
        subject_id = default_sub

    if request.method == 'POST':
        action = request.form.get('action', 'save')
        reason = request.form.get('correction_reason', '').strip()
        records_dict = {}
        for key, val in request.form.items():
            if key.startswith('status_'):
                student_id = int(key.split('_')[1])
                records_dict[student_id] = val

        existing_sess = get_existing_attendance_session(
            date_str, dept_id, year_id, section_id, subject_id, period_number
        )
        if existing_sess and action == 'correct':
            _, changed_cnt, err = update_session_attendance(
                existing_sess.id,
                records_dict,
                updated_by_user_id=session.get('user_id'),
                reason=reason or 'Faculty attendance correction'
            )
            if err:
                flash(err, 'danger')
            else:
                flash(f'Attendance corrected ({changed_cnt} record(s) updated) for Period {period_number}.', 'success')
                return redirect(url_for(
                    'faculty.attendance',
                    department_id=dept_id, year_id=year_id, section_id=section_id,
                    subject_id=subject_id, date=date_str, period_number=period_number,
                    academic_year_id=academic_year_id, semester=semester or ''
                ))
        else:
            session_obj, err = record_daily_attendance(
                date_str, dept_id, year_id, section_id, subject_id, faculty_obj.id,
                records_dict, period_number=period_number,
                academic_year_id=academic_year_id, semester=semester
            )
            if err:
                flash(err, 'danger')
            else:
                stats = get_session_stats(session_obj)
                flash(
                    f"Attendance saved for Period {period_number} — Present: {stats['present']} ({stats['present_pct']}%), "
                    f"Absent: {stats['absent']} ({stats['absent_pct']}%).",
                    'success'
                )
                return redirect(url_for(
                    'faculty.attendance',
                    department_id=dept_id, year_id=year_id, section_id=section_id,
                    subject_id=subject_id, date=date_str, period_number=period_number,
                    academic_year_id=academic_year_id, semester=semester or ''
                ))

    students_query = Student.query.filter_by(
        department_id=dept_id, year_id=year_id, section_id=section_id,
        is_deleted=False, is_discontinued=False
    )
    if search_query:
        sq = f"%{search_query}%"
        students_query = students_query.filter(
            (Student.register_no.ilike(sq)) | (Student.name.ilike(sq))
        )
    students_list = students_query.order_by(Student.register_no.asc()).all()

    parsed_d, d_err = parse_attendance_date(date_str)
    sunday_warning = is_sunday(parsed_d) if not d_err else False

    existing_session = get_existing_attendance_session(
        date_str, dept_id, year_id, section_id, subject_id, period_number
    )
    saved_status_map = {}
    session_stats = None
    if existing_session:
        for r in AttendanceRecord.query.filter_by(session_id=existing_session.id).all():
            saved_status_map[r.student_id] = r.status
        session_stats = get_session_stats(existing_session)

    sel_sub_obj = Subject.query.get(subject_id)
    if not semester and sel_sub_obj:
        semester = sel_sub_obj.semester

    return render_template(
        'faculty/attendance.html',
        students=students_list,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        academic_years=academic_years,
        periods=VALID_PERIODS,
        period_labels=PERIOD_LABELS,
        sel_dept=dept_id,
        sel_year=year_id,
        sel_sec=section_id,
        sel_sub=subject_id,
        sel_period=period_number,
        sel_ay=academic_year_id,
        sel_sem=semester,
        date_str=date_str,
        now_date=date_str,
        sunday_warning=sunday_warning,
        existing_session=existing_session,
        saved_status_map=saved_status_map,
        session_stats=session_stats,
        search_query=search_query
    )

@faculty_bp.route('/attendance/history')
@login_required
@role_required('FACULTY')
def attendance_history():
    faculty_id = session.get('faculty_id')
    faculty_obj = Faculty.query.get(faculty_id) if faculty_id else Faculty.query.filter_by(user_id=session.get('user_id')).first()
    user_dept_id = faculty_obj.department_id if faculty_obj else session.get('department_id')

    filter_date = request.args.get('date') or ''
    filter_period = request.args.get('period_number', type=int)
    filter_sub = request.args.get('subject_id', type=int)

    sess_query = AttendanceSession.query
    if user_dept_id:
        sess_query = sess_query.filter_by(department_id=user_dept_id)
    if filter_date:
        parsed_d, err = parse_attendance_date(filter_date)
        if not err:
            sess_query = sess_query.filter_by(date=parsed_d)
    if filter_period in VALID_PERIODS:
        sess_query = sess_query.filter_by(period_number=filter_period)
    if filter_sub:
        sess_query = sess_query.filter_by(subject_id=filter_sub)

    sessions = sess_query.order_by(AttendanceSession.date.desc(), AttendanceSession.period_number.desc()).all()

    history_data = []
    for s in sessions:
        total_rec = len(s.records)
        pres_count = sum(1 for r in s.records if r.status in ['PRESENT', 'OD'])
        abs_count = total_rec - pres_count
        pct = round((pres_count / total_rec) * 100, 2) if total_rec > 0 else 100.0

        history_data.append({
            'id': s.id,
            'date': s.date,
            'period_number': s.period_number or 1,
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

    departments_list = Department.query.filter_by(id=user_dept_id).all() if user_dept_id else Department.query.all()
    years_list = Year.query.order_by(Year.year_number.asc()).all()
    sections_list = Section.query.order_by(Section.section_name.asc()).all()
    subjects_list = get_faculty_authorized_subjects(faculty_obj) if faculty_obj else Subject.query.all()
    audit_history = get_attendance_audit_history(dept_id=user_dept_id, limit=25)

    return render_template(
        'faculty/attendance_history.html',
        sessions=history_data,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        periods=VALID_PERIODS,
        audit_history=audit_history,
        filter_date=filter_date,
        filter_period=filter_period,
        filter_sub=filter_sub,
        default_date=get_college_today().strftime('%Y-%m-%d')
    )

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

@faculty_bp.route('/students/bulk-delete', methods=['POST'])
@login_required
@role_required('FACULTY')
def bulk_delete_students():
    from services.student_service import soft_delete_student
    faculty_obj = Faculty.query.filter_by(user_id=session.get('user_id')).first()
    if not faculty_obj:
        flash('Faculty profile not found.', 'danger')
        return redirect(url_for('faculty.students'))
    assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty_obj.id).all()
    allowed_classes = {(a.department_id, a.year_id, a.section_id) for a in assignments}
    raw_ids = request.form.getlist('student_ids')
    if not raw_ids:
        raw_str = request.form.get('student_ids_csv', '')
        raw_ids = [x.strip() for x in raw_str.split(',') if x.strip()]
    deleted_count = 0
    for sid in raw_ids:
        try:
            st = db.session.get(Student, int(sid))
            if st and (st.department_id, st.year_id, st.section_id) in allowed_classes:
                soft_delete_student(st.id)
                deleted_count += 1
        except (ValueError, TypeError):
            continue
    if deleted_count:
        flash(f'{deleted_count} assigned student(s) moved to Trash.', 'info')
    else:
        flash('No authorized students selected for deletion.', 'warning')
    return redirect(url_for('faculty.students'))


@faculty_bp.route('/students')
@login_required
@role_required('FACULTY')
def students():
    faculty_id = session.get('faculty_id')
    faculty_obj = Faculty.query.get(faculty_id) if faculty_id else Faculty.query.filter_by(user_id=session.get('user_id')).first()
    students_list = []
    years_list = []
    sections_list = []
    if faculty_obj:
        assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty_obj.id).all()
        classes = {(row.year_id, row.section_id) for row in assignments}
        if not classes and faculty_obj.advisor_year_id and faculty_obj.advisor_section_id:
            classes.add((faculty_obj.advisor_year_id, faculty_obj.advisor_section_id))
        for year_id, section_id in classes:
            students_list.extend(Student.query.filter_by(
                department_id=faculty_obj.department_id, year_id=year_id,
                section_id=section_id, is_deleted=False
            ).all())
        students_list = list({student.id: student for student in students_list}.values())
        years_list = Year.query.filter(Year.id.in_({item[0] for item in classes})).all() if classes else []
        sections_list = Section.query.filter(Section.id.in_({item[1] for item in classes})).all() if classes else []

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

@faculty_bp.route('/profile', methods=['GET', 'POST'])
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

    if request.method == 'POST':
        from services.faculty_service import update_faculty
        allowed_fields = ['name', 'dob', 'gender', 'blood_group', 'qualification', 'experience', 'email', 'mobile', 'address']
        data = {k: request.form.get(k) for k in allowed_fields if k in request.form}
        success, msg = update_faculty(faculty_obj.id, data)
        flash(msg, 'success' if success else 'danger')
        return redirect(url_for('faculty.profile'))

    assigned_subjects = Subject.query.filter_by(department_id=faculty_obj.department_id).all()
    return render_template('faculty/profile.html', faculty=faculty_obj, subjects=assigned_subjects)

@faculty_bp.route('/gps')
@login_required
@role_required('FACULTY', 'HOD')
def gps():
    from services.location_service import get_college_location
    loc = get_college_location()
    return render_template('common/college_gps.html', location=loc)
