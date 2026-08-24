from flask import Blueprint, render_template, session, flash, redirect, url_for, request
from database.models import db, Department, Faculty, Student, Year, Section, Timetable, LeaveRequest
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
    user_dept_id = session.get('department_id')
    if not user_dept_id:
        flash('HOD Department profile not linked.', 'danger')
        return redirect(url_for('auth.landing'))

    dept = Department.query.get(user_dept_id)
    students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False).all()
    active_students = [s for s in students if not s.is_discontinued]
    faculty_members = Faculty.query.filter_by(department_id=user_dept_id, is_active=True).all()
    birthdays = get_upcoming_birthdays(dept_id=user_dept_id)

    # Department Stats Calculation
    total_stud_count = len(active_students)
    avg_cgpa = round(sum(s.cgpa for s in active_students) / total_stud_count, 2) if total_stud_count > 0 else 0.0

    att_sum = 0.0
    low_att_count = 0
    for s in active_students:
        att = get_student_overall_attendance(s.id)
        att_sum += att['percentage']
        if att['percentage'] < 75.0:
            low_att_count += 1

    avg_attendance = round(att_sum / total_stud_count, 2) if total_stud_count > 0 else 100.0
    high_cgpa_count = sum(1 for s in active_students if s.cgpa >= 8.5)

    # Leave requests for this department
    leave_requests = LeaveRequest.query.join(Student).filter(Student.department_id == user_dept_id).order_by(LeaveRequest.created_at.desc()).limit(10).all()

    return render_template(
        'hod/dashboard.html',
        department=dept,
        students=students,
        total_students=total_stud_count,
        total_faculty=len(faculty_members),
        faculty_members=faculty_members,
        avg_attendance=avg_attendance,
        avg_cgpa=avg_cgpa,
        low_att_count=low_att_count,
        high_cgpa_count=high_cgpa_count,
        leave_requests=leave_requests,
        birthdays=birthdays
    )

@hod_bp.route('/students', methods=['GET', 'POST'])
@login_required
@role_required('HOD')
def students():
    user_dept_id = session.get('department_id')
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

    students_list = get_filtered_students(dept_id=user_dept_id, include_deleted=False)
    dept = Department.query.get(user_dept_id)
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

