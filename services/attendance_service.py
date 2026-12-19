from datetime import datetime, date
from collections import defaultdict
from flask import session as flask_session, has_request_context
from sqlalchemy.exc import IntegrityError
from config import get_college_today, get_college_now, Config
from database.models import (
    db, AttendanceSession, AttendanceRecord, AttendanceAuditLog,
    Student, Subject, Department, Year, Section, Faculty,
    AcademicYear, FacultySubjectAssignment, Timetable, User
)
from middleware.audit import log_action

VALID_PERIODS = [1, 2, 3, 4, 5, 6, 7]

PERIOD_LABELS = {
    1: "Period 1 (09:00 AM - 09:50 AM)",
    2: "Period 2 (09:50 AM - 10:40 AM)",
    3: "Period 3 (11:00 AM - 11:50 AM)",
    4: "Period 4 (11:50 AM - 12:40 PM)",
    5: "Period 5 (01:30 PM - 02:20 PM)",
    6: "Period 6 (02:20 PM - 03:10 PM)",
    7: "Period 7 (03:10 PM - 04:00 PM)",
}

VALID_STATUSES = {"PRESENT", "ABSENT", "OD"}


def parse_attendance_date(att_date):
    """Parse and validate attendance date (YYYY-MM-DD or date object)."""
    if isinstance(att_date, datetime):
        return att_date.date(), None
    if isinstance(att_date, date):
        return att_date, None
    if not att_date or not str(att_date).strip():
        return None, "Attendance date is required."
    try:
        parsed = datetime.strptime(str(att_date).strip(), '%Y-%m-%d').date()
        return parsed, None
    except ValueError:
        return None, "Invalid attendance date format. Use YYYY-MM-DD."


def validate_period_number(period_number):
    """Validate that period_number is within 1..7."""
    try:
        p = int(period_number)
    except (TypeError, ValueError):
        return None, "Period number must be an integer between 1 and 7."
    if p not in VALID_PERIODS:
        return None, "Period number must be between 1 and 7."
    return p, None


def is_sunday(att_date):
    """Return True if the given date is a Sunday (holiday)."""
    return att_date.weekday() == 6


def _resolve_actor_user_id(explicit_user_id=None, fallback_faculty_id=None):
    """Resolve user ID for audit tracking cleanly in request or script/test contexts."""
    if explicit_user_id:
        return int(explicit_user_id)
    if has_request_context() and flask_session.get('user_id'):
        return int(flask_session.get('user_id'))
    if fallback_faculty_id:
        fac = db.session.get(Faculty, int(fallback_faculty_id))
        if fac and fac.user_id:
            return fac.user_id
    admin_user = User.query.filter_by(username='admin').first()
    return admin_user.id if admin_user else 1


def get_faculty_authorized_subjects(faculty_obj):
    """Return list of Subject objects a faculty member is authorized to handle."""
    if not faculty_obj:
        return []
    assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty_obj.id).all()
    if assignments:
        sub_ids = {a.subject_id for a in assignments}
        return Subject.query.filter(Subject.id.in_(sub_ids)).order_by(Subject.code.asc()).all()
    return Subject.query.filter_by(department_id=faculty_obj.department_id).order_by(Subject.code.asc()).all()


def authorize_attendance_access(user_role, faculty_obj, dept_id, year_id=None, section_id=None, subject_id=None):
    """
    Strictly enforce backend authorization for viewing/marking/correcting attendance.
    Returns (allowed: bool, error_message: str | None).
    """
    role = (user_role or '').upper()
    if role == 'STUDENT' or role not in ['ADMIN', 'HOD', 'FACULTY']:
        return False, "Access denied: Students are not authorized to manage attendance."

    try:
        dept_id_int = int(dept_id) if dept_id is not None else None
    except (TypeError, ValueError):
        return False, "Invalid department specified."

    if role == 'ADMIN':
        if dept_id_int and not db.session.get(Department, dept_id_int):
            return False, "Department not found."
        if subject_id:
            sub = db.session.get(Subject, int(subject_id))
            if not sub:
                return False, "Subject not found."
        return True, None

    if not faculty_obj:
        return False, "Faculty/HOD profile is not linked to this account."

    if dept_id_int is not None and dept_id_int != faculty_obj.department_id:
        return False, "Access denied: You can only access your assigned department."

    if role == 'HOD':
        if subject_id:
            sub = db.session.get(Subject, int(subject_id))
            if not sub or sub.department_id != faculty_obj.department_id:
                return False, "Access denied: Subject does not belong to your department."
        return True, None

    # FACULTY role validation
    if subject_id:
        sub = db.session.get(Subject, int(subject_id))
        if not sub or sub.department_id != faculty_obj.department_id:
            return False, "Access denied: You are not authorized for this subject."

    assignments = FacultySubjectAssignment.query.filter_by(faculty_id=faculty_obj.id).all()
    if assignments:
        matched = False
        for a in assignments:
            sub_ok = (subject_id is None) or (a.subject_id == int(subject_id))
            yr_ok = (year_id is None) or (a.year_id == int(year_id))
            sec_ok = (section_id is None) or (a.section_id == int(section_id))
            if sub_ok and yr_ok and sec_ok:
                matched = True
                break
        if not matched:
            return False, "Access denied: You are not assigned to this class or subject."

    return True, None


