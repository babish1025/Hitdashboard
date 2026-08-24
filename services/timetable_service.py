from datetime import datetime, time
from database.models import db, Timetable, Subject, Faculty, Department, Year, Section, AttendanceRecord, AttendanceSession
from services.attendance_service import get_student_subject_attendance

STANDARD_PERIODS = [
    {'period': 1, 'start_time': '09:00 AM', 'end_time': '09:50 AM', 'is_break': False, 'label': 'Period 1'},
    {'period': 2, 'start_time': '09:50 AM', 'end_time': '10:40 AM', 'is_break': False, 'label': 'Period 2'},
    {'period': 0, 'start_time': '10:40 AM', 'end_time': '11:00 AM', 'is_break': True, 'label': 'Tea Break'},
    {'period': 3, 'start_time': '11:00 AM', 'end_time': '11:50 AM', 'is_break': False, 'label': 'Period 3'},
    {'period': 4, 'start_time': '11:50 AM', 'end_time': '12:40 PM', 'is_break': False, 'label': 'Period 4'},
    {'period': 0, 'start_time': '12:40 PM', 'end_time': '01:30 PM', 'is_break': True, 'label': 'Lunch Break'},
    {'period': 5, 'start_time': '01:30 PM', 'end_time': '02:20 PM', 'is_break': False, 'label': 'Period 5'},
    {'period': 6, 'start_time': '02:20 PM', 'end_time': '03:10 PM', 'is_break': False, 'label': 'Period 6'},
    {'period': 7, 'start_time': '03:10 PM', 'end_time': '04:00 PM', 'is_break': False, 'label': 'Period 7'},
]

def parse_time_str(t_str):
    """Convert '09:00 AM' into datetime.time object."""
    try:
        return datetime.strptime(t_str.strip(), '%I:%M %p').time()
    except Exception:
        return time(9, 0)

def get_class_timetable(dept_id, year_id, section_id):
    """Backward-compatible alias for get_class_timetable_weekly."""
    return get_class_timetable_weekly(dept_id, year_id, section_id)

def get_class_timetable_weekly(dept_id, year_id, section_id):
    """
    Get weekly timetable for Monday to Saturday.
    """
    entries = db.session.query(Timetable, Subject, Faculty)\
        .join(Subject, Timetable.subject_id == Subject.id)\
        .join(Faculty, Timetable.faculty_id == Faculty.id)\
        .filter(
            Timetable.department_id == dept_id,
            Timetable.year_id == year_id,
            Timetable.section_id == section_id
        ).order_by(Timetable.period_number.asc()).all()

    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    has_entries = len(entries) > 0

    grid = {day: [] for day in days}

    # Group entries by day
    by_day_dict = {d: {} for d in days}
    for tt, sub, fac in entries:
        if tt.day_of_week in by_day_dict:
            by_day_dict[tt.day_of_week][tt.period_number or 1] = {
                'subject_id': sub.id,
                'subject_code': sub.code,
                'subject_name': sub.name,
                'faculty_id': fac.id,
                'faculty_name': fac.name,
                'faculty_designation': fac.designation,
                'room_no': tt.room_no,
                'start_time': tt.start_time,
                'end_time': tt.end_time,
                'period_number': tt.period_number
            }

    # Fill full period matrix with standard breaks
    for day in days:
        day_schedule = []
        for p_def in STANDARD_PERIODS:
            if p_def['is_break']:
                day_schedule.append({
                    'is_break': True,
                    'label': p_def['label'],
                    'start_time': p_def['start_time'],
                    'end_time': p_def['end_time']
                })
            else:
                p_num = p_def['period']
                slot_data = by_day_dict[day].get(p_num)
                if slot_data:
                    day_schedule.append({
                        'is_break': False,
                        'period_number': p_num,
                        'label': f"Period {p_num}",
                        'subject_id': slot_data['subject_id'],
                        'subject_code': slot_data['subject_code'],
                        'subject_name': slot_data['subject_name'],
                        'faculty_name': slot_data['faculty_name'],
                        'faculty_designation': slot_data['faculty_designation'],
                        'room_no': slot_data['room_no'],
                        'start_time': slot_data['start_time'],
                        'end_time': slot_data['end_time']
                    })
                elif has_entries:
                    day_schedule.append({
                        'is_break': False,
                        'period_number': p_num,
                        'label': f"Period {p_num}",
                        'subject_id': None,
                        'subject_code': 'LAB/LIB',
                        'subject_name': 'Library / Self-Study',
                        'faculty_name': 'Advisor',
                        'faculty_designation': 'Faculty',
                        'room_no': 'Lib-1',
                        'start_time': p_def['start_time'],
                        'end_time': p_def['end_time']
                    })
        grid[day] = day_schedule

    return {
        'has_timetable': has_entries,
        'days': days,
        'grid': grid,
        'periods': STANDARD_PERIODS
    }

