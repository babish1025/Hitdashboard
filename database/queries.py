import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import hashlib
import datetime
from database.connection import execute_query, execute_update

def hash_password(password):
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

# =========================================================
# AUTHENTICATION & PROFILES
# =========================================================

def authenticate_faculty(identifier, password):
    """Authenticate faculty by email or faculty_id."""
    hashed = hash_password(password)
    query = """
        SELECT id, faculty_id, name, email, department, role, status 
        FROM faculty 
        WHERE (email = %s OR faculty_id = %s) AND password_hash = %s AND status = 'ACTIVE'
    """
    return execute_query(query, (identifier, identifier, hashed), fetchone=True)

def authenticate_student(register_no, password):
    """Authenticate student by register_no."""
    hashed = hash_password(password)
    query = """
        SELECT id, register_no, name, email, mobile, department, year, section, semester, profile_photo, status 
        FROM students 
        WHERE register_no = %s AND password_hash = %s AND status = 'ACTIVE'
    """
    return execute_query(query, (register_no, hashed), fetchone=True)

def update_student_password(student_id, new_password):
    hashed = hash_password(new_password)
    query = "UPDATE students SET password_hash = %s WHERE id = %s"
    execute_update(query, (hashed, student_id))

# =========================================================
# STUDENT MANAGEMENT
# =========================================================

def get_all_students(dept=None, year=None, section=None, search=None, status=None):
    query = "SELECT * FROM students WHERE 1=1"
    params = []
    
    if dept and dept != 'ALL':
        query += " AND department = %s"
        params.append(dept)
    if year and year != 'ALL':
        query += " AND year = %s"
        params.append(year)
    if section and section != 'ALL':
        query += " AND section = %s"
        params.append(section)
    if status and status != 'ALL':
        query += " AND status = %s"
        params.append(status)
    if search:
        query += " AND (register_no LIKE %s OR name LIKE %s OR email LIKE %s)"
        pattern = f"%{search}%"
        params.extend([pattern, pattern, pattern])
        
    query += " ORDER BY register_no ASC"
    return execute_query(query, tuple(params))

def get_student_by_id(student_id):
    return execute_query("SELECT * FROM students WHERE id = %s", (student_id,), fetchone=True)

def get_student_by_register_no(register_no):
    return execute_query("SELECT * FROM students WHERE register_no = %s", (register_no,), fetchone=True)

def register_number_exists(register_no):
    res = execute_query("SELECT id FROM students WHERE register_no = %s", (register_no,), fetchone=True)
    return res is not None

