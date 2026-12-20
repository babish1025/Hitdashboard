from flask import Blueprint, render_template, session, flash, redirect, url_for, request, abort
from config import get_college_today
from database.models import (
    db, Department, Faculty, Student, Year, Section, Subject,
    Timetable, LeaveRequest, AttendanceSession, AttendanceRecord, User
)
from middleware.rbac import login_required, role_required, check_department_access
from services.student_service import get_filtered_students, create_student, update_student, mark_student_discontinued, soft_delete_student
from services.attendance_service import (
    get_student_overall_attendance, get_live_attendance_stats,
    get_attendance_audit_history, update_session_attendance,
    get_session_stats, authorize_attendance_access,
    VALID_PERIODS, PERIOD_LABELS, parse_attendance_date, is_sunday
)
from services.birthday_service import get_upcoming_birthdays
from services.location_service import get_college_location
from middleware.audit import log_action

hod_bp = Blueprint('hod', __name__, url_prefix='/hod')

@hod_bp.route('/dashboard')
@login_required
@role_required('HOD')
def dashboard():
    user_id = session.get('user_id')
    user = User.query.get(user_id) if user_id else None
    hod_faculty = user.faculty_profile if user else None
    dept = hod_faculty.department if hod_faculty else None

    if not dept:
        dept_id = session.get('department_id')
        dept = Department.query.get(dept_id) if dept_id else None

    if not dept:
        flash('HOD Department profile not linked.', 'danger')
        return redirect(url_for('auth.landing'))

    user_dept_id = dept.id

    # 1. Total Students: Active, non-deleted, non-discontinued students in HOD's department
    active_students = Student.query.filter_by(
        department_id=user_dept_id,
        is_deleted=False,
        is_discontinued=False
    ).all()
    total_stud_count = len(active_students)

    # 2. Department Faculty: Active academic staff in HOD's department (counted once)
    faculty_members = Faculty.query.filter_by(
        department_id=user_dept_id,
        is_active=True
    ).all()
    total_faculty_count = len(faculty_members)

    # 3. Attendance stats & 4. CGPA stats
    valid_att_percentages = []
    low_att_count = 0
    valid_cgpas = []
    high_cgpa_count = 0

    for s in active_students:
        # CGPA calculation (convert safely, ignore invalid, 0.0 <= CGPA <= 10.0, threshold >= 8.5)
        if s.cgpa is not None:
            try:
                cgpa_val = float(s.cgpa)
                if 0.0 <= cgpa_val <= 10.0:
                    valid_cgpas.append(cgpa_val)
                    if cgpa_val >= 8.5:
                        high_cgpa_count += 1
            except (ValueError, TypeError):
                pass

        # Attendance calculation excluding Sundays
        att_info = get_student_overall_attendance(s.id)
        if att_info['total'] > 0:
            pct = att_info['percentage']
            valid_att_percentages.append(pct)
            if pct < 75.0:
                low_att_count += 1

    avg_attendance = round(sum(valid_att_percentages) / len(valid_att_percentages), 1) if valid_att_percentages else 0.0
    avg_cgpa = round(sum(valid_cgpas) / len(valid_cgpas), 2) if valid_cgpas else 0.00

    birthdays = get_upcoming_birthdays(dept_id=user_dept_id)
    live_att_stats = get_live_attendance_stats(dept_id=user_dept_id)

    # Leave requests for this department
    leave_requests = LeaveRequest.query.join(Student).filter(Student.department_id == user_dept_id).order_by(LeaveRequest.created_at.desc()).limit(10).all()

    return render_template(
        'hod/dashboard.html',
        department=dept,
        students=active_students,
        total_students=total_stud_count,
        total_faculty=total_faculty_count,
        faculty_members=faculty_members,
        avg_attendance=avg_attendance,
        avg_cgpa=avg_cgpa,
        low_att_count=low_att_count,
        high_cgpa_count=high_cgpa_count,
        leave_requests=leave_requests,
        birthdays=birthdays,
        live_att_stats=live_att_stats
    )

