import unittest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student, User, Role, Department, Year, Section, Subject, Timetable, Mark, SemesterResult, Assignment, StudentAssignment
from services.attendance_service import get_student_overall_attendance_extended, get_student_subject_attendance
from services.marks_service import get_student_marks_comprehensive, get_student_semester_results, get_available_marksheets_count
from services.timetable_service import get_class_timetable_weekly, get_today_schedule, get_subject_timetable_details
from services.assignment_service import get_student_assignments, get_assignment_stats, submit_student_assignment

class TestStudentDashboard(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_student_profile_and_kpis(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        self.assertIsNotNone(student)
        self.assertIn('Babish', student.name)

        # Test attendance extended
        att = get_student_overall_attendance_extended(student.id)
        self.assertIn('overall', att)
        self.assertIn('percentage', att['overall'])
        self.assertIn('recent_logs', att)
        self.assertIn('monthly_summary', att)

        # Test subject-wise attendance
        sub_att = get_student_subject_attendance(student.id)
        self.assertGreater(len(sub_att), 0)

    def test_weekly_timetable_and_today_schedule(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        tt_data = get_class_timetable_weekly(student.department_id, student.year_id, student.section_id)
        
        self.assertTrue(tt_data['has_timetable'])
        self.assertIn('Monday', tt_data['grid'])
        self.assertIn('Saturday', tt_data['grid'])

        # Verify periods and breaks are present
        mon_slots = tt_data['grid']['Monday']
        break_labels = [s['label'] for s in mon_slots if s.get('is_break')]
        self.assertIn('Tea Break', break_labels)
        self.assertIn('Lunch Break', break_labels)

        # Test today schedule
        today_sched = get_today_schedule(student.department_id, student.year_id, student.section_id)
        self.assertIn('day_name', today_sched)
        self.assertIn('timeline', today_sched)

    def test_unassigned_timetable_class(self):
        # AIDS department has no seeded timetable
        aids_dept = Department.query.filter_by(code='AIDS').first()
        yr = Year.query.filter_by(year_number=2).first()
        sec = Section.query.filter_by(section_name='A').first()
        self.assertIsNotNone(aids_dept)
        tt_data = get_class_timetable_weekly(aids_dept.id, yr.id, sec.id)
        # Should gracefully handle empty timetable without error
        self.assertFalse(tt_data['has_timetable'])

    def test_comprehensive_marks_and_semester_results(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        marks = get_student_marks_comprehensive(student.id)
        self.assertIn('by_subject', marks)
        self.assertGreater(len(marks['by_subject']), 0)

        # Test 8 Semester cards
        sem_res = get_student_semester_results(student.id)
        self.assertEqual(len(sem_res), 8)
        self.assertEqual(sem_res[0]['status'], 'Published')
        self.assertEqual(sem_res[0]['semester'], 1)

    def test_assignment_retrieval_and_submission(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        asgs = get_student_assignments(student.id)
        self.assertGreater(len(asgs), 0)

        stats = get_assignment_stats(student.id)
        self.assertIn('total', stats)
        self.assertIn('completed', stats)
        self.assertIn('pending', stats)

        # Submit an assignment
        asg_id = asgs[0]['id']
        success, msg = submit_student_assignment(student.id, asg_id, 'Unit test assignment submission text')
        self.assertTrue(success)

    def test_student_dashboard_authenticated_route(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        with self.client.session_transaction() as sess:
            sess['user_id'] = student.user_id
            sess['username'] = student.register_no
            sess['role'] = 'STUDENT'
            sess['student_id'] = student.id
            sess['department_id'] = student.department_id

        resp = self.client.get('/student/dashboard')
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'Babish K', resp.data)
        self.assertIn(b'25CSE001', resp.data)
        self.assertIn(b'Current Semester', resp.data)
        self.assertIn(b'Cumulative CGPA', resp.data)
        self.assertIn(b'Attendance Gauge', resp.data)
        self.assertIn(b'Weekly Class Timetable', resp.data)
        self.assertIn(b'Internal Assessments', resp.data)
        self.assertIn(b'Semester Marksheets', resp.data)

    def test_student_quick_stats_api(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        with self.client.session_transaction() as sess:
            sess['user_id'] = student.user_id
            sess['username'] = student.register_no
            sess['role'] = 'STUDENT'
            sess['student_id'] = student.id
            sess['department_id'] = student.department_id

        resp = self.client.get('/api/student/quick-stats')
        self.assertEqual(resp.status_code, 200)
        json_data = resp.get_json()
        self.assertTrue(json_data['success'])
        self.assertIn('current_semester', json_data)
        self.assertIn('cgpa', json_data)
        self.assertIn('attendance_percentage', json_data)

    def test_student_marksheet_download(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        with self.client.session_transaction() as sess:
            sess['user_id'] = student.user_id
            sess['username'] = student.register_no
            sess['role'] = 'STUDENT'
            sess['student_id'] = student.id
            sess['department_id'] = student.department_id

        resp = self.client.get('/student/download-marksheet/1')
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'OFFICIAL GRADE SHEET', resp.data)
        self.assertIn(b'25CSE001', resp.data)

    def test_subject_modal_info_api(self):
        student = Student.query.filter_by(register_no='25CSE001').first()
        sub = Subject.query.filter_by(code='CS8591').first()
        with self.client.session_transaction() as sess:
            sess['user_id'] = student.user_id
            sess['username'] = student.register_no
            sess['role'] = 'STUDENT'
            sess['student_id'] = student.id
            sess['department_id'] = student.department_id

        resp = self.client.post('/student/subject-modal-info', data={'subject_id': sub.id})
        self.assertEqual(resp.status_code, 200)
        json_data = resp.get_json()
        self.assertTrue(json_data['success'])
        self.assertEqual(json_data['subject_code'], 'CS8591')
        self.assertIn('attendance_percentage', json_data)
        self.assertIn('faculty_name', json_data)

if __name__ == '__main__':
    unittest.main()
