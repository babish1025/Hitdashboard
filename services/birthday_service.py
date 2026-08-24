from datetime import date, timedelta
from database.models import Student, Department

def get_upcoming_birthdays(dept_id=None):
    """
    Find students with birthdays today, tomorrow, or in the next 7 days.
    """
    today = date.today()
    tomorrow = today + timedelta(days=1)

    query = Student.query.filter_by(is_deleted=False)
    if dept_id:
        query = query.filter_by(department_id=dept_id)

    students = query.all()

    today_bday = []
    tomorrow_bday = []
    upcoming_bday = []

    for s in students:
        if not s.dob:
            continue
        
        # Compare month & day
        if s.dob.month == today.month and s.dob.day == today.day:
            today_bday.append(s)
        elif s.dob.month == tomorrow.month and s.dob.day == tomorrow.day:
            tomorrow_bday.append(s)
        else:
            # Check within next 7 days
            for d_offset in range(2, 8):
                chk_d = today + timedelta(days=d_offset)
                if s.dob.month == chk_d.month and s.dob.day == chk_d.day:
                    upcoming_bday.append((s, chk_d))
                    break

    return {
        'today': today_bday,
        'tomorrow': tomorrow_bday,
        'upcoming': upcoming_bday
    }