@hod_bp.route('/students', methods=['GET', 'POST'])
@login_required
@role_required('HOD')
def students():
    user_id = session.get('user_id')
    user = User.query.get(user_id) if user_id else None
    hod_faculty = user.faculty_profile if user else None
    dept = hod_faculty.department if hod_faculty else None

    if not dept:
        dept_id = session.get('department_id')
        dept = Department.query.get(dept_id) if dept_id else None

    if not dept:
        flash('HOD Department profile not linked.', 'danger')
        return redirect(url_for('auth.landing'))

    user_dept_id = dept.id

    if request.method == 'POST':
        action = request.form.get('action')
        data = request.form.to_dict()
        data['department_id'] = user_dept_id # Enforce HOD department
        
        if action == 'edit':
            student_id = request.form.get('student_id')
            update_student(student_id, data)
            flash('Student updated successfully.', 'success')
        else:
            student, err = create_student(data)
            if err:
                flash(err, 'danger')
            else:
                flash(f'Student {student.register_no} added successfully.', 'success')

    filter_type = request.args.get('filter_type', 'all')
    attendance_param = request.args.get('attendance')
    if attendance_param in ['below-75', 'low', 'low_attendance', 'below_75'] or filter_type in ['low_attn', 'low_attendance', 'below-75']:
        filter_type = 'low_attn'
    elif filter_type in ['high_cgpa', 'distinction']:
        filter_type = 'high_cgpa'

    sort_by = request.args.get('sort_by')
    search_query = request.args.get('search')
    year_id = request.args.get('year_id')
    section_id = request.args.get('section_id')

    students_list = get_filtered_students(
        dept_id=user_dept_id,
        year_id=year_id,
        section_id=section_id,
        filter_type=filter_type,
        search_query=search_query,
        sort_by=sort_by,
        include_deleted=False
    )
    years_list = Year.query.all()
    sections_list = Section.query.all()

    # Precalculate attendance stats
    student_cards = []
    for s in students_list:
        att = get_student_overall_attendance(s.id)
        dist = s.addresses[0].district if s.addresses else (s.native_place or 'Coimbatore')
        st = s.addresses[0].state if s.addresses else 'Tamil Nadu'
        student_cards.append({
            'student': s,
            'attendance': att,
            'district': dist,
            'state': st
        })

    return render_template(
        'hod/students.html',
        students=students_list,
        students_data=student_cards,
        department=dept,
        years=years_list,
        sections=sections_list
    )

@hod_bp.route('/faculty')
@login_required
@role_required('HOD')
def faculty():
    user_dept_id = session.get('department_id')
    dept = Department.query.get(user_dept_id)
    faculty_members = Faculty.query.filter_by(department_id=user_dept_id).order_by(Faculty.name.asc()).all()
    return render_template('hod/faculty.html', department=dept, faculty_members=faculty_members)

@hod_bp.route('/profile', methods=['GET', 'POST'])
@login_required
@role_required('HOD')
def profile():
    faculty_id = session.get('faculty_id')
    hod_obj = Faculty.query.get(faculty_id) if faculty_id else None
    if not hod_obj:
        hod_obj = Faculty.query.filter_by(user_id=session.get('user_id')).first()
    if not hod_obj:
        flash('HOD profile record not found.', 'danger')
        return redirect(url_for('hod.dashboard'))

    if request.method == 'POST':
        from services.faculty_service import update_faculty
        allowed_fields = ['name', 'dob', 'gender', 'blood_group', 'qualification', 'experience', 'email', 'mobile', 'address']
        data = {k: request.form.get(k) for k in allowed_fields if k in request.form}
        success, msg = update_faculty(hod_obj.id, data)
        flash(msg, 'success' if success else 'danger')
        return redirect(url_for('hod.profile'))

    dept = hod_obj.department
    student_count = Student.query.filter_by(department_id=dept.id, is_deleted=False, is_discontinued=False).count() if dept else 0
    faculty_count = Faculty.query.filter_by(department_id=dept.id, is_active=True).count() if dept else 0
    return render_template('hod/profile.html', hod=hod_obj, department=dept, student_count=student_count, faculty_count=faculty_count)


