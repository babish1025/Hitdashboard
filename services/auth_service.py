from datetime import datetime
from werkzeug.security import check_password_hash, generate_password_hash
from database.models import db, User, Faculty, Student
from middleware.audit import log_action

def authenticate_user(username, password, selected_role):
    """Authenticate user with username/Register No/Faculty ID and password."""
    user = User.query.filter_by(username=username.strip()).first()
    if not user:
        log_action('FAILED_LOGIN', f"User {username} not found for role {selected_role}")
        return None, "Invalid credentials."

    if not user.is_active:
        log_action('FAILED_LOGIN', f"User {username} account deactivated")
        return None, "Account has been deactivated. Please contact Admin."

    if not check_password_hash(user.password_hash, password):
        log_action('FAILED_LOGIN', f"Invalid password attempt for {username}")
        return None, "Invalid credentials."

    user_role_name = user.role.name
    
    # Allow HODs to log in as FACULTY or HOD
    if selected_role == 'HOD':
        # Must be a Faculty account with is_hod == True
        fac = Faculty.query.filter_by(user_id=user.id).first()
        if not fac or not fac.is_hod:
            log_action('UNAUTHORIZED_HOD_LOGIN', f"User {username} attempted HOD login without HOD privilege")
            return None, "Access Denied: Account does not have HOD privileges."
    elif selected_role == 'FACULTY':
        if user_role_name not in ['FACULTY', 'HOD']:
            return None, f"Access Denied: User is not registered as Faculty."
    elif selected_role != user_role_name and user_role_name != 'ADMIN':
        return None, f"Access Denied: Selected role '{selected_role}' does not match account role."

    # Record login timestamp
    user.last_login = datetime.utcnow()
    db.session.commit()
    
    log_action('LOGIN_SUCCESS', f"User {username} logged in successfully as {selected_role}")
    return user, None

def change_user_password(user_id, new_password):
    """Update user password and clear must_change_password flag."""
    user = User.query.get(user_id)
    if user:
        user.password_hash = generate_password_hash(new_password)
        user.must_change_password = False
        db.session.commit()
        log_action('PASSWORD_CHANGED', f"User {user.username} updated password")
        return True
    return False
