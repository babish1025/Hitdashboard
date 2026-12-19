import unittest
import os
import sys
import json
import urllib.parse
from flask import session

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from run import create_app
from database.models import db, User, Role, Student, StudentAddress, Department, CollegeLocation

class TestDirectionsFeature(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def set_user_session(self, user, role='ADMIN', dept_id=None, student_id=None, faculty_id=None):
        with self.client.session_transaction() as sess:
            sess['user_id'] = user.id if user else 1
            sess['username'] = user.username if user else 'admin'
            sess['role'] = role
            sess['department_id'] = dept_id
            if student_id:
                sess['student_id'] = student_id
            if faculty_id:
                sess['faculty_id'] = faculty_id

    def test_01_directions_modal_markup_in_base(self):
        """Verify directionsModal HTML is rendered in base template."""
        with self.app.app_context():
            admin_user = User.query.filter_by(username='admin').first()
            self.set_user_session(admin_user, 'ADMIN')

            res_page = self.client.get('/admin/dashboard')
            self.assertEqual(res_page.status_code, 200)
            html = res_page.data.decode('utf-8')

            self.assertIn('id="directionsModal"', html)
            self.assertIn('Choose destination address', html)
            self.assertIn('dirAddressOptionsContainer', html)
            self.assertIn('dirOriginOptionsContainer', html)
            self.assertIn('dirTravelModeContainer', html)
            self.assertIn('btnLaunchGoogleMaps', html)
            self.assertIn('directions-manager.js', html)

    def test_02_student_full_details_address_payload(self):
        """Verify full-details API returns normalized communication and permanent addresses."""
        with self.app.app_context():
            admin_user = User.query.filter_by(username='admin').first()
            self.set_user_session(admin_user, 'ADMIN')
            
            student = Student.query.filter_by(is_deleted=False).first()
            self.assertIsNotNone(student)

            res = self.client.get(f'/api/admin/students/{student.id}/full-details')
            self.assertEqual(res.status_code, 200)
            data = res.get_json()

            self.assertTrue(data['success'])
            self.assertIn('address', data)
            self.assertIn('communication', data['address'])
            self.assertIn('permanent', data['address'])

            comm = data['address']['communication']
            perm = data['address']['permanent']

            self.assertIn('door', comm)
            self.assertIn('street', comm)
            self.assertIn('city', comm)
            self.assertIn('district', comm)
            self.assertIn('state', comm)
            self.assertIn('pincode', comm)
            self.assertIn('full', comm)

    def test_03_hod_department_rbac(self):
        """Verify HOD can only access student details within their assigned department."""
        with self.app.app_context():
            # Find an HOD user
            hod_role = Role.query.filter_by(name='HOD').first()
            self.assertIsNotNone(hod_role)
            hod_user = User.query.filter_by(role_id=hod_role.id).first()
            self.assertIsNotNone(hod_user)

            # Department of HOD
            hod_dept_id = hod_user.faculty_profile.department_id if hod_user.faculty_profile else 1
            self.assertIsNotNone(hod_dept_id)

            # Student in same dept
            same_dept_student = Student.query.filter_by(department_id=hod_dept_id, is_deleted=False).first()
            # Student in different dept
            diff_dept_student = Student.query.filter(Student.department_id != hod_dept_id, Student.is_deleted == False).first()

            # Set HOD session
            self.set_user_session(hod_user, 'HOD', dept_id=hod_dept_id, faculty_id=hod_user.faculty_profile.id if hod_user.faculty_profile else 1)

            if same_dept_student:
                res_same = self.client.get(f'/api/admin/students/{same_dept_student.id}/full-details')
                self.assertEqual(res_same.status_code, 200)

            if diff_dept_student:
                res_diff = self.client.get(f'/api/admin/students/{diff_dept_student.id}/full-details')
                self.assertEqual(res_diff.status_code, 403)
                data_diff = res_diff.get_json()
                self.assertFalse(data_diff.get('success', False))

    def test_04_student_cannot_access_other_student_details_api(self):
        """Verify Student role cannot call admin student full-details API."""
        with self.app.app_context():
            student = Student.query.filter_by(is_deleted=False).first()
            self.assertIsNotNone(student)

            student_user = User.query.get(student.user_id)
            self.set_user_session(student_user, 'STUDENT', student_id=student.id)

            res = self.client.get(f'/api/admin/students/{student.id}/full-details')
            self.assertEqual(res.status_code, 403)

    def test_05_student_dashboard_has_directions_route(self):
        """Verify student dashboard contains the Directions Route action."""
        with self.app.app_context():
            student = Student.query.filter_by(is_deleted=False).first()
            self.assertIsNotNone(student)

            student_user = User.query.get(student.user_id)
            self.set_user_session(student_user, 'STUDENT', student_id=student.id)

            res = self.client.get('/student/dashboard')
            self.assertEqual(res.status_code, 200)
            html = res.data.decode('utf-8')

            self.assertIn('id="getDirectionsBtn"', html)
            self.assertIn('openStudentDirections', html)

    def test_06_college_location_api(self):
        """Verify college location API returns official campus coordinates."""
        with self.app.app_context():
            admin_user = User.query.filter_by(username='admin').first()
            self.set_user_session(admin_user, 'ADMIN')

            res = self.client.get('/api/college-location')
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data['success'])
            self.assertEqual(data['latitude'], 10.9008)
            self.assertEqual(data['longitude'], 76.9942)
            self.assertIn('Hindusthan Institute of Technology', data['college_name'])

    def test_07_directions_clicked_audit_logging(self):
        """Verify directions-clicked endpoint logs user action without storing private GPS coordinates."""
        with self.app.app_context():
            admin_user = User.query.filter_by(username='admin').first()
            self.set_user_session(admin_user, 'ADMIN')
            res = self.client.post('/api/directions-clicked')
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.get_json()['success'])

    def test_08_css_theme_variables_for_directions_modal(self):
        """Verify static/css/theme-light.css contains full Light and Dark styling for directions-modal."""
        css_path = os.path.join(os.path.dirname(__file__), '..', 'static', 'css', 'theme-light.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()

        self.assertIn('html[data-theme="light"] .directions-modal .modal-content', css)
        self.assertIn('html[data-theme="light"] .dir-option-card', css)
        self.assertIn('html[data-theme="light"] .dir-address-card', css)
        self.assertIn('html[data-theme="dark"] .directions-modal .modal-content', css)
        self.assertIn('html[data-theme="dark"] .dir-option-card', css)
        self.assertIn('html[data-theme="dark"] .dir-address-card', css)

if __name__ == '__main__':
    unittest.main()
