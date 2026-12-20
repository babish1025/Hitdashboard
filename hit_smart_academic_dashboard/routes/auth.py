from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.auth_service import authenticate_user, change_user_password
from middleware.audit import log_action

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/')
def landing():
    """First screen: 'Who are you?' Role selection."""
    return render_template('landing.html')

@auth_bp.route('/login/<role>', methods=['GET', 'POST'])
def login(role):
    role = role.upper()
    if role not in ['ADMIN', 'HOD', 'FACULTY', 'STUDENT']:
        flash('Invalid role selected.', 'danger')
        return redirect(url_for('auth.landing'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        user, err = authenticate_user(username, password, role)
        if err:
            flash(err, 'danger')
            return render_template('login.html', role=role)

        # Establish session
        session['user_id'] = user.id
        session['username'] = user.username
        session['role'] = role
        session['must_change_password'] = user.must_change_password

        if role == 'STUDENT' and user.student_profile:
            session['student_id'] = user.student_profile.id
            session['department_id'] = user.student_profile.department_id
            session['year_id'] = user.student_profile.year_id
            session['section_id'] = user.student_profile.section_id
        elif role in ['FACULTY', 'HOD'] and user.faculty_profile:
            session['faculty_id'] = user.faculty_profile.id
            session['department_id'] = user.faculty_profile.department_id

        # Enforce password change if required
        if user.must_change_password:
            flash('Security Notice: Please update your initial password to continue.', 'warning')
            return redirect(url_for('auth.change_password'))

        # Route to appropriate portal
        if role == 'ADMIN':
            return redirect(url_for('admin.dashboard'))
        elif role == 'HOD':
            return redirect(url_for('hod.dashboard'))
        elif role == 'FACULTY':
            return redirect(url_for('faculty.dashboard'))
        elif role == 'STUDENT':
            return redirect(url_for('student.dashboard'))

    return render_template('login.html', role=role)

@auth_bp.route('/change-password', methods=['GET', 'POST'])
def change_password():
    if 'user_id' not in session:
        return redirect(url_for('auth.landing'))

    if request.method == 'POST':
        new_pass = request.form.get('new_password', '').strip()
        confirm_pass = request.form.get('confirm_password', '').strip()

        if len(new_pass) < 6:
            flash('Password must be at least 6 characters long.', 'danger')
            return render_template('change_password.html')

        if new_pass != confirm_pass:
            flash('Passwords do not match.', 'danger')
            return render_template('change_password.html')

        change_user_password(session['user_id'], new_pass)
        session['must_change_password'] = False
        flash('Password updated successfully! Welcome to your dashboard.', 'success')

        role = session.get('role')
        if role == 'ADMIN':
            return redirect(url_for('admin.dashboard'))
        elif role == 'HOD':
            return redirect(url_for('hod.dashboard'))
        elif role == 'FACULTY':
            return redirect(url_for('faculty.dashboard'))
        else:
            return redirect(url_for('student.dashboard'))

    return render_template('change_password.html')

@auth_bp.route('/logout')
def logout():
    username = session.get('username')
    log_action('LOGOUT', f"User {username} logged out")
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.landing'))