@hod_bp.route('/attendance', methods=['GET', 'POST'])
@login_required
@role_required('HOD')
def attendance():
    """HOD Department-Isolated Attendance Monitoring, 7-Period Inspection & Correction."""
    user_id = session.get('user_id')
    user = User.query.get(user_id) if user_id else None
    hod_faculty = user.faculty_profile if user else None
    dept = hod_faculty.department if hod_faculty else Department.query.get(session.get('department_id'))

    if not dept:
        flash('HOD Department profile not linked.', 'danger')
        return redirect(url_for('auth.landing'))

    req_dept_id = request.args.get('department_id', type=int) or request.form.get('department_id', type=int)
    if req_dept_id and req_dept_id != dept.id:
        abort(403)

    dept_id = dept.id
    today_str = get_college_today().strftime('%Y-%m-%d')
    sel_date = request.args.get('date') or request.form.get('date') or today_str
    sel_year = request.args.get('year_id', type=int)
    sel_sec = request.args.get('section_id', type=int)
    sel_sub = request.args.get('subject_id', type=int)
    sel_period = request.args.get('period_number', type=int)
    search_query = (request.args.get('search') or '').strip()

    if request.method == 'POST':
        session_id = request.form.get('session_id', type=int)
        reason = request.form.get('correction_reason', '').strip()
        sess_obj = AttendanceSession.query.get(session_id) if session_id else None
        if not sess_obj or sess_obj.department_id != dept_id:
            abort(403)

        allowed, auth_err = authorize_attendance_access(
            'HOD', hod_faculty, sess_obj.department_id,
            year_id=sess_obj.year_id, section_id=sess_obj.section_id, subject_id=sess_obj.subject_id
        )
        if not allowed:
            abort(403)

        records_dict = {}
        for key, val in request.form.items():
            if key.startswith('status_'):
                records_dict[int(key.split('_')[1])] = val

        _, changed_cnt, err = update_session_attendance(
            sess_obj.id, records_dict, updated_by_user_id=user_id, reason=reason
        )
        if err:
            flash(err, 'danger')
        else:
            flash(f'Department attendance updated ({changed_cnt} correction(s) logged).', 'success')
        return redirect(url_for(
            'hod.attendance',
            date=sess_obj.date.strftime('%Y-%m-%d'),
            year_id=sess_obj.year_id,
            section_id=sess_obj.section_id,
            subject_id=sess_obj.subject_id,
            period_number=sess_obj.period_number
        ))

    live_stats = get_live_attendance_stats(
        target_date=sel_date, dept_id=dept_id,
        year_id=sel_year, section_id=sel_sec, period_number=sel_period
    )

    parsed_d, d_err = parse_attendance_date(sel_date)
    sessions_query = AttendanceSession.query.filter_by(department_id=dept_id)
    if not d_err:
        sessions_query = sessions_query.filter_by(date=parsed_d)
    if sel_year:
        sessions_query = sessions_query.filter_by(year_id=sel_year)
    if sel_sec:
        sessions_query = sessions_query.filter_by(section_id=sel_sec)
    if sel_sub:
        sessions_query = sessions_query.filter_by(subject_id=sel_sub)
    if sel_period in VALID_PERIODS:
        sessions_query = sessions_query.filter_by(period_number=sel_period)

    matched_sessions = sessions_query.order_by(AttendanceSession.period_number.asc(), AttendanceSession.id.asc()).all()
    inspect_session = matched_sessions[0] if matched_sessions else None
    inspect_records = []
    inspect_stats = None
    if inspect_session:
        inspect_stats = get_session_stats(inspect_session)
        rec_query = (
            db.session.query(AttendanceRecord, Student)
            .join(Student, AttendanceRecord.student_id == Student.id)
            .filter(AttendanceRecord.session_id == inspect_session.id)
        )
        if search_query:
            sq = f"%{search_query}%"
            rec_query = rec_query.filter((Student.register_no.ilike(sq)) | (Student.name.ilike(sq)))
        inspect_records = rec_query.order_by(Student.register_no.asc()).all()

    years_list = Year.query.order_by(Year.year_number.asc()).all()
    sections_list = Section.query.order_by(Section.section_name.asc()).all()
    subjects_list = Subject.query.filter_by(department_id=dept_id).order_by(Subject.code.asc()).all()
    audit_history = get_attendance_audit_history(dept_id=dept_id, limit=25)

    return render_template(
        'hod/attendance.html',
        department=dept,
        live_stats=live_stats,
        matched_sessions=matched_sessions,
        inspect_session=inspect_session,
        inspect_records=inspect_records,
        inspect_stats=inspect_stats,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        periods=VALID_PERIODS,
        period_labels=PERIOD_LABELS,
        sel_date=sel_date,
        sel_year=sel_year,
        sel_sec=sel_sec,
        sel_sub=sel_sub,
        sel_period=sel_period,
        search_query=search_query,
        audit_history=audit_history
    )

