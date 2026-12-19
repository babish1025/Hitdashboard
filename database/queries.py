from sqlalchemy import func
from database.models import (
    db, Department, Subject, Student, Faculty, AttendanceSession,
    AttendanceRecord, Mark, Timetable, Announcement
)


def get_student_by_id(student_id):
    return db.session.get(Student, student_id)


def get_student_by_register_no(register_no):
    return Student.query.filter_by(register_no=register_no).first()


def register_number_exists(register_no):
    return Student.query.filter_by(register_no=register_no).first() is not None


def get_all_students(dept=None, year=None, section=None, search=None, include_deleted=False):
    query = Student.query
    if not include_deleted:
        query = query.filter_by(is_deleted=False)
    if dept and dept != 'ALL':
        query = query.join(Department).filter(Department.code == dept)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            (Student.register_no.ilike(pattern)) |
            (Student.name.ilike(pattern)) |
            (Student.email.ilike(pattern))
        )
    return query.order_by(Student.register_no.asc()).all()


def get_student_overall_academic_pct(student_id):
    avg_val = db.session.query(func.avg(Mark.marks_obtained)).filter(
        Mark.student_id == student_id
    ).scalar()
    return round(float(avg_val), 2) if avg_val is not None else 0.0


def get_departments():
    rows = Department.query.filter_by(is_active=True).order_by(Department.code.asc()).all()
    return [r.code for r in rows] if rows else ['CSE', 'ECE', 'AIDS', 'MECH']


def get_subjects_by_department(dept_code):
    rows = (
        Subject.query.join(Department)
        .filter(Department.code == dept_code)
        .order_by(Subject.name.asc())
        .all()
    )
    return [r.name for r in rows]


def get_all_announcements():
    return Announcement.query.order_by(Announcement.created_at.desc()).all()
