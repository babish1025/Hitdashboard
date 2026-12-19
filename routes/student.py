import os
import io
from flask import Blueprint, render_template, session, redirect, url_for, flash, request, jsonify, abort, current_app, Response, send_file
from database.models import db, Student, Announcement, LeaveRequest, Subject, SemesterResult, StudentDocument, Assignment, StudentAssignment
from middleware.rbac import login_required, role_required, check_student_access
from services.attendance_service import (
    get_student_overall_attendance_extended, get_student_subject_attendance,
    get_student_attendance_history, parse_attendance_date
)
from services.marks_service import get_student_marks_comprehensive, get_student_semester_results, get_available_marksheets_count
from services.timetable_service import get_class_timetable_weekly, get_today_schedule, get_subject_timetable_details
from services.assignment_service import get_student_assignments, get_assignment_stats, submit_student_assignment
from services.leave_service import submit_leave_request
from middleware.audit import log_action

student_bp = Blueprint('student', __name__, url_prefix='/student')

@student_bp.route('/dashboard')
@login_required
@role_required('STUDENT')
def dashboard():
    student_id = session.get('student_id')
    if not student_id:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('auth.landing'))

    student = Student.query.get(student_id)
    if not student:
        flash('Student record not found.', 'danger')
        return redirect(url_for('auth.landing'))

    # 1. Extended Attendance (excluding Sundays, period-wise breakdown)
    att_subject_id = request.args.get('att_subject_id', type=int)
    att_from_str = request.args.get('att_from_date') or ''
    att_to_str = request.args.get('att_to_date') or ''
    att_from_d, f_err = parse_attendance_date(att_from_str) if att_from_str else (None, None)
    att_to_d, t_err = parse_attendance_date(att_to_str) if att_to_str else (None, None)

    att_data = get_student_overall_attendance_extended(student.id)
    att_overall = att_data['overall']
    att_subjects = get_student_subject_attendance(student.id)
    monthly_att = att_data['monthly_summary']
    recent_att_logs = att_data['recent_logs']
    att_full_history = get_student_attendance_history(
        student.id,
        subject_id=att_subject_id,
        from_date=None if f_err else att_from_d,
        to_date=None if t_err else att_to_d
    )
    student_subjects = Subject.query.filter_by(department_id=student.department_id).order_by(Subject.code.asc()).all()

    # 2. Comprehensive Marks & Semester Results
    marks_data = get_student_marks_comprehensive(student.id)
    semester_results = get_student_semester_results(student.id)
    available_marksheets_cnt = get_available_marksheets_count(student.id)

    # 3. Weekly Timetable & Today's Live Schedule
    weekly_timetable = get_class_timetable_weekly(student.department_id, student.year_id, student.section_id)
    today_schedule = get_today_schedule(student.department_id, student.year_id, student.section_id)

    # 4. Assignments & Stats
    assignments_list = get_student_assignments(student.id)
    assignment_stats = get_assignment_stats(student.id)

    # 5. Department Subjects Count
    total_subjects_count = Subject.query.filter_by(
        department_id=student.department_id,
        year_id=student.year_id
    ).count()

    # 6. Announcements matching student profile
    announcements = Announcement.query.filter(
        (Announcement.department_id == None) | (Announcement.department_id == student.department_id)
    ).order_by(Announcement.created_at.desc()).limit(15).all()

    # 7. Clean Formatted Addresses
    comm_dict = None
    perm_dict = None
    comm_addr = None
    perm_addr = None

    for a in student.addresses:
        address_lines = [getattr(a, f'address_line_{index}', None) for index in range(1, 6)]
        address_lines = [line.strip() for line in address_lines if line and line.strip()]
        parts = [p.strip() for p in [a.door_no, a.street, a.area, a.village, a.city, a.taluk, a.district] if p and p.strip()]
        full_parts = address_lines or parts
        if full_parts and a.state:
            full_parts = full_parts + [a.state]
        full_str = ", ".join(full_parts)
        if full_parts and a.pincode:
            full_str += f" - {a.pincode}"
        if not full_parts:
            full_str = 'Address not provided'
        addr_info = {
            'door': a.door_no or '',
            'street': a.street or '',
            'area': a.area or '',
            'village': a.village or '',
            'city': a.city or '',
            'taluk': a.taluk or '',
            'district': a.district or '',
            'state': a.state or '',
            'pincode': a.pincode or '',
            'full': full_str
        }
        if a.address_type == 'COMMUNICATION':
            comm_dict = addr_info
            comm_addr = full_str if full_str != 'Address not provided' else None
        elif a.address_type == 'PERMANENT':
            perm_dict = addr_info
            perm_addr = full_str if full_str != 'Address not provided' else None

    # 8. Student Batch String
    adm_yr = student.admission_year
    batch_str = f"{adm_yr} - {adm_yr + 4}" if adm_yr else 'Not provided'

    # 9. Quick KPI Stats
    quick_stats = {
        'current_semester': f"Semester {student.semester}" if student.semester else 'Not set',
        'cgpa': student.cgpa,
        'attendance_percentage': att_overall['percentage'],
        'attendance_status': att_overall['status'],
        'total_subjects': total_subjects_count or len(att_subjects),
        'completed_assignments': assignment_stats['completed'],
        'pending_assignments': assignment_stats['pending'],
        'available_marksheets': f"{available_marksheets_cnt} / 8",
        'unread_announcements': len(announcements)
    }

    # 10. Leave requests
    leave_requests = LeaveRequest.query.filter_by(student_id=student.id).order_by(LeaveRequest.created_at.desc()).all()

    return render_template(
        'student/dashboard.html',
        student=student,
        batch_str=batch_str,
        quick_stats=quick_stats,
        att_overall=att_overall,
        att_subjects=att_subjects,
        monthly_att=monthly_att,
        recent_att_logs=recent_att_logs,
        att_full_history=att_full_history,
        student_subjects=student_subjects,
        att_filters={'subject_id': att_subject_id, 'from_date': att_from_str, 'to_date': att_to_str},
        marks_data=marks_data,
        semester_results=semester_results,
        weekly_timetable=weekly_timetable,
        today_schedule=today_schedule,
        assignments=assignments_list,
        assignment_stats=assignment_stats,
        announcements=announcements,
        comm_addr=comm_addr,
        perm_addr=perm_addr,
        comm_dict=comm_dict,
        perm_dict=perm_dict,
        leave_requests=leave_requests
    )

