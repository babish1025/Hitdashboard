import os
import io
import csv
import pandas as pd
from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file, current_app, Response, session, abort
from config import get_college_today
from database.models import (
    db, Department, Faculty, Student, Year, Section, Subject,
    Timetable, AuditLog, Role, User, CollegeLocation, SemesterResult,
    AttendanceSession, AttendanceRecord, FacultySubjectAssignment, StudentImportHistory
)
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
from services.attendance_service import (
    get_student_overall_attendance, get_live_attendance_stats,
    get_attendance_audit_history, update_session_attendance,
    get_session_stats, VALID_PERIODS, PERIOD_LABELS, parse_attendance_date
)
from services.import_service import (
    process_student_import_file, commit_student_import, commit_student_import_detailed,
    generate_import_template, generate_import_error_report,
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
    live_att_stats = get_live_attendance_stats()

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
        departments=departments,
        live_att_stats=live_att_stats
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

@admin_bp.route('/hods/create', methods=['POST'])
@login_required
@role_required('ADMIN')
def create_hod():
    data = request.form.to_dict()
    if not data.get('designation'):
        data['designation'] = 'Head of Department'
    fac, err = create_faculty(data)
    if err:
        flash(err, 'danger')
        return redirect(url_for('admin.hods'))
    success, msg = assign_hod(fac.id)
    if success:
        flash(f'New HOD {fac.name} ({fac.faculty_id_code}) created and assigned successfully.', 'success')
    else:
        flash(f'Faculty {fac.name} created, but HOD assignment failed: {msg}', 'warning')
    return redirect(url_for('admin.hods'))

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
    return render_template('admin/faculty_profile.html', faculty=faculty_obj, subjects=assigned_subjects, departments=Department.query.all())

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
    flash(msg, 'success' if success else 'danger')
    return redirect(url_for('admin.faculty'))

@admin_bp.route('/faculty/bulk-delete', methods=['POST'])
@login_required
@role_required('ADMIN')
def bulk_delete_faculty():
    faculty_ids = request.form.getlist('faculty_ids')
    if not faculty_ids:
        flash('No faculty members selected.', 'warning')
        return redirect(url_for('admin.faculty'))
    deleted_count = 0
    for fid in faculty_ids:
        success, _ = delete_faculty(int(fid))
        if success:
            deleted_count += 1
    flash(f'Successfully deleted {deleted_count} faculty member(s).', 'success')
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
            photo_file = request.files.get('photo')
            ok, msg = update_student(student_id, request.form.to_dict(), photo_file=photo_file)
            if ok:
                flash(msg or 'Student updated successfully.', 'success')
            else:
                flash(msg or 'Failed to update student.', 'danger')
        else:
            flash('Only HODs are permitted to create new student accounts in their assigned department.', 'danger')
            return redirect(url_for('admin.students'))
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
        dist = next((address.district for address in s.addresses if address.district), '')
        st = next((address.state for address in s.addresses if address.state), '')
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


@admin_bp.route('/students/bulk-delete', methods=['POST'])
@login_required
@role_required('ADMIN')
def bulk_delete_students():
    raw_ids = request.form.getlist('student_ids')
    if not raw_ids:
        raw_str = request.form.get('student_ids_csv', '')
        raw_ids = [x.strip() for x in raw_str.split(',') if x.strip()]
    deleted_count = 0
    for sid in raw_ids:
        try:
            soft_delete_student(int(sid))
            deleted_count += 1
        except (ValueError, TypeError):
            continue
    if deleted_count:
        log_action('BULK_DELETE_STUDENTS', f"Soft-deleted {deleted_count} students")
        flash(f'{deleted_count} student(s) moved to Trash.', 'info')
    else:
        flash('No students selected for deletion.', 'warning')
    return redirect(url_for('admin.students'))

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

def _student_import_scope():
    role = (session.get('role') or '').upper()
    if role == 'ADMIN':
        return {'role': role, 'department_id': None, 'classes': None, 'faculty': None}
    if role not in ('HOD', 'FACULTY'):
        return None
    faculty = Faculty.query.get(session.get('faculty_id')) if session.get('faculty_id') else None
    if not faculty:
        faculty = Faculty.query.filter_by(user_id=session.get('user_id')).first()
    if not faculty:
        return None
    if role == 'HOD':
        return {'role': role, 'department_id': faculty.department_id, 'classes': None, 'faculty': faculty}
    assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty.id).all()
    allowed_classes = {(row.year_id, row.section_id) for row in assignments}
    if not allowed_classes and faculty.advisor_year_id and faculty.advisor_section_id:
        allowed_classes.add((faculty.advisor_year_id, faculty.advisor_section_id))
    return {'role': role, 'department_id': faculty.department_id, 'classes': allowed_classes, 'faculty': faculty}


