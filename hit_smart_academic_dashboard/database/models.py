from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

class Role(db.Model):
    __tablename__ = 'roles'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False) # ADMIN, HOD, FACULTY, STUDENT
    description = db.Column(db.String(255))
    
    users = db.relationship('User', backref='role', lazy=True)

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False) # Register No or Faculty ID
    password_hash = db.Column(db.String(255), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey('roles.id'), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    must_change_password = db.Column(db.Boolean, default=False)
    last_login = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    faculty_profile = db.relationship('Faculty', backref='user', uselist=False, lazy=True)
    student_profile = db.relationship('Student', backref='user', uselist=False, lazy=True)

class Department(db.Model):
    __tablename__ = 'departments'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False) # CSE, ECE, AIDS, MECH, AERO, AIML
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    hod_faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    students = db.relationship('Student', backref='department', lazy=True, foreign_keys='Student.department_id')
    subjects = db.relationship('Subject', backref='department', lazy=True)

class AcademicYear(db.Model):
    __tablename__ = 'academic_years'
    id = db.Column(db.Integer, primary_key=True)
    year_label = db.Column(db.String(20), nullable=False) # 2025-2026
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    is_current = db.Column(db.Boolean, default=True)

class Year(db.Model):
    __tablename__ = 'years'
    id = db.Column(db.Integer, primary_key=True)
    year_number = db.Column(db.Integer, nullable=False) # 1, 2, 3, 4
    year_name = db.Column(db.String(20), nullable=False) # I Year, II Year, III Year, IV Year

class Section(db.Model):
    __tablename__ = 'sections'
    id = db.Column(db.Integer, primary_key=True)
    section_name = db.Column(db.String(10), nullable=False) # A, B, C, D

