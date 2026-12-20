from datetime import datetime
from database.models import db, Assignment, StudentAssignment, Student, Subject, Faculty
from middleware.audit import log_action

def get_student_assignments(student_id):
    """
    Get all assignments for a student's class with their submission status.
    """
    student = Student.query.get(student_id)
    if not student:
        return []

    assignments = db.session.query(Assignment, Subject, Faculty)\
        .join(Subject, Assignment.subject_id == Subject.id)\
        .join(Faculty, Assignment.faculty_id == Faculty.id)\
        .filter(
            Assignment.department_id == student.department_id,
            Assignment.year_id == student.year_id,
            Assignment.section_id == student.section_id
        ).order_by(Assignment.due_date.asc()).all()

    now_date = datetime.utcnow().date()
    results = []
    for asg, sub, fac in assignments:
        submission = StudentAssignment.query.filter_by(
            assignment_id=asg.id,
            student_id=student.id
        ).first()

        status = submission.status if submission else 'PENDING'
        if status == 'PENDING' and asg.due_date < now_date:
            status = 'LATE'

        results.append({
            'id': asg.id,
            'title': asg.title,
            'description': asg.description,
            'subject_code': sub.code,
            'subject_name': sub.name,
            'faculty_name': fac.name,
            'assigned_date': asg.assigned_date,
            'due_date': asg.due_date,
            'max_marks': asg.max_marks,
            'status': status,
            'is_submitted': status in ['SUBMITTED', 'EVALUATED'],
            'marks_obtained': submission.marks_obtained if submission else None,
            'feedback': submission.feedback if submission else None,
            'submission_text': submission.submission_text if submission else None,
            'submitted_at': submission.submission_date if submission else None,
            'attachment_path': asg.attachment_path,
            'days_left': (asg.due_date - now_date).days
        })

    return results

def get_assignment_stats(student_id):
    """Return summary counts: total, completed, pending."""
    all_asgs = get_student_assignments(student_id)
    total = len(all_asgs)
    completed = sum(1 for a in all_asgs if a['status'] in ['SUBMITTED', 'EVALUATED'])
    pending = total - completed
    return {
        'total': total,
        'completed': completed,
        'pending': pending
    }

def submit_student_assignment(student_id, assignment_id, submission_text, file_path=None):
    """Submit or update assignment for student."""
    asg = Assignment.query.get(assignment_id)
    if not asg:
        return False, "Assignment not found."

    submission = StudentAssignment.query.filter_by(
        assignment_id=assignment_id,
        student_id=student_id
    ).first()

    now = datetime.utcnow()
    status = 'SUBMITTED'
    if asg.due_date < now.date():
        status = 'LATE'

    if submission:
        submission.submission_date = now
        submission.submission_text = submission_text
        if file_path:
            submission.file_path = file_path
        submission.status = status
    else:
        submission = StudentAssignment(
            assignment_id=assignment_id,
            student_id=student_id,
            submission_date=now,
            submission_text=submission_text,
            file_path=file_path,
            status=status
        )
        db.session.add(submission)

    db.session.commit()
    log_action('ASSIGNMENT_SUBMITTED', f"Student #{student_id} submitted assignment #{assignment_id} ({status})")
    return True, "Assignment submitted successfully."