def get_existing_attendance_session(att_date, dept_id, year_id, section_id, subject_id, period_number=1):
    """Fetch existing attendance session for exact date, dept, year, section, subject, and period."""
    parsed_date, err = parse_attendance_date(att_date)
    if err:
        return None
    p_num, p_err = validate_period_number(period_number)
    if p_err:
        return None
    return AttendanceSession.query.filter_by(
        date=parsed_date,
        department_id=int(dept_id),
        year_id=int(year_id),
        section_id=int(section_id),
        subject_id=int(subject_id),
        period_number=p_num
    ).first()


def get_session_stats(session_obj):
    """Return present/absent counts and percentages for a saved AttendanceSession."""
    if not session_obj:
        return {
            'total': 0, 'present': 0, 'absent': 0, 'od': 0,
            'present_pct': 0.0, 'absent_pct': 0.0, 'status': 'Pending'
        }
    records = AttendanceRecord.query.filter_by(session_id=session_obj.id).all()
    total = len(records)
    if total == 0:
        return {
            'total': 0, 'present': 0, 'absent': 0, 'od': 0,
            'present_pct': 0.0, 'absent_pct': 0.0, 'status': 'Pending'
        }
    od_count = sum(1 for r in records if r.status == 'OD')
    present_count = sum(1 for r in records if r.status in ['PRESENT', 'OD'])
    absent_count = total - present_count
    present_pct = round((present_count / total) * 100.0, 2)
    absent_pct = round((absent_count / total) * 100.0, 2)
    return {
        'total': total,
        'present': present_count,
        'absent': absent_count,
        'od': od_count,
        'present_pct': present_pct,
        'absent_pct': absent_pct,
        'status': 'Completed'
    }


def save_attendance_session(
    faculty_id, dept_id, year_id, section_id, subject_id, att_date,
    attendance_map, period_number=1, academic_year_id=None, semester=None
):
    """
    Save period-wise daily attendance session and records in a transaction.
    Rejects Sundays, invalid periods, invalid statuses, and duplicate sessions.
    attendance_map: {student_id: 'PRESENT'|'ABSENT'|'OD'}
    """
    parsed_date, date_err = parse_attendance_date(att_date)
    if date_err:
        return None, date_err

    if is_sunday(parsed_date):
        return None, "Sunday is a college holiday. Regular attendance sessions cannot be recorded on Sundays."

    p_num, p_err = validate_period_number(period_number)
    if p_err:
        return None, p_err

    if not attendance_map:
        return None, "No student attendance records provided."

    dept_id_int = int(dept_id)
    year_id_int = int(year_id)
    section_id_int = int(section_id)
    subject_id_int = int(subject_id)
    faculty_id_int = int(faculty_id)

    # Check for existing duplicate session
    existing = AttendanceSession.query.filter_by(
        date=parsed_date,
        department_id=dept_id_int,
        year_id=year_id_int,
        section_id=section_id_int,
        subject_id=subject_id_int,
        period_number=p_num
    ).first()

    if existing:
        return None, (
            f"An attendance session has already been recorded for {parsed_date.strftime('%d-%m-%Y')} "
            f"(Period {p_num}, Subject #{subject_id_int}, Section #{section_id_int})."
        )

    # Validate student IDs belong to the target class
    valid_student_ids = {
        s.id for s in Student.query.filter_by(
            department_id=dept_id_int,
            year_id=year_id_int,
            section_id=section_id_int,
            is_deleted=False,
            is_discontinued=False
        ).all()
    }

    normalized_map = {}
    for stud_id_raw, status_raw in attendance_map.items():
        try:
            sid = int(stud_id_raw)
        except (TypeError, ValueError):
            return None, "Invalid student identifier in attendance submission."
        if valid_student_ids and sid not in valid_student_ids:
            return None, f"Student ID #{sid} is not assigned to the selected class."
        st_upper = str(status_raw or '').strip().upper()
        if st_upper not in VALID_STATUSES:
            return None, f"Invalid attendance status '{status_raw}'."
        normalized_map[sid] = st_upper

    if not academic_year_id:
        curr_ay = AcademicYear.query.filter_by(is_current=True).first()
        academic_year_id = curr_ay.id if curr_ay else None

    if not semester:
        sub_obj = db.session.get(Subject, subject_id_int)
        semester = sub_obj.semester if sub_obj else None

    try:
        session_obj = AttendanceSession(
            date=parsed_date,
            department_id=dept_id_int,
            year_id=year_id_int,
            section_id=section_id_int,
            subject_id=subject_id_int,
            faculty_id=faculty_id_int,
            period_number=p_num,
            academic_year_id=academic_year_id,
            semester=int(semester) if semester else None
        )
        db.session.add(session_obj)
        db.session.flush()

        records = [
            AttendanceRecord(
                session_id=session_obj.id,
                student_id=sid,
                status=st_val
            )
            for sid, st_val in normalized_map.items()
        ]
        db.session.add_all(records)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None, "Duplicate attendance session or record prevented by database constraint."
    except Exception as exc:
        db.session.rollback()
        return None, f"Failed to save attendance session: {exc}"

    log_action(
        'MARK_ATTENDANCE',
        f"Attendance session #{session_obj.id} (Period {p_num}) recorded for Date {parsed_date} (Total: {len(records)})"
    )
    return session_obj, None


