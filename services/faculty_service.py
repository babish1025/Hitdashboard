from datetime import datetime
from werkzeug.security import generate_password_hash
from database.models import db, User, Role, Faculty, Department
from middleware.audit import log_action

def create_faculty(data):
    """Create new faculty account with null and key safety."""
    faculty_id_code = (data.get('faculty_id_code') or data.get('faculty_id') or '').strip().upper()
    if not faculty_id_code:
        return None, "Faculty ID Code is required."

    existing = Faculty.query.filter_by(faculty_id_code=faculty_id_code).first()
    if existing:
        return None, f"Faculty with ID {faculty_id_code} already exists."

    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip()
    mobile = (data.get('mobile') or '').strip()
    dept_id = data.get('department_id')

    if not name or not email or not dept_id:
        return None, "Faculty Name, Email, and Department are required."

    is_hod = data.get('is_hod') == 'on' or data.get('is_hod') == True or data.get('is_hod') == 'true'
    role_name = 'HOD' if is_hod else 'FACULTY'
    role_obj = Role.query.filter_by(name=role_name).first()

    initial_pass = data.get('password', 'faculty123')
    user = User(
        username=faculty_id_code,
        password_hash=generate_password_hash(initial_pass),
        role_id=role_obj.id,
        must_change_password=False
    )
    db.session.add(user)
    db.session.commit()

    dob_val = None
    if data.get('dob'):
        try:
            dob_val = datetime.strptime(data['dob'], '%Y-%m-%d').date()
        except Exception:
            pass

    joining_val = None
    if data.get('joining_date'):
        try:
            joining_val = datetime.strptime(data['joining_date'], '%Y-%m-%d').date()
        except Exception:
            pass

    faculty = Faculty(
        user_id=user.id,
        faculty_id_code=faculty_id_code,
        name=name,
        photo_path=data.get('photo_path'),
        email=email,
        mobile=mobile,
        whatsapp=data.get('whatsapp', mobile),
        dob=dob_val,
        department_id=int(dept_id),
        designation=data.get('designation', 'Assistant Professor'),
        gender=data.get('gender', 'Male'),
        blood_group=data.get('blood_group', 'O+'),
        qualification=data.get('qualification', 'M.E., Ph.D.'),
        specialization=data.get('specialization', 'Computer Science'),
        experience=data.get('experience', '8 Years'),
        joining_date=joining_val,
        address=data.get('address'),
        district=data.get('district', 'Coimbatore'),
        state=data.get('state', 'Tamil Nadu'),
        pincode=data.get('pincode', '641032'),
        communication_address=data.get('communication_address'),
        is_active=True,
        is_hod=is_hod,
        is_class_advisor=data.get('is_class_advisor') == 'on' or data.get('is_class_advisor') == True or data.get('is_class_advisor') == 'true',
        advisor_year_id=int(data['advisor_year_id']) if data.get('advisor_year_id') else None,
        advisor_section_id=int(data['advisor_section_id']) if data.get('advisor_section_id') else None
    )
    db.session.add(faculty)
    db.session.commit()

    if is_hod:
        dept = Department.query.get(faculty.department_id)
        if dept:
            dept.hod_faculty_id = faculty.id
            db.session.commit()

    log_action('CREATE_FACULTY', f"Created Faculty {faculty_id_code} ({name}) - Designation: {data.get('designation')}")
    return faculty, None

def update_faculty(faculty_id, data):
    faculty = Faculty.query.get(faculty_id)
    if not faculty:
        return False, "Faculty member not found."

    faculty.name = data.get('name', faculty.name).strip()
    faculty.email = data.get('email', faculty.email).strip()
    faculty.mobile = data.get('mobile', faculty.mobile).strip()
    if data.get('whatsapp'):
        faculty.whatsapp = data.get('whatsapp').strip()
    faculty.designation = data.get('designation', faculty.designation)
    if data.get('department_id'):
        faculty.department_id = int(data.get('department_id'))
    if data.get('gender'):
        faculty.gender = data.get('gender')
    if data.get('blood_group'):
        faculty.blood_group = data.get('blood_group')
    if data.get('qualification'):
        faculty.qualification = data.get('qualification')
    if data.get('specialization'):
        faculty.specialization = data.get('specialization')
    if data.get('experience'):
        faculty.experience = data.get('experience')
    if data.get('address'):
        faculty.address = data.get('address')
    if data.get('district'):
        faculty.district = data.get('district')
    if data.get('state'):
        faculty.state = data.get('state')
    if data.get('pincode'):
        faculty.pincode = data.get('pincode')
    if data.get('communication_address'):
        faculty.communication_address = data.get('communication_address')

    if data.get('dob'):
        try:
            faculty.dob = datetime.strptime(data['dob'], '%Y-%m-%d').date()
        except Exception:
            pass

    if data.get('joining_date'):
        try:
            faculty.joining_date = datetime.strptime(data['joining_date'], '%Y-%m-%d').date()
        except Exception:
            pass

    db.session.commit()
    log_action('UPDATE_FACULTY', f"Updated Faculty {faculty.faculty_id_code} ({faculty.name})")
    return True, "Faculty details updated successfully."

