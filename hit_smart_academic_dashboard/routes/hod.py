from flask import Blueprint, render_template, session, flash, redirect, url_for, request
from database.models import db, Department, Faculty, Student, Year, Section, Timetable, LeaveRequest, AttendanceRecord, User
from middleware.rbac import login_required, role_required, check_department_access
from services.student_service import get_filtered_students, create_student, update_student, mark_student_discontinued, soft_delete_student
from services.attendance_service import get_student_overall_attendance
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

        # Attendance calculation: (present_classes / total_conducted_classes) * 100
        records = AttendanceRecord.query.filter_by(student_id=s.id).all()
        total_conducted = len(records)
        if total_conducted > 0:
            present_count = sum(1 for r in records if r.status in ['PRESENT', 'OD'])
            pct = (present_count / total_conducted) * 100.0
            valid_att_percentages.append(pct)
            if pct < 75.0:
                low_att_count += 1

    avg_attendance = round(sum(valid_att_percentages) / len(valid_att_percentages), 1) if valid_att_percentages else 0.0
    avg_cgpa = round(sum(valid_cgpas) / len(valid_cgpas), 2) if valid_cgpas else 0.00

    birthdays = get_upcoming_birthdays(dept_id=user_dept_id)

    # Leave requests for this department
    leave_requests = LeaveRequest.query.join(Student).filter(Student.department_id == user_dept_id).order_by(LeaveRequest.created_at.desc()).limit(10).all()

    from services.announcement_service import get_visible_announcements
    announcements = get_visible_announcements('HOD', user_dept_id, limit=8)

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
        announcements=announcements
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

@hod_bp.route('/profile')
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

    dept = hod_obj.department
    student_count = Student.query.filter_by(department_id=dept.id, is_deleted=False, is_discontinued=False).count() if dept else 0
    faculty_count = Faculty.query.filter_by(department_id=dept.id, is_active=True).count() if dept else 0

    return render_template('hod/profile.html', hod=hod_obj, department=dept, student_count=student_count, faculty_count=faculty_count)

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