def record_daily_attendance(
    date_str, dept_id, year_id, section_id, subject_id, faculty_id,
    records_dict, period_number=1, academic_year_id=None, semester=None
):
    """Alias helper for save_attendance_session."""
    return save_attendance_session(
        faculty_id, dept_id, year_id, section_id, subject_id, date_str,
        records_dict, period_number=period_number, academic_year_id=academic_year_id, semester=semester
    )


def update_session_attendance(session_id, attendance_map, updated_by_user_id=None, reason="Authorized attendance correction"):
    """
    Update attendance records in an existing session and log every change in AttendanceAuditLog.
    Returns (session_obj, changed_count, error_message).
    """
    session_obj = db.session.get(AttendanceSession, int(session_id))
    if not session_obj:
        return None, 0, "Attendance session not found."

    reason_clean = (reason or '').strip()
    if not reason_clean:
        return None, 0, "A correction reason is required."

    actor_user_id = _resolve_actor_user_id(updated_by_user_id, session_obj.faculty_id)
    existing_records = {
        r.student_id: r for r in AttendanceRecord.query.filter_by(session_id=session_obj.id).all()
    }

    changed_count = 0
    audit_entries = []
    try:
        for stud_id_raw, new_status_raw in attendance_map.items():
            sid = int(stud_id_raw)
            new_status = str(new_status_raw or '').strip().upper()
            if new_status not in VALID_STATUSES:
                db.session.rollback()
                return None, 0, f"Invalid attendance status '{new_status_raw}'."

            rec = existing_records.get(sid)
            if rec:
                old_status = rec.status
                if old_status != new_status:
                    rec.status = new_status
                    rec.remarks = f"Corrected from {old_status} to {new_status}. Reason: {reason_clean}"
                    changed_count += 1
                    audit_entries.append(AttendanceAuditLog(
                        student_id=sid,
                        session_id=session_obj.id,
                        record_id=rec.id,
                        previous_status=old_status,
                        updated_status=new_status,
                        updated_by_user_id=actor_user_id,
                        reason=reason_clean,
                        corrected_at=datetime.utcnow()
                    ))
            else:
                new_rec = AttendanceRecord(
                    session_id=session_obj.id,
                    student_id=sid,
                    status=new_status,
                    remarks=f"Added via correction. Reason: {reason_clean}"
                )
                db.session.add(new_rec)
                db.session.flush()
                changed_count += 1
                audit_entries.append(AttendanceAuditLog(
                    student_id=sid,
                    session_id=session_obj.id,
                    record_id=new_rec.id,
                    previous_status='UNMARKED',
                    updated_status=new_status,
                    updated_by_user_id=actor_user_id,
                    reason=reason_clean,
                    corrected_at=datetime.utcnow()
                ))

        if audit_entries:
            db.session.add_all(audit_entries)
        session_obj.updated_at = datetime.utcnow()
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        return None, 0, f"Failed to update attendance: {exc}"

    if changed_count > 0:
        log_action(
            'ATTENDANCE_CORRECTED',
            f"Session #{session_obj.id} (Date {session_obj.date}, P{session_obj.period_number}): "
            f"{changed_count} record(s) corrected. Reason: {reason_clean}"
        )
    return session_obj, changed_count, None


