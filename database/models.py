from datetime import datetime
import base64
import hashlib
import os
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, has_app_context
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class EncryptedIdentifier(db.TypeDecorator):
    """Encrypt Aadhaar/PAN values at rest while exposing plaintext only to server code."""
    impl = db.String(255)
    cache_ok = True
    marker = 'enc:v1:'

    @staticmethod
    def _fernet():
        configured_key = current_app.config.get('IDENTIFIER_ENCRYPTION_KEY') if has_app_context() else None
        raw_key = configured_key or os.environ.get('IDENTIFIER_ENCRYPTION_KEY') or os.environ.get('SECRET_KEY') or 'development-only-key-change-me'
        derived = hashlib.sha256(str(raw_key).encode('utf-8')).digest()
        return Fernet(base64.urlsafe_b64encode(derived))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        value = str(value).strip()
        if not value or value.startswith(self.marker):
            return value or None
        return self.marker + self._fernet().encrypt(value.encode('utf-8')).decode('ascii')

    def process_result_value(self, value, dialect):
        if value is None or not str(value).startswith(self.marker):
            return value
        try:
            return self._fernet().decrypt(str(value)[len(self.marker):].encode('ascii')).decode('utf-8')
        except InvalidToken as exc:
            raise RuntimeError('Encrypted student identifiers cannot be read. Check IDENTIFIER_ENCRYPTION_KEY.') from exc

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

    @property
    def email(self):
        if self.student_profile and self.student_profile.email:
            return self.student_profile.email
        if self.faculty_profile and self.faculty_profile.email:
            return self.faculty_profile.email
        return None

