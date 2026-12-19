import unittest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from run import create_app
from database.models import User, Role

class TestThemeIntegration(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def login_as(self, role_name):
        role = Role.query.filter_by(name=role_name).first()
        if not role:
            return None
        user = User.query.filter_by(role_id=role.id).first()
        if not user:
            return None
        with self.client.session_transaction() as sess:
            sess['user_id'] = user.id
            sess['username'] = user.username
            sess['role'] = role_name
            sess['must_change_password'] = False
            if role_name == 'STUDENT' and user.student_profile:
                sess['student_id'] = user.student_profile.id
                sess['department_id'] = user.student_profile.department_id
                sess['year_id'] = user.student_profile.year_id
                sess['section_id'] = user.student_profile.section_id
            elif role_name in ['FACULTY', 'HOD'] and user.faculty_profile:
                sess['faculty_id'] = user.faculty_profile.id
                sess['department_id'] = user.faculty_profile.department_id
        return user

    def test_01_landing_page_theme(self):
        """Test landing page has theme toggle."""
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')
        self.assertIn('themeToggleBtn', html)

    def test_02_admin_pages_theme(self):
        """Test admin pages have theme toggle and assets."""
        self.login_as('ADMIN')
        admin_pages = [
            '/admin/dashboard',
            '/admin/students',
            '/admin/faculty',
            '/admin/hods',
            '/admin/departments',
            '/admin/profiles',
            '/admin/timetables',
            '/admin/gps',
            '/admin/college-location',
            '/admin/audit-logs'
        ]
        for p in admin_pages:
            resp = self.client.get(p)
            self.assertEqual(resp.status_code, 200, f'Failed {p}: {resp.status_code}')
            html = resp.data.decode('utf-8')
            self.assertIn('themeToggleBtn', html, f'Theme toggle missing on {p}')
            self.assertIn('theme-manager.js', html, f'theme-manager.js missing on {p}')

    def test_03_hod_pages_theme(self):
        """Test HOD pages have theme toggle."""
        user = self.login_as('HOD')
        if user:
            hod_pages = ['/hod/dashboard', '/hod/students', '/hod/faculty', '/hod/timetable', '/hod/gps', '/hod/profile']
            for p in hod_pages:
                resp = self.client.get(p)
                self.assertEqual(resp.status_code, 200, f'Failed {p}: {resp.status_code}')
                html = resp.data.decode('utf-8')
                self.assertIn('themeToggleBtn', html)

    def test_04_faculty_pages_theme(self):
        """Test Faculty pages have theme toggle."""
        user = self.login_as('FACULTY')
        if user:
            fac_pages = ['/faculty/dashboard', '/faculty/students', '/faculty/attendance', '/faculty/attendance/history', '/faculty/marks', '/faculty/timetable', '/faculty/gps', '/faculty/profile']
            for p in fac_pages:
                resp = self.client.get(p)
                self.assertEqual(resp.status_code, 200, f'Failed {p}: {resp.status_code}')
                html = resp.data.decode('utf-8')
                self.assertIn('themeToggleBtn', html)

    def test_05_student_pages_theme(self):
        """Test Student pages have theme toggle."""
        user = self.login_as('STUDENT')
        if user:
            resp = self.client.get('/student/dashboard')
            self.assertEqual(resp.status_code, 200)
            html = resp.data.decode('utf-8')
            self.assertIn('themeToggleBtn', html)

if __name__ == '__main__':
    unittest.main()
