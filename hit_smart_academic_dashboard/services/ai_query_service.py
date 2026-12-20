import os
import re
from datetime import datetime, date
from database.models import (
    db, User, Role, Student, Faculty, Department, Year, Section,
    AttendanceRecord, AttendanceSession, Mark, Subject, Timetable,
    LeaveRequest, Announcement, Assignment, StudentAssignment,
    FacultySubjectAssignment, AuditLog
)
from services.attendance_service import get_student_overall_attendance, get_student_subject_attendance
from services.marks_service import get_student_marks_comprehensive, get_student_semester_results
from services.timetable_service import get_class_timetable_weekly, get_today_schedule
from services.assignment_service import get_student_assignments
from services.announcement_service import get_visible_announcements

def _extract_threshold(prompt_lower, default=75.0):
    m = re.search(r'(?:below|under|<|less than)\s*(\d+(?:\.\d+)?)', prompt_lower)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return default

def _get_faculty_scope(user_dept_id, user_faculty_id=None, user_id=None):
    """Determine faculty object, assigned subject IDs, and permitted student query."""
    fac = None
    if user_faculty_id:
        fac = Faculty.query.get(user_faculty_id)
    if not fac and user_id:
        fac = Faculty.query.filter_by(user_id=user_id).first()

    dept_id = fac.department_id if fac else user_dept_id
    assigned_sub_ids = set()
    assigned_class_keys = set()

    if fac:
        for asg in FacultySubjectAssignment.query.filter_by(faculty_id=fac.id).all():
            assigned_sub_ids.add(asg.subject_id)
            assigned_class_keys.add((asg.year_id, asg.section_id))
        for tt in Timetable.query.filter_by(faculty_id=fac.id).all():
            assigned_sub_ids.add(tt.subject_id)
            assigned_class_keys.add((tt.year_id, tt.section_id))

    return fac, dept_id, assigned_sub_ids, assigned_class_keys

def _optional_gemini_polish(user_prompt, role, structured_result):
    """
    Optional Gemini API summary ONLY if GEMINI_API_KEY is configured in environment.
    Never invents numbers; only summarizes the authorized database facts already retrieved.
    """
    api_key = os.environ.get('GEMINI_API_KEY', '').strip()
    if not api_key or structured_result.get('type') == 'error':
        return structured_result
    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        fact_text = structured_result.get('text', '')
        table_preview = str(structured_result.get('table', [])[:10])
        metrics_preview = str(structured_result.get('metrics', []))
        resp = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=(
                f"You are the HIT Smart Academic Dashboard assistant for role {role}. "
                f"Rewrite the verified database answer concisely in 1-3 sentences without changing or inventing any numbers, names, or facts.\n"
                f"User Question: {user_prompt}\nVerified Answer: {fact_text}\nMetrics: {metrics_preview}\nSample Rows: {table_preview}"
            )
        )
        if resp and getattr(resp, 'text', None):
            structured_result['text'] = resp.text.strip()
            structured_result['ai_provider'] = 'gemini'
    except Exception:
        # Silently fall back to deterministic DB-backed text
        pass
    return structured_result