class Subject(db.Model):
    __tablename__ = 'subjects'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), nullable=False) # CS8591
    name = db.Column(db.String(150), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    semester = db.Column(db.Integer, default=1)
    credits = db.Column(db.Integer, default=3)

    year = db.relationship('Year', backref='subjects')

class Faculty(db.Model):
    __tablename__ = 'faculty'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    faculty_id_code = db.Column(db.String(50), unique=True, nullable=False) # FAC001
    name = db.Column(db.String(100), nullable=False)
    photo_path = db.Column(db.String(255), nullable=True) # Canonical Profile Photo
    email = db.Column(db.String(120), nullable=False)
    mobile = db.Column(db.String(20), nullable=False)
    whatsapp = db.Column(db.String(20), nullable=True)
    dob = db.Column(db.Date, nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    designation = db.Column(db.String(100), default='Assistant Professor') # Professor, Associate Professor, Assistant Professor, Tutor, Lab Instructor
    gender = db.Column(db.String(20), default='Male')
    blood_group = db.Column(db.String(10), default='O+')
    qualification = db.Column(db.String(100), default='M.E., Ph.D.')
    specialization = db.Column(db.String(150), default='Computer Science')
    experience = db.Column(db.String(50), default='8 Years')
    joining_date = db.Column(db.Date, nullable=True)
    address = db.Column(db.Text, nullable=True)
    district = db.Column(db.String(100), default='Coimbatore')
    state = db.Column(db.String(100), default='Tamil Nadu')
    pincode = db.Column(db.String(20), default='641032')
    communication_address = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    is_hod = db.Column(db.Boolean, default=False)
    is_class_advisor = db.Column(db.Boolean, default=False)
    advisor_year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=True)
    advisor_section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship('Department', foreign_keys=[department_id], backref='faculty_members')
    advisor_year = db.relationship('Year')
    advisor_section = db.relationship('Section')

class FacultySubjectAssignment(db.Model):
    __tablename__ = 'faculty_subject_assignments'
    id = db.Column(db.Integer, primary_key=True)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    academic_year_id = db.Column(db.Integer, db.ForeignKey('academic_years.id'), nullable=True)

    faculty = db.relationship('Faculty', backref='assignments')
    subject = db.relationship('Subject', backref='assignments')
    year = db.relationship('Year')
    section = db.relationship('Section')

class Student(db.Model):
    __tablename__ = 'students'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    register_no = db.Column(db.String(50), unique=True, nullable=False) # 25CSE001
    admission_no = db.Column(db.String(50), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    photo_path = db.Column(db.String(255), nullable=True) # Canonical Profile Photo
    dob = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), default='Male')
    blood_group = db.Column(db.String(10), default='O+')
    aadhaar_no = db.Column(db.String(20), nullable=True)
    college_id_card = db.Column(db.String(50), nullable=True)
    
    admission_year = db.Column(db.Integer, default=2025)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    degree = db.Column(db.String(50), default='B.E.')
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    semester = db.Column(db.Integer, default=3)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    quota = db.Column(db.String(50), default='Government') # Government / Management
    admission_category = db.Column(db.String(50), default='Regular') # Regular / Lateral Entry
    admission_date = db.Column(db.Date, nullable=True) # Date of Joining College
    student_type = db.Column(db.String(20), default='Day Scholar') # Day Scholar / Hosteller
    hostel_name = db.Column(db.String(100), nullable=True)
    room_no = db.Column(db.String(50), nullable=True)
    native_place = db.Column(db.String(100), nullable=True)
    community = db.Column(db.String(50), default='BC') # OC / BC / BCM / MBC / SC / ST
    mobile = db.Column(db.String(20), nullable=True)
    whatsapp = db.Column(db.String(20), nullable=True)  # Student's own WhatsApp number
    email = db.Column(db.String(120), nullable=True)
    academic_year_label = db.Column(db.String(20), nullable=True)  # e.g. "2025-2026"
    cgpa = db.Column(db.Float, default=8.0)
    
    # Discontinued Status
    is_discontinued = db.Column(db.Boolean, default=False)
    discontinued_date = db.Column(db.Date, nullable=True)
    discontinued_reason = db.Column(db.String(255), nullable=True)

    # Soft Delete Flag
    is_deleted = db.Column(db.Boolean, default=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    year = db.relationship('Year')
    section = db.relationship('Section')

    education_records = db.relationship('StudentEducation', backref='student', cascade="all, delete-orphan", lazy=True)
    parents = db.relationship('StudentParent', backref='student', uselist=False, cascade="all, delete-orphan", lazy=True)
    addresses = db.relationship('StudentAddress', backref='student', cascade="all, delete-orphan", lazy=True)
    documents = db.relationship('StudentDocument', backref='student', cascade="all, delete-orphan", lazy=True)

class StudentEducation(db.Model):
    __tablename__ = 'student_education'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    level = db.Column(db.String(20), nullable=False) # 10th or 12th or Diploma
    school_name = db.Column(db.String(200), nullable=True)
    board = db.Column(db.String(100), nullable=True)
    passing_year = db.Column(db.Integer, nullable=True)
    marks_obtained = db.Column(db.Float, nullable=True)
    max_marks = db.Column(db.Float, default=500.0)
    percentage = db.Column(db.Float, nullable=True)
    reg_no = db.Column(db.String(50), nullable=True)
    marksheet_path = db.Column(db.String(255), nullable=True)

class StudentParent(db.Model):
    __tablename__ = 'student_parents'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    father_name = db.Column(db.String(100), nullable=True)
    father_occupation = db.Column(db.String(100), nullable=True)
    father_mobile = db.Column(db.String(20), nullable=True)
    father_whatsapp = db.Column(db.String(20), nullable=True)
    mother_name = db.Column(db.String(100), nullable=True)
    mother_occupation = db.Column(db.String(100), nullable=True)
    mother_mobile = db.Column(db.String(20), nullable=True)
    mother_whatsapp = db.Column(db.String(20), nullable=True)
    guardian_name = db.Column(db.String(100), nullable=True)
    guardian_relation = db.Column(db.String(50), nullable=True)
    guardian_mobile = db.Column(db.String(20), nullable=True)

class StudentAddress(db.Model):
    __tablename__ = 'student_addresses'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    address_type = db.Column(db.String(20), nullable=False) # COMMUNICATION or PERMANENT
    door_no = db.Column(db.String(50), nullable=True)
    street = db.Column(db.String(150), nullable=True)
    area = db.Column(db.String(150), nullable=True)
    village = db.Column(db.String(100), nullable=True)
    city = db.Column(db.String(100), nullable=True)
    taluk = db.Column(db.String(100), nullable=True)
    district = db.Column(db.String(100), nullable=True)
    state = db.Column(db.String(100), default='Tamil Nadu')
    pincode = db.Column(db.String(20), nullable=True)

class StudentDocument(db.Model):
    __tablename__ = 'student_documents'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    doc_type = db.Column(db.String(50), nullable=False) # Aadhaar / 10th / 12th / Diploma / Semester Marksheet / TC / Community / Bonafide
    semester = db.Column(db.Integer, nullable=True) # 1 to 8 if Marksheet
    academic_year = db.Column(db.String(50), nullable=True) # 2027-2028
    file_path = db.Column(db.String(255), nullable=False)
    file_name = db.Column(db.String(150), nullable=False)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

class AttendanceSession(db.Model):
    __tablename__ = 'attendance_sessions'
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship('Department')
    year = db.relationship('Year')
    section = db.relationship('Section')
    subject = db.relationship('Subject')
    faculty = db.relationship('Faculty')
    records = db.relationship('AttendanceRecord', backref='session', cascade="all, delete-orphan", lazy=True)

class AttendanceRecord(db.Model):
    __tablename__ = 'attendance_records'
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('attendance_sessions.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False) # PRESENT or ABSENT
    remarks = db.Column(db.String(255), nullable=True)

    student = db.relationship('Student')

class Mark(db.Model):
    __tablename__ = 'marks'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    semester = db.Column(db.Integer, default=3)
    exam_type = db.Column(db.String(50), nullable=False) # IA1, IA2, Assignment, Model Exam, Practical, Semester Examination
    marks_obtained = db.Column(db.Float, nullable=False)
    max_marks = db.Column(db.Float, default=100.0)
    grade = db.Column(db.String(10), default='A+') # O, A+, A, B+, B, RA
    credits = db.Column(db.Integer, default=3)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship('Student')
    subject = db.relationship('Subject')

class Timetable(db.Model):
    __tablename__ = 'timetables'
    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=False)
    room_no = db.Column(db.String(50), default='A-101')
    day_of_week = db.Column(db.String(20), nullable=False) # Monday, Tuesday...
    start_time = db.Column(db.String(10), nullable=False) # 09:00 AM
    end_time = db.Column(db.String(10), nullable=False) # 10:00 AM
    period_number = db.Column(db.Integer, default=1) # 1 to 7

    department = db.relationship('Department')
    year = db.relationship('Year')
    section = db.relationship('Section')
    subject = db.relationship('Subject')
    faculty = db.relationship('Faculty')

class LeaveRequest(db.Model):
    __tablename__ = 'leave_requests'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    from_date = db.Column(db.Date, nullable=False)
    to_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    attachment_path = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), default='PENDING') # PENDING, APPROVED, REJECTED
    approved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    remarks = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship('Student')

