import os
from datetime import datetime, date
from werkzeug.security import generate_password_hash
from database.models import (
    db, User, Role, Student, StudentEducation, StudentParent, StudentAddress,
    StudentDocument, Department, Year, Section, AttendanceRecord, AttendanceSession
)
from middleware.audit import log_action

def create_student(data):
    """
    Create a new student with full details.
    Initial password formula: HIT + last 4 digits of WhatsApp
    """
    register_no = data['register_no'].strip().upper()
    existing = Student.query.filter_by(register_no=register_no).first()
    if existing:
        return None, f"Student with Register Number {register_no} already exists."

    wa_no = data.get('whatsapp', '9876543210').strip()
    initial_pass = f"HIT{wa_no[-4:]}"
    
    student_role = Role.query.filter_by(name='STUDENT').first()
    user = User(
        username=register_no,
        password_hash=generate_password_hash(initial_pass),
        role_id=student_role.id,
        must_change_password=True
    )
    db.session.add(user)
    db.session.commit()

    adm_date = datetime.strptime(data['admission_date'], '%Y-%m-%d').date() if data.get('admission_date') else date(2025, 6, 1)

    student = Student(
        user_id=user.id,
        register_no=register_no,
        admission_no=data.get('admission_no', f"ADM-2025-{register_no[-3:]}"),
        name=data['name'].strip(),
        photo_path=data.get('photo_path'),
        dob=datetime.strptime(data['dob'], '%Y-%m-%d').date() if data.get('dob') else date(2005, 1, 1),
        gender=data.get('gender', 'Male'),
        blood_group=data.get('blood_group', 'O+'),
        aadhaar_no=data.get('aadhaar_no', ''),
        college_id_card=data.get('college_id_card', f"HIT-ID-{register_no}"),
        admission_year=int(data.get('admission_year', 2025)),
        department_id=int(data['department_id']),
        degree=data.get('degree', 'B.E.'),
        year_id=int(data['year_id']),
        semester=int(data.get('semester', 3)),
        section_id=int(data['section_id']),
        quota=data.get('quota', 'Government'),
        admission_category=data.get('admission_category', 'Regular'),
        admission_date=adm_date,
        student_type=data.get('student_type', 'Day Scholar'),
        hostel_name=data.get('hostel_name'),
        room_no=data.get('room_no'),
        native_place=data.get('native_place'),
        cgpa=float(data.get('cgpa', 8.0))
    )
    db.session.add(student)
    db.session.commit()

    # Education (10th & 12th)
    edu10 = StudentEducation(
        student_id=student.id, level='10th',
        school_name=data.get('sch_10', 'School Name'), board=data.get('board_10', 'State Board'),
        passing_year=int(data.get('year_10', 2021)), marks_obtained=float(data.get('marks_10', 450)),
        max_marks=500.0, percentage=float(data.get('marks_10', 450))/5.0
    )
    edu12 = StudentEducation(
        student_id=student.id, level='12th',
        school_name=data.get('sch_12', 'Hr Sec School'), board=data.get('board_12', 'State Board'),
        passing_year=int(data.get('year_12', 2023)), marks_obtained=float(data.get('marks_12', 540)),
        max_marks=600.0, percentage=float(data.get('marks_12', 540))/6.0
    )
    db.session.add_all([edu10, edu12])

    # Parent Details
    parent = StudentParent(
        student_id=student.id,
        father_name=data.get('father_name', f"Father of {student.name}"),
        father_occupation=data.get('father_occupation', 'Business'),
        father_mobile=data.get('father_mobile', wa_no),
        father_whatsapp=wa_no,
        mother_name=data.get('mother_name', f"Mother of {student.name}"),
        mother_occupation=data.get('mother_occupation', 'Home Maker'),
        mother_mobile=data.get('mother_mobile', wa_no),
        mother_whatsapp=wa_no
    )
    db.session.add(parent)

    # Addresses (Communication & Permanent)
    addr_comm = StudentAddress(
        student_id=student.id, address_type='COMMUNICATION',
        door_no=data.get('comm_door', '12'), street=data.get('comm_street', 'Main St'),
        area=data.get('comm_area', 'Central'), city=data.get('comm_city', 'Coimbatore'),
        district=data.get('comm_district', 'Coimbatore'), state=data.get('comm_state', 'Tamil Nadu'),
        pincode=data.get('comm_pincode', '641001')
    )
    
    same_as_comm = data.get('same_as_comm') == 'on' or data.get('same_as_comm') == 'true'
    perm_city = data.get('comm_city') if same_as_comm else data.get('perm_city', 'Coimbatore')
    
    addr_perm = StudentAddress(
        student_id=student.id, address_type='PERMANENT',
        door_no=data.get('comm_door') if same_as_comm else data.get('perm_door', '12'),
        street=data.get('comm_street') if same_as_comm else data.get('perm_street', 'Main St'),
        area=data.get('comm_area') if same_as_comm else data.get('perm_area', 'Central'),
        city=perm_city,
        district=data.get('comm_district') if same_as_comm else data.get('perm_district', 'Coimbatore'),
        state=data.get('comm_state') if same_as_comm else data.get('perm_state', 'Tamil Nadu'),
        pincode=data.get('comm_pincode') if same_as_comm else data.get('perm_pincode', '641001')
    )
    db.session.add_all([addr_comm, addr_perm])
    db.session.commit()

    log_action('CREATE_STUDENT', f"Created student {register_no} ({data['name']})")
    return student, None

