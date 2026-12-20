import os
import re
import time
from datetime import datetime, date
from flask import current_app
from werkzeug.security import generate_password_hash
from sqlalchemy import func
from database.models import db, User, Role, Faculty, Department, Subject, FacultySubjectAssignment, Year, Section
from services.auth_service import generate_secure_password
from middleware.audit import log_action

def create_faculty(data):
    """Create new faculty or HOD account with duplicate checks and secure hashing."""
    faculty_id_code = (data.get('faculty_id_code') or data.get('faculty_id') or '').strip().upper()
    if not faculty_id_code:
        return None, "Faculty / Employee ID Code is required."

    existing = Faculty.query.filter(func.upper(Faculty.faculty_id_code) == faculty_id_code).first()
    if existing:
        return None, f"Faculty / Employee ID {faculty_id_code} already exists."

    existing_user = User.query.filter(func.upper(User.username) == faculty_id_code).first()
    if existing_user:
        return None, f"Username {faculty_id_code} is already registered."

    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip()
    mobile = (data.get('mobile') or '').strip()
    dept_id = data.get('department_id')

    if not name or not email or not dept_id:
        return None, "Name, Email, and Department are required."

    is_hod = data.get('is_hod') in ('on', True, 'true', '1', 1)
    role_name = 'HOD' if is_hod else 'FACULTY'
    role_obj = Role.query.filter_by(name=role_name).first()
    if not role_obj:
        return None, f"{role_name} role is not configured in database."

    generate_pwd = data.get('generate_password') in ('on', True, 'true', '1', 1)
    custom_pass = (data.get('password') or '').strip()
    if custom_pass:
        if len(custom_pass) < 6:
            return None, "Password must be at least 6 characters long."
        initial_pass = custom_pass
        must_change = data.get('must_change_password') in ('on', True, 'true', '1', 1)
    elif generate_pwd:
        initial_pass = generate_secure_password(10)
        must_change = True
    else:
        initial_pass = 'faculty123'
        must_change = False

    try:
        user = User(
            username=faculty_id_code,
            password_hash=generate_password_hash(initial_pass),
            role_id=role_obj.id,
            must_change_password=must_change
        )
        db.session.add(user)
        db.session.flush()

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
            designation=data.get('designation') or ('Professor & HOD' if is_hod else 'Assistant Professor'),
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
            is_class_advisor=data.get('is_class_advisor') in ('on', True, 'true', '1', 1),
            advisor_year_id=int(data['advisor_year_id']) if data.get('advisor_year_id') else None,
            advisor_section_id=int(data['advisor_section_id']) if data.get('advisor_section_id') else None
        )
        db.session.add(faculty)
        db.session.flush()

        if is_hod:
            dept = Department.query.get(faculty.department_id)
            if dept:
                fac_role = Role.query.filter_by(name='FACULTY').first()
                prev_hods = Faculty.query.filter_by(department_id=dept.id, is_hod=True).all()
                for p in prev_hods:
                    if p.id != faculty.id:
                        p.is_hod = False
                        if p.user and fac_role:
                            p.user.role_id = fac_role.id
                dept.hod_faculty_id = faculty.id

        # Optional subject assignments if supplied (comma-separated or single subject_id)
        subj_id = data.get('subject_id')
        if subj_id:
            subj = Subject.query.get(int(subj_id))
            if subj:
                yr_id = int(data['subject_year_id']) if data.get('subject_year_id') else subj.year_id
                sec_id = int(data['subject_section_id']) if data.get('subject_section_id') else (Section.query.first().id if Section.query.first() else 1)
                db.session.add(FacultySubjectAssignment(
                    faculty_id=faculty.id,
                    subject_id=subj.id,
                    year_id=yr_id,
                    section_id=sec_id
                ))

        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return None, f"Failed to create account: {str(e)}"

    # Transient attribute only for immediate one-time UI display (never persisted/logged)
    faculty._generated_temp_password = initial_pass if (generate_pwd or custom_pass) else None

    action_code = 'CREATE_HOD' if is_hod else 'CREATE_FACULTY'
    log_action(action_code, f"Created {'HOD' if is_hod else 'Faculty'} {faculty_id_code} ({name}) in Dept #{dept_id}")
    return faculty, None