def get_today_schedule(dept_id, year_id, section_id):
    """
    Get today's real-time schedule highlighting current and next class.
    """
    now = datetime.now()
    today_name = now.strftime('%A')
    curr_time = now.time()

    weekly_data = get_class_timetable_weekly(dept_id, year_id, section_id)
    if not weekly_data['has_timetable'] or today_name not in weekly_data['grid']:
        return {
            'is_holiday': today_name == 'Sunday',
            'day_name': today_name,
            'has_timetable': weekly_data['has_timetable'],
            'current_class': None,
            'next_class': None,
            'timeline': []
        }

    today_slots = weekly_data['grid'][today_name]
    timeline = []
    current_class = None
    next_class = None

    for slot in today_slots:
        s_time = parse_time_str(slot['start_time'])
        e_time = parse_time_str(slot['end_time'])

        status = 'upcoming'
        if curr_time >= e_time:
            status = 'completed'
        elif s_time <= curr_time < e_time:
            status = 'ongoing'
            current_class = slot
        elif curr_time < s_time and next_class is None and not slot.get('is_break'):
            status = 'next'
            next_class = slot

        slot_copy = dict(slot)
        slot_copy['status'] = status
        timeline.append(slot_copy)

    # If no next class yet but first period is in the future
    if not current_class and not next_class:
        for slot in timeline:
            if not slot.get('is_break') and slot['status'] == 'upcoming':
                next_class = slot
                break

    return {
        'is_holiday': False,
        'day_name': today_name,
        'has_timetable': True,
        'current_class': current_class,
        'next_class': next_class,
        'timeline': timeline
    }

def get_subject_timetable_details(dept_id, year_id, section_id, subject_id, student_id=None):
    """
    Return modal information when clicking on a subject in timetable.
    """
    sub = Subject.query.get(subject_id)
    if not sub:
        return {'success': False, 'message': 'Subject not found.'}

    tt = Timetable.query.filter_by(
        department_id=dept_id,
        year_id=year_id,
        section_id=section_id,
        subject_id=subject_id
    ).first()

    fac = tt.faculty if tt else None

    # Attendance in this subject
    attendance_pct = 100.0
    total_classes = 0
    present_classes = 0
    if student_id:
        sub_attendance = get_student_subject_attendance(student_id)
        for sa in sub_attendance:
            if sa['code'] == sub.code:
                attendance_pct = sa['percentage']
                total_classes = sa['total']
                present_classes = sa['present']
                break

    return {
        'success': True,
        'subject_code': sub.code,
        'subject_name': sub.name,
        'credits': sub.credits or 3,
        'semester': sub.semester or 3,
        'faculty_name': fac.name if fac else 'Assigned Faculty',
        'faculty_designation': fac.designation if fac else 'Assistant Professor',
        'faculty_email': fac.email if fac else 'faculty@hit.edu.in',
        'faculty_mobile': fac.mobile if fac else '-',
        'room_no': tt.room_no if tt else 'C-201',
        'attendance_percentage': attendance_pct,
        'total_classes': total_classes,
        'present_classes': present_classes,
        'status': 'Good Standing' if attendance_pct >= 75.0 else 'Attendance Warning (<75%)'
    }
