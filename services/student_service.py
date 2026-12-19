import os
from datetime import datetime, date
from werkzeug.security import generate_password_hash
from database.models import (
    db, User, Role, Student, StudentEducation, StudentParent, StudentAddress,
    StudentDocument, Department, Year, Section, AttendanceRecord, AttendanceSession,
    StudentGoal, StudentHostelHistory, StudentCounsellingRecord, SemesterResult, Mark, Subject
)
from middleware.audit import log_action

def create_student(data):
    """
    Create a new student with full details from the 6-tab Add Student wizard.
    Does NOT insert fake/default data for optional fields.
    Initial password: HIT + last 4 digits of student mobile (or 1234 fallback).
    """
    import re as _re

    data = dict(data or {})
    data = {key: ('' if value is None else value) for key, value in data.items()}

    register_no = data.get('register_no', '').strip().upper()
    if not register_no:
        return None, "Register Number is required."

    existing = Student.query.filter_by(register_no=register_no).first()
    if existing:
        return None, f"Student with Register Number {register_no} already exists."

    # Unique admission_no check
    admission_no_val = data.get('admission_no', '').strip() or None
    if admission_no_val and Student.query.filter_by(admission_no=admission_no_val).first():
        return None, f"Admission Number '{admission_no_val}' is already assigned to another student."

    # Unique college_id_card check
    college_id_val = data.get('college_id_card', '').strip() or None
    if college_id_val and Student.query.filter_by(college_id_card=college_id_val).first():
        return None, f"College ID Card '{college_id_val}' is already assigned to another student."

    # --- Password from mobile/whatsapp ---
    mobile_raw = (data.get('mobile') or data.get('whatsapp') or data.get('phone') or '').strip()
    wa_raw = (data.get('whatsapp') or '').strip()
    ref_number = mobile_raw or wa_raw or ''
    digits_only = _re.sub(r'\D', '', ref_number)
    last4 = digits_only[-4:] if len(digits_only) >= 4 else '1234'
    initial_pass = f"HIT{last4}"

    student_role = Role.query.filter_by(name='STUDENT').first()
    if not student_role:
        return None, "STUDENT role not found in database. Please contact admin."

    # --- Server-side validation ---
    # Student phone is optional for imported records; validate when supplied.
    mobile_digits = _re.sub(r'\D', '', mobile_raw)
    if mobile_raw and len(mobile_digits) != 10:
        return None, "Student phone number must be exactly 10 digits."

    # Optional mobile numbers
    for field_label, field_key in [('Father mobile', 'father_mobile'), ('Mother mobile', 'mother_mobile'), ('Guardian mobile', 'guardian_mobile')]:
        raw_val = data.get(field_key, '').strip()
        if raw_val:
            digs = _re.sub(r'\D', '', raw_val)
            if len(digs) != 10:
                return None, f"{field_label} must be exactly 10 digits when provided."

    # WhatsApp (optional)
    wa_digits = _re.sub(r'\D', '', wa_raw) if wa_raw else ''
    if wa_raw and len(wa_digits) != 10:
        return None, "WhatsApp number must be exactly 10 digits when provided."

    # Aadhaar (optional, but if provided must be 12 digits — NEVER log raw value)
    aadhaar_raw = data.get('aadhaar_no', '').strip()
    if aadhaar_raw:
        aadh_digits = _re.sub(r'\D', '', aadhaar_raw)
        if len(aadh_digits) != 12:
            return None, "Aadhaar Card Number must be exactly 12 digits when provided."
        aadhaar_raw = aadh_digits  # store only digits, no spaces
    else:
        aadhaar_raw = None

    # Email validation
    email_val = data.get('email', '').strip() or None
    if email_val and not _re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email_val):
        return None, "Official email address format is invalid."

    parent_income_values = {}
    for income_key in ('father_annual_income', 'mother_annual_income', 'guardian_annual_income'):
        raw_income = data.get(income_key, '').strip()
        try:
            amount = float(raw_income) if raw_income else None
        except ValueError:
            return None, "Parent and guardian annual income must be a non-negative amount."
        if amount is not None and amount < 0:
            return None, "Parent and guardian annual income must be a non-negative amount."
        parent_income_values[income_key] = amount
    for email_key in ('father_email', 'mother_email', 'guardian_email'):
        raw_email = data.get(email_key, '').strip()
        if raw_email and not _re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', raw_email):
            return None, f"{email_key.replace('_', ' ').title()} is not a valid email address."
    for whatsapp_key in ('father_whatsapp', 'mother_whatsapp'):
        raw_whatsapp = data.get(whatsapp_key, '').strip()
        if raw_whatsapp and len(_re.sub(r'\D', '', raw_whatsapp)) != 10:
            return None, f"{whatsapp_key.replace('_', ' ').title()} must be 10 digits."

    pan_raw = data.get('pan_no', '').replace(' ', '').strip().upper() or None
    if pan_raw and not _re.fullmatch(r'[A-Z]{5}[0-9]{4}[A-Z]', pan_raw):
        return None, "PAN must use the format ABCDE1234F."
    cut_off_raw = data.get('cut_off_mark', '').strip()
    try:
        cut_off_mark = float(cut_off_raw) if cut_off_raw else None
    except ValueError:
        cut_off_mark = None
    if cut_off_raw and (cut_off_mark is None or not 0 <= cut_off_mark <= 100):
        return None, "Cut-off mark must be a number between 0 and 100."

    # PIN code validation
    comm_pin = data.get('comm_pincode', '').strip()
    if comm_pin:
        pin_digits = _re.sub(r'\D', '', comm_pin)
        if len(pin_digits) != 6:
            return None, "Communication address PIN code must be exactly 6 digits."

    try:
        user = User(
            username=register_no,
            password_hash=generate_password_hash(initial_pass),
            role_id=student_role.id,
            must_change_password=True
        )
        db.session.add(user)
        db.session.flush()  # get user.id without committing yet

        # --- Safe date parser ---
        def _parse_date(val):
            if val and str(val).strip():
                try:
                    return datetime.strptime(str(val).strip(), '%Y-%m-%d').date()
                except ValueError:
                    pass
            return None

        # --- Safe numeric parsers ---
        def _safe_float(val):
            try:
                return float(val) if val and str(val).strip() else None
            except (ValueError, TypeError):
                return None

        def _safe_int(val):
            try:
                return int(val) if val and str(val).strip() else None
            except (ValueError, TypeError):
                return None

        # --- Enrollment status → DB flags ---
        enrollment_status = data.get('student_status') or data.get('enrollment_status', 'Active')
        enrollment_status = str(enrollment_status).strip()
        enrollment_status = {'Active Enrolled': 'Active', 'Inactive': 'Discontinued'}.get(enrollment_status, enrollment_status)
        if enrollment_status not in ('Active', 'Discontinued', 'Graduated', 'Transferred'):
            db.session.rollback()
            return None, 'Student status must be Active, Discontinued, Graduated or Transferred.'
        is_discontinued = enrollment_status in ('Discontinued', 'Graduated', 'Transferred')

        student = Student(
            user_id=user.id,
            register_no=register_no,
            admission_no=admission_no_val,
            roll_no=data.get('roll_no', '').strip() or None,
            name=data.get('name', '').strip(),
            photo_path=data.get('photo_path') or None,
            dob=_parse_date(data.get('dob')),
            gender=data.get('gender', '').strip() or None,
            blood_group=data.get('blood_group', '').strip() or None,
            aadhaar_no=aadhaar_raw,
            pan_no=pan_raw,
            caste=data.get('caste', '').strip() or None,
            cut_off_mark=cut_off_mark,
            college_id_card=college_id_val,
            admission_year=_safe_int(data.get('admission_year')),
            department_id=int(data['department_id']),
            degree=data.get('degree', '').strip() or None,
            regulation=data.get('regulation', '').strip() or None,
            year_id=int(data['year_id']),
            semester=_safe_int(data.get('semester')),
            section_id=int(data['section_id']),
            quota=data.get('quota', '').strip() or None,
            admission_category=data.get('admission_category', '').strip() or None,
            admission_date=_parse_date(data.get('admission_date')),
            student_type=data.get('student_type', '').strip() or None,
            hostel_name=data.get('hostel_name', '').strip() or None,
            room_no=data.get('room_no', '').strip() or None,
            stay_with=data.get('stay_with', '').strip() or None,
            residential_address=data.get('residential_address', '').strip() or None,
            mode_of_transport=data.get('mode_of_transport', '').strip() or None,
            boarding_point=data.get('boarding_point', '').strip() or None,
            hostel_block=data.get('hostel_block', '').strip() or None,
            native_place=data.get('native_place', '').strip() or None,
            community=data.get('community', '').strip() or None,
            mobile=mobile_raw or None,
            whatsapp=wa_raw or None,
            email=email_val,
            academic_year_label=data.get('academic_year_label', '').strip() or None,
            cgpa=_safe_float(data.get('cgpa')),
            attendance_percentage=_safe_float(data.get('attendance_percentage')),
            is_discontinued=is_discontinued,
            student_status=enrollment_status,
        )
        db.session.add(student)
        db.session.flush()  # get student.id

        # --- Parent / Family Details (no fake defaults) ---
        parent = StudentParent(
            student_id=student.id,
            father_name=data.get('father_name', '').strip() or None,
            father_qualification=data.get('father_qualification', '').strip() or None,
            father_occupation=data.get('father_occupation', '').strip() or None,
            father_organization=data.get('father_organization', '').strip() or None,
            father_annual_income=parent_income_values['father_annual_income'],
            father_email=data.get('father_email', '').strip() or None,
            father_mobile=data.get('father_mobile', '').strip() or None,
            father_whatsapp=data.get('father_whatsapp', '').strip() or None,
            mother_name=data.get('mother_name', '').strip() or None,
            mother_qualification=data.get('mother_qualification', '').strip() or None,
            mother_occupation=data.get('mother_occupation', '').strip() or None,
            mother_organization=data.get('mother_organization', '').strip() or None,
            mother_annual_income=parent_income_values['mother_annual_income'],
            mother_email=data.get('mother_email', '').strip() or None,
            mother_mobile=data.get('mother_mobile', '').strip() or None,
            mother_whatsapp=data.get('mother_whatsapp', '').strip() or None,
            guardian_name=data.get('guardian_name', '').strip() or None,
            guardian_relation=data.get('guardian_relation', '').strip() or None,
            guardian_qualification=data.get('guardian_qualification', '').strip() or None,
            guardian_occupation=data.get('guardian_occupation', '').strip() or None,
            guardian_organization=data.get('guardian_organization', '').strip() or None,
            guardian_annual_income=parent_income_values['guardian_annual_income'],
            guardian_mobile=data.get('guardian_mobile', '').strip() or None,
            guardian_email=data.get('guardian_email', '').strip() or None,
            primary_guardian=data.get('primary_guardian', '').strip() or None,
        )
        db.session.add(parent)

        # --- Communication Address ---
        comm_door     = data.get('comm_door', '').strip() or None
        comm_street   = data.get('comm_street', '').strip() or None
        comm_area     = data.get('comm_area', '').strip() or None
        comm_village  = data.get('comm_village', '').strip() or None
        comm_city     = data.get('comm_city', '').strip() or None
        comm_taluk    = data.get('comm_taluk', '').strip() or None
        comm_district = data.get('comm_district', '').strip() or None
        comm_state    = data.get('comm_state', '').strip() or None
        comm_pincode  = data.get('comm_pincode', '').strip() or None

        addr_comm = StudentAddress(
            student_id=student.id,
            address_type='COMMUNICATION',
            door_no=comm_door, street=comm_street, area=comm_area,
            village=comm_village, city=comm_city, taluk=comm_taluk,
            district=comm_district, state=comm_state, pincode=comm_pincode,
            post_office=data.get('comm_post_office', '').strip() or None,
            country=data.get('comm_country', '').strip() or None,
            address_line_1=data.get('address_line_1', '').strip() or None,
            address_line_2=data.get('address_line_2', '').strip() or None,
            address_line_3=data.get('address_line_3', '').strip() or None,
            address_line_4=data.get('address_line_4', '').strip() or None,
            address_line_5=data.get('address_line_5', '').strip() or None,
        )
        db.session.add(addr_comm)

        # --- Permanent Address ---
        same_as_comm = data.get('same_as_comm') in ('on', 'true', '1', 'yes')
        if same_as_comm:
            addr_perm = StudentAddress(
                student_id=student.id, address_type='PERMANENT',
                door_no=comm_door, street=comm_street, area=comm_area,
                village=comm_village, city=comm_city, taluk=comm_taluk,
                district=comm_district, state=comm_state, pincode=comm_pincode,
                post_office=data.get('comm_post_office', '').strip() or None,
                country=data.get('comm_country', '').strip() or None,
                address_line_1=data.get('address_line_1', '').strip() or None,
                address_line_2=data.get('address_line_2', '').strip() or None,
                address_line_3=data.get('address_line_3', '').strip() or None,
                address_line_4=data.get('address_line_4', '').strip() or None,
                address_line_5=data.get('address_line_5', '').strip() or None,
            )
        else:
            perm_pin = data.get('perm_pincode', '').strip() or None
            addr_perm = StudentAddress(
                student_id=student.id,
                address_type='PERMANENT',
                door_no=data.get('perm_door', '').strip() or None,
                street=data.get('perm_street', '').strip() or None,
                area=data.get('perm_area', '').strip() or None,
                village=data.get('perm_village', '').strip() or None,
                city=data.get('perm_city', '').strip() or None,
                taluk=data.get('perm_taluk', '').strip() or None,
                district=data.get('perm_district', '').strip() or None,
                state=data.get('perm_state', '').strip() or None,
                pincode=perm_pin,
                post_office=data.get('perm_post_office', '').strip() or None,
                country=data.get('perm_country', '').strip() or None,
                address_line_1=data.get('perm_address_line_1', '').strip() or None,
                address_line_2=data.get('perm_address_line_2', '').strip() or None,
                address_line_3=data.get('perm_address_line_3', '').strip() or None,
                address_line_4=data.get('perm_address_line_4', '').strip() or None,
                address_line_5=data.get('perm_address_line_5', '').strip() or None,
            )
        db.session.add(addr_perm)

        # --- Education Records (only if provided; no fake defaults) ---
        sch_10 = data.get('sch_10', '').strip()
        marks_10_raw = data.get('marks_10', '').strip()
        if sch_10 or marks_10_raw:
            marks_10 = _safe_float(marks_10_raw)
            pct_10 = round(marks_10 / 5.0, 2) if marks_10 is not None else None
            edu10 = StudentEducation(
                student_id=student.id, level='10th',
                subject_group=data.get('group_10', '').strip() or None,
                school_name=sch_10 or None,
                board=data.get('board_10', '').strip() or None,
                medium=data.get('medium_10', '').strip() or None,
                passing_year=_safe_int(data.get('year_10', '').strip()),
                marks_obtained=marks_10,
                max_marks=500.0,
                percentage=pct_10,
            )
            db.session.add(edu10)

        sch_12 = data.get('sch_12', '').strip()
        marks_12_raw = data.get('marks_12', '').strip()
        if sch_12 or marks_12_raw:
            marks_12 = _safe_float(marks_12_raw)
            pct_12 = round(marks_12 / 6.0, 2) if marks_12 is not None else None
            edu12 = StudentEducation(
                student_id=student.id, level='12th',
                subject_group=data.get('group_12', '').strip() or None,
                school_name=sch_12 or None,
                board=data.get('board_12', '').strip() or None,
                medium=data.get('medium_12', '').strip() or None,
                passing_year=_safe_int(data.get('year_12', '').strip()),
                marks_obtained=marks_12,
                max_marks=600.0,
                percentage=pct_12,
            )
            db.session.add(edu12)

        # Single commit for the whole transaction
        db.session.commit()

    except Exception as e:
        db.session.rollback()
        # Do not expose raw SQL errors or sensitive info
        import logging
        logging.getLogger(__name__).error("create_student failed: %s", type(e).__name__)
        return None, "Student creation failed due to a database error. Please try again or contact support."

    log_action('CREATE_STUDENT', f"Created student {register_no} — {student.name} (Status: {enrollment_status})")
    return student, None

