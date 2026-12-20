import os
import io
from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file, current_app, Response, session
from database.models import (
    db, Department, Faculty, Student, Year, Section, AcademicYear, Subject, Timetable,
    AuditLog, Role, User, CollegeLocation, SemesterResult, AttendanceSession, AttendanceRecord,
    StudentFaceProfile, FaceTrackingLog
)
from middleware.rbac import login_required, role_required
from services.student_service import (
    create_student, update_student, soft_delete_student, restore_student,
    permanently_delete_student, get_filtered_students, mark_student_discontinued, reactivate_student,
    upload_student_photo, delete_student_photo, export_students_csv, get_student_full_profile_details,
    toggle_student_account, reset_student_password
)
from services.marks_service import get_student_marks_comprehensive

from services.faculty_service import (
    create_faculty, update_faculty, toggle_faculty, delete_faculty, assign_hod, revoke_hod,
    reset_faculty_password, reset_faculty_password_secure, upload_faculty_photo, delete_faculty_photo,
    get_filtered_faculty, assign_faculty_subject, remove_faculty_subject
)
from services.auth_service import admin_reset_user_password
from services.location_service import get_college_location, update_college_location
from services.attendance_service import (
    get_student_overall_attendance, get_existing_attendance_session,
    save_or_update_admin_attendance, get_attendance_dashboard_summary,
    update_attendance_session_records, get_student_wise_attendance_report
)
from services.report_service import generate_attendance_report, get_admin_report_data, export_admin_report
from services.import_service import (
    process_student_import_file, commit_student_import, commit_student_import_detailed,
    generate_import_template, generate_import_error_report
)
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

@admin_bp.route('/hod/create', methods=['POST'])
@login_required
@role_required('ADMIN')
def create_hod():
    data = request.form.to_dict()
    data['is_hod'] = True
    if not data.get('designation'):
        data['designation'] = 'Professor & HOD'
    fac, err = create_faculty(data)
    if err:
        flash(err, 'danger')
    else:
        temp_pwd = getattr(fac, '_generated_temp_password', None)
        if temp_pwd:
            flash(f'HOD account {fac.faculty_id_code} ({fac.name}) created. Temporary Password (shown once): {temp_pwd}', 'success')
        else:
            flash(f'HOD account {fac.faculty_id_code} ({fac.name}) created successfully.', 'success')
    return redirect(url_for('admin.hods'))