class Announcement(db.Model):
    __tablename__ = 'announcements'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(20), default='Normal') # Normal, Important, Urgent
    category = db.Column(db.String(50), default='General') # General, Academic, Examination, Attendance, Event, Holiday, Important Notice, College, Department, Exam, Timetable
    target_role = db.Column(db.String(30), default='ALL') # ALL, STUDENT, FACULTY, HOD, FACULTY_AND_HOD
    status = db.Column(db.String(20), default='PUBLISHED') # PUBLISHED, DRAFT, SCHEDULED
    publish_date = db.Column(db.DateTime, nullable=True)
    expiry_date = db.Column(db.DateTime, nullable=True)
    attachment_path = db.Column(db.String(255), nullable=True) # File attachment
    attachment_name = db.Column(db.String(150), nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=True)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=True)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=True)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    faculty = db.relationship('Faculty')
    department = db.relationship('Department')
    year = db.relationship('Year')
    section = db.relationship('Section')
    created_by = db.relationship('User', foreign_keys=[created_by_user_id])

class Assignment(db.Model):
    __tablename__ = 'assignments'
    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    assigned_date = db.Column(db.Date, nullable=False, default=datetime.utcnow)
    due_date = db.Column(db.Date, nullable=False)
    max_marks = db.Column(db.Float, default=100.0)
    attachment_path = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship('Department')
    year = db.relationship('Year')
    section = db.relationship('Section')
    subject = db.relationship('Subject')
    faculty = db.relationship('Faculty')
    submissions = db.relationship('StudentAssignment', backref='assignment', cascade="all, delete-orphan", lazy=True)

