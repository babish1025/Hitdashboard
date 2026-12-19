import unittest
import sys
import os
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student, User, Role, SemesterResult

class TestAdminStudentDetailsModal(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def login_admin(self):
        return self.client.post('/login/ADMIN', data={
            'username': 'admin',
            'password': 'admin123'
        }, follow_redirects=True)

    def login_student(self):
        return self.client.post('/login/STUDENT', data={
            'username': '25cse001',
            'password': 'password123'
        }, follow_redirects=True)

    def test_01_admin_student_full_details_api(self):
        """Verify GET /api/admin/students/<identifier>/full-details returns all 6 tab structures."""
        self.login_admin()
        student = Student.query.filter_by(is_deleted=False).first()
        self.assertIsNotNone(student, "A demo student should exist in database.")

        res = self.client.get(f'/api/admin/students/{student.id}/full-details')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data['success'])

        # 1. Identity & Profile
        st = data['student']
        self.assertEqual(st['register_no'], student.register_no)
        self.assertEqual(st['name'], student.name)
        self.assertIn('initials', st)
        self.assertIn('cgpa', st)
        self.assertIn('status', st)

        # 2. Personal Information
        p = data['personal']
        self.assertIn('dob', p)
        self.assertIn('gender', p)
        self.assertIn('blood_group', p)
        self.assertIn('community', p)
        self.assertIn('quota', p)
        self.assertIn('residence', p)
        self.assertIn('hostel_name', p)
        self.assertIn('room_no', p)
        self.assertIn('native_place', p)
        self.assertIn('aadhaar_masked', p)
        self.assertTrue(p['aadhaar_masked'].startswith('XXXX'))

        # 3. Contact & Family
        c = data['contact']
        self.assertIn('phone', c)
        self.assertIn('whatsapp', c)
        self.assertIn('email', c)
        self.assertIn('whatsapp_link', c)

        f = data['family']
        self.assertIn('father_name', f)
        self.assertIn('father_occupation', f)
        self.assertIn('father_mobile', f)
        self.assertIn('mother_name', f)
        self.assertIn('mother_occupation', f)
        self.assertIn('mother_mobile', f)
        self.assertIn('guardian_name', f)

        # 4. Addresses
        addr = data['address']
        self.assertIn('communication', addr)
        self.assertIn('permanent', addr)
        self.assertIn('full', addr['communication'])
        self.assertIn('full', addr['permanent'])
        self.assertIn('district', addr['communication'])
        self.assertIn('state', addr['communication'])
        self.assertIn('pincode', addr['communication'])

        # 5. Academic
        ac = data['academic']
        self.assertEqual(ac['register_no'], student.register_no)
        self.assertIn('department_code', ac)
        self.assertIn('department_name', ac)
        self.assertIn('degree', ac)
        self.assertIn('batch', ac)
        self.assertIn('academic_year', ac)
        self.assertIn('year_name', ac)
        self.assertIn('semester_name', ac)
        self.assertIn('section_name', ac)
        self.assertIn('admission_no', ac)
        self.assertIn('admission_date', ac)
        self.assertIn('admission_category', ac)
        self.assertIn('college_id_card', ac)

        # 6. Attendance
        att = data['attendance']
        self.assertIn('overall', att)
        self.assertIn('percentage', att['overall'])
        self.assertIn('subjects', att)
        self.assertIsInstance(att['subjects'], list)

        # 7. Timetable
        tt = data['timetable']
        self.assertIn('weekly', tt)
        self.assertIn('today', tt)
        self.assertIn('has_timetable', tt['weekly'])
        self.assertIn('day_name', tt['today'])

        # 8. Marksheets
        marksheets = data['marksheets']
        self.assertEqual(len(marksheets), 8)
        self.assertEqual(marksheets[0]['title'], 'Semester 1')
        self.assertIn('download_url', marksheets[0])
        self.assertIn('view_url', marksheets[0])

    def test_02_query_by_register_no(self):
        """Verify API works with register number identifier."""
        self.login_admin()
        student = Student.query.filter_by(is_deleted=False).first()
        res = self.client.get(f'/api/admin/students/{student.register_no}/full-details')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertEqual(data['student']['register_no'], student.register_no)

    def test_03_aadhaar_privacy_and_reveal(self):
        """Verify Aadhaar reveal endpoint for admin with audit trail."""
        self.login_admin()
        student = Student.query.filter(Student.aadhaar_no != None).first()
        if not student:
            self.skipTest("No student with Aadhaar in demo DB.")

        res = self.client.post(f'/api/admin/students/{student.id}/reveal-aadhaar')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data['success'])
        self.assertEqual(data['aadhaar'], student.aadhaar_no)

    def test_04_marksheet_download_and_view(self):
        """Verify Admin marksheet download and JSON view."""
        self.login_admin()
        sem_res = SemesterResult.query.filter_by(status='Published').first()
        if not sem_res:
            self.skipTest("No published marksheet in demo DB.")

        # Test download
        dl_res = self.client.get(f'/admin/students/{sem_res.student_id}/download-marksheet/{sem_res.semester}')
        self.assertEqual(dl_res.status_code, 200)
        self.assertIn(b'OFFICIAL GRADE SHEET', dl_res.data)

        # Test view
        vw_res = self.client.get(f'/admin/students/{sem_res.student_id}/view-marksheet/{sem_res.semester}')
        self.assertEqual(vw_res.status_code, 200)
        vw_data = json.loads(vw_res.data)
        self.assertTrue(vw_data['success'])
        self.assertEqual(vw_data['semester'], sem_res.semester)

    def test_05_student_rbac_forbidden(self):
        """Verify Student role cannot access Admin student full-details API."""
        self.login_student()
        student = Student.query.filter_by(is_deleted=False).first()
        res = self.client.get(f'/api/admin/students/{student.id}/full-details')
        # Role required returns 403 Forbidden or redirects
        self.assertIn(res.status_code, [403, 302])

    def test_06_nonexistent_student_404(self):
        """Verify 404 response for invalid student ID."""
        self.login_admin()
        res = self.client.get('/api/admin/students/999999/full-details')
        self.assertEqual(res.status_code, 404)

if __name__ == '__main__':
    unittest.main()
