import os
import io
from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file, current_app, Response, session
from database.models import db, Department, Faculty, Student, Year, Section, Subject, Timetable, AuditLog, Role, User, CollegeLocation, SemesterResult
from middleware.rbac import login_required, role_required
from services.student_service import (
    create_student, update_student, soft_delete_student, restore_student,
    permanently_delete_student, get_filtered_students, mark_student_discontinued, reactivate_student,
    upload_student_photo, delete_student_photo, export_students_csv, get_student_full_profile_details
)
from services.marks_service import get_student_marks_comprehensive

from services.faculty_service import (
    create_faculty, update_faculty, toggle_faculty, delete_faculty, assign_hod, revoke_hod,
    reset_faculty_password, upload_faculty_photo, delete_faculty_photo, get_filtered_faculty
)
from services.location_service import get_college_location, update_college_location
from services.attendance_service import get_student_overall_attendance
from services.import_service import process_student_import_file, commit_student_import
from services.birthday_service import get_upcoming_birthdays
from middleware.audit import log_action

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')

@admin_bp.route('/dashboard')
@login_required
@role_required('ADMIN')
def dashboard():
    all_students = Student.query.filter_by(is_deleted=False, is_discontinued=False).all()
    total_students = len(all_students)
    discontinued_count = Student.query.filter_by(is_discontinued=True).count()
    total_faculty = Faculty.query.count()
    total_depts = Department.query.filter_by(is_active=True).count()
    total_hods = Faculty.query.filter_by(is_hod=True).count()
    active_users = User.query.filter_by(is_active=True).count()

    # Calculate low attendance count (< 75%)
    low_attendance_count = 0
    for s in all_students:
        att = get_student_overall_attendance(s.id)
        if att['percentage'] < 75.0:
            low_attendance_count += 1

    birthdays = get_upcoming_birthdays()
    recent_logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(15).all()
    departments = Department.query.all()

    return render_template(
        'admin/dashboard.html',
        total_students=total_students,
        discontinued_count=discontinued_count,
        total_faculty=total_faculty,
        total_depts=total_depts,
        total_hods=total_hods,
        low_attendance_count=low_attendance_count,
        active_users=active_users,
        birthdays=birthdays,
        recent_logs=recent_logs,
        departments=departments
    )