def update_faculty(faculty_id, data, photo_file=None):
    """
    Comprehensive update of faculty record across Personal, Professional,
    Contact & Communication details, and Profile Photo.
    Runs inside a single database transaction with server-side validation.
    """
    faculty = Faculty.query.get(faculty_id)
    if not faculty:
        return False, "Faculty member not found."

    try:
        # 1. Personal Details Validation & Update
        if 'name' in data:
            name_val = data['name'].strip()
            if not name_val:
                return False, "Faculty Full Name is required."
            faculty.name = name_val

        # Faculty ID is read-only: do not permit changing faculty_id_code

        if 'email' in data:
            email_val = data['email'].strip()
            if not email_val:
                return False, "Email address is required."
            if not re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', email_val):
                return False, "Please enter a valid email address."
            faculty.email = email_val

        if 'mobile' in data:
            mob_val = data['mobile'].strip()
            if not mob_val:
                return False, "Mobile number is required."
            clean_mob = re.sub(r'\D', '', mob_val)
            if len(clean_mob) < 10:
                return False, "Please enter a valid 10-digit mobile number."
            faculty.mobile = mob_val

        if 'whatsapp' in data:
            wa_val = data['whatsapp'].strip()
            if wa_val:
                clean_wa = re.sub(r'\D', '', wa_val)
                if len(clean_wa) < 10:
                    return False, "Please enter a valid WhatsApp / Personal number."
                faculty.whatsapp = wa_val
            else:
                faculty.whatsapp = faculty.mobile

        if 'gender' in data:
            g_val = data['gender'].strip()
            if g_val:
                faculty.gender = g_val

        if 'blood_group' in data:
            bg_val = data['blood_group'].strip()
            if bg_val:
                faculty.blood_group = bg_val

        if 'dob' in data and data['dob'].strip():
            dob_str = data['dob'].strip()
            parsed_dob = None
            for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
                try:
                    parsed_dob = datetime.strptime(dob_str, fmt).date()
                    break
                except ValueError:
                    pass
            if parsed_dob:
                if parsed_dob > date.today():
                    return False, "Date of Birth must be a valid past date."
                faculty.dob = parsed_dob

        # 2. Professional Details Validation & Update
        if 'department_id' in data and str(data['department_id']).strip():
            dept_id = int(data['department_id'])
            dept = Department.query.get(dept_id)
            if not dept:
                return False, "Selected department does not exist."
            faculty.department_id = dept_id

        if 'designation' in data and data['designation'].strip():
            faculty.designation = data['designation'].strip()

        if 'qualification' in data:
            faculty.qualification = data['qualification'].strip() or 'M.E., Ph.D.'

        if 'specialization' in data:
            faculty.specialization = data['specialization'].strip() or 'Computer Science'

        if 'experience' in data:
            faculty.experience = data['experience'].strip() or '8 Years'

        if 'joining_date' in data and data['joining_date'].strip():
            jd_str = data['joining_date'].strip()
            parsed_jd = None
            for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
                try:
                    parsed_jd = datetime.strptime(jd_str, fmt).date()
                    break
                except ValueError:
                    pass
            if parsed_jd:
                faculty.joining_date = parsed_jd

        if 'is_active' in data:
            st_val = str(data['is_active']).strip().lower()
            is_act = st_val in ('1', 'true', 'active', 'on')
            faculty.is_active = is_act
            if faculty.user:
                faculty.user.is_active = is_act

        # 3. Contact & Communication Details
        if 'district' in data:
            faculty.district = data['district'].strip() or 'Coimbatore'

        if 'state' in data:
            faculty.state = data['state'].strip() or 'Tamil Nadu'

        if 'pincode' in data:
            pin_val = data['pincode'].strip()
            if pin_val:
                if not (pin_val.isdigit() and len(pin_val) == 6):
                    return False, "PIN code must be exactly 6 digits."
                faculty.pincode = pin_val

        if 'communication_address' in data:
            comm_addr = data['communication_address'].strip()
            faculty.communication_address = comm_addr or None
            faculty.address = comm_addr or None
        elif 'address' in data:
            addr = data['address'].strip()
            faculty.address = addr or None
            faculty.communication_address = addr or None

        # 4. Profile Photo Handling
        if data.get('remove_photo') in ('1', 'true', 'True', True):
            if faculty.photo_path:
                old_file = os.path.join(current_app.static_folder, faculty.photo_path)
                faculty.photo_path = None
                if os.path.exists(old_file):
                    try:
                        os.remove(old_file)
                    except OSError:
                        pass
        elif photo_file and hasattr(photo_file, 'filename') and photo_file.filename != '':
            ext = os.path.splitext(photo_file.filename)[1].lower()
            if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                photo_file.seek(0, 2)
                fsize = photo_file.tell()
                photo_file.seek(0)
                if fsize > 5 * 1024 * 1024:
                    return False, "Profile photo exceeds 5 MB limit. Please choose a smaller image."

                upload_dir = os.path.join(current_app.static_folder, 'uploads', 'profiles')
                os.makedirs(upload_dir, exist_ok=True)
                safe_code = faculty.faculty_id_code.replace('/', '_').replace('\\', '_').upper()
                filename = f"faculty_{safe_code}_{int(time.time())}{ext}"
                target_path = os.path.join(upload_dir, filename)
                photo_file.save(target_path)

                old_path = faculty.photo_path
                faculty.photo_path = f"uploads/profiles/{filename}"

                if old_path:
                    old_abs = os.path.join(current_app.static_folder, old_path)
                    if os.path.exists(old_abs) and old_abs != target_path:
                        try:
                            os.remove(old_abs)
                        except OSError:
                            pass
            else:
                return False, "Invalid image format. Allowed formats: JPG, JPEG, PNG, WEBP."

        db.session.commit()
        log_action('UPDATE_FACULTY', f"Updated Faculty {faculty.faculty_id_code} ({faculty.name})")
        return True, "Faculty details updated successfully."
    except Exception as e:
        db.session.rollback()
        return False, f"Failed to update faculty details: {str(e)}"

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