def update_student(student_id, data, photo_file=None):
    """
    Comprehensive update of student record across Basic/Profile, Personal,
    Contact/Family, Communication & Permanent Addresses, and Academic details.
    Runs inside a single database transaction.
    """
    import os
    import re
    import time
    from flask import current_app

    student = Student.query.get(student_id)
    if not student:
        return False, "Student not found."

    changed_fields = []

    def _track_change(field_name, old_val, new_val):
        old_s = str(old_val or '').strip()
        new_s = str(new_val or '').strip()
        if old_s != new_s:
            changed_fields.append(field_name)

    try:
        # --- 1. Basic & Profile / Identity ---
        if 'name' in data and data['name'].strip():
            _track_change('Name', student.name, data['name'].strip())
            student.name = data['name'].strip()

        if 'register_no' in data and data['register_no'].strip():
            new_reg = data['register_no'].strip().upper()
            if new_reg != student.register_no:
                # Check uniqueness
                existing = Student.query.filter(Student.register_no == new_reg, Student.id != student.id).first()
                if existing:
                    return False, f"Register number '{new_reg}' is already assigned to another student."
                _track_change('Register No', student.register_no, new_reg)
                student.register_no = new_reg
                if student.user_id:
                    user = User.query.get(student.user_id)
                    if user:
                        user.username = new_reg

        if 'status' in data:
            st_val = data['status'].strip().title()
            st_val = {'Active Enrolled': 'Active', 'Inactive': 'Discontinued'}.get(st_val, st_val)
            allowed_statuses = {'Active', 'Discontinued', 'Graduated', 'Transferred'}
            if st_val not in allowed_statuses:
                return False, 'Student status must be Active, Discontinued, Graduated or Transferred.'
            _track_change('Status', student.student_status or ('Discontinued' if student.is_discontinued else 'Active'), st_val)
            student.student_status = st_val
            if st_val == 'Discontinued':
                student.is_discontinued = True
                if not student.discontinued_date:
                    student.discontinued_date = date.today()
            else:
                student.is_discontinued = False
                student.discontinued_date = None
                student.discontinued_reason = None

        if 'roll_no' in data:
            student.roll_no = data['roll_no'].strip() or None
        if 'caste' in data:
            student.caste = data['caste'].strip() or None
        if 'cut_off_mark' in data:
            raw_cutoff = data['cut_off_mark'].strip()
            try:
                cutoff = float(raw_cutoff) if raw_cutoff else None
            except ValueError:
                return False, 'Cut-off mark must be a number between 0 and 100.'
            if cutoff is not None and not 0 <= cutoff <= 100:
                return False, 'Cut-off mark must be a number between 0 and 100.'
            student.cut_off_mark = cutoff
        if 'pan_no' in data:
            pan = data['pan_no'].replace(' ', '').strip().upper()
            if pan and ('x' in pan.lower() or '*' in pan):
                pass
            elif pan and not re.fullmatch(r'[A-Z]{5}[0-9]{4}[A-Z]', pan):
                return False, 'PAN must use the format ABCDE1234F.'
            else:
                student.pan_no = pan or None

        if 'dob' in data and data['dob'].strip():
            dob_str = data['dob'].strip()
            new_dob = None
            for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
                try:
                    new_dob = datetime.strptime(dob_str, fmt).date()
                    break
                except ValueError:
                    pass
            if new_dob:
                _track_change('DOB', student.dob, new_dob)
                student.dob = new_dob

        if 'gender' in data:
            _track_change('Gender', student.gender, data['gender'].strip())
            student.gender = data['gender'].strip()

        if 'blood_group' in data:
            _track_change('Blood Group', student.blood_group, data['blood_group'].strip())
            student.blood_group = data['blood_group'].strip() or None

        if 'community' in data:
            _track_change('Community', student.community, data['community'].strip())
            student.community = data['community'].strip() or None

        if 'quota' in data:
            _track_change('Quota', student.quota, data['quota'].strip())
            student.quota = data['quota'].strip() or None

        if 'student_type' in data:
            st_type = data['student_type'].strip()
            _track_change('Student Type', student.student_type, st_type)
            student.student_type = st_type
            if st_type.lower() == 'hosteller':
                student.hostel_name = data.get('hostel_name', student.hostel_name or '').strip() or None
                student.room_no = data.get('room_no', student.room_no or '').strip() or None
                if 'hostel_block' in data: student.hostel_block = data['hostel_block'].strip() or None
            else:
                student.hostel_name = None
                student.room_no = None
                student.hostel_block = None

        for key, column, limit in (
            ('stay_with', 'stay_with', 120), ('residential_address', 'residential_address', 4000),
            ('mode_of_transport', 'mode_of_transport', 100), ('boarding_point', 'boarding_point', 150),
        ):
            if key in data:
                setattr(student, column, data[key].strip()[:limit] or None)

        if 'native_place' in data:
            _track_change('Native Place', student.native_place, data['native_place'].strip())
            student.native_place = data['native_place'].strip() or None

        if 'aadhaar_no' in data:
            raw_aadhaar = data['aadhaar_no'].replace(' ', '').replace('-', '').strip()
            if raw_aadhaar:
                if 'x' in raw_aadhaar.lower() or '*' in raw_aadhaar or '•' in raw_aadhaar:
                    # Displayed masked value was not changed - preserve existing stored raw Aadhaar
                    pass
                elif len(raw_aadhaar) != 12 or not raw_aadhaar.isdigit():
                    return False, "Aadhaar number must contain exactly 12 digits."
                else:
                    _track_change('Aadhaar', '******', '******')
                    student.aadhaar_no = raw_aadhaar

        # --- 3. Contact Details ---
        if 'mobile' in data:
            clean_mob = re.sub(r'\D', '', data['mobile'].strip())
            if clean_mob and len(clean_mob) != 10:
                return False, "Student phone number must contain 10 digits."
            _track_change('Phone', student.mobile, clean_mob)
            student.mobile = clean_mob or None

        if 'whatsapp' in data:
            clean_wa = re.sub(r'\D', '', data['whatsapp'].strip())
            if clean_wa and len(clean_wa) != 10:
                return False, "WhatsApp number must contain 10 digits."
            _track_change('WhatsApp', getattr(student, 'whatsapp', None), clean_wa)
            student.whatsapp = clean_wa or None

        if 'email' in data:
            clean_email = data['email'].strip()
            if clean_email and '@' not in clean_email:
                return False, "Invalid official college email format."
            _track_change('Email', student.email, clean_email)
            student.email = clean_email or None

        # --- 4. Family Information ---
        if not student.parents:
            parent = StudentParent(student_id=student.id)
            db.session.add(parent)
            student.parents = parent

        if 'father_name' in data:
            student.parents.father_name = data['father_name'].strip() or None
        if 'father_occupation' in data:
            student.parents.father_occupation = data['father_occupation'].strip() or None
        for key in ('father_qualification', 'father_organization', 'father_email', 'mother_qualification', 'mother_organization', 'mother_email', 'guardian_qualification', 'guardian_occupation', 'guardian_organization', 'guardian_email', 'primary_guardian'):
            if key in data:
                setattr(student.parents, key, data[key].strip() or None)
        for key in ('father_annual_income', 'mother_annual_income', 'guardian_annual_income'):
            if key in data:
                raw_income = data[key].strip()
                try:
                    income = float(raw_income) if raw_income else None
                except ValueError:
                    return False, 'Annual income must be a non-negative amount.'
                if income is not None and income < 0:
                    return False, 'Annual income must be a non-negative amount.'
                setattr(student.parents, key, income)
        if 'father_mobile' in data:
            clean_fm = re.sub(r'\D', '', data['father_mobile'].strip())
            student.parents.father_mobile = clean_fm or None
        if 'father_whatsapp' in data:
            clean_fwa = re.sub(r'\D', '', data['father_whatsapp'].strip())
            student.parents.father_whatsapp = clean_fwa or None

        if 'mother_name' in data:
            student.parents.mother_name = data['mother_name'].strip() or None
        if 'mother_occupation' in data:
            student.parents.mother_occupation = data['mother_occupation'].strip() or None
        if 'mother_mobile' in data:
            clean_mm = re.sub(r'\D', '', data['mother_mobile'].strip())
            student.parents.mother_mobile = clean_mm or None
        if 'mother_whatsapp' in data:
            clean_mwa = re.sub(r'\D', '', data['mother_whatsapp'].strip())
            student.parents.mother_whatsapp = clean_mwa or None

        if 'guardian_name' in data:
            student.parents.guardian_name = data['guardian_name'].strip() or None
        if 'guardian_relation' in data:
            student.parents.guardian_relation = data['guardian_relation'].strip() or None
        if 'guardian_mobile' in data:
            clean_gm = re.sub(r'\D', '', data['guardian_mobile'].strip())
            student.parents.guardian_mobile = clean_gm or None

        # --- 5. Communication & Permanent Addresses ---
        comm_addr = None
        perm_addr = None
        for a in student.addresses:
            if a.address_type == 'COMMUNICATION':
                comm_addr = a
            elif a.address_type == 'PERMANENT':
                perm_addr = a

        if not comm_addr:
            comm_addr = StudentAddress(student_id=student.id, address_type='COMMUNICATION')
            db.session.add(comm_addr)
        if not perm_addr:
            perm_addr = StudentAddress(student_id=student.id, address_type='PERMANENT')
            db.session.add(perm_addr)

        comm_fields = ['comm_door', 'comm_street', 'comm_area', 'comm_village', 'comm_city', 'comm_taluk', 'comm_district', 'comm_state', 'comm_pincode']
        comm_fields += ['comm_post_office', 'comm_country']
        comm_fields += [f'address_line_{index}' for index in range(1, 6)]
        if any(k in data for k in comm_fields):
            if 'comm_door' in data: comm_addr.door_no = data['comm_door'].strip() or None
            if 'comm_street' in data: comm_addr.street = data['comm_street'].strip() or None
            if 'comm_area' in data: comm_addr.area = data['comm_area'].strip() or None
            if 'comm_village' in data: comm_addr.village = data['comm_village'].strip() or None
            if 'comm_city' in data: comm_addr.city = data['comm_city'].strip() or None
            if 'comm_taluk' in data: comm_addr.taluk = data['comm_taluk'].strip() or None
            if 'comm_district' in data: comm_addr.district = data['comm_district'].strip() or None
            if 'comm_state' in data: comm_addr.state = data['comm_state'].strip() or None
            if 'comm_post_office' in data: comm_addr.post_office = data['comm_post_office'].strip() or None
            if 'comm_country' in data: comm_addr.country = data['comm_country'].strip() or None
            if 'comm_pincode' in data:
                pin_comm = data['comm_pincode'].strip()
                if pin_comm and len(pin_comm) != 6:
                    return False, "Communication address PIN code must contain 6 digits."
                comm_addr.pincode = pin_comm or None
            for index in range(1, 6):
                key = f'address_line_{index}'
                if key in data:
                    setattr(comm_addr, key, data[key].strip() or None)

        same_as_comm = data.get('same_as_comm') in ('on', 'true', '1', 'yes', True)
        if same_as_comm:
            perm_addr.door_no = comm_addr.door_no
            perm_addr.street = comm_addr.street
            perm_addr.area = comm_addr.area
            perm_addr.village = comm_addr.village
            perm_addr.city = comm_addr.city
            perm_addr.taluk = comm_addr.taluk
            perm_addr.district = comm_addr.district
            perm_addr.state = comm_addr.state
            perm_addr.pincode = comm_addr.pincode
            perm_addr.post_office = comm_addr.post_office
            perm_addr.country = comm_addr.country
        else:
            perm_fields = ['perm_door', 'perm_street', 'perm_area', 'perm_village', 'perm_city', 'perm_taluk', 'perm_district', 'perm_state', 'perm_pincode', 'perm_post_office', 'perm_country']
            if any(k in data for k in perm_fields):
                if 'perm_door' in data: perm_addr.door_no = data['perm_door'].strip() or None
                if 'perm_street' in data: perm_addr.street = data['perm_street'].strip() or None
                if 'perm_area' in data: perm_addr.area = data['perm_area'].strip() or None
                if 'perm_village' in data: perm_addr.village = data['perm_village'].strip() or None
                if 'perm_city' in data: perm_addr.city = data['perm_city'].strip() or None
                if 'perm_taluk' in data: perm_addr.taluk = data['perm_taluk'].strip() or None
                if 'perm_district' in data: perm_addr.district = data['perm_district'].strip() or None
                if 'perm_state' in data: perm_addr.state = data['perm_state'].strip() or None
                if 'perm_post_office' in data: perm_addr.post_office = data['perm_post_office'].strip() or None
                if 'perm_country' in data: perm_addr.country = data['perm_country'].strip() or None
                if 'perm_pincode' in data:
                    pin_perm = data['perm_pincode'].strip()
                    if pin_perm and len(pin_perm) != 6:
                        return False, "Permanent address PIN code must contain 6 digits."
                    perm_addr.pincode = pin_perm or None

        # --- 6. Academic Information ---
        if 'department_id' in data and str(data['department_id']).strip():
            new_dept = int(data['department_id'])
            _track_change('Department', student.department_id, new_dept)
            student.department_id = new_dept

        if 'year_id' in data and str(data['year_id']).strip():
            new_yr = int(data['year_id'])
            _track_change('Year', student.year_id, new_yr)
            student.year_id = new_yr

        if 'semester' in data and str(data['semester']).strip():
            new_sem = int(data['semester'])
            _track_change('Semester', student.semester, new_sem)
            student.semester = new_sem
        elif 'semester' in data:
            student.semester = None

        if 'section_id' in data and str(data['section_id']).strip():
            new_sec = int(data['section_id'])
            _track_change('Section', student.section_id, new_sec)
            student.section_id = new_sec

        if 'degree' in data:
            student.degree = data['degree'].strip() or None
        if 'regulation' in data:
            student.regulation = data['regulation'].strip() or None
        if 'admission_year' in data:
            student.admission_year = int(data['admission_year']) if str(data['admission_year']).strip() else None
        if 'academic_year_label' in data:
            student.academic_year_label = data['academic_year_label'].strip() or None
        if 'cgpa' in data:
            try:
                student.cgpa = float(data['cgpa']) if str(data['cgpa']).strip() else None
            except (TypeError, ValueError):
                return False, "CGPA must be a number."
        if 'attendance_percentage' in data:
            try:
                student.attendance_percentage = (
                    float(data['attendance_percentage']) if str(data['attendance_percentage']).strip() else None
                )
            except (TypeError, ValueError):
                return False, "Attendance percentage must be a number."

        if 'admission_no' in data:
            adm_no = data['admission_no'].strip()
            if adm_no and adm_no != student.admission_no:
                ex_adm = Student.query.filter(Student.admission_no == adm_no, Student.id != student.id).first()
                if ex_adm:
                    return False, f"Admission number '{adm_no}' is already in use."
                student.admission_no = adm_no
            elif not adm_no:
                student.admission_no = None

        if 'admission_date' in data and data['admission_date'].strip():
            adm_date_str = data['admission_date'].strip()
            for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
                try:
                    student.admission_date = datetime.strptime(adm_date_str, fmt).date()
                    break
                except ValueError:
                    pass

        if 'admission_category' in data:
            student.admission_category = data['admission_category'].strip() or None

        if 'college_id_card' in data:
            cid = data['college_id_card'].strip()
            if cid and cid != student.college_id_card:
                ex_cid = Student.query.filter(Student.college_id_card == cid, Student.id != student.id).first()
                if ex_cid:
                    return False, f"College ID card '{cid}' is already in use."
                student.college_id_card = cid
            elif not cid:
                student.college_id_card = None

        # --- 7. Profile Photo Processing ---
        remove_photo = data.get('remove_photo') in ('on', 'true', '1', 'yes', True)
        if remove_photo:
            if student.photo_path:
                old_file = os.path.join(current_app.static_folder, student.photo_path)
                student.photo_path = None
                _track_change('Profile Photo', 'Custom', 'Default')
                if os.path.exists(old_file):
                    try:
                        os.remove(old_file)
                    except OSError:
                        pass
        elif photo_file and hasattr(photo_file, 'filename') and photo_file.filename != '':
            ext = os.path.splitext(photo_file.filename)[1].lower()
            if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                photo_file.seek(0, 2)
                fsize = photo_file.tell()
                photo_file.seek(0)
                if fsize > 5 * 1024 * 1024:
                    return False, "Profile photo exceeds 5 MB limit. Please choose a smaller image."
                
                upload_dir = os.path.join(current_app.static_folder, 'uploads', 'profiles')
                os.makedirs(upload_dir, exist_ok=True)
                safe_reg = student.register_no.replace('/', '_').replace('\\', '_').upper()
                filename = f"student_{safe_reg}_{int(time.time())}{ext}"
                target_path = os.path.join(upload_dir, filename)
                photo_file.save(target_path)
                
                old_path = student.photo_path
                student.photo_path = f"uploads/profiles/{filename}"
                _track_change('Profile Photo', old_path or 'Default', student.photo_path)

                # Clean up old file if safe
                if old_path:
                    old_abs = os.path.join(current_app.static_folder, old_path)
                    if os.path.exists(old_abs) and old_abs != target_path:
                        try:
                            os.remove(old_abs)
                        except OSError:
                            pass
            else:
                return False, "Invalid image format. Allowed formats: JPG, JPEG, PNG, WEBP."

        # Commit everything in single transaction
        db.session.commit()

        change_summary = ", ".join(changed_fields[:6]) if changed_fields else "No core fields changed"
        log_action('UPDATE_STUDENT_PROFILE', f"Admin updated student {student.register_no} ({change_summary})")
        return True, "Student details updated successfully."

    except Exception as e:
        db.session.rollback()
        return False, f"Failed to save student details: {str(e)}"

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
    from database.models import AttendanceRecord, Mark, LeaveRequest, StudentAssignment, SemesterResult, Announcement, AuditLog
    student = Student.query.get(student_id)
    if student:
        reg = student.register_no
        user_id = student.user_id
        AttendanceRecord.query.filter_by(student_id=student.id).delete()
        Mark.query.filter_by(student_id=student.id).delete()
        LeaveRequest.query.filter_by(student_id=student.id).delete()
        StudentAssignment.query.filter_by(student_id=student.id).delete()
        SemesterResult.query.filter_by(student_id=student.id).delete()
        Announcement.query.filter_by(student_id=student.id).update({'student_id': None})
        db.session.delete(student)
        db.session.commit()
        user = User.query.get(user_id)
        if user:
            LeaveRequest.query.filter_by(approved_by_id=user.id).update({'approved_by_id': None})
            AuditLog.query.filter_by(user_id=user.id).update({'user_id': None})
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
        dist = next((address.district for address in s.addresses if address.district), '')
        st = s.addresses[0].state if s.addresses else ''
        status = 'Trash' if s.is_deleted else (s.student_status or ('Discontinued' if s.is_discontinued else 'Active'))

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
    adm_yr = student.admission_year
    batch_str = f"{adm_yr} - {adm_yr + 4}" if adm_yr else "Not provided"
    
    status_label = "Trash" if student.is_deleted else (student.student_status or ("Discontinued" if student.is_discontinued else "Active"))
    residence_norm = (
        "Hosteller" if "hostel" in (student.student_type or "").lower()
        else "Day Scholar" if student.student_type
        else "Not provided"
    )

    # 2. Aadhaar Masking
    aadhaar_raw = student.aadhaar_no or ""
    aadhaar_digits = re.sub(r'\D', '', str(aadhaar_raw))
    if len(aadhaar_digits) >= 4:
        aadhaar_masked = f"XXXX XXXX {aadhaar_digits[-4:]}"
    else:
        aadhaar_masked = "Not provided"
    pan_value = student.pan_no or ''
    pan_masked = f"{'X' * max(0, len(pan_value) - 4)}{pan_value[-4:]}" if pan_value else "Not provided"

    # 3. Contacts
    student_phone = student.mobile
    student_wa = getattr(student, 'whatsapp', None)
    official_email = student.email or "Not provided"
    alt_phone = (student.parents.mother_mobile if student.parents and student.parents.mother_mobile else 
                (student.parents.guardian_mobile if student.parents and student.parents.guardian_mobile else None))

    clean_wa = clean_whatsapp_number(student_wa)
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
    comm_dict = {'door': '', 'street': '', 'area': '', 'village': '', 'city': '', 'taluk': '', 'district': '', 'state': '', 'pincode': '', 'post_office': '', 'country': '', 'full': 'Address not provided', 'line1': 'Not provided', 'line2': 'Not provided', 'line3': 'Not provided'}
    perm_dict = {'door': '', 'street': '', 'area': '', 'village': '', 'city': '', 'taluk': '', 'district': '', 'state': '', 'pincode': '', 'post_office': '', 'country': '', 'full': 'Address not provided', 'line1': 'Not provided', 'line2': 'Not provided', 'line3': 'Not provided'}

    for addr in student.addresses:
        address_lines = [
            getattr(addr, f'address_line_{index}', None)
            for index in range(1, 6)
        ]
        address_lines = [line for line in address_lines if line]
        location_parts = [p.strip() for p in [addr.door_no, addr.street, addr.area, addr.village, addr.city, addr.taluk, addr.district] if p and p.strip()]
        address_content = address_lines or location_parts
        full_parts = address_content + ([addr.state] if address_content and addr.state else [])
        full_str = ", ".join(full_parts)
        if address_content and addr.pincode:
            full_str += f" - {addr.pincode}"
        if not address_content:
            full_str = "Address not provided"

        info = {
            'door': addr.door_no or "",
            'street': addr.street or "",
            'area': addr.area or "",
            'village': addr.village or "",
            'city': addr.city or "",
            'taluk': addr.taluk or "",
            'district': addr.district or "",
            'state': addr.state or "",
            'pincode': addr.pincode or "",
            'post_office': addr.post_office or "",
            'country': addr.country or "",
            'full': full_str,
            'line1': ", ".join([p for p in [addr.door_no, addr.street] if p]) or "Not provided",
            'line2': ", ".join([p for p in [addr.area, addr.village] if p]) or "Not provided",
            'line3': ", ".join([p for p in [addr.city, addr.taluk] if p]) or "Not provided",
            'line4': address_lines[3] if len(address_lines) > 3 else "Not provided",
            'line5': address_lines[4] if len(address_lines) > 4 else "Not provided",
            'address_lines': address_lines,
        }

        if addr.address_type == 'COMMUNICATION':
            comm_dict = info
        elif addr.address_type == 'PERMANENT':
            perm_dict = info

    map_url = None
    if comm_dict['full'] and comm_dict['full'] != 'Address not provided':
        dest_enc = urllib.parse.quote(comm_dict['full'])
        map_url = f"https://www.google.com/maps/dir/?api=1&origin=Hindusthan+Institute+of+Technology+Coimbatore&destination={dest_enc}"

    # 6. Academic
    dept_name = student.department.name if student.department else "Not provided"
    dept_code = student.department.code if student.department else "Not provided"
    year_name = student.year.year_name if student.year else "Not provided"
    year_num = student.year.year_number if student.year else None
    sec_name = student.section.section_name if student.section else "Not provided"
    sem_num = student.semester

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
    qualifications = [{
        'id': row.id, 'level': row.level, 'subject_group': row.subject_group,
        'institution': row.school_name, 'board': row.board, 'medium': row.medium,
        'percentage': row.percentage, 'year': row.passing_year,
        'attachment': row.marksheet_path,
    } for row in StudentEducation.query.filter_by(student_id=student.id).order_by(StudentEducation.passing_year.asc()).all()]
    goal = StudentGoal.query.filter_by(student_id=student.id).first()
    hostel_history = StudentHostelHistory.query.filter_by(student_id=student.id).order_by(StudentHostelHistory.academic_year.asc()).all()
    counselling = StudentCounsellingRecord.query.filter_by(student_id=student.id).order_by(StudentCounsellingRecord.created_at.desc()).all()
    semester_rows = SemesterResult.query.filter_by(student_id=student.id).order_by(SemesterResult.semester.asc()).all()
    subject_marks = Mark.query.filter_by(student_id=student.id).order_by(Mark.semester.asc(), Mark.subject_id.asc(), Mark.exam_type.asc()).all()
    subject_catalog = Subject.query.filter_by(department_id=student.department_id).order_by(Subject.semester.asc(), Subject.code.asc()).all()
    subject_catalog = [row for row in subject_catalog if
                       (not row.regulation or row.regulation == student.regulation)
                       and (not row.batch or row.batch == student.admission_year)]

    payload = {
        'success': True,
        'student': {
            'id': student.id,
            'register_no': student.register_no,
            'name': student.name,
            'photo_path': student.photo_path,
            'initials': initials,
            'cgpa': round(student.cgpa, 2) if student.cgpa is not None else None,
            'status': status_label,
            'is_discontinued': student.is_discontinued,
            'is_deleted': student.is_deleted
        },
        'personal': {
            'dob': student.dob.strftime('%d-%m-%Y') if student.dob else "Not provided",
            'gender': (student.gender or "Not provided").title(),
            'blood_group': student.blood_group or "Not provided",
            'community': student.community or "Not provided",
            'caste': student.caste or "Not provided",
            'quota': student.quota or "Not provided",
            'cut_off_mark': student.cut_off_mark,
            'student_status': student.student_status or status_label,
            'pan_masked': pan_masked,
            'residence': residence_norm,
            'hostel_name': student.hostel_name or "Not provided",
            'room_no': student.room_no or "Not provided",
            'native_place': student.native_place or "Not provided",
            'aadhaar_masked': aadhaar_masked,
            'aadhaar_raw': "Protected"
        },
        'contact': {
            'phone': student_phone or "Not provided",
            'whatsapp': student_wa or "Not provided",
            'email': official_email,
            'alt_phone': alt_phone or "Not provided",
            'whatsapp_link': wa_link,
            'has_whatsapp': bool(clean_wa)
        },
        'family': {
            'father_name': father_name,
            'father_qualification': getattr(parents_obj, 'father_qualification', None) if parents_obj else None,
            'father_occupation': father_occ,
            'father_organization': getattr(parents_obj, 'father_organization', None) if parents_obj else None,
            'father_annual_income': str(parents_obj.father_annual_income) if parents_obj and parents_obj.father_annual_income is not None else None,
            'father_mobile': father_mob,
            'father_whatsapp': parents_obj.father_whatsapp if parents_obj else None,
            'father_email': getattr(parents_obj, 'father_email', None) if parents_obj else None,
            'mother_name': mother_name,
            'mother_qualification': getattr(parents_obj, 'mother_qualification', None) if parents_obj else None,
            'mother_occupation': mother_occ,
            'mother_organization': getattr(parents_obj, 'mother_organization', None) if parents_obj else None,
            'mother_annual_income': str(parents_obj.mother_annual_income) if parents_obj and parents_obj.mother_annual_income is not None else None,
            'mother_mobile': mother_mob,
            'mother_whatsapp': parents_obj.mother_whatsapp if parents_obj else None,
            'mother_email': getattr(parents_obj, 'mother_email', None) if parents_obj else None,
            'guardian_name': guardian_name,
            'guardian_relation': guardian_rel,
            'guardian_qualification': getattr(parents_obj, 'guardian_qualification', None) if parents_obj else None,
            'guardian_occupation': getattr(parents_obj, 'guardian_occupation', None) if parents_obj else None,
            'guardian_organization': getattr(parents_obj, 'guardian_organization', None) if parents_obj else None,
            'guardian_annual_income': str(parents_obj.guardian_annual_income) if parents_obj and parents_obj.guardian_annual_income is not None else None,
            'guardian_mobile': guardian_mob,
            'guardian_email': getattr(parents_obj, 'guardian_email', None) if parents_obj else None,
            'primary_guardian': getattr(parents_obj, 'primary_guardian', None) if parents_obj else None,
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
            'degree': student.degree,
            'admission_year': student.admission_year,
            'regulation': student.regulation,
            'batch': batch_str,
            'academic_year': getattr(student, 'academic_year_label', None) or "Not provided",
            'year_id': student.year_id,
            'year_name': year_name,
            'year_number': year_num,
            'semester': sem_num,
            'semester_name': f"Semester {sem_num}" if sem_num else "Not provided",
            'section_id': student.section_id,
            'section_name': f"Section {sec_name}",
            'admission_no': student.admission_no or None,
            'roll_no': student.roll_no,
            'admission_date': student.admission_date.strftime('%d-%m-%Y') if student.admission_date else "Not provided",
            'admission_date_iso': student.admission_date.isoformat() if student.admission_date else None,
            'admission_category': student.admission_category,
            'college_id_card': student.college_id_card or None,
            'status': status_label,
            'cgpa': round(student.cgpa, 2) if student.cgpa is not None else None,
            'attendance_percentage': (
                round(student.attendance_percentage, 2)
                if getattr(student, 'attendance_percentage', None) is not None
                else None
            )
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
        'marks_summary': marks_summary,
        'qualifications': qualifications,
        'goals': ({
            'personal_goal': goal.personal_goal, 'academic_goal': goal.academic_goal,
            'target_percentage': goal.target_percentage, 'target_cgpa': goal.target_cgpa,
            'career_objective': goal.career_objective, 'placement_goal': goal.placement_goal,
        } if goal else None),
        'residence': {
            'stay_with': student.stay_with,
            'residential_address': student.residential_address,
            'mode_of_transport': student.mode_of_transport,
            'boarding_point': student.boarding_point,
            'hostel_block': student.hostel_block,
            'hostel_history': [{
                'academic_year': row.academic_year, 'hostel_name': row.hostel_name,
                'hostel_block': row.hostel_block, 'room_no': row.room_no,
                'start_date': row.start_date.isoformat() if row.start_date else None,
                'end_date': row.end_date.isoformat() if row.end_date else None,
            } for row in hostel_history],
        },
        'semester_records': [{
            'semester': row.semester, 'academic_year': row.academic_year,
            'attendance_percentage': row.attendance_percentage, 'gpa': row.gpa, 'cgpa': row.cgpa,
            'class_rank': row.class_rank, 'result_status': row.result_status,
            'academic_remarks': row.academic_remarks,
        } for row in semester_rows],
        'subject_results': [{
            'id': row.id, 'semester': row.semester, 'subject_code': row.subject.code if row.subject else None,
            'subject_name': row.subject.name if row.subject else None, 'exam_type': row.exam_type,
            'marks_obtained': row.marks_obtained, 'max_marks': row.max_marks,
            'target_marks': row.target_marks, 'internal_marks': row.internal_marks,
            'ese_grade': row.ese_grade or row.grade, 'passing_month_year': row.passing_month_year,
            'serial_number': row.serial_number,
        } for row in subject_marks],
        'subject_catalog': [{
            'id': row.id, 'code': row.code, 'name': row.name, 'semester': row.semester,
            'credits': row.credits, 'regulation': row.regulation, 'batch': row.batch,
        } for row in subject_catalog],
        'counselling': [{
            'id': row.id, 'semester': row.semester, 'test': row.test, 'reason': row.reason,
            'corrective_action': row.corrective_action, 'target_in_next_test': row.target_in_next_test,
            'signature_date': row.signature_date.isoformat() if row.signature_date else None,
            'tutor_remarks': row.tutor_remarks, 'created_at': row.created_at.isoformat() if row.created_at else None,
        } for row in counselling],
    }

    return payload, None