class StudentAssignment(db.Model):
    __tablename__ = 'student_assignments'
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey('assignments.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    submission_date = db.Column(db.DateTime, default=datetime.utcnow)
    submission_text = db.Column(db.Text, nullable=True)
    file_path = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), default='PENDING') # PENDING, SUBMITTED, LATE, EVALUATED
    marks_obtained = db.Column(db.Float, nullable=True)
    feedback = db.Column(db.String(255), nullable=True)

    student = db.relationship('Student', backref=db.backref('assignment_submissions', lazy=True))

class SemesterResult(db.Model):
    __tablename__ = 'semester_results'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    semester = db.Column(db.Integer, nullable=False) # 1 to 8
    academic_year = db.Column(db.String(50), default='2025-2026')
    gpa = db.Column(db.Float, nullable=True)
    cgpa = db.Column(db.Float, nullable=True)
    total_credits = db.Column(db.Integer, default=24)
    credits_earned = db.Column(db.Integer, default=24)
    result_status = db.Column(db.String(20), default='PASS') # PASS, RA, WITHHELD
    status = db.Column(db.String(30), default='Not uploaded') # Not uploaded, Under verification, Published
    published_date = db.Column(db.Date, nullable=True)
    marksheet_file_path = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship('Student', backref=db.backref('semester_results', lazy=True))

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    username = db.Column(db.String(100), nullable=True)
    role = db.Column(db.String(50), nullable=True)
    action = db.Column(db.String(100), nullable=False)
    details = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(50), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class CollegeLocation(db.Model):
    __tablename__ = 'college_location'
    id = db.Column(db.Integer, primary_key=True)
    college_name = db.Column(db.String(200), default='Hindusthan Institute of Technology')
    address_line = db.Column(db.String(255), default='Othakkalmandapam, Pollachi Highway')
    city = db.Column(db.String(100), default='Coimbatore')
    district = db.Column(db.String(100), default='Coimbatore')
    state = db.Column(db.String(100), default='Tamil Nadu')
    pincode = db.Column(db.String(20), default='641032')
    latitude = db.Column(db.Float, default=10.9008)
    longitude = db.Column(db.Float, default=76.9942)
    official_phone = db.Column(db.String(50), default='+91 422 2930 216')
    official_email = db.Column(db.String(120), default='info@hit.edu.in')
    website = db.Column(db.String(200), default='https://hit.edu.in')
    emergency_contact = db.Column(db.String(50), default='+91 422 2611833')
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class StudentFaceProfile(db.Model):
    __tablename__ = 'student_face_profiles'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), unique=True, nullable=False)
    consent_given = db.Column(db.Boolean, default=False, nullable=False)
    consent_timestamp = db.Column(db.DateTime, nullable=True)
    consent_recorded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reference_image_path = db.Column(db.String(255), nullable=True) # Stored securely in uploads/biometrics/
    feature_vector_json = db.Column(db.Text, nullable=True)
    model_type = db.Column(db.String(80), default='opencv_visual_descriptor')
    is_active = db.Column(db.Boolean, default=True)
    enrolled_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = db.relationship('Student', backref=db.backref('face_profile', uselist=False, cascade="all, delete-orphan"))
    recorded_by = db.relationship('User', foreign_keys=[consent_recorded_by_id])

class FaceTrackingLog(db.Model):
    __tablename__ = 'face_tracking_logs'
    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=True)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=True)
    detected_faces_count = db.Column(db.Integer, default=0)
    matched_student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=True)
    match_status = db.Column(db.String(30), nullable=False) # MATCHED, UNCERTAIN, UNRECOGNIZED, NO_FACE, CONFIRMED_ATTENDANCE, REJECTED
    confidence_score = db.Column(db.Float, nullable=True)
    detection_method = db.Column(db.String(80), nullable=True)
    confirmed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    attendance_session_id = db.Column(db.Integer, db.ForeignKey('attendance_sessions.id'), nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship('Department')
    year = db.relationship('Year')
    section = db.relationship('Section')
    matched_student = db.relationship('Student', foreign_keys=[matched_student_id])
    confirmed_by = db.relationship('User', foreign_keys=[confirmed_by_user_id])