@student_bp.route('/submit-assignment', methods=['POST'])
@login_required
@role_required('STUDENT')
def submit_assignment():
    student_id = session.get('student_id')
    assignment_id = request.form.get('assignment_id', type=int)
    submission_text = request.form.get('submission_text', '').strip()

    file_path = None
    if 'submission_file' in request.files and request.files['submission_file'].filename != '':
        file = request.files['submission_file']
        ext = os.path.splitext(file.filename)[1].lower()
        if ext in ['.pdf', '.zip', '.docx', '.txt', '.py', '.java', '.cpp']:
            upload_dir = os.path.join(current_app.static_folder, 'uploads', 'assignments')
            os.makedirs(upload_dir, exist_ok=True)
            filename = f"stud_{student_id}_asg_{assignment_id}{ext}"
            saved_path = os.path.join(upload_dir, filename)
            file.save(saved_path)
            file_path = f"uploads/assignments/{filename}"

    success, msg = submit_student_assignment(student_id, assignment_id, submission_text, file_path)
    flash(msg, 'success' if success else 'danger')
    return redirect(url_for('student.dashboard'))

@student_bp.route('/download-marksheet/<int:semester>')
@login_required
@role_required('STUDENT')
def download_marksheet(semester):
    """
    Generate or download official semester marksheet.
    """
    student_id = session.get('student_id')
    student = Student.query.get(student_id)
    if not student:
        abort(404)

    sem_res = SemesterResult.query.filter_by(student_id=student.id, semester=semester).first()
    if not sem_res or sem_res.status != 'Published':
        flash(f"Marksheet for Semester {semester} is not yet published.", 'warning')
        return redirect(url_for('student.dashboard'))

    # Generate a clean printable HTML / text document summary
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
    return Response(
        content,
        mimetype="text/plain",
        headers={"Content-disposition": f"attachment; filename=HIT_Marksheet_Sem{semester}_{student.register_no}.txt"}
    )

@student_bp.route('/subject-modal-info', methods=['POST'])
@login_required
@role_required('STUDENT')
def subject_modal_info():
    student_id = session.get('student_id')
    student = Student.query.get(student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student profile not found.'})

    subject_id = request.form.get('subject_id', type=int)
    if not subject_id:
        return jsonify({'success': False, 'message': 'Subject ID required.'})

    details = get_subject_timetable_details(
        student.department_id,
        student.year_id,
        student.section_id,
        subject_id,
        student.id
    )
    return jsonify(details)

@student_bp.route('/apply-leave', methods=['POST'])
@login_required
@role_required('STUDENT')
def apply_leave():
    student_id = session.get('student_id')
    from_d = request.form.get('from_date')
    to_d = request.form.get('to_date')
    reason = request.form.get('reason')
    desc = request.form.get('description')

    if from_d and to_d and reason:
        submit_leave_request(student_id, from_d, to_d, reason, desc)
        flash('Leave application submitted successfully.', 'success')

    return redirect(url_for('student.dashboard'))

@student_bp.route('/directions-clicked', methods=['POST'])
@login_required
def log_directions():
    log_action('DIRECTIONS_CLICKED', f"User opened Google Maps directions for stored address.")
    return {'success': True}

@student_bp.route('/whatsapp-clicked', methods=['POST'])
@login_required
def log_whatsapp():
    log_action('WHATSAPP_CLICKED', f"User clicked WhatsApp chat link.")
    return {'success': True}