def get_class_attendance_summary(dept_id=None, year_id=None, section_id=None):
    """Get attendance summary list across class roster."""
    query = Student.query.filter_by(is_deleted=False, is_discontinued=False)
    if dept_id:
        query = query.filter_by(department_id=int(dept_id))
    if year_id:
        query = query.filter_by(year_id=int(year_id))
    if section_id:
        query = query.filter_by(section_id=int(section_id))

    students = query.order_by(Student.register_no.asc()).all()
    summary = []
    for st in students:
        stat = get_student_overall_attendance(st.id)
        summary.append({'student': st, 'stat': stat})
    return summary


def get_student_overall_attendance(student_id):
    """
    Calculate dynamic attendance percentage from actual recorded non-Sunday sessions:
    Attended Periods / Total Recorded Periods * 100
    """
    rows = (
        db.session.query(AttendanceRecord, AttendanceSession)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .filter(AttendanceRecord.student_id == student_id)
        .all()
    )
    non_sunday_records = [rec for rec, sess in rows if not is_sunday(sess.date)]
    total_conducted = len(non_sunday_records)
    if total_conducted == 0:
        return {
            'total': 0, 'present': 0, 'absent': 0, 'od': 0,
            'attended': 0, 'percentage': 100.0, 'status': 'NORMAL'
        }

    present_count = sum(1 for r in non_sunday_records if r.status in ['PRESENT', 'OD'])
    actual_present = sum(1 for r in non_sunday_records if r.status == 'PRESENT')
    od_count = sum(1 for r in non_sunday_records if r.status == 'OD')
    absent_count = total_conducted - present_count
    pct = round((present_count / total_conducted) * 100.0, 2)

    status_flag = 'NORMAL'
    if pct < 65.0:
        status_flag = 'CRITICAL'
    elif pct < Config.ATTENDANCE_MIN_PERCENTAGE:
        status_flag = 'WARNING'

    return {
        'total': total_conducted,
        'present': actual_present,
        'od': od_count,
        'attended': present_count,
        'absent': absent_count,
        'percentage': pct,
        'status': status_flag
    }


def get_student_attendance_history(student_id, subject_id=None, from_date=None, to_date=None):
    """Return chronological non-Sunday period-wise attendance history for a student."""
    query = (
        db.session.query(AttendanceRecord, AttendanceSession, Subject, Faculty)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .join(Subject, AttendanceSession.subject_id == Subject.id)
        .join(Faculty, AttendanceSession.faculty_id == Faculty.id)
        .filter(AttendanceRecord.student_id == student_id)
    )
    if subject_id:
        query = query.filter(AttendanceSession.subject_id == int(subject_id))
    if from_date:
        query = query.filter(AttendanceSession.date >= from_date)
    if to_date:
        query = query.filter(AttendanceSession.date <= to_date)

    rows = query.order_by(AttendanceSession.date.desc(), AttendanceSession.period_number.desc()).all()
    history = []
    for rec, sess, sub, fac in rows:
        if is_sunday(sess.date):
            continue
        history.append({
            'record_id': rec.id,
            'session_id': sess.id,
            'date_iso': sess.date.strftime('%Y-%m-%d'),
            'date': sess.date.strftime('%d-%m-%Y'),
            'date_pretty': sess.date.strftime('%d %b %Y'),
            'period_number': sess.period_number or 1,
            'subject_id': sub.id,
            'subject_code': sub.code,
            'subject_name': sub.name,
            'faculty_name': fac.name,
            'status': rec.status,
            'remarks': rec.remarks or ''
        })
    return history


def get_student_overall_attendance_extended(student_id):
    """
    Returns full attendance payload with overall stats, monthly distribution,
    recent session logs, and complete period-wise history (excluding Sundays).
    """
    overall = get_student_overall_attendance(student_id)
    full_history = get_student_attendance_history(student_id)

    monthly_data = defaultdict(lambda: {'total': 0, 'present': 0, 'absent': 0, 'od': 0})
    for item in full_history:
        dt = datetime.strptime(item['date_iso'], '%Y-%m-%d').date()
        m_key = dt.strftime('%b %Y')
        monthly_data[m_key]['total'] += 1
        if item['status'] == 'PRESENT':
            monthly_data[m_key]['present'] += 1
        elif item['status'] == 'OD':
            monthly_data[m_key]['od'] += 1
        else:
            monthly_data[m_key]['absent'] += 1

    monthly_summary = []
    for m_label, m_stats in monthly_data.items():
        tot = m_stats['total']
        prs = m_stats['present'] + m_stats['od']
        pct = round((prs / tot) * 100.0, 2) if tot > 0 else 100.0
        monthly_summary.append({
            'month': m_label,
            'total': tot,
            'present': m_stats['present'],
            'absent': m_stats['absent'],
            'od': m_stats['od'],
            'percentage': pct
        })

    return {
        'overall': overall,
        'recent_logs': full_history[:15],
        'full_history': full_history,
        'monthly_summary': monthly_summary
    }


