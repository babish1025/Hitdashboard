from flask import Blueprint, request, jsonify, session
from services.ai_query_service import process_ai_query
from services.image_analysis_service import analyze_classroom_image
from services.birthday_service import get_upcoming_birthdays
from services.attendance_service import get_student_overall_attendance
from services.assignment_service import get_assignment_stats
from services.marks_service import get_available_marksheets_count
from services.timetable_service import get_today_schedule
from database.models import Student, Subject, Announcement
from middleware.rbac import login_required, role_required

api_bp = Blueprint('api', __name__, url_prefix='/api')

@api_bp.route('/ai-assistant', methods=['POST'])
@login_required
def ai_assistant():
    from services.ai_query_service import _optional_gemini_polish
    data = request.get_json() or {}
    prompt = data.get('prompt', '').strip()
    if not prompt:
        return jsonify({'text': 'Please type a query.', 'table': [], 'metrics': [], 'type': 'error'})

    user_role = session.get('role')
    user_dept_id = session.get('department_id')
    user_student_id = session.get('student_id')
    user_faculty_id = session.get('faculty_id')
    user_id = session.get('user_id')

    history = session.get('ai_history', [])
    response = process_ai_query(
        prompt, user_role, user_dept_id, user_student_id,
        user_faculty_id=user_faculty_id, user_id=user_id, history=history
    )
    response = _optional_gemini_polish(prompt, user_role, response)

    # Maintain compact conversation context per session (last 6 turns)
    history.append({'role': 'user', 'prompt': prompt})
    history.append({'role': 'assistant', 'type': response.get('type')})
    session['ai_history'] = history[-12:]

    return jsonify(response)

@api_bp.route('/ai-image-analysis', methods=['POST'])
@login_required
def image_analysis():
    if 'image' not in request.files:
        return jsonify({'success': False, 'message': 'No image file uploaded.'})

    file = request.files['image']
    result = analyze_classroom_image(file)
    return jsonify(result)

@api_bp.route('/birthdays')
@login_required
def birthdays_api():
    dept_id = session.get('department_id') if session.get('role') == 'HOD' else None
    data = get_upcoming_birthdays(dept_id=dept_id)
    return jsonify({
        'today': [{'id': s.id, 'name': s.name, 'reg': s.register_no} for s in data['today']],
        'tomorrow': [{'id': s.id, 'name': s.name, 'reg': s.register_no} for s in data['tomorrow']]
    })

@api_bp.route('/student/quick-stats')
@login_required
@role_required('STUDENT')
def student_quick_stats():
    student_id = session.get('student_id')
    student = Student.query.get(student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404

    att = get_student_overall_attendance(student.id)
    asg_stats = get_assignment_stats(student.id)
    marksheets_cnt = get_available_marksheets_count(student.id)
    total_subjects = Subject.query.filter_by(
        department_id=student.department_id,
        year_id=student.year_id
    ).count()

    from services.announcement_service import get_visible_announcements
    ann_cnt = len(get_visible_announcements('STUDENT', student.department_id, student.year_id, student.section_id, limit=50))

    return jsonify({
        'success': True,
        'current_semester': f"Semester {student.semester or 3}",
        'cgpa': student.cgpa or 8.0,
        'attendance_percentage': att['percentage'],
        'attendance_status': att['status'],
        'total_subjects': total_subjects or 6,
        'completed_assignments': asg_stats['completed'],
        'pending_assignments': asg_stats['pending'],
        'available_marksheets': f"{marksheets_cnt} / 8",
        'unread_announcements': ann_cnt
    })

@api_bp.route('/student/today-schedule')
@login_required
@role_required('STUDENT')
def student_today_schedule():
    student_id = session.get('student_id')
    student = Student.query.get(student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404

    schedule = get_today_schedule(student.department_id, student.year_id, student.section_id)
    return jsonify({'success': True, 'schedule': schedule})

@api_bp.route('/college-location')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def college_location_api():
    """Protected API for official college GPS and coordinates (Students forbidden)."""
    from services.location_service import get_college_location
    loc = get_college_location()
    return jsonify({
        'success': True,
        'college_name': loc.college_name,
        'address_line': loc.address_line,
        'city': loc.city,
        'district': loc.district,
        'state': loc.state,
        'pincode': loc.pincode,
        'latitude': loc.latitude,
        'longitude': loc.longitude,
        'official_phone': loc.official_phone,
        'official_email': loc.official_email,
        'website': loc.website,
        'emergency_contact': loc.emergency_contact
    })

@api_bp.route('/college-contact')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def college_contact_api():
    """Protected API for official college communication contacts (Students forbidden)."""
    from services.location_service import get_college_location
    loc = get_college_location()
    return jsonify({
        'success': True,
        'official_phone': loc.official_phone,
        'official_email': loc.official_email,
        'website': loc.website,
        'emergency_contact': loc.emergency_contact
    })

@api_bp.route('/admin/students/<identifier>/full-details')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def admin_student_full_details(identifier):
    """Secure endpoint returning comprehensive normalized profile, academic, timetable, and marksheet details with RBAC."""
    from services.student_service import get_student_full_profile_details
    from database.models import Student
    
    role = session.get('role')
    user_dept_id = session.get('department_id')
    
    # Department RBAC enforcement for HOD / Faculty
    if role in ['HOD', 'FACULTY'] and user_dept_id:
        student = None
        if str(identifier).isdigit():
            student = Student.query.get(int(identifier))
        else:
            student = Student.query.filter_by(register_no=str(identifier)).first()
            
        if student and student.department_id != user_dept_id:
            return jsonify({'success': False, 'message': 'Access denied: Student is not in your assigned department.'}), 403

    payload, err = get_student_full_profile_details(identifier)
    if err:
        return jsonify({'success': False, 'message': err}), 404
    return jsonify(payload)

@api_bp.route('/directions-clicked', methods=['POST'])
@login_required
def api_directions_clicked():
    """Secure audit log for Google Maps directions route launches without storing sensitive locations."""
    from middleware.audit import log_action
    log_action('DIRECTIONS_CLICKED', f"User {session.get('username')} opened Google Maps directions.")
    return jsonify({'success': True})

@api_bp.route('/admin/students/<int:student_id>/reveal-aadhaar', methods=['POST'])
@login_required
@role_required('ADMIN')
def admin_reveal_aadhaar(student_id):
    """Secure Aadhaar reveal for authorized administrators with audit trail."""
    student = Student.query.get(student_id)
    if not student or not student.aadhaar_no:
        return jsonify({'success': False, 'message': 'Aadhaar record not found.'}), 404
    from middleware.audit import log_action
    log_action('AADHAAR_REVEAL_ADMIN', f"Admin revealed Aadhaar for student {student.register_no}")
    return jsonify({'success': True, 'aadhaar': student.aadhaar_no})

@api_bp.route('/admin/students/<int:student_id>/edit', methods=['POST'])
@login_required
@role_required('ADMIN')
def admin_edit_student_api(student_id):
    """Comprehensive Admin student edit endpoint accepting form-data and files."""
    from services.student_service import update_student
    
    # Collect form data or JSON
    if request.is_json:
        data = request.get_json() or {}
        photo_file = None
    else:
        data = request.form.to_dict()
        photo_file = request.files.get('photo')

    success, msg = update_student(student_id, data, photo_file=photo_file)
    if not success:
        return jsonify({'success': False, 'message': msg}), 400

    return jsonify({
        'success': True,
        'message': msg or 'Student details updated successfully.'
    })


