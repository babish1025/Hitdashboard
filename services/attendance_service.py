from datetime import datetime, date
from collections import defaultdict
from database.models import db, AttendanceSession, AttendanceRecord, Student, Subject, Department, Year, Section, Faculty
from middleware.audit import log_action

def save_attendance_session(faculty_id, dept_id, year_id, section_id, subject_id, att_date, attendance_map):
    """
    Save daily attendance session and records.
    attendance_map: {student_id: 'PRESENT'|'ABSENT'|'OD'}
    """
    if isinstance(att_date, str):
        att_date = datetime.strptime(att_date, '%Y-%m-%d').date()

    # Check for existing duplicate session
    existing = AttendanceSession.query.filter_by(
        date=att_date,
        department_id=int(dept_id),
        year_id=int(year_id),
        section_id=int(section_id),
        subject_id=int(subject_id)
    ).first()

    if existing:
        return None, "An attendance session has already been recorded for this Date, Subject, and Section."

    session = AttendanceSession(
        date=att_date,
        department_id=int(dept_id),
        year_id=int(year_id),
        section_id=int(section_id),
        subject_id=int(subject_id),
        faculty_id=int(faculty_id)
    )
    db.session.add(session)
    db.session.commit()

    records = []
    for stud_id_str, status in attendance_map.items():
        rec = AttendanceRecord(
            session_id=session.id,
            student_id=int(stud_id_str),
            status=status.upper()
        )
        records.append(rec)
        
    db.session.add_all(records)
    db.session.commit()

    log_action('MARK_ATTENDANCE', f"Attendance session #{session.id} recorded for Date {att_date} (Total: {len(records)})")
    return session, None

def record_daily_attendance(date_str, dept_id, year_id, section_id, subject_id, faculty_id, records_dict):
    """Alias helper for save_attendance_session."""
    return save_attendance_session(faculty_id, dept_id, year_id, section_id, subject_id, date_str, records_dict)

def get_class_attendance_summary(dept_id=None, year_id=None, section_id=None):
    """Get attendance summary list across class roster."""
    query = Student.query.filter_by(is_deleted=False, is_discontinued=False)
    if dept_id:
        query = query.filter_by(department_id=dept_id)
    if year_id:
        query = query.filter_by(year_id=year_id)
    if section_id:
        query = query.filter_by(section_id=section_id)

    students = query.all()
    summary = []
    for st in students:
        stat = get_student_overall_attendance(st.id)
        summary.append({'student': st, 'stat': stat})
    return summary

def get_student_overall_attendance(student_id):
    """Calculate dynamic attendance percentage: Present / Total Conducted Classes * 100"""
    records = AttendanceRecord.query.filter_by(student_id=student_id).all()
    total_conducted = len(records)
    if total_conducted == 0:
        return {'total': 0, 'present': 0, 'absent': 0, 'od': 0, 'percentage': 100.0, 'status': 'NORMAL'}

    present_count = sum(1 for r in records if r.status in ['PRESENT', 'OD'])
    actual_present = sum(1 for r in records if r.status == 'PRESENT')
    od_count = sum(1 for r in records if r.status == 'OD')
    absent_count = total_conducted - present_count
    pct = round((present_count / total_conducted) * 100.0, 2)

    status_flag = 'NORMAL'
    if pct < 65.0:
        status_flag = 'CRITICAL'
    elif pct < 75.0:
        status_flag = 'WARNING'

    return {
        'total': total_conducted,
        'present': actual_present,
        'od': od_count,
        'absent': absent_count,
        'percentage': pct,
        'status': status_flag
    }

def get_student_overall_attendance_extended(student_id):
    """
    Returns full attendance payload with overall stats, monthly distribution, and recent session logs.
    """
    overall = get_student_overall_attendance(student_id)

    # Detailed join with sessions and subjects
    records = db.session.query(AttendanceRecord, AttendanceSession, Subject, Faculty)\
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
        .join(Subject, AttendanceSession.subject_id == Subject.id)\
        .join(Faculty, AttendanceSession.faculty_id == Faculty.id)\
        .filter(AttendanceRecord.student_id == student_id)\
        .order_by(AttendanceSession.date.desc()).all()

    recent_logs = []
    monthly_data = defaultdict(lambda: {'total': 0, 'present': 0, 'absent': 0, 'od': 0})

    for rec, sess, sub, fac in records:
        m_key = sess.date.strftime('%b %Y')
        monthly_data[m_key]['total'] += 1
        if rec.status == 'PRESENT':
            monthly_data[m_key]['present'] += 1
        elif rec.status == 'OD':
            monthly_data[m_key]['od'] += 1
        else:
            monthly_data[m_key]['absent'] += 1

        if len(recent_logs) < 10:
            recent_logs.append({
                'date': sess.date.strftime('%d %b %Y'),
                'subject_code': sub.code,
                'subject_name': sub.name,
                'faculty_name': fac.name,
                'status': rec.status
            })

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
        'recent_logs': recent_logs,
        'monthly_summary': monthly_summary
    }

def get_student_subject_attendance(student_id):
    """Get subject-wise attendance breakdown for a student."""
    records = db.session.query(AttendanceRecord, AttendanceSession, Subject)\
        .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
        .join(Subject, AttendanceSession.subject_id == Subject.id)\
        .filter(AttendanceRecord.student_id == student_id).all()

    subject_stats = {}
    for rec, sess, sub in records:
        if sub.id not in subject_stats:
            subject_stats[sub.id] = {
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
    for s_id, stats in subject_stats.items():
        tot = stats['total']
        prs = stats['present'] + stats['od']
        pct = round((prs / tot) * 100.0, 2) if tot > 0 else 100.0
        results.append({
            'code': stats['code'],
            'name': stats['name'],
            'total': tot,
            'present': stats['present'],
            'od': stats['od'],
            'absent': tot - prs,
            'percentage': pct,
            'warning': pct < 75.0,
            'critical': pct < 65.0
        })

    return results

def correct_attendance_record(record_id, new_status, reason):
    """Correct previous attendance record with explicit audit reason."""
    record = AttendanceRecord.query.get(record_id)
    if record:
        old_status = record.status
        record.status = new_status.upper()
        record.remarks = f"Corrected from {old_status} to {new_status}. Reason: {reason}"
        db.session.commit()
        log_action('ATTENDANCE_CORRECTED', f"Record #{record_id} changed from {old_status} to {new_status}. Reason: {reason}")
        return True
    return False
