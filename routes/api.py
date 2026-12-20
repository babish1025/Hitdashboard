from flask import Blueprint, request, jsonify, session
from services.ai_query_service import process_ai_query
from services.image_analysis_service import analyze_classroom_image
from services.birthday_service import get_upcoming_birthdays
from services.attendance_service import get_student_overall_attendance
from services.assignment_service import get_assignment_stats
from services.marks_service import get_available_marksheets_count
from services.timetable_service import get_today_schedule
from database.models import db, Student, Subject, Announcement
from middleware.rbac import login_required, role_required
from routes.documents import can_access_student

api_bp = Blueprint('api', __name__, url_prefix='/api')


@api_bp.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint with safe database identity and counts (no secrets)."""
    from urllib.parse import urlparse
    from flask import current_app
    from sqlalchemy import text
    from database.models import Faculty, Department, User

    uri = current_app.config.get('SQLALCHEMY_DATABASE_URI', '')
    parsed = urlparse(uri)
    db_host = parsed.hostname or 'local-sqlite'
    db_name = (parsed.path or '').lstrip('/') or 'unknown'
    engine_type = current_app.config.get('DB_ENGINE_TYPE', 'unknown')

    try:
        db.session.execute(text('SELECT 1'))
        schema_name = 'main'
        if 'postgresql' in uri:
            schema_name = db.session.execute(text('SELECT current_schema()')).scalar() or 'public'
        counts = {
            'students': Student.query.filter_by(is_deleted=False).count(),
            'faculty': Faculty.query.count(),
            'hods': Faculty.query.filter_by(is_hod=True).count(),
            'departments': Department.query.count(),
            'active_accounts': User.query.filter_by(is_active=True).count(),
        }
        return jsonify({
            'status': 'ok',
            'database': 'connected',
            'engine': engine_type,
            'db_host': db_host,
            'db_name': db_name,
            'schema': schema_name,
            'counts': counts,
        }), 200
    except Exception as exc:
        return jsonify({
            'status': 'error',
            'database': 'disconnected',
            'engine': engine_type,
            'db_host': db_host,
            'detail': str(exc),
        }), 500

@api_bp.route('/ai-assistant', methods=['POST'])
@login_required
def ai_assistant():
    data = request.get_json() or {}
    prompt = data.get('prompt', '')
    if not prompt:
        return jsonify({'text': 'Please type a query.', 'type': 'error'})

    user_role = session.get('role')
    user_dept_id = session.get('department_id')
    user_student_id = session.get('student_id')

    response = process_ai_query(prompt, user_role, user_dept_id, user_student_id)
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

    ann_cnt = Announcement.query.filter(
        (Announcement.department_id == None) | (Announcement.department_id == student.department_id)
    ).count()

    return jsonify({
        'success': True,
        'current_semester': f"Semester {student.semester}" if student.semester else 'Not set',
        'cgpa': student.cgpa,
        'attendance_percentage': att['percentage'],
        'attendance_status': att['status'],
        'total_subjects': total_subjects,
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
    
    student = None
    if str(identifier).isdigit():
        student = Student.query.get(int(identifier))
    else:
        student = Student.query.filter_by(register_no=str(identifier).strip().upper()).first()
    if student and not can_access_student(student):
        return jsonify({'success': False, 'message': 'Access denied: Student is outside your assigned department or class.'}), 403

    payload, err = get_student_full_profile_details(identifier)
    if err:
        return jsonify({'success': False, 'message': err}), 404
    return jsonify(payload)


@api_bp.route('/student/profile')
@login_required
@role_required('STUDENT')
def student_profile_api():
    """Return the authenticated student's own comprehensive profile only."""
    from services.student_service import get_student_full_profile_details
    student_id = session.get('student_id')
    if not student_id:
        return jsonify({'success': False, 'message': 'Student profile is not linked to this account.'}), 404
    payload, error = get_student_full_profile_details(student_id)
    if error:
        return jsonify({'success': False, 'message': error}), 404
    return jsonify(payload)


def _profile_number(data, key, minimum, maximum):
    value = data.get(key)
    if value in (None, ''):
        return None
    number = float(value)
    if not minimum <= number <= maximum:
        raise ValueError(f'{key.replace("_", " ").title()} must be between {minimum} and {maximum}.')
    return number