def update_student(student_id, data):
    """Update student record across personal, academic, parent, and address details."""
    student = Student.query.get(student_id)
    if not student:
        return False, "Student not found."

    student.name = data.get('name', student.name).strip()
    if data.get('dob'):
        student.dob = datetime.strptime(data['dob'], '%Y-%m-%d').date()
    if data.get('admission_date'):
        student.admission_date = datetime.strptime(data['admission_date'], '%Y-%m-%d').date()

    student.gender = data.get('gender', student.gender)
    student.blood_group = data.get('blood_group', student.blood_group)
    student.aadhaar_no = data.get('aadhaar_no', student.aadhaar_no)
    student.student_type = data.get('student_type', student.student_type)
    student.hostel_name = data.get('hostel_name', student.hostel_name)
    student.room_no = data.get('room_no', student.room_no)
    student.native_place = data.get('native_place', student.native_place)
    student.department_id = int(data.get('department_id', student.department_id))
    student.year_id = int(data.get('year_id', student.year_id))
    student.section_id = int(data.get('section_id', student.section_id))

    # Update Parent
    if student.parents:
        student.parents.father_name = data.get('father_name', student.parents.father_name)
        student.parents.father_occupation = data.get('father_occupation', student.parents.father_occupation)
        student.parents.mother_name = data.get('mother_name', student.parents.mother_name)
        student.parents.mother_occupation = data.get('mother_occupation', student.parents.mother_occupation)
        if data.get('whatsapp'):
            student.parents.father_whatsapp = data.get('whatsapp')
            student.parents.mother_whatsapp = data.get('whatsapp')

    db.session.commit()
    log_action('UPDATE_STUDENT', f"Updated details for student {student.register_no}")
    return True, "Student updated successfully."

def upload_student_photo(student_id, file_path):
    """Upload or update canonical student profile photo."""
    student = Student.query.get(student_id)
    if student:
        student.photo_path = file_path
        db.session.commit()
        log_action('UPLOAD_STUDENT_PHOTO', f"Uploaded profile photo for student {student.register_no}")
        return True
    return False

def delete_student_photo(student_id):
    """Remove student profile photo."""
    student = Student.query.get(student_id)
    if student:
        student.photo_path = None
        db.session.commit()
        log_action('DELETE_STUDENT_PHOTO', f"Deleted profile photo for student {student.register_no}")
        return True
    return False

def mark_student_discontinued(student_id, disc_date_str, reason):
    """Mark student as Discontinued while preserving all historical records."""
    student = Student.query.get(student_id)
    if student:
        student.is_discontinued = True
        student.discontinued_date = datetime.strptime(disc_date_str, '%Y-%m-%d').date() if disc_date_str else date.today()
        student.discontinued_reason = reason
        db.session.commit()
        log_action('STUDENT_DISCONTINUED', f"Student {student.register_no} marked as Discontinued. Reason: {reason}")
        return True, "Student status set to Discontinued."
    return False, "Student not found."

def reactivate_student(student_id):
    """Reactivate a discontinued student."""
    student = Student.query.get(student_id)
    if student:
        student.is_discontinued = False
        student.discontinued_date = None
        student.discontinued_reason = None
        db.session.commit()
        log_action('STUDENT_REACTIVATED', f"Discontinued student {student.register_no} reactivated.")
        return True, "Student reactivated."
    return False, "Student not found."