class Department(db.Model):
    __tablename__ = 'departments'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False) # CSE, ECE, AIDS, MECH, AERO, AIML
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    hod_faculty_id = db.Column(
        db.Integer,
        db.ForeignKey('faculty.id', use_alter=True, name='fk_departments_hod_faculty_id'),
        nullable=True
    )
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
    regulation = db.Column(db.String(40), nullable=True)
    batch = db.Column(db.Integer, nullable=True)
    academic_year_id = db.Column(db.Integer, db.ForeignKey('academic_years.id'), nullable=True)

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
    roll_no = db.Column(db.String(50), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    photo_path = db.Column(db.String(255), nullable=True) # Canonical Profile Photo
    dob = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    blood_group = db.Column(db.String(10), nullable=True)
    aadhaar_no = db.Column(EncryptedIdentifier(), nullable=True)
    pan_no = db.Column(EncryptedIdentifier(), nullable=True)
    caste = db.Column(db.String(80), nullable=True)
    cut_off_mark = db.Column(db.Float, nullable=True)
    college_id_card = db.Column(db.String(50), nullable=True)
    
    admission_year = db.Column(db.Integer, nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    degree = db.Column(db.String(50), nullable=True)
    regulation = db.Column(db.String(40), nullable=True)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    semester = db.Column(db.Integer, nullable=True)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    quota = db.Column(db.String(50), nullable=True) # Government / Management
    admission_category = db.Column(db.String(50), nullable=True) # Regular / Lateral Entry
    admission_date = db.Column(db.Date, nullable=True) # Date of Joining College
    student_type = db.Column(db.String(20), nullable=True) # Day Scholar / Hosteller
    hostel_name = db.Column(db.String(100), nullable=True)
    room_no = db.Column(db.String(50), nullable=True)
    stay_with = db.Column(db.String(120), nullable=True)
    residential_address = db.Column(db.Text, nullable=True)
    mode_of_transport = db.Column(db.String(100), nullable=True)
    boarding_point = db.Column(db.String(150), nullable=True)
    hostel_block = db.Column(db.String(80), nullable=True)
    native_place = db.Column(db.String(100), nullable=True)
    community = db.Column(db.String(50), nullable=True) # OC / BC / BCM / MBC / SC / ST
    mobile = db.Column(db.String(20), nullable=True)
    whatsapp = db.Column(db.String(20), nullable=True)  # Student's own WhatsApp number
    email = db.Column(db.String(120), nullable=True)
    academic_year_label = db.Column(db.String(20), nullable=True)  # e.g. "2025-2026"
    cgpa = db.Column(db.Float, nullable=True)
    attendance_percentage = db.Column(db.Float, nullable=True)
    
    # Discontinued Status
    is_discontinued = db.Column(db.Boolean, default=False)
    student_status = db.Column(db.String(30), default='Active')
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
    goals = db.relationship('StudentGoal', backref='student', uselist=False, cascade="all, delete-orphan", lazy=True)
    hostel_history = db.relationship('StudentHostelHistory', backref='student', cascade="all, delete-orphan", lazy=True)
    counselling_records = db.relationship('StudentCounsellingRecord', backref='student', cascade="all, delete-orphan", lazy=True)

class StudentEducation(db.Model):
    __tablename__ = 'student_education'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    level = db.Column(db.String(20), nullable=False) # 10th or 12th or Diploma
    subject_group = db.Column(db.String(150), nullable=True)
    school_name = db.Column(db.String(200), nullable=True)
    board = db.Column(db.String(100), nullable=True)
    medium = db.Column(db.String(80), nullable=True)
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
    father_qualification = db.Column(db.String(150), nullable=True)
    father_occupation = db.Column(db.String(100), nullable=True)
    father_organization = db.Column(db.String(180), nullable=True)
    father_annual_income = db.Column(db.Numeric(12, 2), nullable=True)
    father_email = db.Column(db.String(150), nullable=True)
    father_mobile = db.Column(db.String(20), nullable=True)
    father_whatsapp = db.Column(db.String(20), nullable=True)
    mother_name = db.Column(db.String(100), nullable=True)
    mother_qualification = db.Column(db.String(150), nullable=True)
    mother_occupation = db.Column(db.String(100), nullable=True)
    mother_organization = db.Column(db.String(180), nullable=True)
    mother_annual_income = db.Column(db.Numeric(12, 2), nullable=True)
    mother_email = db.Column(db.String(150), nullable=True)
    mother_mobile = db.Column(db.String(20), nullable=True)
    mother_whatsapp = db.Column(db.String(20), nullable=True)
    guardian_name = db.Column(db.String(100), nullable=True)
    guardian_relation = db.Column(db.String(50), nullable=True)
    guardian_qualification = db.Column(db.String(150), nullable=True)
    guardian_occupation = db.Column(db.String(100), nullable=True)
    guardian_organization = db.Column(db.String(180), nullable=True)
    guardian_annual_income = db.Column(db.Numeric(12, 2), nullable=True)
    guardian_mobile = db.Column(db.String(20), nullable=True)
    guardian_email = db.Column(db.String(150), nullable=True)
    primary_guardian = db.Column(db.String(20), nullable=True)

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
    state = db.Column(db.String(100), nullable=True)
    pincode = db.Column(db.String(20), nullable=True)
    post_office = db.Column(db.String(120), nullable=True)
    country = db.Column(db.String(80), nullable=True)
    address_line_1 = db.Column(db.String(255), nullable=True)
    address_line_2 = db.Column(db.String(255), nullable=True)
    address_line_3 = db.Column(db.String(255), nullable=True)
    address_line_4 = db.Column(db.String(255), nullable=True)
    address_line_5 = db.Column(db.String(255), nullable=True)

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
    category = db.Column(db.String(80), nullable=True)
    description = db.Column(db.Text, nullable=True)
    file_size = db.Column(db.BigInteger, nullable=True)
    mime_type = db.Column(db.String(100), nullable=True)
    file_format = db.Column(db.String(12), nullable=True)
    sha256 = db.Column(db.String(64), nullable=True, index=True)
    storage_provider = db.Column(db.String(20), nullable=True, default='local')

class AttendanceSession(db.Model):
    __tablename__ = 'attendance_sessions'
    __table_args__ = (
        db.UniqueConstraint(
            'date', 'department_id', 'year_id', 'section_id', 'subject_id', 'period_number',
            name='uq_attendance_session_period'
        ),
    )
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=False)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=False)
    period_number = db.Column(db.Integer, nullable=False, default=1)
    academic_year_id = db.Column(db.Integer, db.ForeignKey('academic_years.id'), nullable=True)
    semester = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    department = db.relationship('Department')
    year = db.relationship('Year')
    section = db.relationship('Section')
    subject = db.relationship('Subject')
    faculty = db.relationship('Faculty')
    academic_year = db.relationship('AcademicYear')
    records = db.relationship('AttendanceRecord', backref='session', cascade="all, delete-orphan", lazy=True)

class AttendanceRecord(db.Model):
    __tablename__ = 'attendance_records'
    __table_args__ = (
        db.UniqueConstraint('session_id', 'student_id', name='uq_attendance_record_session_student'),
    )
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('attendance_sessions.id'), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False) # PRESENT or ABSENT
    remarks = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    student = db.relationship('Student')

