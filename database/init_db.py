from datetime import datetime, date, timedelta
from werkzeug.security import generate_password_hash
from sqlalchemy import inspect, text
from database.models import (
    db, Role, User, Department, AcademicYear, Year, Section, Subject,
    Faculty, FacultySubjectAssignment, Student, StudentEducation,
    StudentParent, StudentAddress, StudentDocument, AttendanceSession,
    AttendanceRecord, Mark, Timetable, LeaveRequest, Announcement, AuditLog,
    CollegeLocation, Assignment, StudentAssignment, SemesterResult
)

def migrate_schema():
    """Safely apply schema additions without dropping any tables or existing data."""
    inspector = inspect(db.engine)
    table_names = inspector.get_table_names()

    with db.engine.connect() as conn:
        if 'faculty' in table_names:
            faculty_cols = [c['name'] for c in inspector.get_columns('faculty')]
            cols_to_add = [
                ('gender', "VARCHAR(20) DEFAULT 'Male'"),
                ('blood_group', "VARCHAR(10) DEFAULT 'O+'"),
                ('qualification', "VARCHAR(100) DEFAULT 'M.E., Ph.D.'"),
                ('specialization', "VARCHAR(150) DEFAULT 'Computer Science'"),
                ('experience', "VARCHAR(50) DEFAULT '8 Years'"),
                ('joining_date', 'DATE NULL'),
                ('address', 'TEXT NULL'),
                ('district', "VARCHAR(100) DEFAULT 'Coimbatore'"),
                ('state', "VARCHAR(100) DEFAULT 'Tamil Nadu'"),
                ('pincode', "VARCHAR(20) DEFAULT '641032'"),
                ('communication_address', 'TEXT NULL'),
                ('is_active', 'BOOLEAN DEFAULT TRUE')
            ]
            for col_name, col_def in cols_to_add:
                if col_name not in faculty_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE faculty ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

        if 'students' in table_names:
            student_cols = [c['name'] for c in inspector.get_columns('students')]
            s_cols = [
                ('community', "VARCHAR(50) DEFAULT 'BC'"),
                ('mobile', 'VARCHAR(20) NULL'),
                ('email', 'VARCHAR(120) NULL'),
                ('whatsapp', 'VARCHAR(20) NULL'),
                ('academic_year_label', 'VARCHAR(20) NULL'),
                ('cgpa', 'FLOAT NULL'),
                ('attendance_percentage', 'FLOAT NULL'),
            ]
            for col_name, col_def in s_cols:
                if col_name not in student_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE students ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

        if 'student_addresses' in table_names:
            address_cols = [c['name'] for c in inspector.get_columns('student_addresses')]
            for index in range(1, 6):
                col_name = f'address_line_{index}'
                if col_name not in address_cols:
                    try:
                        conn.execute(text(
                            f"ALTER TABLE student_addresses ADD COLUMN {col_name} VARCHAR(255) NULL"
                        ))
                        conn.commit()
                    except Exception:
                        conn.rollback()

        if 'marks' in table_names:
            marks_cols = [c['name'] for c in inspector.get_columns('marks')]
            m_cols = [
                ('grade', "VARCHAR(10) DEFAULT 'A+'"),
                ('credits', 'INTEGER DEFAULT 3')
            ]
            for col_name, col_def in m_cols:
                if col_name not in marks_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE marks ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

        if 'timetables' in table_names:
            tt_cols = [c['name'] for c in inspector.get_columns('timetables')]
            if 'period_number' not in tt_cols:
                try:
                    conn.execute(text("ALTER TABLE timetables ADD COLUMN period_number INTEGER DEFAULT 1"))
                    conn.commit()
                except Exception:
                    conn.rollback()

        if 'announcements' in table_names:
            ann_cols = [c['name'] for c in inspector.get_columns('announcements')]
            ann_migrations = [
                ('category', "VARCHAR(50) DEFAULT 'General'"),
                ('attachment_path', 'VARCHAR(255) NULL'),
                ('attachment_name', 'VARCHAR(150) NULL'),
                ('year_id', 'INTEGER NULL'),
                ('section_id', 'INTEGER NULL'),
                ('student_id', 'INTEGER NULL'),
            ]
            for col_name, col_def in ann_migrations:
                if col_name not in ann_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE announcements ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

        if 'attendance_sessions' in table_names:
            att_s_cols = [c['name'] for c in inspector.get_columns('attendance_sessions')]
            att_s_migrations = [
                ('period_number', 'INTEGER NOT NULL DEFAULT 1'),
                ('academic_year_id', 'INTEGER NULL'),
                ('semester', 'INTEGER NULL'),
                ('updated_at', 'TIMESTAMP NULL'),
            ]
            for col_name, col_def in att_s_migrations:
                if col_name not in att_s_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE attendance_sessions ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

            try:
                conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_attendance_session_period "
                    "ON attendance_sessions (date, department_id, year_id, section_id, subject_id, period_number)"
                ))
                conn.commit()
            except Exception:
                conn.rollback()

        if 'attendance_records' in table_names:
            att_r_cols = [c['name'] for c in inspector.get_columns('attendance_records')]
            att_r_migrations = [
                ('created_at', 'TIMESTAMP NULL'),
                ('updated_at', 'TIMESTAMP NULL'),
            ]
            for col_name, col_def in att_r_migrations:
                if col_name not in att_r_cols:
                    try:
                        conn.execute(text(f"ALTER TABLE attendance_records ADD COLUMN {col_name} {col_def}"))
                        conn.commit()
                    except Exception:
                        conn.rollback()

            try:
                conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_attendance_record_session_student "
                    "ON attendance_records (session_id, student_id)"
                ))
                conn.commit()
            except Exception:
                conn.rollback()