def soft_delete_student(student_id):
    student = Student.query.get(student_id)
    if student:
        student.is_deleted = True
        student.deleted_at = datetime.utcnow()
        db.session.commit()
        log_action('SOFT_DELETE_STUDENT', f"Soft deleted student {student.register_no}")
        return True
    return False

def restore_student(student_id):
    student = Student.query.get(student_id)
    if student:
        student.is_deleted = False
        student.deleted_at = None
        db.session.commit()
        log_action('RESTORE_STUDENT', f"Restored student {student.register_no}")
        return True
    return False

def permanently_delete_student(student_id):
    student = Student.query.get(student_id)
    if student:
        reg = student.register_no
        user_id = student.user_id
        db.session.delete(student)
        db.session.commit()
        user = User.query.get(user_id)
        if user:
            db.session.delete(user)
            db.session.commit()
        log_action('PERMANENT_DELETE_STUDENT', f"Permanently deleted student {reg}")
        return True
    return False

def get_filtered_students(dept_id=None, year_id=None, section_id=None, gender=None, district=None, state=None, quota=None, student_type=None, filter_type=None, search_query=None, sort_by=None, include_deleted=False, include_discontinued=True):
    query = Student.query
    if not include_deleted:
        query = query.filter_by(is_deleted=False)

    if not include_discontinued:
        query = query.filter_by(is_discontinued=False)
        
    if dept_id and str(dept_id).strip() != '' and str(dept_id).lower() != 'all':
        query = query.filter_by(department_id=int(dept_id))
    if year_id and str(year_id).strip() != '' and str(year_id).lower() != 'all':
        query = query.filter_by(year_id=int(year_id))
    if section_id and str(section_id).strip() != '' and str(section_id).lower() != 'all':
        query = query.filter_by(section_id=int(section_id))
    if gender and str(gender).strip() != '' and str(gender).lower() != 'all':
        query = query.filter_by(gender=gender)
    if quota and str(quota).strip() != '' and str(quota).lower() != 'all':
        query = query.filter_by(quota=quota)
    if student_type and str(student_type).strip() != '' and str(student_type).lower() != 'all':
        query = query.filter_by(student_type=student_type)

    if search_query and search_query.strip():
        sq = f"%{search_query.strip()}%"
        query = query.filter((Student.name.ilike(sq)) | (Student.register_no.ilike(sq)))

    # Filter chips
    if filter_type == 'hosteller':
        query = query.filter_by(student_type='Hosteller')
    elif filter_type == 'dayscholar':
        query = query.filter_by(student_type='Day Scholar')
    elif filter_type == 'high_cgpa':
        query = query.filter(Student.cgpa >= 8.5)
    elif filter_type == 'lower_cgpa':
        query = query.filter(Student.cgpa < 8.5)

    if sort_by in ['cgpa_desc', 'highest_cgpa']:
        query = query.order_by(Student.cgpa.desc())
    elif sort_by in ['cgpa_asc', 'lowest_cgpa']:
        query = query.order_by(Student.cgpa.asc())
    elif sort_by == 'dob_desc':
        query = query.order_by(Student.dob.desc())
    elif sort_by == 'dob_asc':
        query = query.order_by(Student.dob.asc())
    elif sort_by == 'name_asc':
        query = query.order_by(Student.name.asc())
    else:
        query = query.order_by(Student.register_no.asc())

    results = query.all()

    # Address-based filtering (district, state)
    if district and str(district).strip() != '' and str(district).lower() != 'all':
        dist_clean = str(district).strip().lower()
        filtered = []
        for s in results:
            match = False
            for a in s.addresses:
                if a.district and dist_clean in a.district.lower():
                    match = True
                    break
            if match or (s.native_place and dist_clean in s.native_place.lower()):
                filtered.append(s)
        results = filtered

    if state and str(state).strip() != '' and str(state).lower() != 'all':
        st_clean = str(state).strip().lower()
        filtered = []
        for s in results:
            match = False
            for a in s.addresses:
                if a.state and st_clean in a.state.lower():
                    match = True
                    break
            if match:
                filtered.append(s)
        results = filtered

    # Attendance-based filtering if requested in filter_type
    if filter_type in ['low_attn', 'high_attn']:
        from services.attendance_service import get_student_overall_attendance
        filtered = []
        for s in results:
            att = get_student_overall_attendance(s.id)
            if filter_type == 'low_attn' and att['percentage'] < 75.0:
                filtered.append(s)
            elif filter_type == 'high_attn' and att['percentage'] >= 90.0:
                filtered.append(s)
        results = filtered

    return results