class AttendanceAuditLog(db.Model):
    __tablename__ = 'attendance_audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey('attendance_sessions.id'), nullable=False)
    record_id = db.Column(db.Integer, db.ForeignKey('attendance_records.id'), nullable=True)
    previous_status = db.Column(db.String(20), nullable=False)
    updated_status = db.Column(db.String(20), nullable=False)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    corrected_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    student = db.relationship('Student')
    session = db.relationship('AttendanceSession')
    updated_by = db.relationship('User')

class Mark(db.Model):
    __tablename__ = 'marks'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    semester = db.Column(db.Integer, nullable=True)
    exam_type = db.Column(db.String(50), nullable=False) # IA1, IA2, Assignment, Model Exam, Practical, Semester Examination
    marks_obtained = db.Column(db.Float, nullable=False)
    max_marks = db.Column(db.Float, default=100.0)
    grade = db.Column(db.String(10), nullable=True) # O, A+, A, B+, B, RA
    credits = db.Column(db.Integer, default=3)
    target_marks = db.Column(db.Float, nullable=True)
    internal_marks = db.Column(db.Float, nullable=True)
    ese_grade = db.Column(db.String(10), nullable=True)
    passing_month_year = db.Column(db.String(30), nullable=True)
    serial_number = db.Column(db.Integer, nullable=True)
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
    category = db.Column(db.String(50), default='General') # College, Department, Exam, Attendance, Timetable, General
    attachment_path = db.Column(db.String(255), nullable=True) # File attachment
    attachment_name = db.Column(db.String(150), nullable=True)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=True)
    year_id = db.Column(db.Integer, db.ForeignKey('years.id'), nullable=True)
    section_id = db.Column(db.Integer, db.ForeignKey('sections.id'), nullable=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=True)
    faculty_id = db.Column(db.Integer, db.ForeignKey('faculty.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    faculty = db.relationship('Faculty')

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
    academic_year = db.Column(db.String(50), nullable=True)
    gpa = db.Column(db.Float, nullable=True)
    cgpa = db.Column(db.Float, nullable=True)
    total_credits = db.Column(db.Integer, nullable=True)
    credits_earned = db.Column(db.Integer, nullable=True)
    result_status = db.Column(db.String(20), nullable=True) # PASS, RA, WITHHELD
    attendance_percentage = db.Column(db.Float, nullable=True)
    class_rank = db.Column(db.Integer, nullable=True)
    academic_remarks = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), default='Not uploaded') # Not uploaded, Under verification, Published
    published_date = db.Column(db.Date, nullable=True)
    marksheet_file_path = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    student = db.relationship('Student', backref=db.backref('semester_results', lazy=True))


class StudentGoal(db.Model):
    __tablename__ = 'student_goals'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, unique=True)
    personal_goal = db.Column(db.Text, nullable=True)
    academic_goal = db.Column(db.Text, nullable=True)
    target_percentage = db.Column(db.Float, nullable=True)
    target_cgpa = db.Column(db.Float, nullable=True)
    career_objective = db.Column(db.Text, nullable=True)
    placement_goal = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class StudentHostelHistory(db.Model):
    __tablename__ = 'student_hostel_history'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    academic_year = db.Column(db.String(20), nullable=False)
    hostel_name = db.Column(db.String(100), nullable=True)
    hostel_block = db.Column(db.String(80), nullable=True)
    room_no = db.Column(db.String(50), nullable=True)
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    updated_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class StudentCounsellingRecord(db.Model):
    __tablename__ = 'student_counselling_records'
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    semester = db.Column(db.Integer, nullable=False)
    test = db.Column(db.String(20), nullable=True)
    reason = db.Column(db.Text, nullable=True)
    corrective_action = db.Column(db.Text, nullable=True)
    target_in_next_test = db.Column(db.String(80), nullable=True)
    signature_path = db.Column(db.String(255), nullable=True)
    signature_date = db.Column(db.Date, nullable=True)
    tutor_remarks = db.Column(db.Text, nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class StudentImportHistory(db.Model):
    __tablename__ = 'student_import_history'
    id = db.Column(db.Integer, primary_key=True)
    performed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    performed_by = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    scope_data = db.Column(db.Text, nullable=True)
    total_rows = db.Column(db.Integer, default=0, nullable=False)
    imported_count = db.Column(db.Integer, default=0, nullable=False)
    updated_count = db.Column(db.Integer, default=0, nullable=False)
    skipped_duplicates = db.Column(db.Integer, default=0, nullable=False)
    invalid_count = db.Column(db.Integer, default=0, nullable=False)
    failed_count = db.Column(db.Integer, default=0, nullable=False)
    filename = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(40), default='Completed', nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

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