def add_student(data):
    """Add a new student record with hashed default password."""
    default_pass = hash_password(data.get('password', 'student123'))
    query = """
        INSERT INTO students (register_no, name, email, mobile, department, year, section, semester, password_hash, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    params = (
        data['register_no'].strip().upper(),
        data['name'].strip(),
        data['email'].strip().lower(),
        data.get('mobile', ''),
        data['department'],
        int(data['year']),
        data['section'].strip().upper(),
        int(data.get('semester', 1)),
        default_pass,
        data.get('status', 'ACTIVE')
    )
    last_id, _ = execute_update(query, params)
    return last_id

def update_student(student_id, data):
    query = """
        UPDATE students 
        SET name = %s, email = %s, mobile = %s, department = %s, year = %s, section = %s, semester = %s
        WHERE id = %s
    """
    params = (
        data['name'], data['email'], data.get('mobile', ''),
        data['department'], int(data['year']), data['section'], int(data['semester']),
        student_id
    )
    execute_update(query, params)

def set_student_status(student_id, status):
    execute_update("UPDATE students SET status = %s WHERE id = %s", (status, student_id))

def delete_student(student_id):
    execute_update("DELETE FROM students WHERE id = %s", (student_id,))

# =========================================================
# DAILY ATTENDANCE MANAGEMENT
# =========================================================

def get_or_create_attendance_session(session_date, dept, year, section, subject, faculty_id):
    # Check existing session
    query = """
        SELECT id FROM attendance_sessions 
        WHERE session_date = %s AND department = %s AND year = %s AND section = %s AND subject = %s
    """
    res = execute_query(query, (session_date, dept, year, section, subject), fetchone=True)
    if res:
        return res['id']
    
    # Create new session
    ins_query = """
        INSERT INTO attendance_sessions (session_date, department, year, section, subject, faculty_id)
        VALUES (%s, %s, %s, %s, %s, %s)
    """
    session_id, _ = execute_update(ins_query, (session_date, dept, year, section, subject, faculty_id))
    return session_id

def get_session_attendance_details(session_id):
    query = """
        SELECT ar.id, ar.student_id, s.register_no, s.name, ar.status, ar.remarks
        FROM attendance_records ar
        JOIN students s ON ar.student_id = s.id
        WHERE ar.session_id = %s
        ORDER BY s.register_no ASC
    """
    return execute_query(query, (session_id,))

def save_attendance_records(session_id, records_dict):
    """Save or update attendance records dict: {student_id: 'PRESENT'/'ABSENT'}."""
    for student_id, status in records_dict.items():
        query = """
            INSERT INTO attendance_records (session_id, student_id, status)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE status = VALUES(status)
        """
        execute_update(query, (session_id, student_id, status))

def get_student_attendance_summary(student_id):
    """Return overall attendance %, total sessions, present count, absent count."""
    query = """
        SELECT 
            COUNT(ar.id) as total_sessions,
            SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END) as present_count,
            SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END) as absent_count
        FROM attendance_records ar
        WHERE ar.student_id = %s
    """
    res = execute_query(query, (student_id,), fetchone=True)
    total = res['total_sessions'] or 0
    present = res['present_count'] or 0
    absent = res['absent_count'] or 0
    percentage = round((present / total * 100.0), 2) if total > 0 else 100.0
    
    return {
        'total_sessions': total,
        'present_count': present,
        'absent_count': absent,
        'percentage': percentage
    }

def get_student_subject_attendance(student_id):
    """Return list of subject-wise attendance stats for a student."""
    query = """
        SELECT 
            ase.subject,
            COUNT(ar.id) as total_classes,
            SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END) as present_classes,
            SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END) as absent_classes
        FROM attendance_records ar
        JOIN attendance_sessions ase ON ar.session_id = ase.id
        WHERE ar.student_id = %s
        GROUP BY ase.subject
    """
    rows = execute_query(query, (student_id,))
    res = []
    for r in rows:
        tot = r['total_classes']
        pres = r['present_classes']
        pct = round((pres / tot * 100.0), 2) if tot > 0 else 100.0
        res.append({
            'subject': r['subject'],
            'total_classes': tot,
            'present_classes': pres,
            'absent_classes': r['absent_classes'],
            'percentage': pct
        })
    return res

def get_all_students_attendance_summary(dept=None, year=None, section=None):
    """Returns attendance summary for all students filtered by dept, year, section."""
    query = """
        SELECT 
            s.id as student_id,
            s.register_no,
            s.name,
            s.department,
            s.year,
            s.section,
            COUNT(ar.id) as total_sessions,
            SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END) as present_count,
            SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END) as absent_count
        FROM students s
        LEFT JOIN attendance_records ar ON s.id = ar.student_id
        WHERE s.status = 'ACTIVE'
    """
    params = []
    if dept and dept != 'ALL':
        query += " AND s.department = %s"
        params.append(dept)
    if year and year != 'ALL':
        query += " AND s.year = %s"
        params.append(year)
    if section and section != 'ALL':
        query += " AND s.section = %s"
        params.append(section)
        
    query += " GROUP BY s.id ORDER BY s.register_no ASC"
    rows = execute_query(query, tuple(params))
    
    result = []
    for r in rows:
        tot = r['total_sessions'] or 0
        pres = r['present_count'] or 0
        pct = round((pres / tot * 100.0), 2) if tot > 0 else 100.0
        result.append({
            'student_id': r['student_id'],
            'register_no': r['register_no'],
            'name': r['name'],
            'department': r['department'],
            'year': r['year'],
            'section': r['section'],
            'total_sessions': tot,
            'present_count': pres,
            'absent_count': r['absent_count'] or 0,
            'percentage': pct
        })
    return result

def get_dashboard_attendance_kpis():
    """Return top level dashboard stats."""
    # Total Students
    tot_st = execute_query("SELECT COUNT(*) as cnt FROM students WHERE status='ACTIVE'", fetchone=True)['cnt']
    
    # Today's session records
    today = datetime.date.today()
    query_today = """
        SELECT 
            SUM(CASE WHEN ar.status = 'PRESENT' THEN 1 ELSE 0 END) as present_today,
            SUM(CASE WHEN ar.status = 'ABSENT' THEN 1 ELSE 0 END) as absent_today
        FROM attendance_records ar
        JOIN attendance_sessions ase ON ar.session_id = ase.id
        WHERE ase.session_date = %s
    """
    today_res = execute_query(query_today, (today,), fetchone=True)
    pres_today = today_res['present_today'] or 0
    abs_today = today_res['absent_today'] or 0
    
    # Overall attendance average
    all_summaries = get_all_students_attendance_summary()
    pct_list = [s['percentage'] for s in all_summaries]
    avg_pct = round(sum(pct_list) / len(pct_list), 2) if pct_list else 100.0
    low_att_cnt = sum(1 for p in pct_list if p < 75.0)
    
    return {
        'total_students': tot_st,
        'present_today': pres_today,
        'absent_today': abs_today,
        'avg_attendance': avg_pct,
        'low_attendance_count': low_att_cnt
    }

# =========================================================
# MARKS MANAGEMENT
# =========================================================

def save_mark(student_id, subject, exam_type, marks_obtained, max_marks=100.0, entered_by=None):
    query = """
        INSERT INTO marks (student_id, subject, exam_type, marks_obtained, max_marks, entered_by)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE marks_obtained = VALUES(marks_obtained), max_marks = VALUES(max_marks)
    """
    execute_update(query, (student_id, subject, exam_type, float(marks_obtained), float(max_marks), entered_by))

def get_student_marks_transcript(student_id):
    """Return all marks grouped by subject for a student."""
    query = """
        SELECT subject, exam_type, marks_obtained, max_marks 
        FROM marks 
        WHERE student_id = %s 
        ORDER BY subject ASC, exam_type ASC
    """
    rows = execute_query(query, (student_id,))
    
    # Format into subject dict
    subjects_map = {}
    for r in rows:
        subj = r['subject']
        if subj not in subjects_map:
            subjects_map[subj] = {'IA1': '-', 'IA2': '-', 'ASSIGNMENT': '-', 'MODEL': '-', 'SEMESTER': '-'}
        subjects_map[subj][r['exam_type']] = float(r['marks_obtained'])
        
    return subjects_map

def get_student_overall_academic_pct(student_id):
    query = "SELECT AVG(marks_obtained) as avg_marks FROM marks WHERE student_id = %s"
    res = execute_query(query, (student_id,), fetchone=True)
    return round(float(res['avg_marks']), 2) if res and res['avg_marks'] is not None else 0.0

# =========================================================
# TIMETABLE
# =========================================================

def get_timetable(dept, year, section, day=None):
    query = "SELECT * FROM timetable WHERE department = %s AND year = %s AND section = %s"
    params = [dept, year, section]
    if day:
        query += " AND day_of_week = %s"
        params.append(day)
    query += " ORDER BY FIELD(day_of_week, 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'), start_time ASC"
    return execute_query(query, tuple(params))

def save_timetable_slot(dept, year, section, day, start_time, end_time, subject, faculty_name, room):
    query = """
        INSERT INTO timetable (department, year, section, day_of_week, start_time, end_time, subject, faculty_name, room_number)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    execute_update(query, (dept, year, section, day, start_time, end_time, subject, faculty_name, room))