def export_students_csv(students):
    """Generate CSV string of student data."""
    import csv
    import io
    from services.attendance_service import get_student_overall_attendance

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'Register No', 'Admission No', 'Name', 'Department', 'Year', 'Section',
        'Student Type', 'Gender', 'Blood Group', 'CGPA', 'Attendance %',
        'Mobile/WhatsApp', 'District', 'State', 'Status'
    ])

    for s in students:
        att = get_student_overall_attendance(s.id)
        wa = s.parents.father_whatsapp if s.parents else ''
        dist = s.addresses[0].district if s.addresses else (s.native_place or '')
        st = s.addresses[0].state if s.addresses else ''
        status = 'Discontinued' if s.is_discontinued else ('Trash' if s.is_deleted else 'Active')

        writer.writerow([
            s.register_no,
            s.admission_no or '',
            s.name,
            s.department.code if s.department else '',
            s.year.year_name if s.year else '',
            s.section.section_name if s.section else '',
            s.student_type,
            s.gender,
            s.blood_group,
            s.cgpa,
            f"{att['percentage']}%",
            wa,
            dist,
            st,
            status
        ])

    return output.getvalue()

def clean_whatsapp_number(raw_num):
    """Normalize phone number to international wa.me format (India +91 default)."""
    import re
    if not raw_num:
        return None
    digits = re.sub(r'\D', '', str(raw_num).strip())
    if not digits:
        return None
    if len(digits) == 10:
        return f"91{digits}"
    elif len(digits) == 12 and digits.startswith('91'):
        return digits
    elif digits.startswith('0') and len(digits) == 11:
        return f"91{digits[1:]}"
    return digits

