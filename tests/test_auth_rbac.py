import unittest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Role, User
from werkzeug.security import generate_password_hash

class TestAuthAndRBAC(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.app.config['SECRET_KEY'] = 'test-secret'
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_valid_admin_login(self):
        res = self.client.post('/login/ADMIN', data={
            'username': 'admin',
            'password': 'admin123'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Admin Command Center', res.data)

    def test_invalid_login_credentials(self):
        res = self.client.post('/login/ADMIN', data={
            'username': 'admin',
            'password': 'wrongpassword'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Invalid credentials', res.data)

    def test_rbac_student_forbidden_from_admin_route(self):
        with self.client as c:
            c.post('/login/STUDENT', data={'username': '25CSE001', 'password': 'HIT3210'})
            res = c.get('/admin/dashboard')
            self.assertIn(res.status_code, [302, 403])

    def test_rbac_student_forbidden_from_faculty_route(self):
        with self.client as c:
            c.post('/login/STUDENT', data={'username': '25CSE001', 'password': 'HIT3210'})
            res = c.get('/faculty/dashboard')
            self.assertIn(res.status_code, [302, 403])

    def test_logout_clears_session(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})
        res = self.client.get('/logout', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Who are you?', res.data)

if __name__ == '__main__':
    unittest.main()