@api_bp.route('/students/<int:student_id>/academic-records')
@login_required
def student_academic_records(student_id):
    from services.student_service import get_student_full_profile_details
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student):
        return jsonify({'success': False, 'message': 'Access denied.'}), 403
    payload, error = get_student_full_profile_details(student.id)
    if error:
        return jsonify({'success': False, 'message': error}), 404
    return jsonify({key: payload.get(key) for key in (
        'success', 'academic', 'qualifications', 'goals', 'residence',
        'semester_records', 'subject_results', 'counselling', 'marksheets'
    )})


@api_bp.route('/students/<int:student_id>/goals', methods=['PUT', 'POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def update_student_goals(student_id):
    from database.models import StudentGoal
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'Access denied for this student.'}), 403
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        goal = StudentGoal.query.filter_by(student_id=student.id).first()
        if not goal:
            goal = StudentGoal(student_id=student.id)
            db.session.add(goal)
        for key in ('personal_goal', 'academic_goal', 'career_objective', 'placement_goal'):
            if key in data:
                setattr(goal, key, (str(data.get(key) or '').strip()[:4000] or None))
        goal.target_percentage = _profile_number(data, 'target_percentage', 0, 100) if 'target_percentage' in data else goal.target_percentage
        goal.target_cgpa = _profile_number(data, 'target_cgpa', 0, 10) if 'target_cgpa' in data else goal.target_cgpa
        db.session.commit()
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 400
    return jsonify({'success': True, 'message': 'Student goals saved.'})


@api_bp.route('/students/<int:student_id>/counselling', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def create_counselling_record(student_id):
    from datetime import datetime
    from database.models import StudentCounsellingRecord
    from middleware.audit import log_action
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'Access denied for this student.'}), 403
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        semester = int(data.get('semester', student.semester or 1))
        if semester not in range(1, 9):
            raise ValueError('Semester must be between 1 and 8.')
        test = (data.get('test') or '').strip().upper() or None
        if test and test not in ('IAT-1', 'IAT-2', 'OTHER'):
            raise ValueError('Test must be IAT-1, IAT-2, or Other.')
        sig_date = datetime.strptime(data['signature_date'], '%Y-%m-%d').date() if data.get('signature_date') else None
    except (ValueError, TypeError) as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400
    record = StudentCounsellingRecord(
        student_id=student.id, semester=semester, test=test,
        reason=(data.get('reason') or '').strip()[:4000] or None,
        corrective_action=(data.get('corrective_action') or '').strip()[:4000] or None,
        target_in_next_test=(data.get('target_in_next_test') or '').strip()[:80] or None,
        signature_date=sig_date,
        tutor_remarks=(data.get('tutor_remarks') or '').strip()[:4000] or None,
        created_by_id=session.get('user_id'),
    )
    db.session.add(record)
    db.session.commit()
    log_action('CREATE_STUDENT_COUNSELLING', f"Created counselling record for {student.register_no}, semester {semester}")
    return jsonify({'success': True, 'id': record.id, 'message': 'Counselling record saved.'}), 201


