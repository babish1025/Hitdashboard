from datetime import datetime
from sqlalchemy import or_
from database.models import Announcement

def get_visible_announcements(role, department_id=None, year_id=None, section_id=None, limit=15):
    """
    Return published, non-expired announcements visible to the given user role and scope.
    """
    now = datetime.utcnow()
    role_upper = (role or 'STUDENT').upper()

    query = Announcement.query.filter(
        or_(
            Announcement.status == 'PUBLISHED',
            Announcement.status == None,
            (Announcement.status == 'SCHEDULED') & (Announcement.publish_date <= now)
        ),
        or_(Announcement.expiry_date == None, Announcement.expiry_date >= now)
    )

    if role_upper == 'ADMIN':
        pass
    elif role_upper == 'HOD':
        query = query.filter(
            or_(Announcement.target_role == None, Announcement.target_role.in_(['ALL', 'HOD', 'STAFF', 'FACULTY_AND_HOD']))
        )
        if department_id:
            query = query.filter(or_(Announcement.department_id == None, Announcement.department_id == int(department_id)))
    elif role_upper == 'FACULTY':
        query = query.filter(
            or_(Announcement.target_role == None, Announcement.target_role.in_(['ALL', 'FACULTY', 'STAFF', 'FACULTY_AND_HOD']))
        )
        if department_id:
            query = query.filter(or_(Announcement.department_id == None, Announcement.department_id == int(department_id)))
    else:  # STUDENT
        query = query.filter(
            or_(Announcement.target_role == None, Announcement.target_role.in_(['ALL', 'STUDENT']))
        )
        if department_id:
            query = query.filter(or_(Announcement.department_id == None, Announcement.department_id == int(department_id)))
        if year_id:
            query = query.filter(or_(Announcement.year_id == None, Announcement.year_id == int(year_id)))
        if section_id:
            query = query.filter(or_(Announcement.section_id == None, Announcement.section_id == int(section_id)))

    return query.order_by(Announcement.created_at.desc()).limit(limit).all()
