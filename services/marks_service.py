from database.models import db, Mark, Subject, Student, SemesterResult, StudentDocument
from middleware.audit import log_action

def save_student_mark(student_id, subject_id, exam_type, marks_obtained, max_marks=100.0, grade='A+', credits=3):
    """Save or update student mark with null safety and value validation."""
    if marks_obtained is None or str(marks_obtained).strip() == '':
        return False, "Invalid or empty mark value."

    try:
        val_float = float(marks_obtained)
        max_float = float(max_marks)
    except (ValueError, TypeError):
        return False, "Mark value must be a valid number."

    if val_float > max_float:
        return False, f"Marks obtained ({val_float}) cannot exceed maximum marks ({max_float})."

    # Calculate grade automatically if not provided
    if not grade:
        pct = (val_float / max_float) * 100.0 if max_float > 0 else 0.0
        if pct >= 90: grade = 'O'
        elif pct >= 80: grade = 'A+'
        elif pct >= 70: grade = 'A'
        elif pct >= 60: grade = 'B+'
        elif pct >= 50: grade = 'B'
        else: grade = 'RA'

    existing = Mark.query.filter_by(student_id=student_id, subject_id=subject_id, exam_type=exam_type).first()
    if existing:
        existing.marks_obtained = val_float
        existing.max_marks = max_float
        existing.grade = grade
        existing.credits = credits
    else:
        mark = Mark(
            student_id=student_id,
            subject_id=subject_id,
            exam_type=exam_type,
            marks_obtained=val_float,
            max_marks=max_float,
            grade=grade,
            credits=credits
        )
        db.session.add(mark)
    db.session.commit()
    log_action('MARK_UPDATED', f"Mark updated for student #{student_id}, exam {exam_type}: {val_float}/{max_float}")
    return True, "Mark recorded successfully."

def get_student_transcript(student_id):
    """Return basic transcript of all marks."""
    return get_student_marks_comprehensive(student_id)

def get_student_marks_comprehensive(student_id):
    """
    Get all student marks organized by subject and exam type.
    Includes IA1, IA2, Model Exam, Assignment, Practical, Semester Results.
    """
    student = Student.query.get(student_id)
    if not student:
        return {'by_subject': [], 'all_marks': [], 'overall_percentage': 0.0, 'total_credits': 0}

    # Fetch all subjects for this student's department, year, semester
    dept_subjects = Subject.query.filter_by(
        department_id=student.department_id,
        year_id=student.year_id
    ).all()

    # Fetch all recorded marks
    marks = Mark.query.filter_by(student_id=student_id).all()

    # Build subject map
    subject_map = {}
    for sub in dept_subjects:
        subject_map[sub.id] = {
            'subject_id': sub.id,
            'code': sub.code,
            'name': sub.name,
            'semester': sub.semester,
            'credits': sub.credits or 3,
            'ia1': None,
            'ia2': None,
            'model': None,
            'assignment': None,
            'practical': None,
            'semester_exam': None,
            'grade': 'Result not published',
            'has_marks': False
        }

    all_marks_list = []
    total_obtained = 0
    total_max = 0
    total_credits = 0

    for m in marks:
        sub = m.subject
        if not sub:
            continue

        if sub.id not in subject_map:
            subject_map[sub.id] = {
                'subject_id': sub.id,
                'code': sub.code,
                'name': sub.name,
                'semester': m.semester or 3,
                'credits': m.credits or 3,
                'ia1': None,
                'ia2': None,
                'model': None,
                'assignment': None,
                'practical': None,
                'semester_exam': None,
                'grade': 'Result not published',
                'has_marks': False
            }

        s_entry = subject_map[sub.id]
        s_entry['has_marks'] = True
        exam_key = m.exam_type.lower().replace(' ', '').replace('_', '')

        if 'ia1' in exam_key:
            s_entry['ia1'] = {'obtained': m.marks_obtained, 'max': m.max_marks, 'grade': m.grade}
        elif 'ia2' in exam_key:
            s_entry['ia2'] = {'obtained': m.marks_obtained, 'max': m.max_marks, 'grade': m.grade}
        elif 'model' in exam_key:
            s_entry['model'] = {'obtained': m.marks_obtained, 'max': m.max_marks, 'grade': m.grade}
        elif 'assign' in exam_key:
            s_entry['assignment'] = {'obtained': m.marks_obtained, 'max': m.max_marks, 'grade': m.grade}
        elif 'pract' in exam_key or 'lab' in exam_key:
            s_entry['practical'] = {'obtained': m.marks_obtained, 'max': m.max_marks, 'grade': m.grade}
        elif 'sem' in exam_key:
            s_entry['semester_exam'] = {'obtained': m.marks_obtained, 'max': m.max_marks, 'grade': m.grade}

        if m.grade and m.grade != 'RA':
            s_entry['grade'] = m.grade

        all_marks_list.append({
            'subject_code': sub.code,
            'subject_name': sub.name,
            'exam_type': m.exam_type,
            'obtained': m.marks_obtained,
            'max': m.max_marks,
            'grade': m.grade,
            'credits': m.credits,
            'percentage': round((m.marks_obtained / m.max_marks) * 100, 2) if m.max_marks > 0 else 0.0
        })
        total_obtained += m.marks_obtained
        total_max += m.max_marks
        if m.grade and m.grade != 'RA':
            total_credits += (m.credits or 3)

    overall_pct = round((total_obtained / total_max) * 100, 2) if total_max > 0 else 0.0

    return {
        'by_subject': list(subject_map.values()),
        'all_marks': all_marks_list,
        'overall_percentage': overall_pct,
        'total_credits': total_credits
    }

def get_student_semester_results(student_id):
    """
    Get full semester results (Semester 1 to Semester 8) with verified status.
    """
    results = SemesterResult.query.filter_by(student_id=student_id).order_by(SemesterResult.semester.asc()).all()
    results_map = {r.semester: r for r in results}

    sem_list = []
    for s_num in range(1, 9):
        rec = results_map.get(s_num)
        if rec:
            sem_list.append({
                'semester': s_num,
                'title': f"Semester {s_num}",
                'academic_year': rec.academic_year,
                'gpa': rec.gpa,
                'cgpa': rec.cgpa,
                'total_credits': rec.total_credits,
                'credits_earned': rec.credits_earned,
                'result_status': rec.result_status,
                'status': rec.status, # 'Not uploaded', 'Under verification', 'Published'
                'published_date': rec.published_date.strftime('%d %b %Y') if rec.published_date else None,
                'is_available': rec.status == 'Published'
            })
        else:
            sem_list.append({
                'semester': s_num,
                'title': f"Semester {s_num}",
                'academic_year': 'Upcoming',
                'gpa': None,
                'cgpa': None,
                'total_credits': 24,
                'credits_earned': 0,
                'result_status': 'NOT ATTEMPTED',
                'status': 'Not uploaded',
                'published_date': None,
                'is_available': False
            })

    return sem_list

def get_available_marksheets_count(student_id):
    """Count available/published marksheets."""
    published_results = SemesterResult.query.filter_by(student_id=student_id, status='Published').count()
    uploaded_docs = StudentDocument.query.filter_by(student_id=student_id).filter(
        StudentDocument.doc_type.like('%Marksheet%')
    ).count()
    return max(published_results, uploaded_docs)