@admin_bp.route('/departments', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def departments():
    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        name = request.form.get('name', '').strip()
        desc = request.form.get('description', '').strip()
        if code and name:
            existing = Department.query.filter_by(code=code).first()
            if existing:
                flash(f'Department code {code} already exists.', 'danger')
            else:
                dept = Department(code=code, name=name, description=desc)
                db.session.add(dept)
                db.session.commit()
                log_action('CREATE_DEPARTMENT', f"Created department {code} - {name}")
                flash(f'Department {code} created successfully.', 'success')

    departments_list = Department.query.all()
    faculty_list = Faculty.query.all()
    return render_template('admin/departments.html', departments=departments_list, faculty_list=faculty_list)

@admin_bp.route('/department/edit/<int:dept_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_department(dept_id):
    dept = Department.query.get(dept_id)
    if dept:
        dept.name = request.form.get('name', dept.name).strip()
        dept.description = request.form.get('description', dept.description).strip()
        db.session.commit()
        log_action('UPDATE_DEPARTMENT', f"Updated department {dept.code}")
        flash(f'Department {dept.code} updated.', 'success')
    return redirect(url_for('admin.departments'))

@admin_bp.route('/department/toggle/<int:dept_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def toggle_department(dept_id):
    dept = Department.query.get(dept_id)
    if dept:
        dept.is_active = not dept.is_active
        db.session.commit()
        status_str = "Reactivated" if dept.is_active else "Deactivated"
        log_action('TOGGLE_DEPARTMENT', f"{status_str} department {dept.code}")
        flash(f'Department {dept.code} {status_str}.', 'info')
    return redirect(url_for('admin.departments'))

@admin_bp.route('/department/delete/<int:dept_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def delete_department(dept_id):
    dept = Department.query.get(dept_id)
    if dept:
        code = dept.code
        # Safety check: if students or faculty exist, deactivate rather than delete
        if len(dept.students) > 0 or len(dept.faculty_members) > 0:
            dept.is_active = False
            db.session.commit()
            log_action('DEACTIVATE_DEPARTMENT', f"Deactivated department {code} due to existing records")
            flash(f'Department {code} has enrolled students/faculty, so it was deactivated instead of deleted.', 'warning')
        else:
            db.session.delete(dept)
            db.session.commit()
            log_action('DELETE_DEPARTMENT', f"Deleted department {code}")
            flash(f'Department {code} deleted successfully.', 'success')
    return redirect(url_for('admin.departments'))

@admin_bp.route('/hods')
@login_required
@role_required('ADMIN')
def hods():
    hod_members = Faculty.query.filter_by(is_hod=True).all()
    departments_list = Department.query.all()
    faculty_list = Faculty.query.all()
    return render_template('admin/hods.html', hod_members=hod_members, departments=departments_list, faculty_list=faculty_list)

@admin_bp.route('/assign-hod/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def set_hod(faculty_id):
    success, msg = assign_hod(faculty_id)
    flash(msg, 'success' if success else 'danger')
    return redirect(url_for('admin.hods'))

@admin_bp.route('/revoke-hod/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def remove_hod(faculty_id):
    success, msg = revoke_hod(faculty_id)
    flash(msg, 'info')
    return redirect(url_for('admin.hods'))

@admin_bp.route('/hod/<int:faculty_id>')
@login_required
@role_required('ADMIN')
def hod_profile(faculty_id):
    hod_obj = Faculty.query.get(faculty_id)
    if not hod_obj:
        flash('HOD record not found.', 'danger')
        return redirect(url_for('admin.hods'))

    # Calculate department stats
    dept = hod_obj.department
    student_count = Student.query.filter_by(department_id=dept.id, is_deleted=False, is_discontinued=False).count() if dept else 0
    faculty_count = Faculty.query.filter_by(department_id=dept.id, is_active=True).count() if dept else 0

    return render_template(
        'admin/hod_profile.html',
        hod=hod_obj,
        department=dept,
        student_count=student_count,
        faculty_count=faculty_count
    )

@admin_bp.route('/faculty', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def faculty():
    if request.method == 'POST':
        data = request.form.to_dict()
        fac, err = create_faculty(data)
        if err:
            flash(err, 'danger')
        else:
            flash(f'Faculty account {fac.faculty_id_code} created successfully.', 'success')

    dept_id = request.args.get('dept_id')
    search_query = request.args.get('search')
    is_active_only = request.args.get('active_only') == 'true'

    faculty_members = get_filtered_faculty(dept_id=dept_id, search_query=search_query, is_active_only=is_active_only)
    departments_list = Department.query.all()
    years_list = Year.query.all()
    sections_list = Section.query.all()

    return render_template(
        'admin/faculty.html',
        faculty_members=faculty_members,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        sel_dept=dept_id,
        search_query=search_query
    )

@admin_bp.route('/faculty/<int:faculty_id>')
@login_required
@role_required('ADMIN')
def faculty_profile(faculty_id):
    faculty_obj = Faculty.query.get(faculty_id)
    if not faculty_obj:
        flash('Faculty member not found.', 'danger')
        return redirect(url_for('admin.faculty'))

    assigned_subjects = Subject.query.filter_by(department_id=faculty_obj.department_id).all()
    return render_template('admin/faculty_profile.html', faculty=faculty_obj, subjects=assigned_subjects)

@admin_bp.route('/faculty/edit/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_faculty_by_id(faculty_id):
    success, msg = update_faculty(faculty_id, request.form.to_dict())
    flash(msg, 'success' if success else 'danger')
    return redirect(request.referrer or url_for('admin.faculty'))

@admin_bp.route('/faculty/toggle/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def toggle_faculty_by_id(faculty_id):
    success, msg = toggle_faculty(faculty_id)
    flash(msg, 'info' if success else 'danger')
    return redirect(url_for('admin.faculty'))

@admin_bp.route('/faculty/delete/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def delete_faculty_by_id(faculty_id):
    success, msg = delete_faculty(faculty_id)
    flash(msg, 'warning' if success else 'danger')
    return redirect(url_for('admin.faculty'))

@admin_bp.route('/faculty/reset-password/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def reset_faculty_pass(faculty_id):
    success, msg = reset_faculty_password(faculty_id)
    flash(msg, 'info')
    return redirect(request.referrer or url_for('admin.faculty'))

@admin_bp.route('/students', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def students():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'edit':
            student_id = request.form.get('student_id')
            update_student(student_id, request.form.to_dict())
            flash('Student updated successfully.', 'success')
        else:
            data = request.form.to_dict()
            student, err = create_student(data)
            if err:
                flash(err, 'danger')
            else:
                flash(f'Student {student.register_no} added successfully.', 'success')

    dept_id = request.args.get('dept_id')
    year_id = request.args.get('year_id')
    section_id = request.args.get('section_id')
    gender = request.args.get('gender')
    district = request.args.get('district')
    state = request.args.get('state')
    quota = request.args.get('quota')
    student_type = request.args.get('student_type')
    filter_type = request.args.get('filter_type', 'all')
    attendance_param = request.args.get('attendance')
    if attendance_param in ['below-75', 'low', 'low_attendance', 'below_75'] or filter_type in ['low_attn', 'low_attendance', 'below-75']:
        filter_type = 'low_attn'
    search_query = request.args.get('search')
    sort_by = request.args.get('sort_by')
    show_deleted = request.args.get('show_deleted') == 'true'

    # Filter students
    students_list = get_filtered_students(
        dept_id=dept_id, year_id=year_id, section_id=section_id,
        gender=gender, district=district, state=state, quota=quota,
        student_type=student_type, filter_type=filter_type,
        search_query=search_query, sort_by=sort_by,
        include_deleted=show_deleted
    )

    total_count = Student.query.filter_by(is_deleted=False).count()

    # Precalculate attendance stats for each student in list
    student_cards_data = []
    for s in students_list:
        att = get_student_overall_attendance(s.id)
        dist = s.addresses[0].district if s.addresses else (s.native_place or 'Coimbatore')
        st = s.addresses[0].state if s.addresses else 'Tamil Nadu'
        student_cards_data.append({
            'student': s,
            'attendance': att,
            'district': dist,
            'state': st
        })

    departments_list = Department.query.all()
    years_list = Year.query.all()
    sections_list = Section.query.all()

    return render_template(
        'admin/students.html',
        students_data=student_cards_data,
        students=students_list,
        total_count=total_count,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        show_deleted=show_deleted,
        filter_type=filter_type,
        search_query=search_query,
        sort_by=sort_by,
        sel_dept=dept_id,
        sel_year=year_id,
        sel_sec=section_id,
        sel_gender=gender,
        sel_quota=quota
    )

@admin_bp.route('/students/export')
@login_required
@role_required('ADMIN')
def export_students():
    dept_id = request.args.get('dept_id')
    filter_type = request.args.get('filter_type')
    search_query = request.args.get('search')
    students_list = get_filtered_students(dept_id=dept_id, filter_type=filter_type, search_query=search_query)
    csv_data = export_students_csv(students_list)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=hit_students_export.csv"}
    )

@admin_bp.route('/students/discontinue/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def discontinue_student(student_id):
    disc_date = request.form.get('discontinued_date')
    reason = request.form.get('discontinued_reason', 'Discontinued Studies')
    mark_student_discontinued(student_id, disc_date, reason)
    flash('Student marked as Discontinued. Historical records preserved.', 'warning')
    return redirect(url_for('admin.students'))

@admin_bp.route('/students/reactivate/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def reactivate_student_by_id(student_id):
    reactivate_student(student_id)
    flash('Discontinued student reactivated successfully.', 'success')
    return redirect(url_for('admin.students'))

@admin_bp.route('/students/soft-delete/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def delete_student_soft(student_id):
    soft_delete_student(student_id)
    flash('Student moved to Trash (Soft Deleted).', 'info')
    return redirect(url_for('admin.students'))

@admin_bp.route('/students/restore/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def restore_student_by_id(student_id):
    restore_student(student_id)
    flash('Student record restored successfully.', 'success')
    return redirect(url_for('admin.students', show_deleted='true'))

@admin_bp.route('/students/perm-delete/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def delete_student_perm(student_id):
    permanently_delete_student(student_id)
    flash('Student permanently deleted from database.', 'danger')
    return redirect(url_for('admin.students', show_deleted='true'))

@admin_bp.route('/profiles', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def profiles():
    """Dedicated Profile Management center for Student, Faculty, and HOD profiles."""
    if request.method == 'POST':
        action = request.form.get('action', 'photo')
        target_type = request.form.get('target_type') # student or faculty
        target_id = request.form.get('target_id')

        if action == 'remove_photo':
            if target_type == 'student':
                delete_student_photo(target_id)
            elif target_type == 'faculty':
                delete_faculty_photo(target_id)
            flash('Profile photo removed. Default avatar restored.', 'info')
        elif action == 'edit_info':
            if target_type == 'student':
                update_student(target_id, request.form.to_dict())
            elif target_type == 'faculty':
                update_faculty(target_id, request.form.to_dict())
            flash(f'{target_type.capitalize()} profile details synchronized across all portals.', 'success')
        elif action == 'photo' or 'photo' in request.files:
            if 'photo' in request.files and request.files['photo'].filename != '':
                file = request.files['photo']
                ext = os.path.splitext(file.filename)[1].lower()
                if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                    upload_dir = os.path.join(current_app.static_folder, 'uploads', 'profiles')
                    os.makedirs(upload_dir, exist_ok=True)
                    filename = f"{target_type}_{target_id}{ext}"
                    file_path = os.path.join(upload_dir, filename)
                    file.save(file_path)
                    rel_path = f"uploads/profiles/{filename}"

                    if target_type == 'student':
                        upload_student_photo(target_id, rel_path)
                    elif target_type == 'faculty':
                        upload_faculty_photo(target_id, rel_path)
                    flash('Profile photo uploaded and synchronized across all portals.', 'success')
                else:
                    flash('Invalid image format. Please upload JPG, PNG, or WEBP.', 'danger')

    students_list = Student.query.filter_by(is_deleted=False).all()
    faculty_list = Faculty.query.all()
    hod_list = Faculty.query.filter_by(is_hod=True).all()

    return render_template('admin/profiles.html', students=students_list, faculty_members=faculty_list, hods=hod_list)

@admin_bp.route('/college-location', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def college_location():
    """Admin configuration for official college location and GPS coordinates."""
    if request.method == 'POST':
        data = request.form.to_dict()
        success, msg = update_college_location(data)
        flash(msg, 'success' if success else 'danger')

    loc = get_college_location()
    return render_template('admin/college_location.html', location=loc)

@admin_bp.route('/gps')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def gps():
    """College GPS and communication navigation page for Admin, HOD, and Faculty."""
    loc = get_college_location()
    return render_template('common/college_gps.html', location=loc)

@admin_bp.route('/timetables', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def timetables():
    if request.method == 'POST':
        dept_id = request.form.get('department_id')
        year_id = request.form.get('year_id')
        sec_id = request.form.get('section_id')
        sub_id = request.form.get('subject_id')
        fac_id = request.form.get('faculty_id')
        room = request.form.get('room_no', 'A-101')
        day_str = request.form.get('day_of_week')
        start_t = request.form.get('start_time')
        end_t = request.form.get('end_time')

        tt = Timetable(
            department_id=int(dept_id),
            year_id=int(year_id),
            section_id=int(sec_id),
            subject_id=int(sub_id),
            faculty_id=int(fac_id),
            room_no=room,
            day_of_week=day_str,
            start_time=start_t,
            end_time=end_t
        )
        db.session.add(tt)
        db.session.commit()
        log_action('CREATE_TIMETABLE', f"Created timetable slot for Dept {dept_id}, Year {year_id}, Sec {sec_id}")
        flash('Timetable slot created successfully.', 'success')

    timetables_list = Timetable.query.all()
    departments_list = Department.query.all()
    years_list = Year.query.all()
    sections_list = Section.query.all()
    subjects_list = Subject.query.all()
    faculty_list = Faculty.query.all()

    return render_template(
        'admin/timetable.html',
        timetables=timetables_list,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        faculty_members=faculty_list
    )

@admin_bp.route('/import-students', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def import_students():
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file uploaded.', 'danger')
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            flash('No file selected.', 'danger')
            return redirect(request.url)

        upload_dir = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_dir, exist_ok=True)
        file_path = os.path.join(upload_dir, file.filename)
        file.save(file_path)

        try:
            summary, err = process_student_import_file(file_path)
            if err:
                flash(err, 'danger')
                return render_template('admin/import_students.html')

            import_count, errors = commit_student_import(summary['valid_records'])
            flash(f"Import Summary: Total Rows: {summary['total_rows']} | Successfully Imported: {import_count} | Duplicates Skipped: {summary['duplicate_count']} | Invalid: {summary['invalid_count']}", 'success')
            return render_template('admin/import_students.html', summary=summary, imported_count=import_count)
        finally:
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception:
                    pass

    return render_template('admin/import_students.html')

@admin_bp.route('/audit-logs')
@login_required
@role_required('ADMIN')
def audit_logs():
    action_filter = request.args.get('action')
    query = AuditLog.query
    if action_filter:
        query = query.filter(AuditLog.action.like(f"%{action_filter}%"))
    logs = query.order_by(AuditLog.timestamp.desc()).limit(200).all()
    return render_template('admin/audit_logs.html', logs=logs, action_filter=action_filter)

@admin_bp.route('/users')
@login_required
@role_required('ADMIN')
def users():
    """Active User Accounts Management for Administrator."""
    role_filter = request.args.get('role')
    search_query = request.args.get('search')
    status_filter = request.args.get('status')
    
    query = User.query
    if role_filter and role_filter.upper() != 'ALL':
        role_obj = Role.query.filter_by(name=role_filter.upper()).first()
        if role_obj:
            query = query.filter_by(role_id=role_obj.id)
            
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'inactive':
        query = query.filter_by(is_active=False)
        
    if search_query and search_query.strip():
        sq = f"%{search_query.strip()}%"
        query = query.filter((User.username.ilike(sq)) | (User.email.ilike(sq)))
        
    users_list = query.order_by(User.id.asc()).all()
    roles_list = Role.query.all()
    active_count = User.query.filter_by(is_active=True).count()
    total_count = User.query.count()
    
    return render_template(
        'admin/users.html',
        users=users_list,
        roles=roles_list,
        role_filter=role_filter,
        status_filter=status_filter,
        search_query=search_query,
        active_count=active_count,
        total_count=total_count
    )

@admin_bp.route('/user/toggle/<int:user_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def toggle_user_status(user_id):
    """Enable or disable user account access."""
    user = User.query.get(user_id)
    if user:
        if user.id == session.get('user_id'):
            flash("You cannot deactivate your own active admin account.", "warning")
            return redirect(url_for('admin.users'))
        user.is_active = not user.is_active
        db.session.commit()
        status_str = "activated" if user.is_active else "deactivated"
        log_action('TOGGLE_USER_ACCOUNT', f"User account {user.username} (ID {user.id}) was {status_str}.")
        flash(f"Account for {user.username} {status_str} successfully.", "info")
    return redirect(url_for('admin.users'))

@admin_bp.route('/students/<int:student_id>/download-marksheet/<int:semester>')
@login_required
@role_required('ADMIN', 'HOD')
def download_student_marksheet(student_id, semester):
    """Generate and download official student marksheet as an authentic grade card."""
    student = Student.query.get(student_id)
    if not student:
        flash("Student record not found.", "danger")
        return redirect(url_for('admin.students'))

    sem_res = SemesterResult.query.filter_by(student_id=student.id, semester=semester).first()
    if not sem_res or sem_res.status != 'Published':
        flash(f"Marksheet for Semester {semester} is not yet published for {student.register_no}.", "warning")
        return redirect(url_for('admin.students'))

    marks_data = get_student_marks_comprehensive(student.id)
    content = f"""
================================================================================
          HINDUSTHAN INSTITUTE OF TECHNOLOGY (AUTONOMOUS) - COIMBATORE
                    OFFICIAL GRADE SHEET & SEMESTER MARKSHEET
================================================================================
Register Number : {student.register_no}
Student Name    : {student.name}
Department      : {student.department.name} ({student.department.code})
Semester        : Semester {semester}
Academic Year   : {sem_res.academic_year}
Date Issued     : {sem_res.published_date}
Result Status   : {sem_res.result_status}
Semester GPA    : {sem_res.gpa}
Cumulative CGPA : {sem_res.cgpa}
Total Credits   : {sem_res.total_credits}
Credits Earned  : {sem_res.credits_earned}
--------------------------------------------------------------------------------
SUBJECT RESULTS BREAKDOWN:
"""
    for sub in marks_data['by_subject']:
        content += f"  * {sub['code']} - {sub['name']} | Credits: {sub['credits']} | Grade: {sub['grade']}\n"

    content += """
================================================================================
                This is a computer-generated authentic grade card.
================================================================================
"""
    log_action('ADMIN_DOWNLOAD_MARKSHEET', f"Admin downloaded Sem {semester} marksheet for student {student.register_no}")
    return Response(
        content,
        mimetype="text/plain",
        headers={"Content-disposition": f"attachment; filename=HIT_Marksheet_Sem{semester}_{student.register_no}.txt"}
    )

@admin_bp.route('/students/<int:student_id>/view-marksheet/<int:semester>')
@login_required
@role_required('ADMIN', 'HOD')
def view_student_marksheet(student_id, semester):
    """JSON details of student grade card for modal preview."""
    student = Student.query.get(student_id)
    if not student:
        return {'success': False, 'message': 'Student record not found.'}, 404

    sem_res = SemesterResult.query.filter_by(student_id=student.id, semester=semester).first()
    if not sem_res:
        return {'success': False, 'message': f'Semester {semester} result record not found.'}, 404

    marks_data = get_student_marks_comprehensive(student.id)
    return {
        'success': True,
        'student_name': student.name,
        'register_no': student.register_no,
        'department': student.department.name,
        'semester': semester,
        'academic_year': sem_res.academic_year,
        'gpa': sem_res.gpa,
        'cgpa': sem_res.cgpa,
        'result_status': sem_res.result_status,
        'status': sem_res.status,
        'published_date': str(sem_res.published_date) if sem_res.published_date else None,
        'subjects': marks_data['by_subject']
    }