@admin_bp.route('/hod/edit/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_hod(faculty_id):
    photo_file = request.files.get('photo')
    data = request.form.to_dict()
    old_dept_id = None
    fac = Faculty.query.get(faculty_id)
    if fac:
        old_dept_id = fac.department_id
    success, msg = update_faculty(faculty_id, data, photo_file=photo_file)
    if success and fac and fac.is_hod:
        if old_dept_id and old_dept_id != fac.department_id:
            old_dept = Department.query.get(old_dept_id)
            if old_dept and old_dept.hod_faculty_id == fac.id:
                old_dept.hod_faculty_id = None
            new_dept = Department.query.get(fac.department_id)
            if new_dept:
                new_dept.hod_faculty_id = fac.id
            db.session.commit()
    flash(msg, 'success' if success else 'danger')
    return redirect(request.referrer or url_for('admin.hods'))

@admin_bp.route('/hod/toggle/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def toggle_hod(faculty_id):
    success, msg = toggle_faculty(faculty_id)
    flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.hods'))

@admin_bp.route('/hod/reset-password/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def reset_hod_pass(faculty_id):
    custom_pwd = request.form.get('new_password', '').strip() or None
    success, msg, temp_pwd = reset_faculty_password_secure(faculty_id, custom_pass=custom_pwd, must_change=True)
    if success and temp_pwd:
        flash(f'{msg} Temporary Password (shown once): {temp_pwd}', 'info')
    else:
        flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.hods'))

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
        departments=Department.query.all(),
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
            temp_pwd = getattr(fac, '_generated_temp_password', None)
            if temp_pwd:
                flash(f'Faculty account {fac.faculty_id_code} created. Temporary Password (shown once): {temp_pwd}', 'success')
            else:
                flash(f'Faculty account {fac.faculty_id_code} created successfully.', 'success')

    dept_id = request.args.get('dept_id')
    search_query = request.args.get('search')
    is_active_only = request.args.get('active_only') == 'true'

    faculty_members = get_filtered_faculty(dept_id=dept_id, search_query=search_query, is_active_only=is_active_only)
    departments_list = Department.query.all()
    years_list = Year.query.all()
    sections_list = Section.query.all()
    subjects_list = Subject.query.order_by(Subject.code.asc()).all()

    return render_template(
        'admin/faculty.html',
        faculty_members=faculty_members,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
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
    all_subjects = Subject.query.order_by(Subject.code.asc()).all()
    years_list = Year.query.all()
    sections_list = Section.query.all()
    return render_template(
        'admin/faculty_profile.html',
        faculty=faculty_obj,
        subjects=assigned_subjects,
        all_subjects=all_subjects,
        years=years_list,
        sections=sections_list
    )

@admin_bp.route('/faculty/<int:faculty_id>/assign-subject', methods=['POST'])
@login_required
@role_required('ADMIN')
def assign_subject_to_faculty(faculty_id):
    subject_id = request.form.get('subject_id', type=int)
    year_id = request.form.get('year_id', type=int)
    section_id = request.form.get('section_id', type=int)
    if not subject_id or not year_id or not section_id:
        flash('Subject, Year, and Section are required.', 'danger')
        return redirect(request.referrer or url_for('admin.faculty_profile', faculty_id=faculty_id))
    success, msg = assign_faculty_subject(faculty_id, subject_id, year_id, section_id)
    flash(msg, 'success' if success else 'warning')
    return redirect(request.referrer or url_for('admin.faculty_profile', faculty_id=faculty_id))

@admin_bp.route('/faculty/remove-subject/<int:assignment_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def remove_subject_from_faculty(assignment_id):
    success, msg = remove_faculty_subject(assignment_id)
    flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.faculty'))

@admin_bp.route('/faculty/edit/<int:faculty_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_faculty_by_id(faculty_id):
    photo_file = request.files.get('photo')
    success, msg = update_faculty(faculty_id, request.form.to_dict(), photo_file=photo_file)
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
    custom_pwd = request.form.get('new_password', '').strip() or None
    success, msg, temp_pwd = reset_faculty_password_secure(faculty_id, custom_pass=custom_pwd, must_change=True)
    if success and temp_pwd:
        flash(f'{msg} Temporary Password (shown once): {temp_pwd}', 'info')
    else:
        flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.faculty'))

@admin_bp.route('/students/departments')
@login_required
@role_required('ADMIN')
def students_departments():
    """Department selection hub before opening department-specific Student Management Dashboard."""
    active_depts = Department.query.filter_by(is_active=True).order_by(Department.id.asc()).all()
    dept_cards = []
    for d in active_depts:
        dept_students = Student.query.filter_by(department_id=d.id, is_deleted=False).all()
        if not dept_students:
            # Do not display empty or imaginary department data
            continue
        active_cnt = sum(1 for s in dept_students if not s.is_discontinued and (not s.user or s.user.is_active))
        inactive_cnt = len(dept_students) - active_cnt

        year_breakdown = {}
        sec_breakdown = {}
        for s in dept_students:
            y_label = s.year.year_name if s.year else f"Year {s.year_id}"
            s_label = f"Sec {s.section.section_name}" if s.section else f"Sec {s.section_id}"
            year_breakdown[y_label] = year_breakdown.get(y_label, 0) + 1
            sec_breakdown[s_label] = sec_breakdown.get(s_label, 0) + 1

        dept_cards.append({
            'department': d,
            'total_students': len(dept_students),
            'active_students': active_cnt,
            'inactive_students': inactive_cnt,
            'year_breakdown': year_breakdown,
            'section_breakdown': sec_breakdown
        })

    return render_template('admin/student_departments.html', dept_cards=dept_cards)

@admin_bp.route('/students', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def students():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'edit':
            student_id = request.form.get('student_id')
            photo_file = request.files.get('photo')
            ok, msg = update_student(student_id, request.form.to_dict(), photo_file=photo_file)
            if ok:
                flash(msg or 'Student updated successfully.', 'success')
            else:
                flash(msg or 'Failed to update student.', 'danger')
        else:
            data = request.form.to_dict()

            # --- Handle profile photo upload from the Add New Student wizard ---
            if 'photo' in request.files and request.files['photo'].filename:
                photo_file = request.files['photo']
                ext = os.path.splitext(photo_file.filename)[1].lower()
                if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                    # Check file size (max 5 MB)
                    photo_file.seek(0, 2)
                    file_size = photo_file.tell()
                    photo_file.seek(0)
                    if file_size <= 5 * 1024 * 1024:
                        import time as _time
                        safe_reg = data.get('register_no', 'new').replace('/', '_').replace('\\', '_').upper()
                        upload_dir = os.path.join(current_app.static_folder, 'uploads', 'profiles')
                        os.makedirs(upload_dir, exist_ok=True)
                        safe_name = f"student_{safe_reg}_{int(_time.time())}{ext}"
                        photo_file.save(os.path.join(upload_dir, safe_name))
                        data['photo_path'] = f"uploads/profiles/{safe_name}"
                    else:
                        flash('Profile photo exceeds 5 MB limit. Student created without photo.', 'warning')
                else:
                    flash('Invalid photo format. Accepted: JPG, PNG, WEBP. Student created without photo.', 'warning')

            student, err = create_student(data)
            if err:
                flash(err, 'danger')
            else:
                temp_pwd = getattr(student, '_generated_temp_password', None)
                if temp_pwd:
                    flash(f'Student {student.register_no} — {student.name} added. Temporary Password (shown once): {temp_pwd}', 'success')
                else:
                    flash(f'Student {student.register_no} — {student.name} added successfully.', 'success')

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

    selected_department = Department.query.get(int(dept_id)) if (dept_id and str(dept_id).isdigit()) else None
    scope_query = Student.query.filter_by(is_deleted=False)
    if selected_department:
        scope_query = scope_query.filter_by(department_id=selected_department.id)
    scope_students = scope_query.all()
    active_students_count = sum(1 for s in scope_students if not s.is_discontinued and (not s.user or s.user.is_active))
    inactive_students_count = len(scope_students) - active_students_count
    year_counts = {}
    section_counts = {}
    for s in scope_students:
        y_name = s.year.year_name if s.year else f"Year {s.year_id}"
        sec_name = s.section.section_name if s.section else str(s.section_id)
        year_counts[y_name] = year_counts.get(y_name, 0) + 1
        section_counts[sec_name] = section_counts.get(sec_name, 0) + 1

    return render_template(
        'admin/students.html',
        students_data=student_cards_data,
        students=students_list,
        total_count=total_count,
        scope_total=len(scope_students),
        active_students_count=active_students_count,
        inactive_students_count=inactive_students_count,
        year_counts=year_counts,
        section_counts=section_counts,
        selected_department=selected_department,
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

@admin_bp.route('/students/<int:student_id>/toggle-account', methods=['POST'])
@login_required
@role_required('ADMIN')
def toggle_student_user_account(student_id):
    success, msg = toggle_student_account(student_id)
    flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.students'))

@admin_bp.route('/students/<int:student_id>/reset-password', methods=['POST'])
@login_required
@role_required('ADMIN')
def reset_student_user_password(student_id):
    custom_pwd = request.form.get('new_password', '').strip() or None
    success, msg, temp_pwd = reset_student_password(student_id, custom_pass=custom_pwd, must_change=True)
    if success and temp_pwd:
        flash(f'{msg} Temporary Password (shown once): {temp_pwd}', 'info')
    else:
        flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.students'))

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
    import json
    import uuid
    from werkzeug.utils import secure_filename

    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file uploaded.', 'danger')
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            flash('No file selected.', 'danger')
            return redirect(request.url)

        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ['.csv', '.xlsx', '.xls']:
            flash('Invalid file format. Please upload a .csv or .xlsx file.', 'danger')
            return redirect(request.url)

        upload_dir = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_dir, exist_ok=True)
        safe_name = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
        file_path = os.path.join(upload_dir, safe_name)
        file.save(file_path)

        try:
            summary, err = process_student_import_file(file_path, strict_fields=True)
            if err:
                flash(err, 'danger')
                return render_template('admin/import_students.html')

            preview_token = uuid.uuid4().hex
            preview_dir = os.path.join(upload_dir, 'import_previews')
            os.makedirs(preview_dir, exist_ok=True)
            preview_path = os.path.join(preview_dir, f"{preview_token}.json")
            with open(preview_path, 'w', encoding='utf-8') as pf:
                json.dump(summary, pf)

            flash(
                f"File validated: {summary['total_rows']} total rows | {summary['valid_count']} valid | "
                f"{summary['duplicate_count']} duplicates | {summary['invalid_count']} invalid. Review preview below and confirm import.",
                'info'
            )
            return render_template(
                'admin/import_students.html',
                summary=summary,
                preview_token=preview_token,
                preview_mode=True
            )
        finally:
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception:
                    pass

    return render_template('admin/import_students.html')

@admin_bp.route('/import-students/confirm', methods=['POST'])
@login_required
@role_required('ADMIN')
def confirm_import_students():
    import json
    token = (request.form.get('preview_token') or '').strip()
    if not token or not token.isalnum():
        flash('Invalid or expired import preview session. Please upload the file again.', 'danger')
        return redirect(url_for('admin.import_students'))

    preview_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'import_previews')
    preview_path = os.path.join(preview_dir, f"{token}.json")
    if not os.path.exists(preview_path):
        flash('Import preview expired or already processed. Please upload the file again.', 'warning')
        return redirect(url_for('admin.import_students'))

    with open(preview_path, 'r', encoding='utf-8') as pf:
        summary = json.load(pf)

    confirm_overwrite = request.form.get('confirm_overwrite') in ('on', 'true', '1', 'yes')
    result = commit_student_import_detailed(
        summary.get('valid_records', []),
        duplicate_records=summary.get('duplicate_records', []),
        confirm_overwrite=confirm_overwrite
    )

    # Store error report payload alongside token for download
    summary['failed_rows'] = result.get('failed_rows', [])
    with open(preview_path, 'w', encoding='utf-8') as pf:
        json.dump(summary, pf)

    flash(
        f"Import Complete: Imported {result['imported_count']} student(s)"
        + (f", Updated {result['updated_count']}" if result['updated_count'] else "")
        + f", Duplicates Skipped: {result['skipped_duplicates']}, Failed: {result['failed_count']}.",
        'success' if result['failed_count'] == 0 else 'warning'
    )
    return render_template(
        'admin/import_students.html',
        summary=summary,
        import_result=result,
        preview_token=token,
        preview_mode=False
    )

@admin_bp.route('/import-students/template/<fmt>')
@login_required
@role_required('ADMIN')
def download_import_template(fmt):
    stream, filename = generate_import_template(fmt)
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if fmt.lower() in ('xlsx', 'excel') else 'text/csv'
    return send_file(stream, mimetype=mime, as_attachment=True, download_name=filename)

@admin_bp.route('/import-students/error-report/<token>')
@login_required
@role_required('ADMIN')
def download_import_error_report(token):
    import json
    if not token or not token.isalnum():
        flash('Invalid error report token.', 'danger')
        return redirect(url_for('admin.import_students'))

    fmt = request.args.get('format', 'csv')
    preview_path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'import_previews', f"{token}.json")
    if not os.path.exists(preview_path):
        flash('Error report expired or not found.', 'warning')
        return redirect(url_for('admin.import_students'))

    with open(preview_path, 'r', encoding='utf-8') as pf:
        summary = json.load(pf)

    stream, filename = generate_import_error_report(
        summary.get('invalid_records', []),
        summary.get('duplicate_records', []),
        summary.get('failed_rows', []),
        format_type=fmt
    )
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if fmt.lower() in ('xlsx', 'excel') else 'text/csv'
    return send_file(stream, mimetype=mime, as_attachment=True, download_name=filename)

@admin_bp.route('/attendance', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def attendance():
    from datetime import date as _date
    departments_list = Department.query.filter_by(is_active=True).order_by(Department.id.asc()).all()
    academic_years = AcademicYear.query.order_by(AcademicYear.id.desc()).all()
    years_list = Year.query.order_by(Year.year_number.asc()).all()
    sections_list = Section.query.order_by(Section.section_name.asc()).all()

    default_dept_id = departments_list[0].id if departments_list else 1
    sel_dept = request.values.get('department_id', type=int) or default_dept_id
    sel_acad_yr = request.values.get('academic_year_id', type=int) or (academic_years[0].id if academic_years else None)
    sel_year = request.values.get('year_id', type=int) or 2
    sel_sec = request.values.get('section_id', type=int) or 1
    date_str = request.values.get('date') or _date.today().strftime('%Y-%m-%d')

    subjects_list = Subject.query.filter_by(department_id=sel_dept).order_by(Subject.code.asc()).all()
    if not subjects_list:
        subjects_list = Subject.query.order_by(Subject.code.asc()).all()
    sel_sub = request.values.get('subject_id', type=int) or (subjects_list[0].id if subjects_list else None)

    duplicate_warning = False
    existing_session = None

    if request.method == 'POST':
        records_dict = {}
        for key, val in request.form.items():
            if key.startswith('status_'):
                sid = int(key.split('_')[1])
                records_dict[sid] = val

        confirm_overwrite = request.form.get('confirm_overwrite') in ('true', '1', 'on', 'yes')
        edit_reason = request.form.get('edit_reason', '').strip() or None

        if not sel_sub:
            flash('Please select a subject for this attendance session.', 'danger')
        else:
            sess_obj, status_code, info = save_or_update_admin_attendance(
                sel_dept, sel_year, sel_sec, sel_sub, date_str, records_dict,
                confirm_overwrite=confirm_overwrite, edit_reason=edit_reason
            )
            if status_code == 'DUPLICATE_EXISTS':
                duplicate_warning = True
                existing_session = info
                flash(
                    f'Attendance already exists for {date_str} (Session #{info.id}). '
                    'Check "Confirm Overwrite" to update existing records, or edit via Attendance History.',
                    'warning'
                )
            elif status_code in ('CREATED', 'UPDATED'):
                verb = 'updated' if status_code == 'UPDATED' else 'recorded'
                flash(f'Daily attendance {verb} successfully (Session #{sess_obj.id}).', 'success')
                return redirect(url_for(
                    'admin.attendance',
                    department_id=sel_dept, academic_year_id=sel_acad_yr,
                    year_id=sel_year, section_id=sel_sec, subject_id=sel_sub, date=date_str
                ))
            else:
                flash(f'Could not save attendance: {info}', 'danger')

    if sel_sub and not existing_session:
        existing_session = get_existing_attendance_session(date_str, sel_dept, sel_year, sel_sec, sel_sub)

    existing_status_map = {}
    if existing_session:
        existing_status_map = {r.student_id: r.status for r in existing_session.records}

    students_list = Student.query.filter_by(
        department_id=sel_dept, year_id=sel_year, section_id=sel_sec,
        is_deleted=False, is_discontinued=False
    ).order_by(Student.register_no.asc()).all()

    student_rows = []
    for s in students_list:
        att = get_student_overall_attendance(s.id)
        student_rows.append({
            'student': s,
            'overall': att,
            'session_status': existing_status_map.get(s.id, 'PRESENT')
        })

    dash_stats = get_attendance_dashboard_summary(
        dept_id=sel_dept, year_id=sel_year, section_id=sel_sec, target_date=date_str
    )

    return render_template(
        'admin/attendance.html',
        departments=departments_list,
        academic_years=academic_years,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        student_rows=student_rows,
        dash_stats=dash_stats,
        sel_dept=sel_dept,
        sel_acad_yr=sel_acad_yr,
        sel_year=sel_year,
        sel_sec=sel_sec,
        sel_sub=sel_sub,
        date_str=date_str,
        existing_session=existing_session,
        duplicate_warning=duplicate_warning
    )

@admin_bp.route('/attendance/history')
@login_required
@role_required('ADMIN')
def attendance_history():
    dept_id = request.args.get('department_id', type=int)
    year_id = request.args.get('year_id', type=int)
    section_id = request.args.get('section_id', type=int)
    from_date = request.args.get('from_date', '').strip()
    to_date = request.args.get('to_date', '').strip()

    q = AttendanceSession.query
    if dept_id:
        q = q.filter_by(department_id=dept_id)
    if year_id:
        q = q.filter_by(year_id=year_id)
    if section_id:
        q = q.filter_by(section_id=section_id)
    if from_date:
        from datetime import datetime as _dt
        try:
            q = q.filter(AttendanceSession.date >= _dt.strptime(from_date, '%Y-%m-%d').date())
        except ValueError:
            pass
    if to_date:
        from datetime import datetime as _dt
        try:
            q = q.filter(AttendanceSession.date <= _dt.strptime(to_date, '%Y-%m-%d').date())
        except ValueError:
            pass

    sessions_list = q.order_by(AttendanceSession.date.desc(), AttendanceSession.id.desc()).limit(100).all()
    history_data = []
    for s in sessions_list:
        tot = len(s.records)
        prs = sum(1 for r in s.records if r.status in ('PRESENT', 'OD'))
        abs_c = tot - prs
        pct = round((prs / tot) * 100.0, 2) if tot > 0 else 100.0
        history_data.append({
            'session': s,
            'total': tot,
            'present': prs,
            'absent': abs_c,
            'percentage': pct
        })

    student_wise = get_student_wise_attendance_report(dept_id=dept_id, year_id=year_id, section_id=section_id)

    return render_template(
        'admin/attendance_history.html',
        sessions=history_data,
        student_wise=student_wise,
        departments=Department.query.all(),
        years=Year.query.all(),
        sections=Section.query.all(),
        sel_dept=dept_id,
        sel_year=year_id,
        sel_sec=section_id,
        from_date=from_date,
        to_date=to_date
    )

@admin_bp.route('/attendance/edit/<int:session_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_attendance_session(session_id):
    reason = request.form.get('reason', '').strip() or 'Authorized Admin correction'
    status_map = {}
    for key, val in request.form.items():
        if key.startswith('status_'):
            sid = int(key.split('_')[1])
            status_map[sid] = val

    ok, msg = update_attendance_session_records(session_id, status_map, reason=reason)
    flash(msg, 'success' if ok else 'danger')
    return redirect(request.referrer or url_for('admin.attendance_history'))

@admin_bp.route('/attendance/export')
@login_required
@role_required('ADMIN')
def export_attendance():
    from datetime import date as _date, timedelta
    fmt = request.args.get('format', 'csv')
    dept_id = request.args.get('department_id', type=int)
    year_id = request.args.get('year_id', type=int)
    section_id = request.args.get('section_id', type=int)
    from_date = request.args.get('from_date') or (_date.today() - timedelta(days=30)).strftime('%Y-%m-%d')
    to_date = request.args.get('to_date') or _date.today().strftime('%Y-%m-%d')

    stream, filename = generate_attendance_report(
        from_date, to_date, dept_id=dept_id, year_id=year_id, section_id=section_id, format_type=fmt
    )
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if fmt.lower() in ('xlsx', 'excel') else 'text/csv'
    log_action('EXPORT_ATTENDANCE_REPORT', f"Admin exported attendance report ({fmt.upper()}) from {from_date} to {to_date}")
    return send_file(stream, mimetype=mime, as_attachment=True, download_name=filename)

@admin_bp.route('/reports')
@login_required
@role_required('ADMIN')
def reports():
    report_type = request.args.get('type', 'dept_students')
    dept_id = request.args.get('department_id', type=int)
    year_id = request.args.get('year_id', type=int)
    section_id = request.args.get('section_id', type=int)
    from_date = request.args.get('from_date', '').strip() or None
    to_date = request.args.get('to_date', '').strip() or None

    title, columns, rows = get_admin_report_data(
        report_type, dept_id=dept_id, year_id=year_id, section_id=section_id,
        from_date_str=from_date, to_date_str=to_date
    )

    return render_template(
        'admin/reports.html',
        report_type=report_type,
        report_title=title,
        columns=columns,
        rows=rows,
        departments=Department.query.filter_by(is_active=True).all(),
        years=Year.query.all(),
        sections=Section.query.all(),
        sel_dept=dept_id,
        sel_year=year_id,
        sel_sec=section_id,
        from_date=from_date or '',
        to_date=to_date or ''
    )

@admin_bp.route('/reports/export')
@login_required
@role_required('ADMIN')
def export_report():
    report_type = request.args.get('type', 'dept_students')
    fmt = request.args.get('format', 'csv')
    dept_id = request.args.get('department_id', type=int)
    year_id = request.args.get('year_id', type=int)
    section_id = request.args.get('section_id', type=int)
    from_date = request.args.get('from_date', '').strip() or None
    to_date = request.args.get('to_date', '').strip() or None

    stream, filename = export_admin_report(
        report_type, format_type=fmt, dept_id=dept_id, year_id=year_id,
        section_id=section_id, from_date_str=from_date, to_date_str=to_date
    )
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if fmt.lower() in ('xlsx', 'excel') else 'text/csv'
    log_action('EXPORT_ADMIN_REPORT', f"Admin exported {report_type} report as {fmt.upper()}")
    return send_file(stream, mimetype=mime, as_attachment=True, download_name=filename)

@admin_bp.route('/face-tracking')
@login_required
@role_required('ADMIN')
def face_tracking():
    from datetime import date as _date
    from services.face_tracking_service import get_face_engine_status

    departments_list = Department.query.filter_by(is_active=True).order_by(Department.id.asc()).all()
    years_list = Year.query.order_by(Year.year_number.asc()).all()
    sections_list = Section.query.order_by(Section.section_name.asc()).all()

    default_dept_id = departments_list[0].id if departments_list else 1
    sel_dept = request.args.get('department_id', type=int) or default_dept_id
    sel_year = request.args.get('year_id', type=int) or 2
    sel_sec = request.args.get('section_id', type=int) or 1
    date_str = request.args.get('date') or _date.today().strftime('%Y-%m-%d')

    subjects_list = Subject.query.filter_by(department_id=sel_dept).order_by(Subject.code.asc()).all()
    if not subjects_list:
        subjects_list = Subject.query.order_by(Subject.code.asc()).all()
    sel_sub = request.args.get('subject_id', type=int) or (subjects_list[0].id if subjects_list else None)

    students_list = Student.query.filter_by(
        department_id=sel_dept, year_id=sel_year, section_id=sel_sec,
        is_deleted=False, is_discontinued=False
    ).order_by(Student.register_no.asc()).all()

    enrolled_profiles = {
        p.student_id: p for p in StudentFaceProfile.query.filter(
            StudentFaceProfile.student_id.in_([s.id for s in students_list]) if students_list else False
        ).all()
    } if students_list else {}

    recent_face_logs = FaceTrackingLog.query.order_by(FaceTrackingLog.created_at.desc()).limit(25).all()
    engine_status = get_face_engine_status()

    return render_template(
        'admin/face_tracking.html',
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        students=students_list,
        enrolled_profiles=enrolled_profiles,
        recent_face_logs=recent_face_logs,
        engine_status=engine_status,
        sel_dept=sel_dept,
        sel_year=sel_year,
        sel_sec=sel_sec,
        sel_sub=sel_sub,
        date_str=date_str
    )

@admin_bp.route('/face-tracking/enroll', methods=['POST'])
@login_required
@role_required('ADMIN')
def face_tracking_enroll():
    from services.face_tracking_service import enroll_student_face

    student_id = request.form.get('student_id', type=int)
    consent_given = request.form.get('consent_given') in ('true', '1', 'on', 'yes')
    image_file = request.files.get('reference_image')
    frame_data = request.form.get('frame_data', '').strip()

    image_input = image_file if (image_file and image_file.filename) else (frame_data if frame_data else None)
    if not student_id or not image_input:
        flash('Student selection and a reference photo or camera snapshot are required.', 'danger')
        return redirect(request.referrer or url_for('admin.face_tracking'))

    ok, msg = enroll_student_face(student_id, image_input, consent_given, session.get('user_id'))
    flash(msg, 'success' if ok else 'danger')
    return redirect(request.referrer or url_for('admin.face_tracking'))

@admin_bp.route('/face-tracking/remove/<int:student_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def face_tracking_remove(student_id):
    from services.face_tracking_service import remove_student_face_enrollment
    ok, msg = remove_student_face_enrollment(student_id)
    flash(msg, 'info' if ok else 'danger')
    return redirect(request.referrer or url_for('admin.face_tracking'))

@admin_bp.route('/face-tracking/analyze', methods=['POST'])
@login_required
@role_required('ADMIN')
def face_tracking_analyze():
    from flask import jsonify
    from services.face_tracking_service import analyze_frame_for_attendance

    if request.is_json:
        payload = request.get_json() or {}
        image_input = payload.get('frame_data')
        dept_id = payload.get('department_id')
        year_id = payload.get('year_id')
        section_id = payload.get('section_id')
    else:
        image_file = request.files.get('frame')
        frame_data = request.form.get('frame_data')
        image_input = image_file if (image_file and image_file.filename) else frame_data
        dept_id = request.form.get('department_id', type=int)
        year_id = request.form.get('year_id', type=int)
        section_id = request.form.get('section_id', type=int)

    if not image_input:
        return jsonify({'success': False, 'message': 'No camera frame or image supplied.'}), 400

    res = analyze_frame_for_attendance(
        image_input, dept_id=dept_id, year_id=year_id, section_id=section_id,
        actor_user_id=session.get('user_id')
    )
    return jsonify(res)

@admin_bp.route('/face-tracking/confirm-attendance', methods=['POST'])
@login_required
@role_required('ADMIN')
def face_tracking_confirm_attendance():
    human_confirmed = request.form.get('human_confirmed') in ('true', '1', 'on', 'yes')
    if not human_confirmed:
        flash('Human confirmation checkbox is required before saving face-assisted attendance.', 'danger')
        return redirect(request.referrer or url_for('admin.face_tracking'))

    dept_id = request.form.get('department_id', type=int)
    year_id = request.form.get('year_id', type=int)
    section_id = request.form.get('section_id', type=int)
    subject_id = request.form.get('subject_id', type=int)
    date_str = request.form.get('date')
    confirm_overwrite = request.form.get('confirm_overwrite') in ('true', '1', 'on', 'yes')

    records_dict = {}
    for key, val in request.form.items():
        if key.startswith('status_'):
            sid = int(key.split('_')[1])
            records_dict[sid] = val

    if not subject_id or not date_str or not records_dict:
        flash('Department, Year, Section, Subject, Date, and at least one student status are required.', 'danger')
        return redirect(request.referrer or url_for('admin.face_tracking'))

    sess_obj, status_code, info = save_or_update_admin_attendance(
        dept_id, year_id, section_id, subject_id, date_str, records_dict,
        confirm_overwrite=confirm_overwrite, edit_reason='Human-confirmed after face tracking review'
    )
    if status_code == 'DUPLICATE_EXISTS':
        flash(
            f'Attendance session #{info.id} already exists for {date_str}. Check "Confirm Overwrite" to update.',
            'warning'
        )
        return redirect(url_for('admin.face_tracking', department_id=dept_id, year_id=year_id, section_id=section_id, subject_id=subject_id, date=date_str))
    elif status_code in ('CREATED', 'UPDATED'):
        db.session.add(FaceTrackingLog(
            department_id=dept_id,
            year_id=year_id,
            section_id=section_id,
            detected_faces_count=len(records_dict),
            match_status='CONFIRMED_ATTENDANCE',
            detection_method='Human-Confirmed Face Tracking Attendance',
            confirmed_by_user_id=session.get('user_id'),
            attendance_session_id=sess_obj.id,
            notes=f'Admin confirmed attendance for {len(records_dict)} student(s) on {date_str}'
        ))
        db.session.commit()
        log_action('FACE_ATTENDANCE_CONFIRMED', f"Admin confirmed and saved face-assisted attendance session #{sess_obj.id} for {date_str}")
        flash(f'Human-confirmed attendance saved successfully (Session #{sess_obj.id}).', 'success')
    else:
        flash(f'Failed to save attendance: {info}', 'danger')

    return redirect(url_for('admin.face_tracking', department_id=dept_id, year_id=year_id, section_id=section_id, subject_id=subject_id, date=date_str))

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
        
    all_users = query.order_by(User.id.asc()).all()
    if search_query and search_query.strip():
        sq = search_query.strip().lower()
        filtered_users = []
        for u in all_users:
            matched = sq in (u.username or '').lower()
            if not matched and u.faculty_profile:
                matched = sq in (u.faculty_profile.name or '').lower() or sq in (u.faculty_profile.email or '').lower()
            if not matched and u.student_profile:
                matched = sq in (u.student_profile.name or '').lower() or sq in (u.student_profile.email or '').lower()
            if matched:
                filtered_users.append(u)
        users_list = filtered_users
    else:
        users_list = all_users

    roles_list = Role.query.all()
    active_count = User.query.filter_by(is_active=True).count()
    inactive_count = User.query.filter_by(is_active=False).count()
    total_count = User.query.count()
    departments_list = Department.query.filter_by(is_active=True).all()
    years_list = Year.query.all()
    sections_list = Section.query.all()
    subjects_list = Subject.query.order_by(Subject.code.asc()).all()
    
    return render_template(
        'admin/users.html',
        users=users_list,
        roles=roles_list,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        role_filter=role_filter,
        status_filter=status_filter,
        search_query=search_query,
        active_count=active_count,
        inactive_count=inactive_count,
        total_count=total_count
    )

@admin_bp.route('/user/create', methods=['POST'])
@login_required
@role_required('ADMIN')
def create_user_account():
    """Unified Admin account creation for HOD, Faculty, and Student."""
    account_type = (request.form.get('account_type') or '').strip().upper()
    data = request.form.to_dict()

    if account_type == 'HOD':
        data['is_hod'] = True
        if not data.get('designation'):
            data['designation'] = 'Professor & HOD'
        fac, err = create_faculty(data)
        if err:
            flash(err, 'danger')
        else:
            temp_pwd = getattr(fac, '_generated_temp_password', None)
            msg = f'HOD account {fac.faculty_id_code} ({fac.name}) created.'
            if temp_pwd:
                msg += f' Temporary Password (shown once): {temp_pwd}'
            flash(msg, 'success')
    elif account_type == 'FACULTY':
        data['is_hod'] = False
        fac, err = create_faculty(data)
        if err:
            flash(err, 'danger')
        else:
            temp_pwd = getattr(fac, '_generated_temp_password', None)
            msg = f'Faculty account {fac.faculty_id_code} ({fac.name}) created.'
            if temp_pwd:
                msg += f' Temporary Password (shown once): {temp_pwd}'
            flash(msg, 'success')
    elif account_type == 'STUDENT':
        student, err = create_student(data)
        if err:
            flash(err, 'danger')
        else:
            temp_pwd = getattr(student, '_generated_temp_password', None)
            msg = f'Student account {student.register_no} ({student.name}) created.'
            if temp_pwd:
                msg += f' Temporary Password (shown once): {temp_pwd}'
            flash(msg, 'success')
    else:
        flash('Invalid account type selected.', 'danger')

    return redirect(url_for('admin.users'))

@admin_bp.route('/user/reset-password/<int:user_id>', methods=['POST'])
@login_required
@role_required('ADMIN')
def reset_user_pass(user_id):
    """Securely reset any user's password."""
    custom_pwd = request.form.get('new_password', '').strip() or None
    success, msg, temp_pwd = admin_reset_user_password(user_id, custom_password=custom_pwd, must_change=True)
    if success and temp_pwd:
        flash(f'{msg} Temporary Password (shown once): {temp_pwd}', 'info')
    else:
        flash(msg, 'info' if success else 'danger')
    return redirect(request.referrer or url_for('admin.users'))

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
        if user.faculty_profile:
            user.faculty_profile.is_active = user.is_active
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

@admin_bp.route('/announcements', methods=['GET'])
@login_required
@role_required('ADMIN')
def announcements():
    from database.models import Announcement, Year, Section
    from datetime import datetime, timedelta

    # --- Filters ---
    search = request.args.get('search', '').strip()
    priority_filter = request.args.get('priority', '').strip()
    category_filter = request.args.get('category', '').strip()
    dept_id_filter = request.args.get('dept_id', '').strip()
    status_filter = request.args.get('status', '').strip()
    target_role_filter = request.args.get('target_role', '').strip()

    query = Announcement.query

    if search:
        query = query.filter(
            (Announcement.title.ilike(f'%{search}%')) |
            (Announcement.message.ilike(f'%{search}%'))
        )
    if priority_filter:
        query = query.filter(Announcement.priority == priority_filter)
    if category_filter:
        query = query.filter(Announcement.category == category_filter)
    if status_filter:
        query = query.filter(Announcement.status == status_filter)
    if target_role_filter:
        query = query.filter(Announcement.target_role == target_role_filter)
    if dept_id_filter == '0':
        query = query.filter(Announcement.department_id == None)
    elif dept_id_filter:
        try:
            query = query.filter(Announcement.department_id == int(dept_id_filter))
        except ValueError:
            pass

    all_announcements = query.order_by(Announcement.created_at.desc()).all()

    # --- Stats ---
    one_week_ago = datetime.utcnow() - timedelta(days=7)
    total_count = Announcement.query.count()
    published_count = Announcement.query.filter((Announcement.status == 'PUBLISHED') | (Announcement.status == None)).count()
    draft_count = Announcement.query.filter_by(status='DRAFT').count()
    urgent_count = Announcement.query.filter_by(priority='Urgent').count()
    college_wide_count = Announcement.query.filter(
        Announcement.department_id == None,
        Announcement.year_id == None,
        Announcement.section_id == None
    ).count()
    this_week_count = Announcement.query.filter(Announcement.created_at >= one_week_ago).count()

    departments_list = Department.query.filter_by(is_active=True).all()
    years_list = Year.query.all()
    sections_list = Section.query.all()

    return render_template(
        'admin/announcements.html',
        announcements=all_announcements,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        stats={
            'total': total_count,
            'published': published_count,
            'draft': draft_count,
            'urgent': urgent_count,
            'college_wide': college_wide_count,
            'this_week': this_week_count,
        },
        filters={
            'search': search,
            'priority': priority_filter,
            'category': category_filter,
            'dept_id': dept_id_filter,
            'status': status_filter,
            'target_role': target_role_filter,
        }
    )


@admin_bp.route('/announcements/create', methods=['POST'])
@login_required
@role_required('ADMIN')
def create_announcement():
    from database.models import Announcement
    from datetime import datetime
    from werkzeug.utils import secure_filename
    import os
    import time

    title = request.form.get('title', '').strip()
    message = request.form.get('message', '').strip()
    priority = request.form.get('priority', 'Normal')
    category = request.form.get('category', 'General')
    target_role = (request.form.get('target_role') or 'ALL').strip().upper()
    status_val = (request.form.get('status') or 'PUBLISHED').strip().upper()
    if status_val not in ('PUBLISHED', 'DRAFT', 'SCHEDULED'):
        status_val = 'PUBLISHED'

    dept_id = request.form.get('department_id') or None
    year_id = request.form.get('year_id') or None
    section_id = request.form.get('section_id') or None

    if not title or not message:
        flash('Title and message are required.', 'danger')
        return redirect(url_for('admin.announcements'))

    dept_id = int(dept_id) if dept_id else None
    year_id = int(year_id) if year_id else None
    section_id = int(section_id) if section_id else None

    def _parse_ann_dt(raw_s):
        if not raw_s or not raw_s.strip():
            return None
        for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d'):
            try:
                return datetime.strptime(raw_s.strip(), fmt)
            except ValueError:
                continue
        return None

    publish_date = _parse_ann_dt(request.form.get('publish_date'))
    expiry_date = _parse_ann_dt(request.form.get('expiry_date'))
    if status_val == 'PUBLISHED' and not publish_date:
        publish_date = datetime.utcnow()

    attachment_path = None
    attachment_name = None
    if 'attachment' in request.files and request.files['attachment'].filename != '':
        f = request.files['attachment']
        ext = os.path.splitext(f.filename)[1].lower()
        if ext in ['.pdf', '.docx', '.xlsx', '.jpg', '.jpeg', '.png']:
            upload_dir = os.path.join(current_app.static_folder, 'uploads', 'announcements')
            os.makedirs(upload_dir, exist_ok=True)
            safe_name = f"announcement_{int(time.time())}_{secure_filename(f.filename)}"
            f.save(os.path.join(upload_dir, safe_name))
            attachment_path = f'uploads/announcements/{safe_name}'
            attachment_name = f.filename
        else:
            flash('Invalid file type. Allowed: PDF, DOCX, XLSX, JPG, PNG.', 'warning')

    ann = Announcement(
        title=title,
        message=message,
        priority=priority,
        category=category,
        target_role=target_role,
        status=status_val,
        publish_date=publish_date,
        expiry_date=expiry_date,
        department_id=dept_id,
        year_id=year_id,
        section_id=section_id,
        faculty_id=None,
        created_by_user_id=session.get('user_id'),
        attachment_path=attachment_path,
        attachment_name=attachment_name,
    )
    db.session.add(ann)
    db.session.commit()

    target_str = "College-Wide"
    if dept_id:
        dept_obj = Department.query.get(dept_id)
        target_str = dept_obj.code if dept_obj else f"Dept #{dept_id}"

    log_action('CREATE_ANNOUNCEMENT', f"Admin saved announcement '{title}' (Status: {status_val}, Role: {target_role}, Target: {target_str})")
    flash(f'Announcement "{title}" ({status_val.title()}) saved successfully!', 'success')
    return redirect(url_for('admin.announcements'))


@admin_bp.route('/announcements/<int:ann_id>/edit', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_announcement(ann_id):
    from database.models import Announcement
    from datetime import datetime

    ann = Announcement.query.get(ann_id)
    if not ann:
        flash('Announcement not found.', 'danger')
        return redirect(url_for('admin.announcements'))

    ann.title = request.form.get('title', ann.title).strip()
    ann.message = request.form.get('message', ann.message).strip()
    ann.priority = request.form.get('priority', ann.priority)
    ann.category = request.form.get('category', ann.category)
    ann.target_role = (request.form.get('target_role') or ann.target_role or 'ALL').strip().upper()
    if request.form.get('status'):
        ann.status = request.form.get('status').strip().upper()

    dept_id = request.form.get('department_id') or None
    year_id = request.form.get('year_id') or None
    section_id = request.form.get('section_id') or None

    ann.department_id = int(dept_id) if dept_id else None
    ann.year_id = int(year_id) if year_id else None
    ann.section_id = int(section_id) if section_id else None

    for attr, field in [('publish_date', 'publish_date'), ('expiry_date', 'expiry_date')]:
        raw_v = request.form.get(field)
        if raw_v is not None:
            if not raw_v.strip():
                setattr(ann, attr, None)
            else:
                for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d'):
                    try:
                        setattr(ann, attr, datetime.strptime(raw_v.strip(), fmt))
                        break
                    except ValueError:
                        continue

    db.session.commit()
    log_action('EDIT_ANNOUNCEMENT', f"Admin updated announcement #{ann_id}: '{ann.title}' (Status: {ann.status})")
    flash(f'Announcement "{ann.title}" updated successfully.', 'success')
    return redirect(url_for('admin.announcements'))

@admin_bp.route('/announcements/<int:ann_id>/publish', methods=['POST'])
@login_required
@role_required('ADMIN')
def publish_announcement(ann_id):
    from database.models import Announcement
    from datetime import datetime

    ann = Announcement.query.get(ann_id)
    if not ann:
        flash('Announcement not found.', 'danger')
        return redirect(url_for('admin.announcements'))

    ann.status = 'PUBLISHED'
    ann.publish_date = datetime.utcnow()
    db.session.commit()
    log_action('PUBLISH_ANNOUNCEMENT', f"Admin published announcement #{ann_id}: '{ann.title}'")
    flash(f'Announcement "{ann.title}" is now published.', 'success')
    return redirect(url_for('admin.announcements'))


@admin_bp.route('/announcements/<int:ann_id>/delete', methods=['POST'])
@login_required
@role_required('ADMIN')
def delete_announcement(ann_id):
    from database.models import Announcement
    import os

    ann = Announcement.query.get(ann_id)
    if not ann:
        flash('Announcement not found.', 'danger')
        return redirect(url_for('admin.announcements'))

    title = ann.title
    # Remove attachment file if present
    if ann.attachment_path:
        try:
            file_full_path = os.path.join(current_app.static_folder, ann.attachment_path)
            if os.path.exists(file_full_path):
                os.remove(file_full_path)
        except Exception:
            pass

    db.session.delete(ann)
    db.session.commit()
    log_action('DELETE_ANNOUNCEMENT', f"Admin deleted announcement '{title}' (ID #{ann_id})")
    flash(f'Announcement "{title}" has been permanently deleted.', 'info')
    return redirect(url_for('admin.announcements'))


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