@api_bp.route('/students/<int:student_id>/residence', methods=['PUT', 'POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def update_student_residence(student_id):
    from datetime import datetime
    from database.models import StudentHostelHistory
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'Access denied for this student.'}), 403
    data = request.get_json(silent=True) or request.form.to_dict()
    residence_type = (data.get('student_type') or student.student_type or '').strip()
    if residence_type.lower() not in ('day scholar', 'hosteller'):
        return jsonify({'success': False, 'message': 'Residence type must be Day Scholar or Hosteller.'}), 400
    student.student_type = 'Hosteller' if residence_type.lower() == 'hosteller' else 'Day Scholar'
    keys = ('stay_with', 'residential_address', 'mode_of_transport', 'boarding_point', 'hostel_name', 'hostel_block', 'room_no')
    if student.student_type == 'Day Scholar':
        student.hostel_name = student.hostel_block = student.room_no = None
    else:
        for key in ('hostel_name', 'hostel_block', 'room_no'):
            if key in data:
                setattr(student, key, (str(data.get(key) or '').strip()[:150] or None))
    for key in ('stay_with', 'residential_address', 'mode_of_transport', 'boarding_point'):
        if key in data:
            setattr(student, key, (str(data.get(key) or '').strip()[:1000] or None))
    academic_year = (data.get('academic_year') or '').strip()[:20]
    if student.student_type == 'Hosteller' and academic_year:
        try:
            start_date = datetime.strptime(data['start_date'], '%Y-%m-%d').date() if data.get('start_date') else None
            end_date = datetime.strptime(data['end_date'], '%Y-%m-%d').date() if data.get('end_date') else None
        except ValueError:
            db.session.rollback()
            return jsonify({'success': False, 'message': 'Dates must use YYYY-MM-DD format.'}), 400
        current = StudentHostelHistory.query.filter_by(
            student_id=student.id, academic_year=academic_year
        ).order_by(StudentHostelHistory.created_at.desc()).first()
        changed_room = current and (
            current.hostel_name != student.hostel_name
            or current.hostel_block != student.hostel_block
            or current.room_no != student.room_no
        )
        if changed_room:
            if current.end_date is None and start_date:
                from datetime import timedelta
                current.end_date = start_date - timedelta(days=1)
            current = None
        if not current:
            current = StudentHostelHistory(student_id=student.id, academic_year=academic_year)
            db.session.add(current)
        current.hostel_name = student.hostel_name
        current.hostel_block = student.hostel_block
        current.room_no = student.room_no
        current.updated_by_id = session.get('user_id')
        current.start_date = start_date if start_date else current.start_date
        current.end_date = end_date if end_date else current.end_date
    db.session.commit()
    return jsonify({'success': True, 'message': 'Residence information saved.'})


@api_bp.route('/students/<int:student_id>/semester-results', methods=['PUT', 'POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def upsert_semester_result(student_id):
    from database.models import SemesterResult
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'Access denied for this student.'}), 403
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        semester = int(data.get('semester'))
        if semester not in range(1, 9):
            raise ValueError('Semester must be between 1 and 8.')
        row = SemesterResult.query.filter_by(student_id=student.id, semester=semester).first()
        if not row:
            row = SemesterResult(student_id=student.id, semester=semester)
            db.session.add(row)
        row.gpa = _profile_number(data, 'gpa', 0, 10) if 'gpa' in data else row.gpa
        row.cgpa = _profile_number(data, 'cgpa', 0, 10) if 'cgpa' in data else row.cgpa
        row.attendance_percentage = _profile_number(data, 'attendance_percentage', 0, 100) if 'attendance_percentage' in data else row.attendance_percentage
        row.class_rank = int(data['class_rank']) if data.get('class_rank') not in (None, '') else row.class_rank
        row.academic_year = (data.get('academic_year') or row.academic_year or '').strip() or None
        if 'result_status' in data:
            result_status = (data.get('result_status') or '').strip().upper()
            if result_status and result_status not in {'PASS', 'RA', 'WITHHELD'}:
                raise ValueError('Result status must be PASS, RA, or WITHHELD.')
            row.result_status = result_status or None
        row.academic_remarks = (data.get('academic_remarks') or row.academic_remarks or '').strip()[:4000] or None
        if student.semester == semester and row.cgpa is not None:
            student.cgpa = row.cgpa
        db.session.commit()
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(exc)}), 400
    return jsonify({'success': True, 'message': f'Semester {semester} result saved.'})


@api_bp.route('/students/<int:student_id>/qualifications', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def add_student_qualification(student_id):
    from database.models import StudentEducation
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'Access denied for this student.'}), 403
    data = request.get_json(silent=True) or request.form.to_dict()
    level = (data.get('level') or '').strip()
    if level.lower() in ('sslc', '10th'):
        level = 'SSLC'
    elif level.lower() in ('hsc', '12th'):
        level = 'HSC'
    elif level.lower() == 'diploma':
        level = 'Diploma'
    elif level.lower() == 'other':
        level = 'Other'
    else:
        return jsonify({'success': False, 'message': 'Qualification must be SSLC, HSC, Diploma, or Other.'}), 400
    try:
        year = int(data['passing_year']) if data.get('passing_year') else None
        if year is not None and not 1900 <= year <= 2100:
            raise ValueError('Year of completion must be between 1900 and 2100.')
        percentage = _profile_number(data, 'percentage', 0, 100)
    except (ValueError, TypeError) as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400
    record = StudentEducation(
        student_id=student.id, level=level,
        subject_group=(data.get('subject_group') or '').strip()[:150] or None,
        school_name=(data.get('institution') or '').strip()[:200] or None,
        board=(data.get('board') or '').strip()[:100] or None,
        medium=(data.get('medium') or '').strip()[:80] or None,
        percentage=percentage, passing_year=year,
        marksheet_path=(data.get('marksheet_path') or '').strip()[:255] or None,
    )
    db.session.add(record)
    db.session.commit()
    return jsonify({'success': True, 'id': record.id, 'message': 'Qualification record saved.'}), 201