def _record_in_import_scope(record, scope):
    if scope['department_id'] is not None and int(record.get('department_id') or 0) != int(scope['department_id']):
        return False
    if scope['classes'] is not None:
        return (int(record.get('year_id') or 0), int(record.get('section_id') or 0)) in scope['classes']
    return True


def _enforce_import_scope(summary, scope):
    if scope['role'] == 'ADMIN':
        return summary
    permitted, invalid = [], list(summary.get('invalid_records', []))
    for record in summary.get('valid_records', []):
        if _record_in_import_scope(record, scope):
            permitted.append(record)
        else:
            invalid.append({'row': record.get('row'), 'reg_no': record.get('register_no'), 'name': record.get('name'),
                            'reason': 'Department or class is outside your import permissions.'})
    duplicates = []
    for duplicate in summary.get('duplicate_records', []):
        row_data = duplicate.get('record_data') or {}
        if _record_in_import_scope(row_data, scope):
            duplicates.append(duplicate)
        else:
            invalid.append({'row': duplicate.get('row'), 'reg_no': duplicate.get('reg_no'), 'name': duplicate.get('name'),
                            'reason': 'Department or class is outside your import permissions.'})
    summary['valid_records'] = permitted
    summary['duplicate_records'] = duplicates
    summary['invalid_records'] = invalid
    summary['valid_count'] = len(permitted)
    summary['duplicate_count'] = len(duplicates)
    summary['invalid_count'] = len(invalid)
    return summary


