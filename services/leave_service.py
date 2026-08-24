from datetime import datetime, date
from database.models import db, LeaveRequest, Student
from middleware.audit import log_action

def submit_leave_request(student_id, from_date_str, to_date_str, reason, description=None):
    from_date = datetime.strptime(from_date_str, '%Y-%m-%d').date()
    to_date = datetime.strptime(to_date_str, '%Y-%m-%d').date()

    req = LeaveRequest(
        student_id=student_id,
        from_date=from_date,
        to_date=to_date,
        reason=reason,
        description=description,
        status='PENDING'
    )
    db.session.add(req)
    db.session.commit()
    log_action('SUBMIT_LEAVE', f"Student #{student_id} submitted leave request for {from_date} to {to_date}")
    return req

def process_leave_request(leave_id, status, approver_user_id, remarks=None):
    req = LeaveRequest.query.get(leave_id)
    if req:
        req.status = status.upper()
        req.approved_by_id = approver_user_id
        req.remarks = remarks
        db.session.commit()
        log_action('PROCESS_LEAVE', f"Leave #{leave_id} set to {status} by user #{approver_user_id}")
        return True
    return False