def get_student_subject_attendance(student_id):
    """Get subject-wise attendance breakdown for a student (excluding Sundays)."""
    records = (
        db.session.query(AttendanceRecord, AttendanceSession, Subject)
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)
        .join(Subject, AttendanceSession.subject_id == Subject.id)
        .filter(AttendanceRecord.student_id == student_id)
        .all()
    )

    subject_stats = {}
    for rec, sess, sub in records:
        if is_sunday(sess.date):
            continue
        if sub.id not in subject_stats:
            subject_stats[sub.id] = {
                'subject_id': sub.id,
                'code': sub.code,
                'name': sub.name,
                'total': 0,
                'present': 0,
                'od': 0
            }
        subject_stats[sub.id]['total'] += 1
        if rec.status == 'PRESENT':
            subject_stats[sub.id]['present'] += 1
        elif rec.status == 'OD':
            subject_stats[sub.id]['od'] += 1

    results = []
    for _, stats in subject_stats.items():
        tot = stats['total']
        prs = stats['present'] + stats['od']
        pct = round((prs / tot) * 100.0, 2) if tot > 0 else 100.0
        results.append({
            'subject_id': stats['subject_id'],
            'code': stats['code'],
            'name': stats['name'],
            'total': tot,
            'present': stats['present'],
            'od': stats['od'],
            'attended': prs,
            'absent': tot - prs,
            'percentage': pct,
            'warning': pct < Config.ATTENDANCE_MIN_PERCENTAGE,
            'critical': pct < 65.0
        })

    return results


def correct_attendance_record(record_id, new_status, reason, updated_by_user_id=None):
    """Correct a single attendance record with mandatory AttendanceAuditLog and AuditLog entry."""
    record = db.session.get(AttendanceRecord, int(record_id))
    if not record:
        return False

    new_status_clean = str(new_status or '').strip().upper()
    if new_status_clean not in VALID_STATUSES:
        return False

    reason_clean = (reason or '').strip() or 'Manual attendance correction'
    sess = db.session.get(AttendanceSession, record.session_id)
    actor_id = _resolve_actor_user_id(updated_by_user_id, sess.faculty_id if sess else None)

    old_status = record.status
    if old_status == new_status_clean:
        return True

    try:
        record.status = new_status_clean
        record.remarks = f"Corrected from {old_status} to {new_status_clean}. Reason: {reason_clean}"
        record.updated_at = datetime.utcnow()
        audit_entry = AttendanceAuditLog(
            student_id=record.student_id,
            session_id=record.session_id,
            record_id=record.id,
            previous_status=old_status,
            updated_status=new_status_clean,
            updated_by_user_id=actor_id,
            reason=reason_clean,
            corrected_at=datetime.utcnow()
        )
        db.session.add(audit_entry)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return False

    log_action(
        'ATTENDANCE_CORRECTED',
        f"Record #{record_id} changed from {old_status} to {new_status_clean}. Reason: {reason_clean}"
    )
    return True


def get_attendance_audit_history(dept_id=None, session_id=None, student_id=None, limit=50):
    """Return recent AttendanceAuditLog entries joined with student, session, and user info."""
    query = (
        db.session.query(AttendanceAuditLog, Student, AttendanceSession, Subject, Department, User)
        .join(Student, AttendanceAuditLog.student_id == Student.id)
        .join(AttendanceSession, AttendanceAuditLog.session_id == AttendanceSession.id)
        .join(Subject, AttendanceSession.subject_id == Subject.id)
        .join(Department, AttendanceSession.department_id == Department.id)
        .join(User, AttendanceAuditLog.updated_by_user_id == User.id)
    )
    if dept_id:
        query = query.filter(AttendanceSession.department_id == int(dept_id))
    if session_id:
        query = query.filter(AttendanceAuditLog.session_id == int(session_id))
    if student_id:
        query = query.filter(AttendanceAuditLog.student_id == int(student_id))

    rows = query.order_by(AttendanceAuditLog.corrected_at.desc()).limit(limit).all()
    results = []
    for audit, stud, sess, sub, dept, usr in rows:
        results.append({
            'id': audit.id,
            'student_id': stud.id,
            'register_no': stud.register_no,
            'student_name': stud.name,
            'session_id': sess.id,
            'date': sess.date.strftime('%d-%m-%Y'),
            'period_number': sess.period_number or 1,
            'department_code': dept.code,
            'subject_code': sub.code,
            'subject_name': sub.name,
            'previous_status': audit.previous_status,
            'updated_status': audit.updated_status,
            'updated_by': usr.username,
            'reason': audit.reason,
            'corrected_at': audit.corrected_at.strftime('%d-%m-%Y %H:%M') if audit.corrected_at else ''
        })
    return results