def ensure_student_import_schema():
    """Apply the additive student-import columns before any ORM query uses them."""
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    additions = {
        'students': {
            'cgpa': 'FLOAT NULL',
            'attendance_percentage': 'FLOAT NULL',
        },
        'student_addresses': {
            f'address_line_{index}': 'VARCHAR(255) NULL'
            for index in range(1, 6)
        },
    }

    with db.engine.begin() as conn:
        for table_name, columns in additions.items():
            if table_name not in tables:
                continue
            existing_columns = {
                column['name'] for column in inspector.get_columns(table_name)
            }
            for column_name, column_definition in columns.items():
                if column_name not in existing_columns:
                    conn.execute(text(
                        f'ALTER TABLE {table_name} ADD COLUMN '
                        f'{column_name} {column_definition}'
                    ))

def seed_database():
    """Seed database with complete college dataset safely."""
    db.create_all()
    ensure_student_import_schema()

    # Fast-path: check in one roundtrip if core tables and upgraded attendance columns already exist
    try:
        row = db.session.execute(text(
            "SELECT "
            "(SELECT COUNT(*) FROM roles), "
            "(SELECT COUNT(*) FROM students), "
            "(SELECT COUNT(*) FROM attendance_sessions), "
            "(SELECT COUNT(*) FROM marks), "
            "(SELECT COUNT(*) FROM timetables), "
            "(SELECT COUNT(*) FROM semester_results), "
            "(SELECT COUNT(*) FROM assignments), "
            "(SELECT COUNT(*) FROM announcements), "
            "(SELECT COUNT(*) FROM college_location), "
            "(SELECT COUNT(period_number) FROM attendance_sessions), "
            "(SELECT COUNT(*) FROM attendance_audit_logs)"
        )).fetchone()
        if row and (
            row[0] >= 4 and row[1] >= 5 and row[2] >= 5 and row[3] >= 10
            and row[4] >= 15 and row[5] >= 40 and row[6] >= 3 and row[7] >= 4 and row[8] >= 1
        ):
            return
    except Exception:
        db.session.rollback()

    try:
        migrate_schema()
    except Exception:
        pass

    # 1. Seed Roles
    roles = {r.name: r for r in Role.query.all()}
    role_defs = [
        ('ADMIN', 'College Administrator'),
        ('HOD', 'Head of Department'),
        ('FACULTY', 'Teaching Faculty'),
        ('STUDENT', 'Enrolled Student'),
    ]
    roles_added = False
    for r_name, r_desc in role_defs:
        if r_name not in roles:
            r_obj = Role(name=r_name, description=r_desc)
            db.session.add(r_obj)
            roles[r_name] = r_obj
            roles_added = True
    if roles_added:
        db.session.commit()

    # 2. Seed Academic Years, Years, Sections
    acad_yr = AcademicYear.query.filter_by(year_label='2025-2026').first()
    if not acad_yr:
        acad_yr = AcademicYear(year_label='2025-2026', start_date=date(2025, 6, 1), end_date=date(2026, 5, 31), is_current=True)
        db.session.add(acad_yr)

    years_map = {y.year_number: y for y in Year.query.all()}
    for y_num, y_name in [(1, 'I Year'), (2, 'II Year'), (3, 'III Year'), (4, 'IV Year')]:
        if y_num not in years_map:
            y_obj = Year(year_number=y_num, year_name=y_name)
            db.session.add(y_obj)
            years_map[y_num] = y_obj

    sec_map = {s.section_name: s for s in Section.query.all()}
    for s_name in ['A', 'B', 'C', 'D']:
        if s_name not in sec_map:
            s_obj = Section(section_name=s_name)
            db.session.add(s_obj)
            sec_map[s_name] = s_obj

    db.session.commit()

    # 3. Seed Departments
    depts = [
        ('CSE', 'Computer Science & Engineering'),
        ('ECE', 'Electronics & Communication Engineering'),
        ('AIDS', 'Artificial Intelligence & Data Science'),
        ('MECH', 'Mechanical Engineering'),
        ('AERO', 'Aeronautical Engineering')
    ]
    dept_map = {d.code: d for d in Department.query.all()}
    depts_added = False
    for code, name in depts:
        if code not in dept_map:
            d_obj = Department(code=code, name=name)
            db.session.add(d_obj)
            dept_map[code] = d_obj
            depts_added = True
    if depts_added:
        db.session.commit()

    # 4. Seed Admin User
    admin_user = User.query.filter_by(username='admin').first()
    if not admin_user:
        admin_user = User(
            username='admin',
            password_hash=generate_password_hash('admin123'),
            role_id=roles['ADMIN'].id,
            must_change_password=False
        )
        db.session.add(admin_user)
        db.session.commit()

    # 5. Seed Faculty & HODs
    faculty_data = [
        ('FAC001', 'Dr. Arun Kumar', 'arunkumar@hit.edu.in', '9842100001', 'CSE', 'Professor & HOD', True, True, 2, 'A'),
        ('FAC002', 'Prof. Priya Raman', 'priyar@hit.edu.in', '9842100002', 'CSE', 'Assistant Professor', False, False, 2, 'A'),
        ('FAC003', 'Dr. Suresh Vance', 'suresh@hit.edu.in', '9842100003', 'ECE', 'Professor & HOD', True, False, None, None),
        ('FAC004', 'Dr. Ramesh Babu', 'rameshb@hit.edu.in', '9842100004', 'AIDS', 'Associate Professor & HOD', True, False, None, None),
    ]

    fac_map = {f.faculty_id_code: f for f in Faculty.query.all()}
    fac_pwd_hash = None
    fac_changed = False
    for f_code, name, email, mobile, d_code, desig, is_hod, is_adv, adv_y, adv_s in faculty_data:
        if f_code not in fac_map:
            if fac_pwd_hash is None:
                fac_pwd_hash = generate_password_hash('faculty123')
            role_assigned = roles['HOD'] if is_hod else roles['FACULTY']
            fac_user = User(
                username=f_code,
                password_hash=fac_pwd_hash,
                role_id=role_assigned.id,
                must_change_password=False
            )
            db.session.add(fac_user)
            db.session.flush()

            fac_profile = Faculty(
                user_id=fac_user.id,
                faculty_id_code=f_code,
                name=name,
                email=email,
                mobile=mobile,
                whatsapp=mobile,
                dob=date(1982, 5, 14),
                department_id=dept_map[d_code].id,
                designation=desig,
                is_hod=is_hod,
                is_class_advisor=is_adv,
                advisor_year_id=years_map[adv_y].id if adv_y else None,
                advisor_section_id=sec_map[adv_s].id if adv_s else None
            )
            db.session.add(fac_profile)
            db.session.flush()
            fac_map[f_code] = fac_profile
            if is_hod:
                dept_map[d_code].hod_faculty_id = fac_profile.id
            fac_changed = True
    if fac_changed:
        db.session.commit()

    # 6. Seed Subjects
    subjects_data = [
        ('CS8591', 'Data Structures & Algorithms', 'CSE', 2, 3, 4),
        ('CS8592', 'Object Oriented Programming with Java', 'CSE', 2, 3, 4),
        ('CS8593', 'Operating Systems', 'CSE', 2, 3, 3),
        ('CS8594', 'Computer Networks', 'CSE', 2, 3, 3),
        ('CS8595', 'Data Structures & Algorithms Lab', 'CSE', 2, 3, 2),
        ('CS8596', 'Java Programming Lab', 'CSE', 2, 3, 2),
        ('EC8351', 'Digital Electronics', 'ECE', 2, 3, 4),
        ('EC8352', 'Signals & Systems', 'ECE', 2, 3, 4),
        ('AI8401', 'Artificial Intelligence Fundamentals', 'AIDS', 2, 3, 4),
        ('ME8351', 'Thermodynamics', 'MECH', 3, 5, 4),
    ]
    sub_map = {s.code: s for s in Subject.query.all()}
    subs_added = False
    for code, s_name, d_code, y_num, sem, creds in subjects_data:
        if code not in sub_map:
            sub_obj = Subject(
                code=code,
                name=s_name,
                department_id=dept_map[d_code].id,
                year_id=years_map[y_num].id,
                semester=sem,
                credits=creds
            )
            db.session.add(sub_obj)
            sub_map[code] = sub_obj
            subs_added = True
    if subs_added:
        db.session.commit()

    # 7. Seed Students
    students_info_data = [
        {
            'reg': '25CSE001', 'name': 'Babish K', 'dept': 'CSE', 'year': 2, 'sec': 'A',
            'mobile': '9876543210', 'email': 'babish@hit.edu.in', 'dob': date(2005, 8, 20),
            'gender': 'Male', 'bg': 'O+', 'aadhaar': '123456789012', 'type': 'Day Scholar',
            'cgpa': 8.65, 'quota': 'Government', 'category': 'Regular', 'comm': 'BC',
            'hostel': None, 'room': None, 'native': 'Coimbatore',
            'father_name': 'Kandhasamy P', 'father_occ': 'Business Executive', 'father_mob': '9876543210', 'father_wa': '9876543210',
            'mother_name': 'Lakshmi K', 'mother_occ': 'School Teacher', 'mother_mob': '9876543210', 'mother_wa': '9876543210',
            'guardian_name': 'Palanisamy K', 'guardian_rel': 'Uncle', 'guardian_mob': '9876543299',
            'comm_door': '12/A', 'comm_street': 'Gandhi Road', 'comm_area': 'R.S. Puram', 'comm_village': 'R.S. Puram',
            'comm_city': 'Coimbatore', 'comm_taluk': 'Coimbatore South', 'comm_dist': 'Coimbatore', 'comm_state': 'Tamil Nadu', 'comm_pin': '641002',
            'perm_door': '12/A', 'perm_street': 'Gandhi Road', 'perm_area': 'R.S. Puram', 'perm_village': 'R.S. Puram',
            'perm_city': 'Coimbatore', 'perm_taluk': 'Coimbatore South', 'perm_dist': 'Coimbatore', 'perm_state': 'Tamil Nadu', 'perm_pin': '641002'
        },
        {
            'reg': '25CSE002', 'name': 'Arunachalam M', 'dept': 'CSE', 'year': 2, 'sec': 'A',
            'mobile': '9876543211', 'email': 'arun@hit.edu.in', 'dob': date(2005, 4, 12),
            'gender': 'Male', 'bg': 'A+', 'aadhaar': '234567890123', 'type': 'Hosteller',
            'cgpa': 6.80, 'quota': 'Government', 'category': 'Regular', 'comm': 'MBC',
            'hostel': 'Kaveri Hostel Block B', 'room': '304', 'native': 'Madurai',
            'father_name': 'Murugesan V', 'father_occ': 'Agriculture & Farming', 'father_mob': '9876543211', 'father_wa': '9876543211',
            'mother_name': 'Selvi M', 'mother_occ': 'Home Maker', 'mother_mob': '9876543211', 'mother_wa': '9876543211',
            'guardian_name': None, 'guardian_rel': None, 'guardian_mob': None,
            'comm_door': '45', 'comm_street': 'East Veli Street', 'comm_area': 'Simmakkal', 'comm_village': 'Madurai Main',
            'comm_city': 'Madurai', 'comm_taluk': 'Madurai North', 'comm_dist': 'Madurai', 'comm_state': 'Tamil Nadu', 'comm_pin': '625001',
            'perm_door': '45', 'perm_street': 'East Veli Street', 'perm_area': 'Simmakkal', 'perm_village': 'Madurai Main',
            'perm_city': 'Madurai', 'perm_taluk': 'Madurai North', 'perm_dist': 'Madurai', 'perm_state': 'Tamil Nadu', 'perm_pin': '625001'
        },
        {
            'reg': '25CSE003', 'name': 'Rahul S', 'dept': 'CSE', 'year': 2, 'sec': 'A',
            'mobile': '9876543212', 'email': 'rahuls@hit.edu.in', 'dob': date(2005, 11, 5),
            'gender': 'Male', 'bg': 'B+', 'aadhaar': '345678901234', 'type': 'Day Scholar',
            'cgpa': 9.10, 'quota': 'Management', 'category': 'Regular', 'comm': 'BC',
            'hostel': None, 'room': None, 'native': 'Erode',
            'father_name': 'Sundaram K', 'father_occ': 'Bank Manager', 'father_mob': '9876543212', 'father_wa': '9876543212',
            'mother_name': 'Revathi S', 'mother_occ': 'High School Principal', 'mother_mob': '9876543212', 'mother_wa': '9876543212',
            'guardian_name': None, 'guardian_rel': None, 'guardian_mob': None,
            'comm_door': '8/14', 'comm_street': 'Perundurai Road', 'comm_area': 'Thindal', 'comm_village': 'Thindal',
            'comm_city': 'Erode', 'comm_taluk': 'Erode', 'comm_dist': 'Erode', 'comm_state': 'Tamil Nadu', 'comm_pin': '638012',
            'perm_door': '8/14', 'perm_street': 'Perundurai Road', 'perm_area': 'Thindal', 'perm_village': 'Thindal',
            'perm_city': 'Erode', 'perm_taluk': 'Erode', 'perm_dist': 'Erode', 'perm_state': 'Tamil Nadu', 'perm_pin': '638012'
        },
        {
            'reg': '25ECE015', 'name': 'Priya V', 'dept': 'ECE', 'year': 2, 'sec': 'B',
            'mobile': '9876543215', 'email': 'priyav@hit.edu.in', 'dob': date(2005, 8, 21),
            'gender': 'Female', 'bg': 'O+', 'aadhaar': '456789012345', 'type': 'Hosteller',
            'cgpa': 8.25, 'quota': 'Government', 'category': 'Regular', 'comm': 'BC',
            'hostel': 'Bhavani Ladies Hostel Block A', 'room': '210', 'native': 'Salem',
            'father_name': 'Venkatesan R', 'father_occ': 'Government Service (TNEB)', 'father_mob': '9876543215', 'father_wa': '9876543215',
            'mother_name': 'Deepa V', 'mother_occ': 'Associate Professor', 'mother_mob': '9876543215', 'mother_wa': '9876543215',
            'guardian_name': None, 'guardian_rel': None, 'guardian_mob': None,
            'comm_door': '102', 'comm_street': 'Cherry Road', 'comm_area': 'Hasthampatti', 'comm_village': 'Hasthampatti',
            'comm_city': 'Salem', 'comm_taluk': 'Salem', 'comm_dist': 'Salem', 'comm_state': 'Tamil Nadu', 'comm_pin': '636007',
            'perm_door': '102', 'perm_street': 'Cherry Road', 'perm_area': 'Hasthampatti', 'perm_village': 'Hasthampatti',
            'perm_city': 'Salem', 'perm_taluk': 'Salem', 'perm_dist': 'Salem', 'perm_state': 'Tamil Nadu', 'perm_pin': '636007'
        },
        {
            'reg': '25MECH008', 'name': 'Karthik R', 'dept': 'MECH', 'year': 3, 'sec': 'A',
            'mobile': '9876543218', 'email': 'karthikr@hit.edu.in', 'dob': date(2004, 2, 18),
            'gender': 'Male', 'bg': 'AB+', 'aadhaar': '567890123456', 'type': 'Day Scholar',
            'cgpa': 7.50, 'quota': 'Management', 'category': 'Regular', 'comm': 'OC',
            'hostel': None, 'room': None, 'native': 'Palakkad',
            'father_name': 'Ramachandran N', 'father_occ': 'Mechanical Engineer', 'father_mob': '9876543218', 'father_wa': '9876543218',
            'mother_name': 'Saraswathi R', 'mother_occ': 'Chartered Accountant', 'mother_mob': '9876543218', 'mother_wa': '9876543218',
            'guardian_name': None, 'guardian_rel': None, 'guardian_mob': None,
            'comm_door': '22', 'comm_street': 'Victoria College Road', 'comm_area': 'Palakkad Town', 'comm_village': 'Palakkad',
            'comm_city': 'Palakkad', 'comm_taluk': 'Palakkad', 'comm_dist': 'Palakkad', 'comm_state': 'Kerala', 'comm_pin': '678001',
            'perm_door': '22', 'perm_street': 'Victoria College Road', 'perm_area': 'Palakkad Town', 'perm_village': 'Palakkad',
            'perm_city': 'Palakkad', 'perm_taluk': 'Palakkad', 'perm_dist': 'Palakkad', 'perm_state': 'Kerala', 'perm_pin': '678001'
        },
    ]

    stud_map = {s.register_no: s for s in Student.query.all()}
    students_added = False
    for s_info in students_info_data:
        reg = s_info['reg']
        if reg in stud_map:
            continue

        wa = s_info['mobile']
        pass_word = f"HIT{wa[-4:]}" # e.g. HIT3210
        stud_user = User(
            username=reg,
            password_hash=generate_password_hash(pass_word),
            role_id=roles['STUDENT'].id,
            must_change_password=False
        )
        db.session.add(stud_user)
        db.session.flush()

        stud_profile = Student(
            user_id=stud_user.id,
            register_no=reg,
            admission_no=f"ADM-2025-{reg[-3:]}",
            name=s_info['name'],
            dob=s_info['dob'],
            gender=s_info['gender'],
            blood_group=s_info['bg'],
            aadhaar_no=s_info['aadhaar'],
            college_id_card=f"HIT-ID-{reg}",
            photo_path=None,
            admission_year=2025,
            department_id=dept_map[s_info['dept']].id,
            degree='B.E.',
            year_id=years_map[s_info['year']].id,
            semester=3 if s_info['year'] == 2 else 5,
            section_id=sec_map[s_info['sec']].id,
            quota=s_info['quota'],
            admission_category=s_info['category'],
            admission_date=date(2025, 6, 1),
            student_type=s_info['type'],
            hostel_name=s_info['hostel'],
            room_no=s_info['room'],
            native_place=s_info['native'],
            community=s_info['comm'],
            mobile=s_info['mobile'],
            email=s_info['email'],
            cgpa=s_info['cgpa']
        )
        db.session.add(stud_profile)
        db.session.flush()

        edu10 = StudentEducation(student_id=stud_profile.id, level='10th', school_name='Hindusthan Matriculation School', board='State Board', passing_year=2021, marks_obtained=465, max_marks=500, percentage=93.0, reg_no=f"10th-{reg}")
        edu12 = StudentEducation(student_id=stud_profile.id, level='12th', school_name='Hindusthan Hr. Sec. School', board='State Board', passing_year=2023, marks_obtained=540, max_marks=600, percentage=90.0, reg_no=f"12th-{reg}")
        db.session.add_all([edu10, edu12])

        par = StudentParent(
            student_id=stud_profile.id,
            father_name=s_info['father_name'],
            father_occupation=s_info['father_occ'],
            father_mobile=s_info['father_mob'],
            father_whatsapp=s_info['father_wa'],
            mother_name=s_info['mother_name'],
            mother_occupation=s_info['mother_occ'],
            mother_mobile=s_info['mother_mob'],
            mother_whatsapp=s_info['mother_wa'],
            guardian_name=s_info['guardian_name'],
            guardian_relation=s_info['guardian_rel'],
            guardian_mobile=s_info['guardian_mob']
        )
        db.session.add(par)

        addr_comm = StudentAddress(
            student_id=stud_profile.id,
            address_type='COMMUNICATION',
            door_no=s_info['comm_door'],
            street=s_info['comm_street'],
            area=s_info['comm_area'],
            village=s_info['comm_village'],
            city=s_info['comm_city'],
            taluk=s_info['comm_taluk'],
            district=s_info['comm_dist'],
            state=s_info['comm_state'],
            pincode=s_info['comm_pin']
        )
        addr_perm = StudentAddress(
            student_id=stud_profile.id,
            address_type='PERMANENT',
            door_no=s_info['perm_door'],
            street=s_info['perm_street'],
            area=s_info['perm_area'],
            village=s_info['perm_village'],
            city=s_info['perm_city'],
            taluk=s_info['perm_taluk'],
            district=s_info['perm_dist'],
            state=s_info['perm_state'],
            pincode=s_info['perm_pin']
        )
        db.session.add_all([addr_comm, addr_perm])
        stud_map[reg] = stud_profile
        students_added = True

    if students_added:
        db.session.commit()

    # Cache IDs so commits never trigger expired-attribute SELECT roundtrips
    dept_ids = {k: v.id for k, v in dept_map.items()}
    year_ids = {k: v.id for k, v in years_map.items()}
    sec_ids = {k: v.id for k, v in sec_map.items()}
    sub_ids = {k: v.id for k, v in sub_map.items()}
    fac_ids = {k: v.id for k, v in fac_map.items()}
    stud_ids = {k: v.id for k, v in stud_map.items()}
    stud_cgpas = {k: v.cgpa for k, v in stud_map.items()}

    # 8. Seed Attendance Sessions & Records if not present
    if AttendanceSession.query.count() < 5:
        AttendanceRecord.query.delete()
        AttendanceSession.query.delete()
        db.session.flush()

        fac_arun_id = fac_ids['FAC001']
        fac_priya_id = fac_ids['FAC002']
        cse_dept_id = dept_ids['CSE']
        yr_2_id = year_ids[2]
        sec_a_id = sec_ids['A']
        sub_ds_id = sub_ids['CS8591']
        sub_java_id = sub_ids['CS8592']
        s1_id = stud_ids['25CSE001']
        s2_id = stud_ids['25CSE002']
        s3_id = stud_ids['25CSE003']

        today = date.today()
        for i in range(1, 15):
            s_date = today - timedelta(days=i)
            if s_date.weekday() < 6: # Mon to Sat
                target_sub_id = sub_ds_id if i % 2 == 0 else sub_java_id
                target_fac_id = fac_arun_id if i % 2 == 0 else fac_priya_id
                sess = AttendanceSession(
                    date=s_date,
                    department_id=cse_dept_id,
                    year_id=yr_2_id,
                    section_id=sec_a_id,
                    subject_id=target_sub_id,
                    faculty_id=target_fac_id
                )
                db.session.add(sess)
                db.session.flush()

                rec1 = AttendanceRecord(session_id=sess.id, student_id=s1_id, status='PRESENT')
                status_arun = 'ABSENT' if i in [1, 3, 5, 8, 11] else 'PRESENT'
                rec2 = AttendanceRecord(session_id=sess.id, student_id=s2_id, status=status_arun)
                rec3 = AttendanceRecord(session_id=sess.id, student_id=s3_id, status='PRESENT')

                db.session.add_all([rec1, rec2, rec3])
        db.session.commit()

    # 9. Seed Marks if not present or missing types
    if Mark.query.count() < 10:
        Mark.query.delete()
        for s_reg in ['25CSE001', '25CSE002', '25CSE003']:
            s_id = stud_ids[s_reg]
            marks_list = [
                # Subject CS8591
                Mark(student_id=s_id, subject_id=sub_ids['CS8591'], semester=3, exam_type='IA1', marks_obtained=88.0, max_marks=100.0, grade='A+', credits=4),
                Mark(student_id=s_id, subject_id=sub_ids['CS8591'], semester=3, exam_type='IA2', marks_obtained=90.0, max_marks=100.0, grade='O', credits=4),
                Mark(student_id=s_id, subject_id=sub_ids['CS8591'], semester=3, exam_type='Model Exam', marks_obtained=85.0, max_marks=100.0, grade='A+', credits=4),
                Mark(student_id=s_id, subject_id=sub_ids['CS8591'], semester=3, exam_type='Assignment', marks_obtained=48.0, max_marks=50.0, grade='O', credits=4),
                
                # Subject CS8592
                Mark(student_id=s_id, subject_id=sub_ids['CS8592'], semester=3, exam_type='IA1', marks_obtained=92.0, max_marks=100.0, grade='O', credits=4),
                Mark(student_id=s_id, subject_id=sub_ids['CS8592'], semester=3, exam_type='IA2', marks_obtained=86.0, max_marks=100.0, grade='A+', credits=4),
                Mark(student_id=s_id, subject_id=sub_ids['CS8592'], semester=3, exam_type='Model Exam', marks_obtained=88.0, max_marks=100.0, grade='A+', credits=4),
                Mark(student_id=s_id, subject_id=sub_ids['CS8592'], semester=3, exam_type='Assignment', marks_obtained=46.0, max_marks=50.0, grade='A+', credits=4),

                # Subject CS8593
                Mark(student_id=s_id, subject_id=sub_ids['CS8593'], semester=3, exam_type='IA1', marks_obtained=82.0, max_marks=100.0, grade='A', credits=3),
                Mark(student_id=s_id, subject_id=sub_ids['CS8593'], semester=3, exam_type='IA2', marks_obtained=84.0, max_marks=100.0, grade='A', credits=3),

                # Practical Labs
                Mark(student_id=s_id, subject_id=sub_ids['CS8595'], semester=3, exam_type='Practical', marks_obtained=95.0, max_marks=100.0, grade='O', credits=2),
                Mark(student_id=s_id, subject_id=sub_ids['CS8596'], semester=3, exam_type='Practical', marks_obtained=94.0, max_marks=100.0, grade='O', credits=2),
            ]
            db.session.add_all(marks_list)
        db.session.commit()

    # 10. Seed Timetables for multi-departments
    if Timetable.query.count() < 15:
        Timetable.query.delete()
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        period_slots = [
            (1, '09:00 AM', '09:50 AM'),
            (2, '09:50 AM', '10:40 AM'),
            # Tea Break: 10:40 AM - 11:00 AM
            (3, '11:00 AM', '11:50 AM'),
            (4, '11:50 AM', '12:40 PM'),
            # Lunch Break: 12:40 PM - 01:30 PM
            (5, '01:30 PM', '02:20 PM'),
            (6, '02:20 PM', '03:10 PM'),
            (7, '03:10 PM', '04:00 PM')
        ]

        # CSE II-A Timetable
        sub_cycle = ['CS8591', 'CS8592', 'CS8593', 'CS8594', 'CS8595', 'CS8596', 'CS8591']
        fac_cycle = ['FAC001', 'FAC002', 'FAC001', 'FAC002', 'FAC001', 'FAC002', 'FAC001']
        rooms = ['C-201', 'C-202', 'C-201', 'C-203', 'Lab-3', 'Lab-4', 'C-201']

        for d_idx, day_str in enumerate(days):
            for p_num, s_time, e_time in period_slots:
                s_idx = (d_idx + p_num - 1) % len(sub_cycle)
                tt_entry = Timetable(
                    department_id=dept_ids['CSE'],
                    year_id=year_ids[2],
                    section_id=sec_ids['A'],
                    subject_id=sub_ids[sub_cycle[s_idx]],
                    faculty_id=fac_ids[fac_cycle[s_idx]],
                    room_no=rooms[s_idx],
                    day_of_week=day_str,
                    start_time=s_time,
                    end_time=e_time,
                    period_number=p_num
                )
                db.session.add(tt_entry)

        # ECE II-B Timetable
        ece_subs = ['EC8351', 'EC8352', 'EC8351', 'EC8352', 'EC8351', 'EC8352', 'EC8351']
        for d_idx, day_str in enumerate(days):
            for p_num, s_time, e_time in period_slots:
                s_idx = (d_idx + p_num - 1) % len(ece_subs)
                tt_entry = Timetable(
                    department_id=dept_ids['ECE'],
                    year_id=year_ids[2],
                    section_id=sec_ids['B'],
                    subject_id=sub_ids[ece_subs[s_idx]],
                    faculty_id=fac_ids['FAC003'],
                    room_no='E-105',
                    day_of_week=day_str,
                    start_time=s_time,
                    end_time=e_time,
                    period_number=p_num
                )
                db.session.add(tt_entry)

        # MECH III-A Timetable
        mech_subs = ['ME8351', 'ME8351', 'ME8351', 'ME8351', 'ME8351', 'ME8351', 'ME8351']
        for d_idx, day_str in enumerate(days):
            for p_num, s_time, e_time in period_slots:
                tt_entry = Timetable(
                    department_id=dept_ids['MECH'],
                    year_id=year_ids[3],
                    section_id=sec_ids['A'],
                    subject_id=sub_ids['ME8351'],
                    faculty_id=fac_ids['FAC001'],
                    room_no='M-301',
                    day_of_week=day_str,
                    start_time=s_time,
                    end_time=e_time,
                    period_number=p_num
                )
                db.session.add(tt_entry)
        db.session.commit()

    # 11. Seed Semester Results (Sem 1 to Sem 8) for all students
    all_seeded_regs = ['25CSE001', '25CSE002', '25CSE003', '25ECE015', '25MECH008']
    existing_sem_counts = dict(
        db.session.query(SemesterResult.student_id, db.func.count(SemesterResult.id))
        .group_by(SemesterResult.student_id)
        .all()
    )
    sem_changed = False
    for s_reg in all_seeded_regs:
        st_id = stud_ids.get(s_reg)
        if not st_id:
            continue
        if existing_sem_counts.get(st_id, 0) < 8:
            SemesterResult.query.filter_by(student_id=st_id).delete()
            res1 = SemesterResult(
                student_id=st_id, semester=1, academic_year='2024-2025',
                gpa=8.80 if s_reg == '25CSE001' else (7.20 if s_reg == '25CSE002' else (8.40 if s_reg == '25ECE015' else (7.60 if s_reg == '25MECH008' else 9.20))),
                cgpa=8.80 if s_reg == '25CSE001' else (7.20 if s_reg == '25CSE002' else (8.40 if s_reg == '25ECE015' else (7.60 if s_reg == '25MECH008' else 9.20))),
                total_credits=24, credits_earned=24, result_status='PASS', status='Published',
                published_date=date(2025, 1, 25)
            )
            res2 = SemesterResult(
                student_id=st_id, semester=2, academic_year='2024-2025',
                gpa=8.50 if s_reg == '25CSE001' else (6.40 if s_reg == '25CSE002' else (8.10 if s_reg == '25ECE015' else (7.40 if s_reg == '25MECH008' else 9.00))),
                cgpa=8.65 if s_reg == '25CSE001' else (6.80 if s_reg == '25CSE002' else (8.25 if s_reg == '25ECE015' else (7.50 if s_reg == '25MECH008' else 9.10))),
                total_credits=24, credits_earned=24, result_status='PASS' if s_reg != '25CSE002' else 'RA',
                status='Published', published_date=date(2025, 6, 20)
            )
            res3 = SemesterResult(
                student_id=st_id, semester=3, academic_year='2025-2026',
                gpa=None, cgpa=stud_cgpas[s_reg], total_credits=24, credits_earned=0,
                result_status='UNDER EVALUATION', status='Under verification', published_date=None
            )
            db.session.add_all([res1, res2, res3])

            for sem_idx in range(4, 9):
                res_future = SemesterResult(
                    student_id=st_id, semester=sem_idx, academic_year=f"{2025 + (sem_idx//2)}-{2026 + (sem_idx//2)}",
                    gpa=None, cgpa=None, total_credits=24, credits_earned=0,
                    result_status='NOT ATTEMPTED', status='Not uploaded', published_date=None
                )
                db.session.add(res_future)
            sem_changed = True
    if sem_changed:
        db.session.commit()

    # 12. Seed Assignments and Submissions
    if Assignment.query.count() == 0:
        cse_d_id = dept_ids['CSE']
        y2_id = year_ids[2]
        sa_id = sec_ids['A']
        today = date.today()

        asg1 = Assignment(
            department_id=cse_d_id, year_id=y2_id, section_id=sa_id,
            subject_id=sub_ids['CS8591'], faculty_id=fac_ids['FAC001'],
            title='Binary Search Trees & AVL Balancing Algorithms',
            description='Implement an AVL tree with left and right rotation balancing in C++/Python. Submit source code with complexity analysis.',
            assigned_date=today - timedelta(days=5),
            due_date=today + timedelta(days=3),
            max_marks=50.0
        )
        asg2 = Assignment(
            department_id=cse_d_id, year_id=y2_id, section_id=sa_id,
            subject_id=sub_ids['CS8592'], faculty_id=fac_ids['FAC002'],
            title='Java Multithreading & Producer-Consumer Problem',
            description='Design a thread-safe blocking queue implementing synchronization locks and condition variables.',
            assigned_date=today - timedelta(days=2),
            due_date=today + timedelta(days=7),
            max_marks=50.0
        )
        asg3 = Assignment(
            department_id=cse_d_id, year_id=y2_id, section_id=sa_id,
            subject_id=sub_ids['CS8593'], faculty_id=fac_ids['FAC001'],
            title='Process Scheduling Simulation (Round Robin & SJF)',
            description='Simulate CPU scheduling algorithms and calculate average waiting time and turnaround time.',
            assigned_date=today - timedelta(days=10),
            due_date=today - timedelta(days=1),
            max_marks=50.0
        )
        db.session.add_all([asg1, asg2, asg3])
        db.session.flush()

        # Seed student submissions
        st_babish_id = stud_ids['25CSE001']
        subm1 = StudentAssignment(
            assignment_id=asg1.id, student_id=st_babish_id,
            submission_date=datetime.utcnow() - timedelta(days=1),
            submission_text='Submitted AVL balancing implementation with O(log N) tree height proof.',
            status='SUBMITTED', marks_obtained=48.0, feedback='Well-structured code and test coverage.'
        )
        subm2 = StudentAssignment(
            assignment_id=asg2.id, student_id=st_babish_id,
            status='PENDING'
        )
        subm3 = StudentAssignment(
            assignment_id=asg3.id, student_id=st_babish_id,
            submission_date=datetime.utcnow() - timedelta(days=2),
            submission_text='Implemented Round Robin simulation with dynamic time quantum.',
            status='EVALUATED', marks_obtained=46.0, feedback='Good job on Gantt chart visualizations.'
        )
        db.session.add_all([subm1, subm2, subm3])
        db.session.commit()

    # 13. Seed Announcements
    if Announcement.query.count() < 4:
        Announcement.query.delete()
        ann1 = Announcement(
            title='Internal Assessment II Schedule Released',
            message='Internal Assessment II examinations for II Year CSE will commence from next Monday. All students must bring their official college ID cards and report by 08:45 AM.',
            priority='Urgent',
            category='Exam',
            department_id=dept_ids['CSE'],
            year_id=year_ids[2],
            faculty_id=fac_ids['FAC001']
        )
        ann2 = Announcement(
            title='HITECH National Level Technical Symposium (INNOVATE 2026)',
            message='Registration for the annual Hindusthan Technical Symposium is now open. Cash prizes for Hackathon, Paper Presentation, and Code Debugging.',
            priority='Important',
            category='College',
            faculty_id=fac_ids['FAC001']
        )
        ann3 = Announcement(
            title='Department Library & Digital Resource Access',
            message='IEEE and Springer digital library credentials have been renewed for all II CSE students. Access via the campus LAN portal.',
            priority='Normal',
            category='Department',
            department_id=dept_ids['CSE'],
            faculty_id=fac_ids['FAC002']
        )
        ann4 = Announcement(
            title='Mandatory Attendance Notice for Semester 3',
            message='Students with attendance below 75% are advised to meet their respective Class Advisor immediately.',
            priority='Urgent',
            category='Attendance',
            department_id=dept_ids['CSE'],
            faculty_id=fac_ids['FAC001']
        )
        db.session.add_all([ann1, ann2, ann3, ann4])
        db.session.commit()

    # 14. Seed College Location if not present
    if CollegeLocation.query.count() == 0:
        hit_loc = CollegeLocation(
            college_name="Hindusthan Institute of Technology",
            address_line="Othakkalmandapam, Pollachi Highway",
            city="Coimbatore",
            district="Coimbatore",
            state="Tamil Nadu",
            pincode="641032",
            latitude=10.9008,
            longitude=76.9942,
            official_phone="+91 422 2930 216",
            official_email="info@hit.edu.in",
            website="https://hit.edu.in",
            emergency_contact="+91 422 2611833"
        )
        db.session.add(hit_loc)
        db.session.commit()

    print("[Database Seed] Database successfully populated with complete HITECH college data!")