@hod_bp.route('/gps')
@login_required
@role_required('HOD')
def gps():
    loc = get_college_location()
    return render_template('common/college_gps.html', location=loc)

@hod_bp.route('/students/discontinue/<int:student_id>', methods=['POST'])
@login_required
@role_required('HOD')
def discontinue_student(student_id):
    student = Student.query.get(student_id)
    if student and str(student.department_id) == str(session.get('department_id')):
        reason = request.form.get('discontinued_reason', 'Discontinued Studies')
        disc_date = request.form.get('discontinued_date')
        mark_student_discontinued(student_id, disc_date, reason)
        flash('Student marked as Discontinued.', 'warning')
    return redirect(url_for('hod.students'))


@hod_bp.route('/students/bulk-delete', methods=['POST'])
@login_required
@role_required('HOD')
def bulk_delete_students():
    from services.student_service import soft_delete_student
    dept_id = session.get('department_id')
    raw_ids = request.form.getlist('student_ids')
    if not raw_ids:
        raw_str = request.form.get('student_ids_csv', '')
        raw_ids = [x.strip() for x in raw_str.split(',') if x.strip()]
    deleted_count = 0
    for sid in raw_ids:
        try:
            st = db.session.get(Student, int(sid))
            if st and str(st.department_id) == str(dept_id):
                soft_delete_student(st.id)
                deleted_count += 1
        except (ValueError, TypeError):
            continue
    if deleted_count:
        flash(f'{deleted_count} department student(s) moved to Trash.', 'info')
    else:
        flash('No authorized students selected for deletion.', 'warning')
    return redirect(url_for('hod.students'))

@hod_bp.route('/timetable')
@login_required
@role_required('HOD')
def timetable():
    user_dept_id = session.get('department_id')
    dept = Department.query.get(user_dept_id)
    timetables_list = Timetable.query.filter_by(department_id=user_dept_id).all()
    return render_template('hod/timetable.html', department=dept, timetables=timetables_list)

@hod_bp.route('/leave-action/<int:leave_id>', methods=['POST'])
@login_required
@role_required('HOD')
def leave_action(leave_id):
    user_dept_id = session.get('department_id')
    leave = LeaveRequest.query.get(leave_id)
    if leave and str(leave.student.department_id) == str(user_dept_id):
        action = request.form.get('action') # APPROVE / REJECT
        leave.status = 'APPROVED' if action == 'APPROVE' else 'REJECTED'
        leave.remarks = request.form.get('remarks', '')
        leave.approved_by_id = session.get('user_id')
        db.session.commit()
        log_action('HOD_LEAVE_ACTION', f"HOD {action} leave #{leave.id} for student {leave.student.register_no}")
        flash(f"Leave request #{leave.id} {leave.status.lower()} successfully.", 'info')
    return redirect(url_for('hod.dashboard'))