def reset_faculty_password_secure(faculty_id, custom_pass=None, must_change=True):
    """Reset faculty or HOD password with optional auto-generated secure credential."""
    faculty = Faculty.query.get(faculty_id)
    if not faculty or not faculty.user:
        return False, "Account user not found.", None

    temp_pass = custom_pass.strip() if (custom_pass and custom_pass.strip()) else generate_secure_password(10)
    if len(temp_pass) < 6:
        return False, "Password must be at least 6 characters long.", None

    faculty.user.password_hash = generate_password_hash(temp_pass)
    faculty.user.must_change_password = bool(must_change)
    db.session.commit()
    action_name = 'RESET_HOD_PASSWORD' if faculty.is_hod else 'RESET_FACULTY_PASSWORD'
    log_action(action_name, f"Reset password for {faculty.faculty_id_code} ({faculty.name})")
    return True, f"Password reset successfully for {faculty.name}.", temp_pass

def assign_faculty_subject(faculty_id, subject_id, year_id, section_id):
    """Assign a subject/class to a faculty member without duplicates."""
    faculty = Faculty.query.get(faculty_id)
    subject = Subject.query.get(subject_id)
    if not faculty or not subject:
        return False, "Faculty or Subject not found."

    existing = FacultySubjectAssignment.query.filter_by(
        faculty_id=int(faculty_id),
        subject_id=int(subject_id),
        year_id=int(year_id),
        section_id=int(section_id)
    ).first()
    if existing:
        return False, "This subject and class assignment already exists for this faculty member."

    asg = FacultySubjectAssignment(
        faculty_id=int(faculty_id),
        subject_id=int(subject_id),
        year_id=int(year_id),
        section_id=int(section_id)
    )
    db.session.add(asg)
    db.session.commit()
    log_action('ASSIGN_FACULTY_SUBJECT', f"Assigned {subject.code} to {faculty.faculty_id_code} (Year #{year_id}, Sec #{section_id})")
    return True, f"Assigned {subject.code} - {subject.name} successfully."

def remove_faculty_subject(assignment_id):
    """Remove a faculty subject assignment."""
    asg = FacultySubjectAssignment.query.get(assignment_id)
    if not asg:
        return False, "Assignment not found."
    fac_code = asg.faculty.faculty_id_code if asg.faculty else str(asg.faculty_id)
    sub_code = asg.subject.code if asg.subject else str(asg.subject_id)
    db.session.delete(asg)
    db.session.commit()
    log_action('REMOVE_FACULTY_SUBJECT', f"Removed {sub_code} assignment from {fac_code}")
    return True, "Subject assignment removed."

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