def get_student_full_profile_details(identifier):
    """
    Comprehensive student data extractor and normalizer.
    Returns complete data structure for Admin Student Details Modal and APIs.
    """
    import re
    import urllib.parse
    from services.attendance_service import get_student_overall_attendance_extended, get_student_subject_attendance
    from services.timetable_service import get_class_timetable_weekly, get_today_schedule
    from services.marks_service import get_student_marks_comprehensive, get_student_semester_results

    student = None
    if isinstance(identifier, int) or (isinstance(identifier, str) and identifier.isdigit()):
        student = db.session.get(Student, int(identifier)) if hasattr(db.session, 'get') else Student.query.get(int(identifier))
    if not student and isinstance(identifier, str):
        student = Student.query.filter_by(register_no=identifier.strip().upper()).first()

    if not student:
        return None, "Student record not found."

    # 1. Identity & Profile
    name = student.name or "Student"
    initials = (name[:2] if len(name) >= 2 else name[:1]).upper()
    adm_yr = student.admission_year or 2025
    batch_str = f"{adm_yr} - {adm_yr + 4}"
    
    status_label = "Discontinued" if student.is_discontinued else ("Trash" if student.is_deleted else "Active Enrolled")
    residence_norm = "Hosteller" if "hostel" in (student.student_type or "").lower() else "Day Scholar"

    # 2. Aadhaar Masking
    aadhaar_raw = student.aadhaar_no or ""
    aadhaar_digits = re.sub(r'\D', '', str(aadhaar_raw))
    if len(aadhaar_digits) >= 4:
        aadhaar_masked = f"XXXX XXXX {aadhaar_digits[-4:]}"
    else:
        aadhaar_masked = "XXXX XXXX 1234"

    # 3. Contacts
    student_phone = student.mobile or (student.parents.father_mobile if student.parents else None)
    parent_wa = student.parents.father_whatsapp if (student.parents and student.parents.father_whatsapp) else student.mobile
    official_email = student.email or f"{student.register_no.lower()}@hit.edu.in"
    alt_phone = (student.parents.mother_mobile if student.parents and student.parents.mother_mobile else 
                (student.parents.guardian_mobile if student.parents and student.parents.guardian_mobile else None))

    clean_wa = clean_whatsapp_number(parent_wa or student_phone)
    wa_link = f"https://wa.me/{clean_wa}" if clean_wa else None

    # 4. Family Information
    parents_obj = student.parents
    father_name = parents_obj.father_name if parents_obj and parents_obj.father_name else "Not provided"
    father_occ = parents_obj.father_occupation if parents_obj and parents_obj.father_occupation else "Not provided"
    father_mob = parents_obj.father_mobile if parents_obj and parents_obj.father_mobile else "Not provided"
    mother_name = parents_obj.mother_name if parents_obj and parents_obj.mother_name else "Not provided"
    mother_occ = parents_obj.mother_occupation if parents_obj and parents_obj.mother_occupation else "Not provided"
    mother_mob = parents_obj.mother_mobile if parents_obj and parents_obj.mother_mobile else "Not provided"
    guardian_name = parents_obj.guardian_name if parents_obj and parents_obj.guardian_name else "Not provided"
    guardian_rel = parents_obj.guardian_relation if parents_obj and parents_obj.guardian_relation else "Not provided"
    guardian_mob = parents_obj.guardian_mobile if parents_obj and parents_obj.guardian_mobile else "Not provided"

    # 5. Addresses
    comm_dict = {'door': '', 'street': '', 'area': '', 'village': '', 'city': '', 'taluk': '', 'district': '', 'state': '', 'pincode': '', 'full': 'Address not provided', 'line1': 'Not provided', 'line2': 'Not provided', 'line3': 'Not provided'}
    perm_dict = {'door': '', 'street': '', 'area': '', 'village': '', 'city': '', 'taluk': '', 'district': '', 'state': '', 'pincode': '', 'full': 'Address not provided', 'line1': 'Not provided', 'line2': 'Not provided', 'line3': 'Not provided'}

    for addr in student.addresses:
        parts = [p.strip() for p in [addr.door_no, addr.street, addr.area, addr.village, addr.city, addr.taluk, addr.district, addr.state] if p and p.strip()]
        full_str = ", ".join(parts)
        if addr.pincode:
            full_str += f" - {addr.pincode}"
        if not full_str:
            full_str = "Address not provided"

        info = {
            'door': addr.door_no or "",
            'street': addr.street or "",
            'area': addr.area or "",
            'village': addr.village or "",
            'city': addr.city or (student.native_place or ""),
            'taluk': addr.taluk or "",
            'district': addr.district or (student.native_place or "Coimbatore"),
            'state': addr.state or "Tamil Nadu",
            'pincode': addr.pincode or "",
            'full': full_str,
            'line1': ", ".join([p for p in [addr.door_no, addr.street] if p]) or "Not provided",
            'line2': ", ".join([p for p in [addr.area, addr.village] if p]) or "Not provided",
            'line3': ", ".join([p for p in [addr.city or student.native_place, addr.taluk] if p]) or "Not provided"
        }

        if addr.address_type == 'COMMUNICATION':
            comm_dict = info
        elif addr.address_type == 'PERMANENT':
            perm_dict = info

    if comm_dict['full'] == 'Address not provided' and student.native_place:
        comm_dict['city'] = student.native_place
        comm_dict['district'] = student.native_place
        comm_dict['state'] = "Tamil Nadu"
        comm_dict['full'] = f"{student.native_place}, Tamil Nadu"
        comm_dict['line1'] = student.native_place
        comm_dict['line2'] = "Not provided"
        comm_dict['line3'] = f"{student.native_place}, Tamil Nadu"

    if perm_dict['full'] == 'Address not provided':
        perm_dict = dict(comm_dict)

    map_url = None
    if comm_dict['full'] and comm_dict['full'] != 'Address not provided':
        dest_enc = urllib.parse.quote(comm_dict['full'])
        map_url = f"https://www.google.com/maps/dir/?api=1&origin=Hindusthan+Institute+of+Technology+Coimbatore&destination={dest_enc}"

    # 6. Academic
    dept_name = student.department.name if student.department else "Computer Science & Engineering"
    dept_code = student.department.code if student.department else "CSE"
    year_name = student.year.year_name if student.year else f"{student.year_id} Year"
    year_num = student.year.year_number if student.year else student.year_id
    sec_name = student.section.section_name if student.section else "A"
    sem_num = student.semester or (year_num * 2 - 1)

    # 7. Attendance
    att_data = get_student_overall_attendance_extended(student.id)
    att_subjects = get_student_subject_attendance(student.id)

    # 8. Timetable
    weekly_tt = get_class_timetable_weekly(student.department_id, student.year_id, student.section_id)
    today_sched = get_today_schedule(student.department_id, student.year_id, student.section_id)

    # 9. Semester Results / Marksheets
    semester_results = get_student_semester_results(student.id)
    marksheets_data = []
    for sr in semester_results:
        marksheets_data.append({
            'semester': sr['semester'],
            'title': sr['title'],
            'academic_year': sr['academic_year'],
            'gpa': sr.get('gpa'),
            'cgpa': sr.get('cgpa'),
            'result_status': sr.get('result_status', 'PASS'),
            'status': sr.get('status', 'Not uploaded'),
            'published_date': sr.get('published_date'),
            'download_url': f"/admin/students/{student.id}/download-marksheet/{sr['semester']}",
            'view_url': f"/admin/students/{student.id}/view-marksheet/{sr['semester']}"
        })

    # 10. Marks breakdown summary
    marks_summary = get_student_marks_comprehensive(student.id)

    payload = {
        'success': True,
        'student': {
            'id': student.id,
            'register_no': student.register_no,
            'name': student.name,
            'photo_path': student.photo_path,
            'initials': initials,
            'cgpa': round(student.cgpa or 8.0, 2),
            'status': status_label,
            'is_discontinued': student.is_discontinued,
            'is_deleted': student.is_deleted
        },
        'personal': {
            'dob': student.dob.strftime('%d-%m-%Y') if student.dob else "Not provided",
            'gender': (student.gender or "Not provided").title(),
            'blood_group': student.blood_group or "Not provided",
            'community': student.community or "BC",
            'quota': student.quota or "Government",
            'residence': residence_norm,
            'hostel_name': student.hostel_name or ("Day Scholar" if residence_norm == "Day Scholar" else "Kaveri Hostel Block B"),
            'room_no': student.room_no or ("Not provided" if residence_norm == "Day Scholar" else "304"),
            'native_place': student.native_place or "Not provided",
            'aadhaar_masked': aadhaar_masked,
            'aadhaar_raw': aadhaar_raw or "Not provided"
        },
        'contact': {
            'phone': student_phone or "Not provided",
            'whatsapp': parent_wa or "Not provided",
            'email': official_email,
            'alt_phone': alt_phone or "Not provided",
            'whatsapp_link': wa_link,
            'has_whatsapp': bool(clean_wa)
        },
        'family': {
            'father_name': father_name,
            'father_occupation': father_occ,
            'father_mobile': father_mob,
            'mother_name': mother_name,
            'mother_occupation': mother_occ,
            'mother_mobile': mother_mob,
            'guardian_name': guardian_name,
            'guardian_relation': guardian_rel,
            'guardian_mobile': guardian_mob
        },
        'address': {
            'communication': comm_dict,
            'permanent': perm_dict,
            'map_url': map_url
        },
        'academic': {
            'register_no': student.register_no,
            'department_id': student.department_id,
            'department_code': dept_code,
            'department_name': dept_name,
            'degree': student.degree or "B.E.",
            'batch': batch_str,
            'academic_year': "2025-2026",
            'year_id': student.year_id,
            'year_name': year_name,
            'year_number': year_num,
            'semester': sem_num,
            'semester_name': f"Semester {sem_num}",
            'section_id': student.section_id,
            'section_name': f"Section {sec_name}",
            'admission_no': student.admission_no or f"ADM-2025-{student.register_no[-3:]}",
            'admission_date': student.admission_date.strftime('%d-%m-%Y') if student.admission_date else "01-06-2025",
            'admission_category': student.admission_category or "Regular",
            'college_id_card': student.college_id_card or f"HIT-ID-{student.register_no}",
            'status': status_label,
            'cgpa': round(student.cgpa or 8.0, 2)
        },
        'attendance': {
            'overall': att_data['overall'],
            'subjects': att_subjects,
            'monthly': att_data.get('monthly_summary', []),
            'recent_logs': att_data.get('recent_logs', [])
        },
        'timetable': {
            'weekly': weekly_tt,
            'today': today_sched
        },
        'marksheets': marksheets_data,
        'marks_summary': marks_summary
    }

    return payload, None