def process_ai_query(prompt, user_role, user_dept_id=None, user_student_id=None, user_faculty_id=None, user_id=None, history=None):
    """
    Process natural language queries with strict backend RBAC enforcement and real SQLAlchemy DB data.
    Returns dict: {'text': str, 'metrics': list, 'table': list, 'type': str, 'suggestions': list}
    """
    if not prompt or not str(prompt).strip():
        return {'text': 'Please enter a question.', 'table': [], 'metrics': [], 'type': 'error'}

    role = (user_role or '').upper().strip()
    p_lower = prompt.lower().strip()

    # Follow-up context support (resolve short follow-ups using previous turn topic)
    if history and len(p_lower.split()) <= 4 and any(k in p_lower for k in ['more', 'details', 'list', 'show them', 'who are they', 'which ones']):
        for prev in reversed(history):
            if prev.get('role') == 'user' and prev.get('prompt'):
                p_lower = f"{prev['prompt'].lower()} {p_lower}"
                break

    # =========================================================================
    # 1. STUDENT ROLE - Strictly own authorized academic data only
    # =========================================================================
    if role == 'STUDENT':
        student = Student.query.get(user_student_id)
        if not student and user_id:
            student = Student.query.filter_by(user_id=user_id).first()
        if not student:
            return {'text': "Student profile not found.", 'table': [], 'metrics': [], 'type': 'error'}

        # RBAC check: block queries asking about other students' reg nos or admin/college-wide data
        reg_mentions = re.findall(r'\b\d{2}[a-z]{2,5}\d{2,4}\b', p_lower)
        for rm in reg_mentions:
            if rm.upper() != student.register_no.upper():
                return {
                    'text': f"Access Denied: You are only authorized to view your own academic records ({student.register_no}).",
                    'table': [], 'metrics': [], 'type': 'error'
                }
        forbidden_student_terms = [
            'all students', 'other student', 'how many students', 'registered', 'faculty members',
            'hod account', 'inactive account', 'audit log', 'leave requests pending', 'college summary',
            'department-wise', 'department wise'
        ]
        if any(term in p_lower for term in forbidden_student_terms):
            return {
                'text': "Access Denied: Students can only access their own personal attendance, marks, timetable, assignments, leave status, and announcements.",
                'table': [], 'metrics': [], 'type': 'error'
            }

        # 1a. Missed / absent classes
        if any(k in p_lower for k in ['miss', 'absent', 'skipped']):
            absent_rows = db.session.query(AttendanceRecord, AttendanceSession, Subject)\
                .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
                .join(Subject, AttendanceSession.subject_id == Subject.id)\
                .filter(AttendanceRecord.student_id == student.id, AttendanceRecord.status == 'ABSENT')\
                .order_by(AttendanceSession.date.desc()).all()
            table = [{
                'Date': sess.date.strftime('%Y-%m-%d'),
                'Subject Code': sub.code,
                'Subject Name': sub.name,
                'Status': rec.status
            } for rec, sess, sub in absent_rows]
            return {
                'text': f"{student.name} ({student.register_no}), you have missed {len(table)} recorded class session(s)." if table else f"Great news {student.name}! You have 0 missed classes on record.",
                'metrics': [{'label': 'Missed Classes', 'value': str(len(table))}],
                'table': table,
                'type': 'warning' if table else 'success'
            }

        # 1b. Subject-wise attendance
        if 'subject' in p_lower and 'attendance' in p_lower:
            subs = get_student_subject_attendance(student.id)
            table = [{
                'Subject Code': s['code'],
                'Subject Name': s['name'],
                'Present': s['present'] + s['od'],
                'Total': s['total'],
                'Attendance %': f"{s['percentage']}%",
                'Status': 'Warning' if s['warning'] else 'Good'
            } for s in subs]
            return {
                'text': f"Subject-wise attendance breakdown for {student.name} ({student.register_no}):",
                'table': table,
                'metrics': [{'label': 'Subjects Tracked', 'value': str(len(table))}],
                'type': 'info'
            }

        # 1c. Overall attendance
        if 'attendance' in p_lower:
            att = get_student_overall_attendance(student.id)
            return {
                'text': f"Hello {student.name}, your overall attendance is {att['percentage']}% ({att['present']} present + {att['od']} OD out of {att['total']} conducted classes; {att['absent']} absent). Status: {att['status']}.",
                'metrics': [
                    {'label': 'Attendance %', 'value': f"{att['percentage']}%"},
                    {'label': 'Present / Total', 'value': f"{att['present'] + att['od']}/{att['total']}"},
                    {'label': 'Absent', 'value': str(att['absent'])}
                ],
                'table': [],
                'type': 'success' if att['percentage'] >= 75.0 else 'warning'
            }

        # 1d. Marks & CGPA
        if any(k in p_lower for k in ['cgpa', 'gpa', 'mark', 'grade', 'result', 'score']):
            marks_data = get_student_marks_comprehensive(student.id)
            sem_res = get_student_semester_results(student.id)
            table = [{
                'Subject': f"{m['subject_code']} - {m['subject_name']}",
                'Exam': m['exam_type'],
                'Marks': f"{m['obtained']} / {m['max']}",
                'Grade': m['grade']
            } for m in marks_data['all_marks']]
            published = [r for r in sem_res if r.get('is_available') and r.get('gpa') is not None]
            return {
                'text': f"Hello {student.name} ({student.register_no}), your recorded CGPA is {student.cgpa}. Found {len(table)} recorded assessment mark(s) and {len(published)} published semester result(s).",
                'metrics': [
                    {'label': 'CGPA', 'value': str(student.cgpa)},
                    {'label': 'Overall Marks %', 'value': f"{marks_data['overall_percentage']}%"}
                ],
                'table': table,
                'type': 'success'
            }

        # 1e. Next class / Today's schedule / Timetable
        if 'next class' in p_lower or 'today' in p_lower and ('class' in p_lower or 'schedule' in p_lower):
            sched = get_today_schedule(student.department_id, student.year_id, student.section_id)
            nxt = sched.get('next_class')
            cur = sched.get('current_class')
            if sched.get('is_holiday'):
                return {'text': f"Today ({sched['day_name']}) is a holiday. No scheduled classes.", 'table': [], 'metrics': [], 'type': 'info'}
            msg_parts = []
            if cur:
                msg_parts.append(f"Ongoing class: {cur.get('subject_code')} - {cur.get('subject_name')} ({cur.get('start_time')} - {cur.get('end_time')}, Room {cur.get('room_no')}).")
            if nxt:
                msg_parts.append(f"Your next class is {nxt.get('subject_code')} - {nxt.get('subject_name')} from {nxt.get('start_time')} to {nxt.get('end_time')} with {nxt.get('faculty_name')} in Room {nxt.get('room_no')}.")
            if not cur and not nxt:
                msg_parts.append(f"No upcoming classes remaining for today ({sched['day_name']}).")
            timeline = [{
                'Period': t.get('label'),
                'Time': f"{t.get('start_time')} - {t.get('end_time')}",
                'Subject': t.get('subject_name', t.get('label')),
                'Room': t.get('room_no', '-'),
                'Status': t.get('status', '').upper()
            } for t in sched.get('timeline', [])]
            return {'text': ' '.join(msg_parts), 'table': timeline, 'metrics': [{'label': 'Day', 'value': sched['day_name']}], 'type': 'info'}

        if 'timetable' in p_lower or 'schedule' in p_lower:
            tt = get_class_timetable_weekly(student.department_id, student.year_id, student.section_id)
            if not tt['has_timetable']:
                return {'text': "No timetable entries are configured yet for your class.", 'table': [], 'metrics': [], 'type': 'info'}
            table = []
            for day, slots in tt['grid'].items():
                for sl in slots:
                    if not sl.get('is_break'):
                        table.append({
                            'Day': day,
                            'Time': f"{sl['start_time']} - {sl['end_time']}",
                            'Subject': f"{sl.get('subject_code', '')} - {sl.get('subject_name', '')}",
                            'Room': sl.get('room_no', '-')
                        })
            return {
                'text': f"Weekly timetable for {student.department.code} {student.year.year_name} Sec {student.section.section_name} ({len(table)} period slots):",
                'table': table[:25],
                'metrics': [{'label': 'Total Slots', 'value': str(len(table))}],
                'type': 'info'
            }

        # 1f. Assignments & Deadlines
        if 'assignment' in p_lower or 'deadline' in p_lower or 'due' in p_lower:
            asgs = get_student_assignments(student.id)
            table = [{
                'Subject': f"{a['subject_code']} - {a['subject_name']}",
                'Title': a['title'],
                'Due Date': a['due_date'].strftime('%Y-%m-%d'),
                'Status': a['status'],
                'Marks': a['marks_obtained'] if a['marks_obtained'] is not None else '-'
            } for a in asgs]
            pending_cnt = sum(1 for a in asgs if a['status'] in ('PENDING', 'LATE'))
            return {
                'text': f"You have {len(asgs)} assignment(s) ({pending_cnt} pending/overdue).",
                'metrics': [{'label': 'Total Assignments', 'value': str(len(asgs))}, {'label': 'Pending', 'value': str(pending_cnt)}],
                'table': table,
                'type': 'warning' if pending_cnt > 0 else 'success'
            }

        # 1g. Leave request status
        if 'leave' in p_lower:
            leaves = LeaveRequest.query.filter_by(student_id=student.id).order_by(LeaveRequest.created_at.desc()).all()
            table = [{
                'From': l.from_date.strftime('%Y-%m-%d'),
                'To': l.to_date.strftime('%Y-%m-%d'),
                'Reason': l.reason,
                'Status': l.status,
                'Remarks': l.remarks or '-'
            } for l in leaves]
            return {
                'text': f"Found {len(table)} leave request(s) for {student.register_no}." if table else "You have not submitted any leave requests.",
                'table': table,
                'metrics': [{'label': 'Leave Requests', 'value': str(len(table))}],
                'type': 'info'
            }

        # 1h. Announcements
        if 'announcement' in p_lower or 'notice' in p_lower or 'circular' in p_lower:
            anns = get_visible_announcements('STUDENT', student.department_id, student.year_id, student.section_id, limit=10)
            table = [{
                'Title': a.title,
                'Category': a.category,
                'Priority': a.priority,
                'Date': a.created_at.strftime('%Y-%m-%d')
            } for a in anns]
            return {
                'text': f"Showing {len(table)} active announcement(s) for your class/department.",
                'table': table,
                'metrics': [{'label': 'Announcements', 'value': str(len(table))}],
                'type': 'info'
            }

        return {
            'text': (
                f"Student Assistant ({student.register_no}): Ask about your attendance %, subject-wise attendance, "
                "missed classes, marks, CGPA, timetable, next class, assignments, deadlines, leave status, or announcements."
            ),
            'table': [], 'metrics': [], 'type': 'info',
            'suggestions': [
                'What is my attendance percentage?',
                'Show my subject-wise attendance',
                'Which classes have I missed?',
                'Show my marks and CGPA',
                'What is my next class?',
                'Show my assignments and deadlines',
                'Show my leave request status',
                'Show my announcements'
            ]
        }

    # =========================================================================
    # 2. HOD ROLE - Strictly restricted to own department
    # =========================================================================
    elif role == 'HOD':
        dept = Department.query.get(user_dept_id)
        dept_name = dept.code if dept else "Your Department"

        # RBAC check against cross-department queries
        other_depts = Department.query.filter(Department.id != user_dept_id).all() if user_dept_id else []
        for od in other_depts:
            if re.search(rf'\b{re.escape(od.code.lower())}\b', p_lower):
                return {
                    'text': f"Access Restricted: As HOD of {dept_name}, you can only access data for {dept_name} department.",
                    'table': [], 'metrics': [], 'type': 'error'
                }

        if 'below' in p_lower or 'low attendance' in p_lower:
            thresh = _extract_threshold(p_lower, 75.0)
            students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False, is_discontinued=False).all()
            low_att_list = []
            for s in students:
                att = get_student_overall_attendance(s.id)
                if att['percentage'] < thresh:
                    low_att_list.append({
                        'Register No': s.register_no,
                        'Name': s.name,
                        'Year': s.year.year_name,
                        'Section': s.section.section_name,
                        'Attendance %': f"{att['percentage']}%",
                        'Status': att['status']
                    })
            return {
                'text': f"Found {len(low_att_list)} student(s) in {dept_name} department with attendance below {thresh}%.",
                'table': low_att_list,
                'type': 'warning' if low_att_list else 'success'
            }

        if 'cgpa above' in p_lower or 'top student' in p_lower or 'highest cgpa' in p_lower:
            students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False)\
                .filter(Student.cgpa >= 8.5).order_by(Student.cgpa.desc()).all()
            top_list = [{
                'Register No': s.register_no,
                'Name': s.name,
                'Year': s.year.year_name,
                'Section': s.section.section_name,
                'CGPA': s.cgpa
            } for s in students]
            return {
                'text': f"Found {len(top_list)} student(s) in {dept_name} with CGPA >= 8.5.",
                'table': top_list,
                'type': 'success'
            }

        if 'leave' in p_lower:
            leaves = LeaveRequest.query.join(Student).filter(Student.department_id == user_dept_id, LeaveRequest.status == 'PENDING').all()
            table = [{
                'Register No': l.student.register_no,
                'Name': l.student.name,
                'Dates': f"{l.from_date} to {l.to_date}",
                'Reason': l.reason
            } for l in leaves]
            return {'text': f"Found {len(table)} pending leave request(s) in {dept_name}.", 'table': table, 'type': 'info'}

        if 'summary' in p_lower or 'faculty' in p_lower or 'student' in p_lower:
            stud_cnt = Student.query.filter_by(department_id=user_dept_id, is_deleted=False, is_discontinued=False).count()
            fac_cnt = Faculty.query.filter_by(department_id=user_dept_id, is_active=True).count()
            return {
                'text': f"{dept_name} Department Summary: {stud_cnt} active student(s), {fac_cnt} active faculty member(s).",
                'metrics': [{'label': 'Students', 'value': str(stud_cnt)}, {'label': 'Faculty', 'value': str(fac_cnt)}],
                'table': [],
                'type': 'info'
            }

        return {
            'text': f"HOD Assistant ({dept_name}): Ask 'Which students are below 75% attendance?', 'Which students have CGPA above 8.5?', 'Show pending leave requests', or 'Department summary'.",
            'table': [], 'metrics': [], 'type': 'info'
        }

    # =========================================================================
    # 3. FACULTY ROLE - Strictly restricted to own department & assigned subjects
    # =========================================================================
    elif role == 'FACULTY':
        fac, dept_id, assigned_sub_ids, assigned_class_keys = _get_faculty_scope(user_dept_id, user_faculty_id, user_id)
        dept = Department.query.get(dept_id) if dept_id else None
        dept_code = dept.code if dept else 'Assigned Dept'

        # RBAC check: deny cross-department or admin-only system requests
        if dept_id:
            other_depts = Department.query.filter(Department.id != dept_id).all()
            for od in other_depts:
                if re.search(rf'\b{re.escape(od.code.lower())}\b', p_lower):
                    return {
                        'text': f"Access Restricted: You are assigned to {dept_code} and cannot query {od.code} department data.",
                        'table': [], 'metrics': [], 'type': 'error'
                    }
        admin_only_terms = ['hod account', 'inactive account', 'audit log', 'user account', 'all departments', 'college dashboard summary', 'how many faculty']
        if any(t in p_lower for t in admin_only_terms):
            return {
                'text': "Access Restricted: System-wide account, audit log, and multi-department administrative queries are restricted to Administrators.",
                'table': [], 'metrics': [], 'type': 'error'
            }

        # Scope students: if faculty has explicit class assignments, match those; otherwise their department students
        stud_q = Student.query.filter_by(is_deleted=False, is_discontinued=False)
        if dept_id:
            stud_q = stud_q.filter_by(department_id=dept_id)
        dept_students = stud_q.order_by(Student.register_no.asc()).all()
        if assigned_class_keys:
            assigned_students = [s for s in dept_students if (s.year_id, s.section_id) in assigned_class_keys]
            if not assigned_students:
                assigned_students = dept_students
        else:
            assigned_students = dept_students

        # 3a. Timetable
        if 'timetable' in p_lower or 'schedule' in p_lower:
            tt_rows = Timetable.query.filter_by(faculty_id=fac.id).order_by(Timetable.day_of_week.asc(), Timetable.period_number.asc()).all() if fac else []
            table = [{
                'Day': t.day_of_week,
                'Time': f"{t.start_time} - {t.end_time}",
                'Class': f"{t.department.code} {t.year.year_name} Sec {t.section.section_name}",
                'Subject': f"{t.subject.code} - {t.subject.name}",
                'Room': t.room_no
            } for t in tt_rows]
            return {
                'text': f"Found {len(table)} timetable slot(s) assigned to {fac.name if fac else 'you'}.",
                'table': table,
                'metrics': [{'label': 'Assigned Periods', 'value': str(len(table))}],
                'type': 'info'
            }

        # 3b. Pending assignments / submission status
        if 'assignment' in p_lower or 'submission' in p_lower:
            asg_q = Assignment.query
            if fac:
                asg_q = asg_q.filter((Assignment.faculty_id == fac.id) | (Assignment.department_id == dept_id))
            elif dept_id:
                asg_q = asg_q.filter_by(department_id=dept_id)
            asgs = asg_q.order_by(Assignment.due_date.asc()).all()
            table = []
            for a in asgs:
                total_cls = Student.query.filter_by(
                    department_id=a.department_id, year_id=a.year_id, section_id=a.section_id,
                    is_deleted=False, is_discontinued=False
                ).count()
                subm_cnt = StudentAssignment.query.filter(
                    StudentAssignment.assignment_id == a.id,
                    StudentAssignment.status.in_(['SUBMITTED', 'LATE', 'EVALUATED'])
                ).count()
                pending_cnt = max(0, total_cls - subm_cnt)
                table.append({
                    'Subject': a.subject.code if a.subject else '-',
                    'Title': a.title,
                    'Due Date': a.due_date.strftime('%Y-%m-%d'),
                    'Submitted': f"{subm_cnt}/{total_cls}",
                    'Pending': pending_cnt
                })
            return {
                'text': f"Assignment status for {len(table)} assignment(s) in your scope ({dept_code}):",
                'table': table,
                'metrics': [{'label': 'Assignments', 'value': str(len(table))}],
                'type': 'info'
            }

        # 3c. Absent students (today or recent)
        if 'absent' in p_lower:
            today_d = date.today()
            q = db.session.query(AttendanceRecord, AttendanceSession, Student, Subject)\
                .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
                .join(Student, AttendanceRecord.student_id == Student.id)\
                .join(Subject, AttendanceSession.subject_id == Subject.id)\
                .filter(AttendanceRecord.status == 'ABSENT')
            if dept_id:
                q = q.filter(AttendanceSession.department_id == dept_id)
            if assigned_sub_ids:
                q = q.filter(AttendanceSession.subject_id.in_(list(assigned_sub_ids)))

            if 'today' in p_lower:
                rows = q.filter(AttendanceSession.date == today_d).all()
                label = f"today ({today_d})"
            else:
                rows = q.filter(AttendanceSession.date == today_d).all()
                label = f"today ({today_d})"
                if not rows:
                    rows = q.order_by(AttendanceSession.date.desc()).limit(15).all()
                    label = "in recent sessions"

            table = [{
                'Date': sess.date.strftime('%Y-%m-%d'),
                'Register No': st.register_no,
                'Name': st.name,
                'Subject': sub.code,
                'Status': rec.status
            } for rec, sess, st, sub in rows]
            return {
                'text': f"Found {len(table)} absent record(s) {label} in {dept_code}.",
                'table': table,
                'metrics': [{'label': 'Absent Records', 'value': str(len(table))}],
                'type': 'warning' if table else 'success'
            }

        # 3d. Today's attendance
        if 'today' in p_lower and 'attendance' in p_lower:
            today_d = date.today()
            sess_q = AttendanceSession.query.filter_by(date=today_d)
            if dept_id:
                sess_q = sess_q.filter_by(department_id=dept_id)
            if assigned_sub_ids:
                sess_q = sess_q.filter(AttendanceSession.subject_id.in_(list(assigned_sub_ids)))
            sessions = sess_q.all()
            table = []
            tot_p, tot_a = 0, 0
            for s in sessions:
                prs = sum(1 for r in s.records if r.status in ('PRESENT', 'OD'))
                abs_c = len(s.records) - prs
                tot_p += prs
                tot_a += abs_c
                table.append({
                    'Subject': s.subject.code if s.subject else '-',
                    'Class': f"{s.year.year_name} Sec {s.section.section_name}",
                    'Present': prs,
                    'Absent': abs_c
                })
            return {
                'text': f"Today's ({today_d}) attendance in {dept_code}: {len(sessions)} session(s), {tot_p} present, {tot_a} absent.",
                'metrics': [{'label': 'Sessions Today', 'value': str(len(sessions))}, {'label': 'Present', 'value': str(tot_p)}, {'label': 'Absent', 'value': str(tot_a)}],
                'table': table,
                'type': 'info'
            }

        # 3e. Low attendance (< 75%)
        if 'below' in p_lower or 'low attendance' in p_lower:
            thresh = _extract_threshold(p_lower, 75.0)
            low_att = []
            for s in assigned_students:
                att = get_student_overall_attendance(s.id)
                if att['percentage'] < thresh:
                    low_att.append({
                        'Register No': s.register_no,
                        'Name': s.name,
                        'Class': f"{s.year.year_name} Sec {s.section.section_name}",
                        'Attendance %': f"{att['percentage']}%",
                        'Status': att['status']
                    })
            return {
                'text': f"Found {len(low_att)} student(s) in {dept_code} with attendance below {thresh}%.",
                'table': low_att,
                'type': 'warning' if low_att else 'success'
            }

        # 3f. Subject-wise attendance
        if 'subject' in p_lower and 'attendance' in p_lower:
            sub_q = Subject.query
            if assigned_sub_ids:
                sub_q = sub_q.filter(Subject.id.in_(list(assigned_sub_ids)))
            elif dept_id:
                sub_q = sub_q.filter_by(department_id=dept_id)
            table = []
            for sub in sub_q.all():
                recs = db.session.query(AttendanceRecord).join(AttendanceSession).filter(AttendanceSession.subject_id == sub.id).all()
                tot = len(recs)
                prs = sum(1 for r in recs if r.status in ('PRESENT', 'OD'))
                pct = round((prs / tot) * 100.0, 2) if tot > 0 else 0.0
                table.append({
                    'Subject Code': sub.code,
                    'Subject Name': sub.name,
                    'Total Marked': tot,
                    'Present': prs,
                    'Attendance %': f"{pct}%" if tot > 0 else 'No sessions'
                })
            return {'text': f"Subject-wise attendance summary for {dept_code}:", 'table': table, 'type': 'info'}

        # 3g. Student-wise attendance
        if 'student-wise' in p_lower or 'student wise' in p_lower or 'attendance' in p_lower:
            table = []
            for s in assigned_students:
                att = get_student_overall_attendance(s.id)
                table.append({
                    'Register No': s.register_no,
                    'Name': s.name,
                    'Present / Total': f"{att['present'] + att['od']}/{att['total']}",
                    'Attendance %': f"{att['percentage']}%",
                    'Status': att['status']
                })
            return {'text': f"Student-wise attendance for {len(table)} student(s) in {dept_code}:", 'table': table, 'type': 'info'}

        # 3h. Academic performance / marks / CGPA
        if any(k in p_lower for k in ['performance', 'cgpa', 'mark', 'academic']):
            table = [{
                'Register No': s.register_no,
                'Name': s.name,
                'Class': f"{s.year.year_name} Sec {s.section.section_name}",
                'CGPA': round(s.cgpa or 0.0, 2)
            } for s in sorted(assigned_students, key=lambda x: x.cgpa or 0.0, reverse=True)]
            avg_cgpa = round(sum(s.cgpa or 0.0 for s in assigned_students) / len(assigned_students), 2) if assigned_students else 0.0
            return {
                'text': f"Academic performance for {len(table)} student(s) in {dept_code} (Average CGPA: {avg_cgpa}).",
                'metrics': [{'label': 'Students', 'value': str(len(table))}, {'label': 'Avg CGPA', 'value': str(avg_cgpa)}],
                'table': table,
                'type': 'success'
            }

        # 3i. Assigned students list
        if 'student' in p_lower:
            table = [{
                'Register No': s.register_no,
                'Name': s.name,
                'Year': s.year.year_name,
                'Section': s.section.section_name,
                'CGPA': round(s.cgpa or 0.0, 2)
            } for s in assigned_students]
            return {
                'text': f"Showing {len(table)} assigned student(s) in {dept_code}.",
                'metrics': [{'label': 'Assigned Students', 'value': str(len(table))}],
                'table': table,
                'type': 'info'
            }

        return {
            'text': f"Faculty Assistant ({dept_code}): Ask about your assigned students, today's attendance, absent students, below 75% attendance, subject-wise/student-wise attendance, your timetable, pending assignments, or student performance.",
            'table': [], 'metrics': [], 'type': 'info',
            'suggestions': [
                'Show my assigned students',
                'Show today\'s attendance',
                'Which students have attendance below 75%?',
                'Show student-wise attendance',
                'Show subject-wise attendance',
                'Show my timetable',
                'Show my pending assignments',
                'Show student academic performance'
            ]
        }

    # =========================================================================
    # 4. ADMIN ROLE - College-wide authorized DB analytics
    # =========================================================================
    elif role == 'ADMIN':
        active_students = Student.query.filter_by(is_deleted=False, is_discontinued=False).all()
        total_students_all = Student.query.filter_by(is_deleted=False).count()
        today_d = date.today()

        # 4a. Complete college dashboard summary
        if 'college' in p_lower and 'summary' in p_lower or 'complete' in p_lower and 'summary' in p_lower:
            total_fac = Faculty.query.filter_by(is_active=True).count()
            total_hod = Faculty.query.filter_by(is_hod=True, is_active=True).count()
            active_acc = User.query.filter_by(is_active=True).count()
            inact_acc = User.query.filter_by(is_active=False).count()
            all_recs = AttendanceRecord.query.all()
            tot_c = len(all_recs)
            prs_c = sum(1 for r in all_recs if r.status in ('PRESENT', 'OD'))
            overall_pct = round((prs_c / tot_c) * 100.0, 2) if tot_c > 0 else 0.0
            pending_leaves = LeaveRequest.query.filter_by(status='PENDING').count()
            return {
                'text': (
                    f"HIT College Summary: {len(active_students)} active students ({total_students_all} total), "
                    f"{total_fac} active faculty, {total_hod} active HOD(s), {active_acc} active / {inact_acc} inactive accounts, "
                    f"overall attendance {overall_pct}%, and {pending_leaves} pending leave request(s)."
                ),
                'metrics': [
                    {'label': 'Active Students', 'value': str(len(active_students))},
                    {'label': 'Active Faculty', 'value': str(total_fac)},
                    {'label': 'Active HODs', 'value': str(total_hod)},
                    {'label': 'Overall Att %', 'value': f"{overall_pct}%"},
                    {'label': 'Pending Leaves', 'value': str(pending_leaves)}
                ],
                'table': [],
                'type': 'success'
            }

        # 4b. Department-wise student counts
        if 'department' in p_lower and ('count' in p_lower or 'student' in p_lower or 'wise' in p_lower):
            table = []
            for d in Department.query.filter_by(is_active=True).order_by(Department.code.asc()).all():
                cnt = Student.query.filter_by(department_id=d.id, is_deleted=False, is_discontinued=False).count()
                if cnt > 0:
                    table.append({'Department Code': d.code, 'Department Name': d.name, 'Active Students': cnt})
            return {
                'text': f"Department-wise active student counts across {len(table)} active department(s) with enrolled students:",
                'table': table,
                'metrics': [{'label': 'Total Active Students', 'value': str(len(active_students))}],
                'type': 'info'
            }

        # 4c. Year-wise student counts
        if 'year' in p_lower and ('count' in p_lower or 'student' in p_lower or 'wise' in p_lower):
            table = []
            for y in Year.query.order_by(Year.year_number.asc()).all():
                cnt = Student.query.filter_by(year_id=y.id, is_deleted=False, is_discontinued=False).count()
                table.append({'Year': y.year_name, 'Active Students': cnt})
            return {'text': "Year-wise active student counts:", 'table': table, 'type': 'info'}

        # 4d. HOD accounts
        if 'hod' in p_lower:
            hods = Faculty.query.filter_by(is_hod=True).all()
            table = [{
                'ID': h.faculty_id_code,
                'Name': h.name,
                'Department': h.department.code if h.department else '-',
                'Email': h.email,
                'Status': 'Active' if h.is_active else 'Inactive'
            } for h in hods]
            return {
                'text': f"There are {len(hods)} HOD account(s) in the system.",
                'metrics': [{'label': 'Total HODs', 'value': str(len(hods))}],
                'table': table,
                'type': 'info'
            }

        # 4e. Faculty count / active faculty
        if 'faculty' in p_lower:
            active_fac = Faculty.query.filter_by(is_active=True).all()
            total_fac = Faculty.query.count()
            table = [{
                'ID': f.faculty_id_code,
                'Name': f.name,
                'Department': f.department.code if f.department else '-',
                'Designation': f.designation,
                'Role': 'HOD' if f.is_hod else 'FACULTY'
            } for f in active_fac]
            return {
                'text': f"There are {len(active_fac)} active faculty member(s) (out of {total_fac} total faculty records).",
                'metrics': [{'label': 'Active Faculty', 'value': str(len(active_fac))}, {'label': 'Total Faculty', 'value': str(total_fac)}],
                'table': table,
                'type': 'info'
            }

        # 4f. Inactive accounts
        if 'inactive' in p_lower:
            inact_users = User.query.filter_by(is_active=False).all()
            table = [{
                'Username': u.username,
                'Role': u.role.name if u.role else '-',
                'Name': u.faculty_profile.name if u.faculty_profile else (u.student_profile.name if u.student_profile else 'Admin'),
                'Status': 'Inactive'
            } for u in inact_users]
            return {
                'text': f"Found {len(table)} inactive user account(s).",
                'metrics': [{'label': 'Inactive Accounts', 'value': str(len(table))}],
                'table': table,
                'type': 'warning' if table else 'success'
            }

        # 4g. Recent account activities / audit logs
        if any(k in p_lower for k in ['activity', 'activities', 'audit', 'recent action', 'log']):
            logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(15).all()
            table = [{
                'Time': l.timestamp.strftime('%Y-%m-%d %H:%M'),
                'User': l.username or 'SYSTEM',
                'Role': l.role or '-',
                'Action': l.action,
                'Details': (l.details or '')[:90]
            } for l in logs]
            return {'text': f"Showing {len(table)} most recent system & account activities:", 'table': table, 'type': 'info'}

        # 4h. Pending leave requests
        if 'leave' in p_lower:
            leaves = LeaveRequest.query.filter_by(status='PENDING').order_by(LeaveRequest.created_at.desc()).all()
            table = [{
                'Register No': l.student.register_no,
                'Name': l.student.name,
                'Dept': l.student.department.code if l.student.department else '-',
                'Dates': f"{l.from_date} to {l.to_date}",
                'Reason': l.reason
            } for l in leaves]
            return {
                'text': f"There are {len(table)} pending student leave request(s).",
                'metrics': [{'label': 'Pending Leaves', 'value': str(len(table))}],
                'table': table,
                'type': 'warning' if table else 'success'
            }

        # 4i. Recent announcements
        if 'announcement' in p_lower or 'notice' in p_lower:
            anns = Announcement.query.order_by(Announcement.created_at.desc()).limit(10).all()
            table = [{
                'Title': a.title,
                'Category': a.category,
                'Priority': a.priority,
                'Status': getattr(a, 'status', 'PUBLISHED') or 'PUBLISHED',
                'Date': a.created_at.strftime('%Y-%m-%d')
            } for a in anns]
            return {'text': f"Showing {len(table)} recent announcement(s):", 'table': table, 'type': 'info'}

        # 4j. Absent students today
        if 'absent' in p_lower:
            today_rows = db.session.query(AttendanceRecord, AttendanceSession, Student, Subject)\
                .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
                .join(Student, AttendanceRecord.student_id == Student.id)\
                .join(Subject, AttendanceSession.subject_id == Subject.id)\
                .filter(AttendanceRecord.status == 'ABSENT', AttendanceSession.date == today_d).all()
            if today_rows:
                table = [{
                    'Date': sess.date.strftime('%Y-%m-%d'),
                    'Register No': st.register_no,
                    'Name': st.name,
                    'Dept': st.department.code if st.department else '-',
                    'Subject': sub.code
                } for rec, sess, st, sub in today_rows]
                return {
                    'text': f"{len(table)} student absence record(s) recorded today ({today_d}).",
                    'metrics': [{'label': 'Absent Today', 'value': str(len(table))}],
                    'table': table,
                    'type': 'warning'
                }
            # Honest reporting: 0 today, check if any sessions happened today
            today_sess_cnt = AttendanceSession.query.filter_by(date=today_d).count()
            return {
                'text': f"0 students are marked absent today ({today_d}). ({today_sess_cnt} attendance session(s) recorded today.)",
                'metrics': [{'label': 'Absent Today', 'value': '0'}, {'label': 'Sessions Today', 'value': str(today_sess_cnt)}],
                'table': [],
                'type': 'info'
            }

        # 4k. Today's attendance summary
        if 'today' in p_lower and 'attendance' in p_lower:
            sessions = AttendanceSession.query.filter_by(date=today_d).all()
            prs = sum(1 for s in sessions for r in s.records if r.status in ('PRESENT', 'OD'))
            tot = sum(len(s.records) for s in sessions)
            abs_c = tot - prs
            pct = round((prs / tot) * 100.0, 2) if tot > 0 else 0.0
            table = [{
                'Class': f"{s.department.code} {s.year.year_name} Sec {s.section.section_name}",
                'Subject': s.subject.code if s.subject else '-',
                'Present': sum(1 for r in s.records if r.status in ('PRESENT', 'OD')),
                'Absent': sum(1 for r in s.records if r.status == 'ABSENT')
            } for s in sessions]
            return {
                'text': f"Today's ({today_d}) attendance summary: {len(sessions)} session(s), {prs} present, {abs_c} absent ({pct}%)." if sessions else f"No attendance sessions have been recorded yet for today ({today_d}).",
                'metrics': [{'label': 'Sessions Today', 'value': str(len(sessions))}, {'label': 'Present', 'value': str(prs)}, {'label': 'Absent', 'value': str(abs_c)}],
                'table': table,
                'type': 'info'
            }

        # 4l. Low attendance students
        if 'low attendance' in p_lower or 'below' in p_lower:
            thresh = _extract_threshold(p_lower, 75.0)
            low_list = []
            for s in active_students:
                att = get_student_overall_attendance(s.id)
                if att['percentage'] < thresh:
                    low_list.append({
                        'Register No': s.register_no,
                        'Name': s.name,
                        'Department': s.department.code if s.department else '-',
                        'Year': s.year.year_name if s.year else '-',
                        'Attendance %': f"{att['percentage']}%"
                    })
            return {
                'text': f"Found {len(low_list)} student(s) with attendance below {thresh}%.",
                'metrics': [{'label': 'Low Attendance Students', 'value': str(len(low_list))}],
                'table': low_list,
                'type': 'warning' if low_list else 'success'
            }

        # 4m. Overall attendance percentage
        if 'overall' in p_lower and 'attendance' in p_lower or 'attendance percentage' in p_lower:
            all_recs = AttendanceRecord.query.all()
            tot = len(all_recs)
            prs = sum(1 for r in all_recs if r.status in ('PRESENT', 'OD'))
            pct = round((prs / tot) * 100.0, 2) if tot > 0 else 0.0
            return {
                'text': f"Overall college attendance percentage is {pct}% ({prs} present/OD out of {tot} total conducted student-class records).",
                'metrics': [{'label': 'Overall Attendance %', 'value': f"{pct}%"}, {'label': 'Total Records', 'value': str(tot)}],
                'table': [],
                'type': 'success' if pct >= 75.0 else 'warning'
            }

        # 4n. How many students are registered
        if 'student' in p_lower and ('how many' in p_lower or 'registered' in p_lower or 'total' in p_lower or 'count' in p_lower):
            discont = Student.query.filter_by(is_deleted=False, is_discontinued=True).count()
            return {
                'text': f"There are {total_students_all} registered student(s) ({len(active_students)} active enrolled, {discont} discontinued).",
                'metrics': [
                    {'label': 'Total Registered', 'value': str(total_students_all)},
                    {'label': 'Active Enrolled', 'value': str(len(active_students))},
                    {'label': 'Discontinued', 'value': str(discont)}
                ],
                'table': [],
                'type': 'info'
            }

        return {
            'text': (
                "Admin AI Assistant: Ask about registered students, active faculty, HOD accounts, department/year counts, "
                "low attendance, overall attendance %, today's attendance, absent students today, inactive accounts, "
                "recent activities, pending leave requests, recent announcements, or a complete college summary."
            ),
            'table': [], 'metrics': [], 'type': 'info',
            'suggestions': [
                'How many students are registered?',
                'Show department-wise student counts',
                'Which students have low attendance?',
                'What is the overall attendance percentage?',
                'Show today\'s attendance summary',
                'Show recent account activities',
                'Give me a complete college dashboard summary'
            ]
        }

    return {'text': 'Unsupported user role.', 'table': [], 'metrics': [], 'type': 'error'}