def delete_timetable_slot(slot_id):
    execute_update("DELETE FROM timetable WHERE id = %s", (slot_id,))

# =========================================================
# ANNOUNCEMENTS & NOTIFICATIONS
# =========================================================

def create_announcement(title, message, priority='NORMAL', target_type='ALL', target_value='', faculty_id=1):
    query = """
        INSERT INTO announcements (title, message, priority, target_type, target_value, faculty_id)
        VALUES (%s, %s, %s, %s, %s, %s)
    """
    ann_id, _ = execute_update(query, (title, message, priority, target_type, target_value, faculty_id))
    return ann_id

def get_announcements_for_student(student_id):
    st = get_student_by_id(student_id)
    if not st:
        return []
    
    query = """
        SELECT a.*, f.name as faculty_name 
        FROM announcements a
        LEFT JOIN faculty f ON a.faculty_id = f.id
        WHERE a.target_type = 'ALL'
           OR (a.target_type = 'DEPT' AND a.target_value = %s)
           OR (a.target_type = 'YEAR' AND a.target_value = %s)
           OR (a.target_type = 'SECTION' AND a.target_value = %s)
           OR (a.target_type = 'STUDENT' AND a.target_value = %s)
        ORDER BY a.publish_date DESC
    """
    params = (st['department'], str(st['year']), st['section'], st['register_no'])
    return execute_query(query, params)

def get_all_announcements():
    query = """
        SELECT a.*, f.name as faculty_name 
        FROM announcements a
        LEFT JOIN faculty f ON a.faculty_id = f.id
        ORDER BY a.publish_date DESC
    """
    return execute_query(query)

def get_notifications(user_type, user_id):
    query = "SELECT * FROM notifications WHERE user_type = %s AND user_id = %s ORDER BY created_at DESC"
    return execute_query(query, (user_type, user_id))

def mark_notification_read(notif_id):
    execute_update("UPDATE notifications SET is_read = 1 WHERE id = %s", (notif_id,))

def log_faculty_activity(faculty_id, activity_type, description):
    query = "INSERT INTO faculty_activity_logs (faculty_id, activity_type, description) VALUES (%s, %s, %s)"
    execute_update(query, (faculty_id, activity_type, description))

def get_recent_faculty_activities(limit=10):
    query = """
        SELECT l.*, f.name as faculty_name 
        FROM faculty_activity_logs l
        LEFT JOIN faculty f ON l.faculty_id = f.id
        ORDER BY l.timestamp DESC LIMIT %s
    """
    return execute_query(query, (limit,))

# =========================================================
# SUBJECTS & DEPARTMENTS LIST
# =========================================================

def get_departments():
    rows = execute_query("SELECT code, name FROM departments ORDER BY code ASC")
    return [r['code'] for r in rows] if rows else ['CSE', 'ECE', 'IT', 'MECH']

def get_subjects_by_department(dept):
    rows = execute_query("SELECT name FROM subjects WHERE department = %s ORDER BY name ASC", (dept,))
    return [r['name'] for r in rows] if rows else ['Data Structures', 'Java Programming', 'Discrete Mathematics']
