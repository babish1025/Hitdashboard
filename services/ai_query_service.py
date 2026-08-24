from database.models import db, Student, Faculty, Department, AttendanceRecord, AttendanceSession, Mark, Subject
from services.attendance_service import get_student_overall_attendance

def process_ai_query(prompt, user_role, user_dept_id, user_student_id=None):
    """
    Process natural language queries with strict RBAC enforcement.
    Returns: dict with text summary, metrics, and data table rows.
    """
    p_lower = prompt.lower().strip()

    # 1. STUDENT ROLE - Self queries only
    if user_role == 'STUDENT':
        student = Student.query.get(user_student_id)
        if not student:
            return {'text': "Student profile not found.", 'table': [], 'type': 'error'}

        if 'attendance' in p_lower:
            att = get_student_overall_attendance(student.id)
            return {
                'text': f"Hello {student.name}, your overall attendance is {att['percentage']}% ({att['present']} present out of {att['total']} classes). Status: {att['status']}.",
                'metrics': [{'label': 'Overall Attendance', 'value': f"{att['percentage']}%"}],
                'type': 'success'
            }
        elif 'cgpa' in p_lower or 'mark' in p_lower:
            return {
                'text': f"Hello {student.name}, your recorded CGPA is {student.cgpa}.",
                'metrics': [{'label': 'CGPA', 'value': str(student.cgpa)}],
                'type': 'success'
            }
        else:
            return {
                'text': f"Student Assistant: You can ask 'What is my attendance?' or 'What is my CGPA?'",
                'type': 'info'
            }

    # 2. HOD ROLE - Restricted to own department
    elif user_role == 'HOD':
        dept = Department.query.get(user_dept_id)
        dept_name = dept.code if dept else "Your Department"
        
        # Query 1: Students below 75% attendance in HOD's department
        if 'below 75%' in p_lower or 'low attendance' in p_lower:
            students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False).all()
            low_att_list = []
            for s in students:
                att = get_student_overall_attendance(s.id)
                if att['percentage'] < 75.0:
                    low_att_list.append({
                        'Register No': s.register_no,
                        'Name': s.name,
                        'Year': s.year.year_name,
                        'Section': s.section.section_name,
                        'Attendance %': f"{att['percentage']}%",
                        'Status': att['status']
                    })
            return {
                'text': f"Found {len(low_att_list)} student(s) in {dept_name} department with attendance below 75%.",
                'table': low_att_list,
                'type': 'warning' if low_att_list else 'success'
            }
            
        # Query 2: Students with high CGPA (> 8.5)
        elif 'cgpa above' in p_lower or 'top student' in p_lower or 'highest cgpa' in p_lower:
            students = Student.query.filter_by(department_id=user_dept_id, is_deleted=False)\
                .filter(Student.cgpa >= 8.5).order_by(Student.cgpa.desc()).all()
            top_list = [{
                'Register No': s.register_no,
                'Name': s.name,
                'Year': s.year.year_name,
                'Section': s.section.section_name,
                'CGPA': s.cgpa
            } for s in students]
            return {
                'text': f"Found {len(top_list)} student(s) in {dept_name} with CGPA >= 8.5.",
                'table': top_list,
                'type': 'success'
            }

        # Default HOD response
        else:
            return {
                'text': f"HOD Assistant ({dept_name}): You can ask queries like 'Which students are below 75% attendance?' or 'Which students have CGPA above 8.5?'",
                'type': 'info'
            }

    # 3. FACULTY / ADMIN ROLE - Department or College-wide queries
    else:
        if 'absent today' in p_lower or 'absent' in p_lower:
            # Fetch recent absent records
            recent_absents = db.session.query(AttendanceRecord, Student, Subject)\
                .join(Student, AttendanceRecord.student_id == Student.id)\
                .join(AttendanceSession, AttendanceRecord.session_id == AttendanceSession.id)\
                .join(Subject, AttendanceSession.subject_id == Subject.id)\
                .filter(AttendanceRecord.status == 'ABSENT').limit(10).all()

            absent_list = [{
                'Register No': s.register_no,
                'Name': s.name,
                'Subject': sub.code,
                'Status': 'ABSENT'
            } for rec, s, sub in recent_absents]

            return {
                'text': f"Displaying recent absent student records.",
                'table': absent_list,
                'type': 'warning'
            }

        elif 'below 75%' in p_lower or 'low attendance' in p_lower:
            query = Student.query.filter_by(is_deleted=False)
            if user_role == 'FACULTY' and user_dept_id:
                query = query.filter_by(department_id=user_dept_id)
            students = query.all()
            low_att_list = []
            for s in students:
                att = get_student_overall_attendance(s.id)
                if att['percentage'] < 75.0:
                    low_att_list.append({
                        'Register No': s.register_no,
                        'Name': s.name,
                        'Department': s.department.code,
                        'Attendance %': f"{att['percentage']}%"
                    })
            return {
                'text': f"Found {len(low_att_list)} student(s) with attendance below 75%.",
                'table': low_att_list,
                'type': 'warning'
            }

        else:
            return {
                'text': "Academic AI Assistant: Ask questions such as 'Who was absent today?' or 'Which students have low attendance?'",
                'type': 'info'
            }
