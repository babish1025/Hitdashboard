import unittest
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student, User, Role

class TestNavigationVisibility(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def login_user(self, role, username, password):
        return self.client.post(f'/login/{role}', data={
            'username': username,
            'password': password
        }, follow_redirects=True)

    def test_01_public_landing_page_no_admin_nav(self):
        """Unauthenticated visitor on '/' must NOT see admin navigation bar or dropdown."""
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')

        # Admin menu items must NOT be present in navigation
        self.assertNotIn('/admin/dashboard', html)
        self.assertNotIn('/admin/students', html)
        self.assertNotIn('/admin/faculty', html)
        self.assertNotIn('/admin/hods', html)
        self.assertNotIn('/admin/departments', html)
        self.assertNotIn('/admin/profiles', html)
        self.assertNotIn('/admin/timetables', html)
        self.assertNotIn('/admin/college-location', html)
        self.assertNotIn('/admin/audit-logs', html)

        # Brand header and portal cards must be present
        self.assertIn('HITECH', html)
        self.assertIn('Select your portal to log in', html)
        self.assertIn('ADMIN', html)
        self.assertIn('HOD', html)
        self.assertIn('FACULTY', html)
        self.assertIn('STUDENT', html)

    def test_02_login_pages_no_admin_nav(self):
        """Login pages must NOT render admin navigation menu."""
        for role in ['ADMIN', 'HOD', 'FACULTY', 'STUDENT']:
            res = self.client.get(f'/login/{role}')
            self.assertEqual(res.status_code, 200)
            html = res.data.decode('utf-8')
            self.assertNotIn('/admin/dashboard', html)
            self.assertNotIn('/admin/students', html)
            self.assertNotIn('/admin/departments', html)
            self.assertNotIn('/admin/audit-logs', html)

    def test_03_authenticated_admin_sees_complete_nav(self):
        """Authenticated Admin on admin pages must see all 10 menu items."""
        self.login_user('ADMIN', 'admin', 'admin123')
        res = self.client.get('/admin/dashboard')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')

        # All 10 admin menu options must be visible
        self.assertIn('/admin/dashboard', html)
        self.assertIn('/admin/students', html)
        self.assertIn('/admin/faculty', html)
        self.assertIn('/admin/hods', html)
        self.assertIn('/admin/departments', html)
        self.assertIn('/admin/profiles', html)
        self.assertIn('/admin/timetables', html)
        self.assertIn('/admin/gps', html)
        self.assertIn('/admin/college-location', html)
        self.assertIn('/admin/audit-logs', html)

        # Dropdown with username
        self.assertIn('admin (ADMIN)', html)

    def test_04_logged_in_admin_on_role_selection_page_no_nav(self):
        """When logged-in admin visits '/', admin navigation and user dropdown must NOT appear."""
        self.login_user('ADMIN', 'admin', 'admin123')
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')

        # Navigation bar must NOT be rendered on '/'
        self.assertNotIn('/admin/dashboard', html)
        self.assertNotIn('/admin/students', html)
        self.assertNotIn('/admin/departments', html)
        self.assertNotIn('/admin/audit-logs', html)
        self.assertNotIn('admin (ADMIN)', html)

    def test_05_admin_logout_clears_session_and_nav(self):
        """Logout must clear session and return to clean role selection page."""
        self.login_user('ADMIN', 'admin', 'admin123')
        res = self.client.get('/logout', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')

        self.assertNotIn('/admin/dashboard', html)
        self.assertNotIn('/admin/students', html)
        self.assertNotIn('admin (ADMIN)', html)
        self.assertIn('You have been logged out.', html)

    def test_06_student_cannot_see_or_access_admin(self):
        """Student cannot see admin nav and cannot access admin URLs."""
        self.login_user('STUDENT', '25CSE001', 'HIT3210')
        
        # Student dashboard
        res = self.client.get('/student/dashboard')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')
        self.assertNotIn('/admin/dashboard', html)
        self.assertNotIn('/admin/students', html)

        # Attempt to access admin routes directly
        admin_urls = ['/admin/dashboard', '/admin/students', '/admin/faculty', '/admin/departments', '/admin/audit-logs']
        for url in admin_urls:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 403, f"Student should be forbidden (403) from {url}")

    def test_07_faculty_and_hod_cannot_access_admin_dashboard(self):
        """Faculty and HOD cannot access Admin Dashboard."""
        self.login_user('FACULTY', 'FAC002', 'faculty123')
        res = self.client.get('/admin/dashboard')
        self.assertEqual(res.status_code, 403)

        self.client.get('/logout')

        self.login_user('HOD', 'FAC001', 'faculty123')
        res = self.client.get('/admin/dashboard')
        self.assertEqual(res.status_code, 403)

    def test_08_unauthenticated_direct_access_redirects(self):
        """Unauthenticated direct access to admin URLs redirects to landing/login."""
        admin_urls = ['/admin/dashboard', '/admin/students', '/admin/faculty', '/admin/departments', '/admin/audit-logs']
        for url in admin_urls:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, f"Unauthenticated request to {url} must redirect.")

if __name__ == '__main__':
    unittest.main()
