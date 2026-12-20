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

def resolve_faculty_for_session(dept_id, year_id, section_id, subject_id):
    """Find the most appropriate faculty_id for an attendance session."""
    from database.models import Timetable, FacultySubjectAssignment
    tt = Timetable.query.filter_by(
        department_id=int(dept_id), year_id=int(year_id),
        section_id=int(section_id), subject_id=int(subject_id)
    ).first()
    if tt:
        return tt.faculty_id
    fsa = FacultySubjectAssignment.query.filter_by(
        subject_id=int(subject_id), year_id=int(year_id), section_id=int(section_id)
    ).first()
    if fsa:
        return fsa.faculty_id
    hod = Faculty.query.filter_by(department_id=int(dept_id), is_hod=True, is_active=True).first()
    if hod:
        return hod.id
    dept_fac = Faculty.query.filter_by(department_id=int(dept_id), is_active=True).first()
    if dept_fac:
        return dept_fac.id
    any_fac = Faculty.query.first()
    return any_fac.id if any_fac else None

def get_existing_attendance_session(att_date, dept_id, year_id, section_id, subject_id):
    """Check if an attendance session already exists for the given parameters."""
    if isinstance(att_date, str):
        att_date = datetime.strptime(att_date, '%Y-%m-%d').date()
    return AttendanceSession.query.filter_by(
        date=att_date,
        department_id=int(dept_id),
        year_id=int(year_id),
        section_id=int(section_id),
        subject_id=int(subject_id)
    ).first()

def save_or_update_admin_attendance(dept_id, year_id, section_id, subject_id, att_date, attendance_map, confirm_overwrite=False, faculty_id=None, edit_reason=None):
    """
    Admin daily attendance save with duplicate prevention and explicit overwrite confirmation.
    Returns (session_obj, status_code, existing_session) where status_code in ('CREATED', 'UPDATED', 'DUPLICATE_EXISTS', 'ERROR').
    """
    if isinstance(att_date, str):
        att_date = datetime.strptime(att_date, '%Y-%m-%d').date()

    if not attendance_map:
        return None, 'ERROR', "No students provided for attendance marking."

    existing = get_existing_attendance_session(att_date, dept_id, year_id, section_id, subject_id)
    if existing and not confirm_overwrite:
        return None, 'DUPLICATE_EXISTS', existing

    if existing and confirm_overwrite:
        existing_records = {r.student_id: r for r in existing.records}
        updated_cnt = 0
        for stud_id_str, status in attendance_map.items():
            sid = int(stud_id_str)
            new_stat = status.upper()
            if new_stat not in ('PRESENT', 'ABSENT', 'OD'):
                new_stat = 'PRESENT'
            if sid in existing_records:
                rec = existing_records[sid]
                if rec.status != new_stat:
                    old_st = rec.status
                    rec.status = new_stat
                    rec.remarks = f"Admin updated from {old_st} to {new_stat}" + (f" ({edit_reason})" if edit_reason else "")
                    updated_cnt += 1
            else:
                db.session.add(AttendanceRecord(session_id=existing.id, student_id=sid, status=new_stat))
                updated_cnt += 1
        db.session.commit()
        log_action(
            'ADMIN_UPDATE_ATTENDANCE',
            f"Admin updated attendance session #{existing.id} for {att_date} (Dept #{dept_id}, Yr #{year_id}, Sec #{section_id}, Sub #{subject_id}; {updated_cnt} changes)"
        )
        return existing, 'UPDATED', None

    resolved_fac_id = int(faculty_id) if faculty_id else resolve_faculty_for_session(dept_id, year_id, section_id, subject_id)
    if not resolved_fac_id:
        return None, 'ERROR', "No faculty member available in database to associate with this attendance session."

    try:
        sess = AttendanceSession(
            date=att_date,
            department_id=int(dept_id),
            year_id=int(year_id),
            section_id=int(section_id),
            subject_id=int(subject_id),
            faculty_id=resolved_fac_id
        )
        db.session.add(sess)
        db.session.flush()

        records = []
        for stud_id_str, status in attendance_map.items():
            st_upper = status.upper()
            if st_upper not in ('PRESENT', 'ABSENT', 'OD'):
                st_upper = 'PRESENT'
            records.append(AttendanceRecord(
                session_id=sess.id,
                student_id=int(stud_id_str),
                status=st_upper
            ))
        db.session.add_all(records)
        db.session.commit()

        log_action(
            'ADMIN_MARK_ATTENDANCE',
            f"Admin recorded attendance session #{sess.id} for {att_date} (Total students: {len(records)})"
        )
        return sess, 'CREATED', None
    except Exception as e:
        db.session.rollback()
        return None, 'ERROR', str(e)