@api_bp.route('/students/<int:student_id>/subject-results', methods=['POST', 'PUT'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def upsert_subject_result(student_id):
    from database.models import Faculty, FacultySubjectAssignment, Mark, Subject
    from middleware.audit import log_action
    student = db.session.get(Student, student_id)
    if not student:
        return jsonify({'success': False, 'message': 'Student record not found.'}), 404
    if not can_access_student(student, allow_upload=True):
        return jsonify({'success': False, 'message': 'Access denied for this student.'}), 403
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        subject_id = int(data.get('subject_id'))
        semester = int(data.get('semester'))
        subject = db.session.get(Subject, subject_id)
        if not subject or subject.department_id != student.department_id:
            raise ValueError('Choose a subject configured for this student\'s department.')
        if semester not in range(1, 9) or subject.semester != semester:
            raise ValueError('Choose the subject\'s configured semester (1–8).')
        if subject.year and subject.year.year_number != ((semester + 1) // 2):
            raise ValueError('Subject year does not match its configured semester.')
        if subject.regulation and subject.regulation != student.regulation:
            raise ValueError('Subject is configured for a different regulation.')
        if subject.batch and subject.batch != student.admission_year:
            raise ValueError('Subject is configured for a different admission batch.')
        exam_type = (data.get('exam_type') or '').strip().upper()
        exam_type = {'IAT-1': 'IA1', 'IAT-2': 'IA2', 'INTERNAL': 'Internal Assessment', 'ESE': 'Semester Examination'}.get(exam_type, exam_type)
        allowed_exams = {'IA1', 'IA2', 'Internal Assessment', 'Semester Examination', 'Practical'}
        if exam_type not in allowed_exams:
            raise ValueError('Assessment type must be IAT-1, IAT-2, Internal, ESE, or Practical.')
        maximum = float(data.get('max_marks') or 100)
        score = float(data.get('marks_obtained'))
        if maximum <= 0 or maximum > 1000 or score < 0 or score > maximum:
            raise ValueError('Marks must be between zero and the subject maximum.')
        target = _profile_number(data, 'target_marks', 0, maximum) if data.get('target_marks') not in (None, '') else None
        internal = _profile_number(data, 'internal_marks', 0, maximum) if data.get('internal_marks') not in (None, '') else None
    except (ValueError, TypeError) as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400

    if session.get('role') == 'FACULTY':
        faculty = Faculty.query.get(session.get('faculty_id')) if session.get('faculty_id') else Faculty.query.filter_by(user_id=session.get('user_id')).first()
        faculty_assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty.id).all() if faculty else []
        assignments = [row for row in faculty_assignments if row.subject_id == subject.id]
        if faculty_assignments and not any(row.year_id == subject.year_id and row.section_id == student.section_id for row in assignments):
            return jsonify({'success': False, 'message': 'You are not assigned to teach this subject for the student\'s class.'}), 403
        if not faculty_assignments and (not faculty or faculty.advisor_year_id != student.year_id or faculty.advisor_section_id != student.section_id):
            return jsonify({'success': False, 'message': 'You are not assigned to this subject or class.'}), 403

    row = Mark.query.filter_by(student_id=student.id, subject_id=subject.id, semester=semester, exam_type=exam_type).first()
    if not row:
        row = Mark(student_id=student.id, subject_id=subject.id, semester=semester, exam_type=exam_type,
                   marks_obtained=score, max_marks=maximum, credits=subject.credits or 0)
        db.session.add(row)
    row.marks_obtained = score
    row.max_marks = maximum
    row.target_marks = target if target is not None else row.target_marks
    row.internal_marks = internal if internal is not None else row.internal_marks
    row.grade = (data.get('grade') or row.grade or '').strip()[:10] or None
    row.ese_grade = (data.get('ese_grade') or row.ese_grade or '').strip()[:10] or None
    row.passing_month_year = (data.get('passing_month_year') or row.passing_month_year or '').strip()[:30] or None
    row.serial_number = int(data['serial_number']) if data.get('serial_number') else (row.serial_number or Mark.query.filter_by(student_id=student.id, semester=semester).count() + 1)
    db.session.commit()
    log_action('UPSERT_STUDENT_SUBJECT_RESULT', f"Saved {exam_type} for {student.register_no}, subject {subject.code}, semester {semester}")
    return jsonify({'success': True, 'message': f'{exam_type} result saved.'})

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


@api_bp.route('/attendance/live-stats')
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def attendance_live_stats():
    """Real-time attendance monitoring API scoped by user role and department permissions."""
    from database.models import Faculty
    from services.attendance_service import get_live_attendance_stats, authorize_attendance_access

    role = (session.get('role') or '').upper()
    target_date = request.args.get('date') or None
    req_dept_id = request.args.get('department_id', type=int)
    year_id = request.args.get('year_id', type=int)
    section_id = request.args.get('section_id', type=int)
    period_number = request.args.get('period_number', type=int)

    if role in ['HOD', 'FACULTY']:
        fac_id = session.get('faculty_id')
        fac = Faculty.query.get(fac_id) if fac_id else Faculty.query.filter_by(user_id=session.get('user_id')).first()
        assigned_dept_id = fac.department_id if fac else session.get('department_id')
        if req_dept_id and assigned_dept_id and req_dept_id != assigned_dept_id:
            return jsonify({'success': False, 'message': 'Access denied: Department outside your authorization.'}), 403
        allowed, err = authorize_attendance_access(role, fac, assigned_dept_id, year_id=year_id, section_id=section_id)
        if not allowed:
            return jsonify({'success': False, 'message': err}), 403
        req_dept_id = assigned_dept_id

    stats = get_live_attendance_stats(
        target_date=target_date,
        dept_id=req_dept_id,
        year_id=year_id,
        section_id=section_id,
        period_number=period_number
    )
    stats['success'] = True
    return jsonify(stats)


@api_bp.route('/attendance/correct-record', methods=['POST'])
@login_required
@role_required('ADMIN', 'HOD', 'FACULTY')
def api_correct_attendance_record():
    """Authorized manual attendance correction API with audit history."""
    from database.models import AttendanceRecord, AttendanceSession, Faculty
    from services.attendance_service import (
        authorize_attendance_access, correct_attendance_record, get_session_stats
    )

    data = request.get_json() if request.is_json else request.form.to_dict()
    record_id = data.get('record_id')
    new_status = (data.get('new_status') or '').strip().upper()
    reason = (data.get('reason') or '').strip()

    if not record_id or new_status not in ['PRESENT', 'ABSENT', 'OD']:
        return jsonify({'success': False, 'message': 'Valid record_id and status (PRESENT/ABSENT/OD) are required.'}), 400
    if not reason:
        return jsonify({'success': False, 'message': 'Reason for correction is required.'}), 400

    rec = AttendanceRecord.query.get(int(record_id))
    if not rec:
        return jsonify({'success': False, 'message': 'Attendance record not found.'}), 404
    sess = AttendanceSession.query.get(rec.session_id)
    if not sess:
        return jsonify({'success': False, 'message': 'Attendance session not found.'}), 404

    role = (session.get('role') or '').upper()
    fac = None
    if role in ['HOD', 'FACULTY']:
        fac_id = session.get('faculty_id')
        fac = Faculty.query.get(fac_id) if fac_id else Faculty.query.filter_by(user_id=session.get('user_id')).first()

    allowed, err = authorize_attendance_access(
        role, fac, sess.department_id, year_id=sess.year_id,
        section_id=sess.section_id, subject_id=sess.subject_id
    )
    if not allowed:
        return jsonify({'success': False, 'message': err}), 403

    ok = correct_attendance_record(rec.id, new_status, reason, updated_by_user_id=session.get('user_id'))
    if not ok:
        return jsonify({'success': False, 'message': 'Failed to correct attendance record.'}), 400

    return jsonify({
        'success': True,
        'message': f'Attendance updated to {new_status}.',
        'session_stats': get_session_stats(sess)
    })



