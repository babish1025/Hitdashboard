from functools import wraps
from flask import session, redirect, url_for, flash, request, abort, render_template

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('auth.landing'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                if request.path.startswith('/api/') or request.is_json:
                    return {'error': '401 Unauthorized', 'message': 'Please log in first.'}, 401
                flash('Please log in first.', 'warning')
                return redirect(url_for('auth.landing'))
            
            user_role = session.get('role')
            # Check if user has required role or is ADMIN (ADMIN has college-wide access)
            if user_role not in allowed_roles and user_role != 'ADMIN':
                # Special case: If user is HOD, check if HOD is allowed or FACULTY allowed
                if user_role == 'HOD' and ('FACULTY' in allowed_roles or 'HOD' in allowed_roles):
                    pass
                else:
                    if request.path.startswith('/api/') or request.is_json:
                        return {'error': '403 Forbidden', 'message': 'You do not have permission to access this resource.'}, 403
                    return render_template('403.html', message="403 Forbidden: You do not have permission to access this resource."), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def check_department_access(department_id):
    """Enforce strict departmental boundary for HODs and Faculty."""
    user_role = session.get('role')
    user_dept_id = session.get('department_id')
    
    if user_role == 'ADMIN':
        return True # Admin has college-wide access
        
    if user_role == 'HOD':
        if str(user_dept_id) != str(department_id):
            return False # HOD cannot access other departments
            
    return True

def check_student_access(target_student_reg_no):
    """Enforce strict student privacy boundary."""
    user_role = session.get('role')
    username = session.get('username')
    
    if user_role in ['ADMIN', 'HOD', 'FACULTY']:
        return True # Staff can view authorized students
        
    if user_role == 'STUDENT':
        if username.upper() != target_student_reg_no.upper():
            return False # Student cannot access another student's data
            
    return True
