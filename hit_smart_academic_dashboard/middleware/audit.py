from flask import session, request, has_request_context
from database.models import db, AuditLog

def log_action(action, details=None):
    """Log user action to audit_logs table safely in both web request and test contexts."""
    try:
        if has_request_context():
            user_id = session.get('user_id')
            username = session.get('username', 'ANONYMOUS')
            role = session.get('role', 'GUEST')
            ip_addr = request.remote_addr or '127.0.0.1'
        else:
            user_id = None
            username = 'SYSTEM_TEST'
            role = 'SYSTEM'
            ip_addr = '127.0.0.1'

        log_entry = AuditLog(
            user_id=user_id,
            username=username,
            role=role,
            action=action,
            details=details,
            ip_address=ip_addr
        )
        db.session.add(log_entry)
        db.session.commit()
    except Exception as e:
        print(f"[Audit Log Warning] Could not record audit log entry: {e}")