def _count_expected_sessions_for_date(target_date, dept_id=None, year_id=None, section_id=None):
    """
    Determine expected sessions on a working day based on Timetable slots or active classes * 7 periods.
    Returns 0 on Sunday (holiday).
    """
    if is_sunday(target_date):
        return 0

    day_name = target_date.strftime('%A')
    tt_query = Timetable.query.filter_by(day_of_week=day_name)
    if dept_id:
        tt_query = tt_query.filter_by(department_id=int(dept_id))
    if year_id:
        tt_query = tt_query.filter_by(year_id=int(year_id))
    if section_id:
        tt_query = tt_query.filter_by(section_id=int(section_id))

    tt_slots = tt_query.all()
    if tt_slots:
        distinct_slots = {
            (t.department_id, t.year_id, t.section_id, t.period_number or 1)
            for t in tt_slots
        }
        return len(distinct_slots)

    # Fallback: count distinct active class sections in scope * 7 periods
    st_query = db.session.query(
        Student.department_id, Student.year_id, Student.section_id
    ).filter(Student.is_deleted == False, Student.is_discontinued == False)
    if dept_id:
        st_query = st_query.filter(Student.department_id == int(dept_id))
    if year_id:
        st_query = st_query.filter(Student.year_id == int(year_id))
    if section_id:
        st_query = st_query.filter(Student.section_id == int(section_id))

    active_classes = st_query.distinct().all()
    return len(active_classes) * len(VALID_PERIODS)