def update_attendance_session_records(session_id, status_map, reason="Admin edit"):
    """Update records in an existing attendance session with audit logging."""
    sess = AttendanceSession.query.get(session_id)
    if not sess:
        return False, "Attendance session not found."

    rec_map = {r.student_id: r for r in sess.records}
    changes = 0
    for stud_id_str, new_status in status_map.items():
        sid = int(stud_id_str)
        st_upper = new_status.upper()
        if st_upper not in ('PRESENT', 'ABSENT', 'OD'):
            continue
        if sid in rec_map:
            rec = rec_map[sid]
            if rec.status != st_upper:
                old_st = rec.status
                rec.status = st_upper
                rec.remarks = f"Changed {old_st} -> {st_upper}. Reason: {reason}"
                changes += 1
    db.session.commit()
    log_action('ADMIN_EDIT_ATTENDANCE_SESSION', f"Edited session #{session_id} ({sess.date}): {changes} record(s) modified. Reason: {reason}")
    return True, f"Attendance session #{session_id} updated ({changes} change(s))."

def get_attendance_dashboard_summary(dept_id=None, year_id=None, section_id=None, target_date=None):
    """Compute real DB attendance KPIs for Admin Daily Attendance dashboard."""
    if isinstance(target_date, str):
        try:
            target_date = datetime.strptime(target_date, '%Y-%m-%d').date()
        except ValueError:
            target_date = date.today()
    elif target_date is None:
        target_date = date.today()

    stud_q = Student.query.filter_by(is_deleted=False, is_discontinued=False)
    if dept_id:
        stud_q = stud_q.filter_by(department_id=int(dept_id))
    if year_id:
        stud_q = stud_q.filter_by(year_id=int(year_id))
    if section_id:
        stud_q = stud_q.filter_by(section_id=int(section_id))
    students = stud_q.order_by(Student.register_no.asc()).all()

    low_attendance_students = []
    full_attendance_students = []
    overall_present_total = 0
    overall_conducted_total = 0

    for st in students:
        stat = get_student_overall_attendance(st.id)
        if stat['total'] > 0:
            overall_present_total += (stat['present'] + stat['od'])
            overall_conducted_total += stat['total']
            if stat['percentage'] < 75.0:
                low_attendance_students.append({'student': st, 'stat': stat})
            if stat['percentage'] == 100.0:
                full_attendance_students.append({'student': st, 'stat': stat})

    overall_pct = round((overall_present_total / overall_conducted_total) * 100.0, 2) if overall_conducted_total > 0 else 0.0

    # Target date session stats
    sess_q = AttendanceSession.query.filter_by(date=target_date)
    if dept_id:
        sess_q = sess_q.filter_by(department_id=int(dept_id))
    if year_id:
        sess_q = sess_q.filter_by(year_id=int(year_id))
    if section_id:
        sess_q = sess_q.filter_by(section_id=int(section_id))
    day_sessions = sess_q.all()

    day_present = 0
    day_absent = 0
    for ds in day_sessions:
        for r in ds.records:
            if r.status in ('PRESENT', 'OD'):
                day_present += 1
            else:
                day_absent += 1
    day_total = day_present + day_absent
    day_pct = round((day_present / day_total) * 100.0, 2) if day_total > 0 else 0.0

    return {
        'target_date': target_date,
        'total_students': len(students),
        'day_present': day_present,
        'day_absent': day_absent,
        'day_total': day_total,
        'day_percentage': day_pct,
        'day_sessions_count': len(day_sessions),
        'overall_percentage': overall_pct,
        'overall_conducted': overall_conducted_total,
        'overall_present': overall_present_total,
        'low_attendance_students': low_attendance_students,
        'full_attendance_students': full_attendance_students,
    }

def get_student_wise_attendance_report(dept_id=None, year_id=None, section_id=None):
    """Return student-wise attendance breakdown list for Admin reports."""
    stud_q = Student.query.filter_by(is_deleted=False, is_discontinued=False)
    if dept_id:
        stud_q = stud_q.filter_by(department_id=int(dept_id))
    if year_id:
        stud_q = stud_q.filter_by(year_id=int(year_id))
    if section_id:
        stud_q = stud_q.filter_by(section_id=int(section_id))

    rows = []
    for s in stud_q.order_by(Student.register_no.asc()).all():
        stat = get_student_overall_attendance(s.id)
        rows.append({
            'student': s,
            'register_no': s.register_no,
            'name': s.name,
            'department': s.department.code if s.department else '-',
            'year': s.year.year_name if s.year else '-',
            'section': s.section.section_name if s.section else '-',
            'total_classes': stat['total'],
            'present_classes': stat['present'],
            'od_classes': stat['od'],
            'absent_classes': stat['absent'],
            'percentage': stat['percentage'],
            'status': stat['status']
        })
    return rows