@admin_bp.route('/import-students', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def import_students():
    import json
    import uuid
    from werkzeug.utils import secure_filename

    scope = _student_import_scope()
    if not scope or (scope['classes'] is not None and not scope['classes']):
        abort(403)
    allowed_department = Department.query.get(scope['department_id']) if scope['department_id'] else None

    def _render_import(**context):
        if scope['role'] == 'ADMIN':
            departments = Department.query.filter_by(is_active=True).all()
            years = Year.query.order_by(Year.year_number).all()
            sections = Section.query.order_by(Section.section_name).all()
        else:
            departments = [allowed_department] if allowed_department else []
            years = Year.query.filter(Year.id.in_({row[0] for row in scope['classes']})).order_by(Year.year_number).all() if scope['classes'] else Year.query.order_by(Year.year_number).all()
            sections = Section.query.filter(Section.id.in_({row[1] for row in scope['classes']})).order_by(Section.section_name).all() if scope['classes'] else Section.query.order_by(Section.section_name).all()
        context.update(departments=departments, years=years, sections=sections, import_role=scope['role'])
        return render_template('admin/import_students.html', **context)

    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file uploaded.', 'danger')
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            flash('No file selected.', 'danger')
            return redirect(request.url)

        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ('.csv', '.xlsx', '.xls'):
            flash('Invalid file format. Please upload a CSV or XLSX file.', 'danger')
            return redirect(request.url)

        upload_dir = current_app.config['UPLOAD_FOLDER']
        os.makedirs(upload_dir, exist_ok=True)
        file_path = os.path.join(upload_dir, f"{uuid.uuid4().hex}_{secure_filename(file.filename)}")
        file.save(file_path)

        try:
            mappings = {
                key.removeprefix('mapping_'): value.strip()
                for key, value in request.form.items()
                if key.startswith('mapping_') and value.strip()
            }
            academic_defaults = {
                'department': request.form.get('academic_department', '').strip(),
                'year': request.form.get('academic_year', '').strip(),
                'section': request.form.get('academic_section', '').strip(),
            }
            if allowed_department and academic_defaults['department'].upper() not in (allowed_department.code.upper(), allowed_department.name.upper()):
                flash('Select your assigned department for this import.', 'danger')
                return _render_import()
            summary, err = process_student_import_file(
                file_path, mappings=mappings, academic_defaults=academic_defaults
            )
            if err:
                flash(err, 'danger')
                return _render_import()

            summary = _enforce_import_scope(summary, scope)

            preview_token = uuid.uuid4().hex
            preview_dir = os.path.join(upload_dir, 'import_previews')
            os.makedirs(preview_dir, exist_ok=True)
            preview_path = os.path.join(preview_dir, f"{preview_token}.json")
            summary['_owner_id'] = session.get('user_id')
            summary['_owner_role'] = scope['role']
            summary['filename'] = secure_filename(file.filename) or file.filename
            summary['_scope'] = {'department_id': scope['department_id'], 'classes': sorted(list(scope['classes'])) if scope['classes'] is not None else None}
            with open(preview_path, 'w', encoding='utf-8') as preview_file:
                json.dump(summary, preview_file)

            flash(
                f"Validation complete: {summary['valid_count']} valid, "
                f"{summary['duplicate_count']} duplicate, {summary['invalid_count']} invalid.",
                'info',
            )
            return _render_import(
                summary=summary,
                preview_token=preview_token,
                preview_mode=True,
            )
        finally:
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception:
                    pass

    return _render_import()

@admin_bp.route('/import-students/confirm', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def confirm_import_students():
    import json
    token = (request.form.get('preview_token') or '').strip()
    if not token or not token.isalnum():
        flash('Invalid or expired import preview.', 'danger')
        return redirect(url_for('admin.import_students'))

    preview_path = os.path.join(
        current_app.config['UPLOAD_FOLDER'], 'import_previews', f"{token}.json"
    )
    if not os.path.exists(preview_path):
        flash('Import preview expired or already processed.', 'warning')
        return redirect(url_for('admin.import_students'))

    with open(preview_path, 'r', encoding='utf-8') as preview_file:
        summary = json.load(preview_file)

    scope = _student_import_scope()
    if not scope or summary.get('_owner_id') != session.get('user_id') or summary.get('_owner_role') != scope['role']:
        abort(403)
    if summary.get('_processed'):
        flash('This import preview has already been confirmed.', 'warning')
        return redirect(url_for('admin.import_students'))
    summary = _enforce_import_scope(summary, scope)

    confirm_overwrite = request.form.get('confirm_overwrite') in ('on', 'true', '1', 'yes')
    result = commit_student_import_detailed(
        summary.get('valid_records', []),
        duplicate_records=summary.get('duplicate_records', []),
        confirm_overwrite=confirm_overwrite,
    )
    invalid_cnt = summary.get('invalid_count', 0)
    if result['failed_count'] == 0 and invalid_cnt == 0:
        import_status = 'Completed'
    elif result['imported_count'] > 0 or result['updated_count'] > 0:
        import_status = 'Completed with Errors'
    elif result['skipped_duplicates'] > 0 and result['failed_count'] == 0:
        import_status = 'Skipped Duplicates'
    else:
        import_status = 'Failed'

    try:
        db.session.add(StudentImportHistory(
            performed_by_id=session.get('user_id'),
            performed_by=session.get('username') or 'unknown',
            role=scope['role'],
            scope_data=json.dumps(summary.get('_scope') or {}),
            total_rows=summary.get('total_rows', 0),
            imported_count=result['imported_count'],
            updated_count=result['updated_count'],
            skipped_duplicates=result['skipped_duplicates'],
            invalid_count=invalid_cnt,
            failed_count=result['failed_count'],
            filename=summary.get('filename') or 'unknown',
            status=import_status,
        ))
        summary['failed_rows'] = result['failed_rows']
        summary['_processed'] = True
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception('Failed to record import history or finalize import: %s', exc)
        flash('Database error while finalizing import. Please check logs and retry.', 'danger')
        return redirect(url_for('admin.import_students'))
    with open(preview_path, 'w', encoding='utf-8') as preview_file:
        json.dump(summary, preview_file)

    flash(
        f"Import complete: {result['imported_count']} imported, "
        f"{result['updated_count']} updated, {result['skipped_duplicates']} duplicates skipped, "
        f"{result['failed_count']} failed.",
        'success' if result['failed_count'] == 0 else 'warning',
    )
    if scope['role'] == 'ADMIN':
        departments = Department.query.filter_by(is_active=True).all()
        years = Year.query.order_by(Year.year_number).all()
        sections = Section.query.order_by(Section.section_name).all()
    else:
        departments = [Department.query.get(scope['department_id'])] if scope['department_id'] else []
        years = Year.query.filter(Year.id.in_({row[0] for row in scope['classes']})).order_by(Year.year_number).all() if scope['classes'] else Year.query.order_by(Year.year_number).all()
        sections = Section.query.filter(Section.id.in_({row[1] for row in scope['classes']})).order_by(Section.section_name).all() if scope['classes'] else Section.query.order_by(Section.section_name).all()
    return render_template(
        'admin/import_students.html',
        summary=summary,
        import_result=result,
        preview_token=token,
        preview_mode=False,
        departments=departments,
        years=years,
        sections=sections,
        import_role=scope['role'],
    )

@admin_bp.route('/import-students/template/<file_format>')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def student_import_template(file_format):
    stream, filename = generate_import_template(file_format)
    mime = (
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        if file_format.lower() in ('xlsx', 'excel')
        else 'text/csv'
    )
    return send_file(stream, mimetype=mime, as_attachment=True, download_name=filename)

@admin_bp.route('/import-students/error-report/<token>')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def download_import_error_report(token):
    import json
    if not token or not token.isalnum():
        flash('Invalid error report token.', 'danger')
        return redirect(url_for('admin.import_students'))
    preview_path = os.path.join(
        current_app.config['UPLOAD_FOLDER'], 'import_previews', f"{token}.json"
    )
    if not os.path.exists(preview_path):
        flash('Error report not found.', 'warning')
        return redirect(url_for('admin.import_students'))
    with open(preview_path, 'r', encoding='utf-8') as preview_file:
        summary = json.load(preview_file)
    scope = _student_import_scope()
    if not scope or (summary.get('_owner_id') != session.get('user_id') and scope['role'] != 'ADMIN'):
        abort(403)
    fmt = request.args.get('format', 'csv')
    stream, filename = generate_import_error_report(
        summary.get('invalid_records', []),
        summary.get('duplicate_records', []),
        summary.get('failed_rows', []),
        fmt,
    )
    mime = (
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        if fmt.lower() in ('xlsx', 'excel')
        else 'text/csv'
    )
    return send_file(stream, mimetype=mime, as_attachment=True, download_name=filename)


@admin_bp.route('/import-history')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def student_import_history():
    import json
    scope = _student_import_scope()
    if not scope:
        abort(403)
    query = StudentImportHistory.query
    if scope['role'] == 'FACULTY':
        query = query.filter_by(performed_by_id=session.get('user_id'))
    rows = query.order_by(StudentImportHistory.created_at.desc()).limit(500).all()
    if scope['role'] == 'HOD':
        visible = []
        for row in rows:
            try:
                stored_scope = json.loads(row.scope_data or '{}')
            except (TypeError, ValueError):
                continue
            if stored_scope.get('department_id') == scope['department_id']:
                visible.append(row)
        rows = visible
    return render_template('admin/import_history.html', import_history=rows, import_role=scope['role'])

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
        query = query.outerjoin(Faculty, Faculty.user_id == User.id).outerjoin(
            Student, Student.user_id == User.id
        ).filter(
            (User.username.ilike(sq)) |
            (Faculty.email.ilike(sq)) |
            (Faculty.name.ilike(sq)) |
            (Student.email.ilike(sq)) |
            (Student.name.ilike(sq))
        )
        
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
        flash(f"Account '{user.username}' {status_str}.", "info")
    return redirect(url_for('admin.users'))

@admin_bp.route('/user/<int:user_id>/edit-username', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD')
def edit_user_username(user_id):
    """Update a user's login username with uniqueness validation."""
    user = User.query.get(user_id)
    if not user:
        flash('User account not found.', 'danger')
        return redirect(request.referrer or url_for('admin.users'))
    if session.get('role') == 'HOD':
        if not user.student_profile or user.student_profile.department_id != session.get('department_id'):
            abort(403)
    new_username = (request.form.get('username') or '').strip()
    if not new_username:
        flash('Username cannot be empty.', 'danger')
        return redirect(url_for('admin.users'))
    existing = User.query.filter(User.username == new_username, User.id != user.id).first()
    if existing:
        flash(f"Username '{new_username}' is already taken.", 'danger')
        return redirect(url_for('admin.users'))
    old_username = user.username
    user.username = new_username
    db.session.commit()
    log_action('EDIT_USERNAME', f"Updated username for User ID {user.id} from '{old_username}' to '{new_username}'.")
    flash(f"Username updated to '{new_username}'.", 'success')
    return redirect(url_for('admin.users'))

@admin_bp.route('/user/<int:user_id>/reset-password', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD')
def reset_user_password(user_id):
    """Securely reset a user's password (custom or generated temporary password) and require change on next login."""
    import secrets
    import string
    from werkzeug.security import generate_password_hash
    user = User.query.get(user_id)
    if not user:
        flash('User account not found.', 'danger')
        return redirect(url_for('admin.users'))
    custom_pw = (request.form.get('new_password') or '').strip()
    if custom_pw:
        temp_pw = custom_pw
    else:
        alphabet = string.ascii_letters + string.digits
        temp_pw = ''.join(secrets.choice(alphabet) for _ in range(10))
    user.password_hash = generate_password_hash(temp_pw)
    user.must_change_password = True
    db.session.commit()
    log_action('RESET_USER_PASSWORD', f"Password reset for user '{user.username}' (ID {user.id}); must_change_password=True.")
    flash(f"Password reset for '{user.username}'. Temporary password (shown once): {temp_pw}", 'success')
    return redirect(url_for('admin.users'))

@admin_bp.route('/users/bulk-action', methods=['POST'])
@login_required
@role_required('ADMIN')
def bulk_user_action():
    """Bulk activate, deactivate, or delete selected user accounts (excluding self)."""
    user_ids = request.form.getlist('user_ids')
    action = request.form.get('action', 'deactivate')
    if not user_ids:
        flash('No user accounts selected.', 'warning')
        return redirect(url_for('admin.users'))
    current_uid = session.get('user_id')
    processed = 0
    for uid_str in user_ids:
        uid = int(uid_str)
        if uid == current_uid:
            continue
        u = User.query.get(uid)
        if not u:
            continue
        if action == 'activate':
            u.is_active = True
            processed += 1
        elif action == 'deactivate':
            u.is_active = False
            processed += 1
        elif action == 'delete':
            if u.student_profile or u.faculty_profile:
                u.is_active = False
            else:
                db.session.delete(u)
            processed += 1
    db.session.commit()
    log_action('BULK_USER_ACTION', f"Performed '{action}' on {processed} user account(s).")
    flash(f"Bulk action '{action}' applied to {processed} account(s).", 'success')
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
    from datetime import timedelta

    # --- Filters ---
    search = request.args.get('search', '').strip()
    priority_filter = request.args.get('priority', '').strip()
    category_filter = request.args.get('category', '').strip()
    dept_id_filter = request.args.get('dept_id', '').strip()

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
    if dept_id_filter == '0':
        query = query.filter(Announcement.department_id == None)
    elif dept_id_filter:
        try:
            query = query.filter(Announcement.department_id == int(dept_id_filter))
        except ValueError:
            pass

    all_announcements = query.order_by(Announcement.created_at.desc()).all()

    # --- Stats ---
    from datetime import datetime, timedelta
    one_week_ago = datetime.utcnow() - timedelta(days=7)
    total_count = Announcement.query.count()
    urgent_count = Announcement.query.filter_by(priority='Urgent').count()
    college_wide_count = Announcement.query.filter(
        Announcement.department_id == None,
        Announcement.year_id == None,
        Announcement.section_id == None
    ).count()
    this_week_count = Announcement.query.filter(Announcement.created_at >= one_week_ago).count()

    # Pre-load related data for dropdown selects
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
            'urgent': urgent_count,
            'college_wide': college_wide_count,
            'this_week': this_week_count,
        },
        filters={
            'search': search,
            'priority': priority_filter,
            'category': category_filter,
            'dept_id': dept_id_filter,
        }
    )


@admin_bp.route('/announcements/create', methods=['POST'])
@login_required
@role_required('ADMIN')
def create_announcement():
    from database.models import Announcement
    import os

    title = request.form.get('title', '').strip()
    message = request.form.get('message', '').strip()
    priority = request.form.get('priority', 'Normal')
    category = request.form.get('category', 'General')
    dept_id = request.form.get('department_id') or None
    year_id = request.form.get('year_id') or None
    section_id = request.form.get('section_id') or None

    if not title or not message:
        flash('Title and message are required.', 'danger')
        return redirect(url_for('admin.announcements'))

    # Convert empty strings to None for FK fields
    dept_id = int(dept_id) if dept_id else None
    year_id = int(year_id) if year_id else None
    section_id = int(section_id) if section_id else None

    # Determine the faculty_id for the admin user (use first faculty or None)
    # For admin-created announcements, we use None for faculty_id
    # (model has been updated to allow NULL)
    attachment_path = None
    attachment_name = None
    if 'attachment' in request.files and request.files['attachment'].filename != '':
        f = request.files['attachment']
        ext = os.path.splitext(f.filename)[1].lower()
        if ext in ['.pdf', '.docx', '.xlsx', '.jpg', '.jpeg', '.png']:
            upload_dir = os.path.join(current_app.static_folder, 'uploads', 'announcements')
            os.makedirs(upload_dir, exist_ok=True)
            import time
            safe_name = f"announcement_{int(time.time())}{ext}"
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
        department_id=dept_id,
        year_id=year_id,
        section_id=section_id,
        faculty_id=None,
        attachment_path=attachment_path,
        attachment_name=attachment_name,
    )
    db.session.add(ann)
    db.session.commit()

    target_str = "College-Wide"
    if dept_id:
        dept_obj = Department.query.get(dept_id)
        target_str = dept_obj.code if dept_obj else f"Dept #{dept_id}"

    log_action('CREATE_ANNOUNCEMENT', f"Admin published announcement '{title}' (Priority: {priority}, Target: {target_str})")
    flash(f'Announcement "{title}" published successfully!', 'success')
    return redirect(url_for('admin.announcements'))


@admin_bp.route('/announcements/<int:ann_id>/edit', methods=['POST'])
@login_required
@role_required('ADMIN')
def edit_announcement(ann_id):
    from database.models import Announcement

    ann = Announcement.query.get(ann_id)
    if not ann:
        flash('Announcement not found.', 'danger')
        return redirect(url_for('admin.announcements'))

    ann.title = request.form.get('title', ann.title).strip()
    ann.message = request.form.get('message', ann.message).strip()
    ann.priority = request.form.get('priority', ann.priority)
    ann.category = request.form.get('category', ann.category)

    dept_id = request.form.get('department_id') or None
    year_id = request.form.get('year_id') or None
    section_id = request.form.get('section_id') or None

    ann.department_id = int(dept_id) if dept_id else None
    ann.year_id = int(year_id) if year_id else None
    ann.section_id = int(section_id) if section_id else None

    db.session.commit()
    log_action('EDIT_ANNOUNCEMENT', f"Admin updated announcement #{ann_id}: '{ann.title}'")
    flash(f'Announcement "{ann.title}" updated successfully.', 'success')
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


@admin_bp.route('/attendance', methods=['GET', 'POST'])
@login_required
@role_required('ADMIN')
def attendance():
    """College-Wide Attendance Monitoring, Department Filtering, Inspection & Manual Correction."""
    today_str = get_college_today().strftime('%Y-%m-%d')
    sel_date = request.args.get('date') or request.form.get('date') or today_str
    sel_dept = request.args.get('department_id', type=int)
    sel_year = request.args.get('year_id', type=int)
    sel_sec = request.args.get('section_id', type=int)
    sel_sub = request.args.get('subject_id', type=int)
    sel_period = request.args.get('period_number', type=int)
    search_query = (request.args.get('search') or '').strip()

    if request.method == 'POST':
        session_id = request.form.get('session_id', type=int)
        reason = request.form.get('correction_reason', '').strip()
        sess_obj = AttendanceSession.query.get(session_id) if session_id else None
        if not sess_obj:
            flash('Attendance session not found.', 'danger')
            return redirect(url_for('admin.attendance', date=sel_date))

        records_dict = {}
        for key, val in request.form.items():
            if key.startswith('status_'):
                records_dict[int(key.split('_')[1])] = val

        _, changed_cnt, err = update_session_attendance(
            sess_obj.id, records_dict, updated_by_user_id=session.get('user_id'), reason=reason
        )
        if err:
            flash(err, 'danger')
        else:
            flash(f'Attendance updated successfully ({changed_cnt} correction(s) recorded in audit log).', 'success')
        return redirect(url_for(
            'admin.attendance',
            date=sess_obj.date.strftime('%Y-%m-%d'),
            department_id=sess_obj.department_id,
            year_id=sess_obj.year_id,
            section_id=sess_obj.section_id,
            subject_id=sess_obj.subject_id,
            period_number=sess_obj.period_number
        ))

    live_stats = get_live_attendance_stats(
        target_date=sel_date, dept_id=sel_dept,
        year_id=sel_year, section_id=sel_sec, period_number=sel_period
    )

    parsed_d, d_err = parse_attendance_date(sel_date)
    sess_query = AttendanceSession.query
    if not d_err:
        sess_query = sess_query.filter_by(date=parsed_d)
    if sel_dept:
        sess_query = sess_query.filter_by(department_id=sel_dept)
    if sel_year:
        sess_query = sess_query.filter_by(year_id=sel_year)
    if sel_sec:
        sess_query = sess_query.filter_by(section_id=sel_sec)
    if sel_sub:
        sess_query = sess_query.filter_by(subject_id=sel_sub)
    if sel_period in VALID_PERIODS:
        sess_query = sess_query.filter_by(period_number=sel_period)

    matched_sessions = sess_query.order_by(AttendanceSession.period_number.asc(), AttendanceSession.id.asc()).all()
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

    departments_list = Department.query.filter_by(is_active=True).order_by(Department.code.asc()).all()
    years_list = Year.query.order_by(Year.year_number.asc()).all()
    sections_list = Section.query.order_by(Section.section_name.asc()).all()
    subjects_query = Subject.query
    if sel_dept:
        subjects_query = subjects_query.filter_by(department_id=sel_dept)
    subjects_list = subjects_query.order_by(Subject.code.asc()).all()
    audit_history = get_attendance_audit_history(dept_id=sel_dept, limit=30)

    return render_template(
        'admin/attendance.html',
        live_stats=live_stats,
        matched_sessions=matched_sessions,
        inspect_session=inspect_session,
        inspect_records=inspect_records,
        inspect_stats=inspect_stats,
        departments=departments_list,
        years=years_list,
        sections=sections_list,
        subjects=subjects_list,
        periods=VALID_PERIODS,
        period_labels=PERIOD_LABELS,
        sel_date=sel_date,
        sel_dept=sel_dept,
        sel_year=sel_year,
        sel_sec=sel_sec,
        sel_sub=sel_sub,
        sel_period=sel_period,
        search_query=search_query,
        audit_history=audit_history
    )