def get_live_attendance_stats(target_date=None, dept_id=None, year_id=None, section_id=None, period_number=None):
    """
    Calculate real-time attendance dashboard statistics from saved database records.
    Strictly separates today's unique-student status, period-wise breakdown (P1..P7),
    department/class/subject breakdowns, and faculty submission status.
    """
    if target_date is None:
        parsed_date = get_college_today()
    else:
        parsed_date, err = parse_attendance_date(target_date)
        if err:
            parsed_date = get_college_today()

    sunday_flag = is_sunday(parsed_date)

    # Active students in scope
    st_query = Student.query.filter_by(is_deleted=False, is_discontinued=False)
    if dept_id:
        st_query = st_query.filter_by(department_id=int(dept_id))
    if year_id:
        st_query = st_query.filter_by(year_id=int(year_id))
    if section_id:
        st_query = st_query.filter_by(section_id=int(section_id))
    students = st_query.order_by(Student.register_no.asc()).all()
    total_students = len(students)
    student_by_id = {s.id: s for s in students}

    # All sessions on target_date in scope
    sess_query = AttendanceSession.query.filter_by(date=parsed_date)
    if dept_id:
        sess_query = sess_query.filter_by(department_id=int(dept_id))
    if year_id:
        sess_query = sess_query.filter_by(year_id=int(year_id))
    if section_id:
        sess_query = sess_query.filter_by(section_id=int(section_id))
    if period_number:
        p_val, p_err = validate_period_number(period_number)
        if not p_err:
            sess_query = sess_query.filter_by(period_number=p_val)

    sessions_today = sess_query.order_by(AttendanceSession.period_number.asc(), AttendanceSession.id.asc()).all()
    session_ids = [s.id for s in sessions_today]
    records_by_session = defaultdict(list)
    if session_ids:
        for r in AttendanceRecord.query.filter(AttendanceRecord.session_id.in_(session_ids)).all():
            records_by_session[r.session_id].append(r)

    # Latest recorded status per student on target_date (prevents cross-period double counting)
    student_latest_status = {}
    for sess in sessions_today:
        for rec in records_by_session[sess.id]:
            if rec.student_id in student_by_id:
                student_latest_status[rec.student_id] = rec.status

    present_students = sum(1 for st in student_latest_status.values() if st in ['PRESENT', 'OD'])
    absent_students = sum(1 for st in student_latest_status.values() if st == 'ABSENT')
    marked_students = len(student_latest_status)
    present_pct = round((present_students / total_students) * 100.0, 2) if total_students > 0 else 0.0
    absent_pct = round((absent_students / total_students) * 100.0, 2) if total_students > 0 else 0.0

    # Sessions completed vs pending
    completed_keys = {
        (s.department_id, s.year_id, s.section_id, s.period_number or 1)
        for s in sessions_today
    }
    sessions_completed = len(completed_keys)
    expected_sessions = _count_expected_sessions_for_date(
        parsed_date, dept_id=dept_id, year_id=year_id, section_id=section_id
    )
    if period_number and expected_sessions > 0:
        # Per-period expectation is number of distinct active classes
        distinct_classes = {
            (s.department_id, s.year_id, s.section_id) for s in students
        }
        expected_sessions = len(distinct_classes)
    sessions_pending = max(0, expected_sessions - sessions_completed)

    # Period-wise breakdown (Periods 1..7)
    period_breakdown = []
    for p_num in VALID_PERIODS:
        p_sessions = [s for s in sessions_today if (s.period_number or 1) == p_num]
        p_stud_status = {}
        for s in p_sessions:
            for r in records_by_session[s.id]:
                if r.student_id in student_by_id:
                    p_stud_status[r.student_id] = r.status
        p_pres = sum(1 for v in p_stud_status.values() if v in ['PRESENT', 'OD'])
        p_abs = sum(1 for v in p_stud_status.values() if v == 'ABSENT')
        p_marked = len(p_stud_status)
        period_breakdown.append({
            'period': p_num,
            'label': PERIOD_LABELS[p_num],
            'sessions_count': len(p_sessions),
            'marked': p_marked,
            'present': p_pres,
            'absent': p_abs,
            'present_pct': round((p_pres / total_students) * 100.0, 2) if total_students > 0 and p_marked > 0 else 0.0,
            'absent_pct': round((p_abs / total_students) * 100.0, 2) if total_students > 0 and p_marked > 0 else 0.0,
            'status': 'Holiday' if sunday_flag else ('Completed' if len(p_sessions) > 0 else 'Pending')
        })

    # Department-wise breakdown
    depts_query = Department.query.filter_by(is_active=True)
    if dept_id:
        depts_query = depts_query.filter_by(id=int(dept_id))
    departments = depts_query.order_by(Department.code.asc()).all()

    department_breakdown = []
    for d in departments:
        d_students = [s for s in students if s.department_id == d.id]
        d_total = len(d_students)
        d_latest = {s.id: student_latest_status[s.id] for s in d_students if s.id in student_latest_status}
        d_pres = sum(1 for v in d_latest.values() if v in ['PRESENT', 'OD'])
        d_abs = sum(1 for v in d_latest.values() if v == 'ABSENT')
        d_sessions = [s for s in sessions_today if s.department_id == d.id]
        d_completed = len({(s.department_id, s.year_id, s.section_id, s.period_number or 1) for s in d_sessions})
        d_expected = _count_expected_sessions_for_date(parsed_date, dept_id=d.id)
        department_breakdown.append({
            'department_id': d.id,
            'code': d.code,
            'name': d.name,
            'total_students': d_total,
            'present': d_pres,
            'absent': d_abs,
            'marked': len(d_latest),
            'present_pct': round((d_pres / d_total) * 100.0, 2) if d_total > 0 else 0.0,
            'absent_pct': round((d_abs / d_total) * 100.0, 2) if d_total > 0 else 0.0,
            'sessions_completed': d_completed,
            'sessions_pending': max(0, d_expected - d_completed),
        })

    # Class & section-wise breakdown
    class_groups = defaultdict(list)
    for s in students:
        class_groups[(s.department_id, s.year_id, s.section_id)].append(s)

    dept_map = {d.id: d for d in Department.query.all()}
    year_map = {y.id: y for y in Year.query.all()}
    sec_map = {sec.id: sec for sec in Section.query.all()}

    class_breakdown = []
    for (d_id, y_id, sec_id), cls_students in sorted(class_groups.items()):
        c_total = len(cls_students)
        c_latest = {s.id: student_latest_status[s.id] for s in cls_students if s.id in student_latest_status}
        c_pres = sum(1 for v in c_latest.values() if v in ['PRESENT', 'OD'])
        c_abs = sum(1 for v in c_latest.values() if v == 'ABSENT')
        c_sessions = [
            s for s in sessions_today
            if s.department_id == d_id and s.year_id == y_id and s.section_id == sec_id
        ]
        c_completed = len({s.period_number or 1 for s in c_sessions})
        c_expected = 0 if sunday_flag else len(VALID_PERIODS)
        d_obj = dept_map.get(d_id)
        y_obj = year_map.get(y_id)
        sec_obj = sec_map.get(sec_id)
        c_pres_pct = round((c_pres / c_total) * 100.0, 2) if c_total > 0 else 0.0

        # Overall class historical standing
        hist_pcts = []
        for cs in cls_students:
            ov = get_student_overall_attendance(cs.id)
            if ov['total'] > 0:
                hist_pcts.append(ov['percentage'])
        overall_class_pct = round(sum(hist_pcts) / len(hist_pcts), 2) if hist_pcts else 100.0

        class_breakdown.append({
            'department_id': d_id,
            'department_code': d_obj.code if d_obj else '',
            'year_id': y_id,
            'year_name': y_obj.year_name if y_obj else '',
            'section_id': sec_id,
            'section_name': sec_obj.section_name if sec_obj else '',
            'label': f"{d_obj.code if d_obj else ''} - {y_obj.year_name if y_obj else ''} (Sec {sec_obj.section_name if sec_obj else ''})",
            'total_students': c_total,
            'present': c_pres,
            'absent': c_abs,
            'marked': len(c_latest),
            'present_pct': c_pres_pct,
            'absent_pct': round((c_abs / c_total) * 100.0, 2) if c_total > 0 else 0.0,
            'overall_pct': overall_class_pct,
            'low_attendance': overall_class_pct < Config.ATTENDANCE_MIN_PERCENTAGE,
            'sessions_completed': c_completed,
            'sessions_pending': max(0, c_expected - c_completed),
        })

    # Subject-wise breakdown on target_date (plus overall records in scope)
    sub_query = Subject.query
    if dept_id:
        sub_query = sub_query.filter_by(department_id=int(dept_id))
    subjects = sub_query.order_by(Subject.code.asc()).all()
    subject_breakdown = []
    for sub in subjects:
        s_sessions = [s for s in sessions_today if s.subject_id == sub.id]
        s_recs = []
        for ss in s_sessions:
            s_recs.extend(records_by_session[ss.id])
        if not s_recs:
            continue
        s_tot = len(s_recs)
        s_pres = sum(1 for r in s_recs if r.status in ['PRESENT', 'OD'])
        s_abs = s_tot - s_pres
        subject_breakdown.append({
            'subject_id': sub.id,
            'code': sub.code,
            'name': sub.name,
            'sessions_count': len(s_sessions),
            'total_records': s_tot,
            'present': s_pres,
            'absent': s_abs,
            'present_pct': round((s_pres / s_tot) * 100.0, 2) if s_tot > 0 else 0.0,
            'absent_pct': round((s_abs / s_tot) * 100.0, 2) if s_tot > 0 else 0.0,
        })

    # Faculty-wise submission status
    fac_query = Faculty.query.filter_by(is_active=True)
    if dept_id:
        fac_query = fac_query.filter_by(department_id=int(dept_id))
    faculty_list = fac_query.order_by(Faculty.faculty_id_code.asc()).all()
    faculty_status = []
    for fac in faculty_list:
        f_sessions = [s for s in sessions_today if s.faculty_id == fac.id]
        f_periods = sorted({s.period_number or 1 for s in f_sessions})
        d_obj = dept_map.get(fac.department_id)
        faculty_status.append({
            'faculty_id': fac.id,
            'faculty_code': fac.faculty_id_code,
            'name': fac.name,
            'department_code': d_obj.code if d_obj else '',
            'sessions_submitted': len(f_sessions),
            'periods': f_periods,
            'status': 'Holiday' if sunday_flag else ('Submitted' if f_sessions else 'Pending')
        })

    # Absent students list on target_date
    absent_students_list = []
    for sess in sessions_today:
        sub_obj = sess.subject
        d_obj = dept_map.get(sess.department_id)
        y_obj = year_map.get(sess.year_id)
        sec_obj = sec_map.get(sess.section_id)
        for rec in records_by_session[sess.id]:
            if rec.status == 'ABSENT' and rec.student_id in student_by_id:
                st_obj = student_by_id[rec.student_id]
                absent_students_list.append({
                    'record_id': rec.id,
                    'student_id': st_obj.id,
                    'register_no': st_obj.register_no,
                    'name': st_obj.name,
                    'class_label': f"{d_obj.code if d_obj else ''} {y_obj.year_name if y_obj else ''} ({sec_obj.section_name if sec_obj else ''})",
                    'subject_code': sub_obj.code if sub_obj else '',
                    'period_number': sess.period_number or 1,
                })

    return {
        'date': parsed_date.strftime('%Y-%m-%d'),
        'date_display': parsed_date.strftime('%d-%m-%Y'),
        'day_name': parsed_date.strftime('%A'),
        'is_sunday': sunday_flag,
        'total_students': total_students,
        'present_students': present_students,
        'absent_students': absent_students,
        'marked_students': marked_students,
        'present_percentage': present_pct,
        'absent_percentage': absent_pct,
        'sessions_completed': sessions_completed,
        'sessions_pending': sessions_pending,
        'expected_sessions': expected_sessions,
        'period_breakdown': period_breakdown,
        'department_breakdown': department_breakdown,
        'class_breakdown': class_breakdown,
        'subject_breakdown': subject_breakdown,
        'faculty_submission_status': faculty_status,
        'absent_students_list': absent_students_list,
        'refreshed_at': get_college_now().strftime('%d-%m-%Y %I:%M:%S %p %Z')
    }