def toggle_faculty(faculty_id):
    """Toggle faculty active/inactive status."""
    faculty = Faculty.query.get(faculty_id)
    if not faculty:
        return False, "Faculty member not found."

    faculty.is_active = not faculty.is_active
    if faculty.user:
        faculty.user.is_active = faculty.is_active
    db.session.commit()
    status_str = "Activated" if faculty.is_active else "Deactivated"
    log_action('TOGGLE_FACULTY', f"{status_str} Faculty {faculty.faculty_id_code}")
    return True, f"Faculty {faculty.name} {status_str} successfully."

def delete_faculty(faculty_id):
    """Safe deletion of faculty member if no crucial foreign keys exist, otherwise deactivate."""
    faculty = Faculty.query.get(faculty_id)
    if not faculty:
        return False, "Faculty member not found."

    code = faculty.faculty_id_code
    name = faculty.name
    user_id = faculty.user_id

    # If HOD of a department, clear the assignment first
    dept = Department.query.filter_by(hod_faculty_id=faculty.id).first()
    if dept:
        dept.hod_faculty_id = None

    try:
        db.session.delete(faculty)
        db.session.commit()
        if user_id:
            user = User.query.get(user_id)
            if user:
                db.session.delete(user)
                db.session.commit()
        log_action('DELETE_FACULTY', f"Deleted Faculty {code} ({name})")
        return True, f"Faculty {name} deleted successfully."
    except Exception:
        db.session.rollback()
        faculty.is_active = False
        if faculty.user:
            faculty.user.is_active = False
        db.session.commit()
        log_action('DEACTIVATE_FACULTY', f"Deactivated Faculty {code} due to existing academic records.")
        return True, f"Faculty {name} has existing academic records, so account was deactivated instead."

def get_filtered_faculty(dept_id=None, search_query=None, is_hod_only=False, is_active_only=False):
    query = Faculty.query
    if dept_id:
        query = query.filter_by(department_id=int(dept_id))
    if is_hod_only:
        query = query.filter_by(is_hod=True)
    if is_active_only:
        query = query.filter_by(is_active=True)

    if search_query:
        sq = f"%{search_query.strip()}%"
        query = query.filter((Faculty.name.like(sq)) | (Faculty.faculty_id_code.like(sq)) | (Faculty.email.like(sq)))

    return query.order_by(Faculty.name.asc()).all()

def upload_faculty_photo(faculty_id, file_path):
    faculty = Faculty.query.get(faculty_id)
    if faculty:
        faculty.photo_path = file_path
        db.session.commit()
        log_action('UPLOAD_FACULTY_PHOTO', f"Uploaded profile photo for faculty {faculty.faculty_id_code}")
        return True
    return False

def delete_faculty_photo(faculty_id):
    faculty = Faculty.query.get(faculty_id)
    if faculty:
        faculty.photo_path = None
        db.session.commit()
        log_action('DELETE_FACULTY_PHOTO', f"Deleted profile photo for faculty {faculty.faculty_id_code}")
        return True
    return False

def reset_faculty_password(faculty_id, new_pass="faculty123"):
    faculty = Faculty.query.get(faculty_id)
    if faculty and faculty.user:
        faculty.user.password_hash = generate_password_hash(new_pass)
        db.session.commit()
        log_action('RESET_FACULTY_PASSWORD', f"Reset password for faculty {faculty.faculty_id_code}")
        return True, "Password reset successfully."
    return False, "Faculty user not found."

def assign_hod(faculty_id):
    faculty = Faculty.query.get(faculty_id)
    if not faculty:
        return False, "Faculty not found."

    hod_role = Role.query.filter_by(name='HOD').first()
    faculty.is_hod = True
    if faculty.user:
        faculty.user.role_id = hod_role.id
    
    dept = Department.query.get(faculty.department_id)
    if dept:
        prev_hods = Faculty.query.filter_by(department_id=dept.id, is_hod=True).all()
        fac_role = Role.query.filter_by(name='FACULTY').first()
        for p in prev_hods:
            if p.id != faculty.id:
                p.is_hod = False
                if p.user:
                    p.user.role_id = fac_role.id
                
        dept.hod_faculty_id = faculty.id

    db.session.commit()
    log_action('ASSIGN_HOD', f"Assigned Faculty {faculty.faculty_id_code} ({faculty.name}) as HOD of {dept.code if dept else 'Department'}")
    return True, f"{faculty.name} assigned as HOD of {dept.code if dept else 'Department'}."

def revoke_hod(faculty_id):
    faculty = Faculty.query.get(faculty_id)
    if not faculty:
        return False, "Faculty not found."

    fac_role = Role.query.filter_by(name='FACULTY').first()
    faculty.is_hod = False
    if faculty.user:
        faculty.user.role_id = fac_role.id
    
    dept = Department.query.get(faculty.department_id)
    if dept and dept.hod_faculty_id == faculty.id:
        dept.hod_faculty_id = None

    db.session.commit()
    log_action('REVOKE_HOD', f"Revoked HOD status from Faculty {faculty.faculty_id_code}")
    return True, f"HOD status revoked from {faculty.name}."
