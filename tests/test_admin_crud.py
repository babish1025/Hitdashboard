import unittest
import sys
import os
import uuid
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Department, Faculty, Student, User, CollegeLocation

class TestAdminManagementCRUD(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_admin_create_and_toggle_department(self):
        # Login as Admin
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})

        unique_code = f"DP{uuid.uuid4().hex[:4].upper()}"
        # Create department
        res = self.client.post('/admin/departments', data={
            'code': unique_code,
            'name': 'Test Unique Department',
            'description': 'Test Dept Description'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)

        db.session.expire_all()
        dept = Department.query.filter_by(code=unique_code).first()
        self.assertIsNotNone(dept)
        self.assertEqual(dept.name, 'Test Unique Department')
        self.assertTrue(dept.is_active)

        # Toggle active state
        self.client.post(f'/admin/department/toggle/{dept.id}', follow_redirects=True)
        db.session.expire_all()
        dept_check = Department.query.get(dept.id)
        self.assertFalse(dept_check.is_active)

    def test_admin_assign_and_revoke_hod(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})

        fac = Faculty.query.filter_by(faculty_id_code='FAC002').first()
        self.assertIsNotNone(fac)

        # Assign HOD
        res_assign = self.client.post(f'/admin/assign-hod/{fac.id}', follow_redirects=True)
        self.assertEqual(res_assign.status_code, 200)
        db.session.expire_all()
        fac_updated = Faculty.query.get(fac.id)
        self.assertTrue(fac_updated.is_hod)

        # Revoke HOD
        res_revoke = self.client.post(f'/admin/revoke-hod/{fac.id}', follow_redirects=True)
        self.assertEqual(res_revoke.status_code, 200)
        db.session.expire_all()
        fac_revoked = Faculty.query.get(fac.id)
        self.assertFalse(fac_revoked.is_hod)

    def test_admin_faculty_crud(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})

        fac_code = f"FC{uuid.uuid4().hex[:4].upper()}"
        cse_dept = Department.query.filter_by(code='CSE').first()

        # Create Faculty
        res = self.client.post('/admin/faculty', data={
            'faculty_id_code': fac_code,
            'name': 'Dr. Test Professor',
            'department_id': cse_dept.id,
            'designation': 'Associate Professor',
            'email': f'{fac_code.lower()}@hit.edu.in',
            'mobile': '9842109999',
            'qualification': 'Ph.D. Computer Science',
            'experience': '10 Years',
            'district': 'Coimbatore',
            'state': 'Tamil Nadu'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)

        db.session.expire_all()
        fac = Faculty.query.filter_by(faculty_id_code=fac_code).first()
        self.assertIsNotNone(fac)
        self.assertEqual(fac.name, 'Dr. Test Professor')
        self.assertEqual(fac.qualification, 'Ph.D. Computer Science')

        # Edit Faculty
        res_edit = self.client.post(f'/admin/faculty/edit/{fac.id}', data={
            'name': 'Dr. Test Professor Updated',
            'email': fac.email,
            'mobile': '9842108888',
            'designation': 'Professor',
            'department_id': cse_dept.id,
            'qualification': 'Ph.D., PostDoc'
        }, follow_redirects=True)
        self.assertEqual(res_edit.status_code, 200)

        db.session.expire_all()
        fac_edited = Faculty.query.get(fac.id)
        self.assertEqual(fac_edited.name, 'Dr. Test Professor Updated')
        self.assertEqual(fac_edited.mobile, '9842108888')

        # Toggle Active
        self.client.post(f'/admin/faculty/toggle/{fac.id}', follow_redirects=True)
        db.session.expire_all()
        fac_toggled = Faculty.query.get(fac.id)
        self.assertFalse(fac_toggled.is_active)

    def test_admin_college_location_management(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})

        # Update college location
        res = self.client.post('/admin/college-location', data={
            'college_name': 'Hindusthan Institute of Technology',
            'address_line': 'Othakkalmandapam, Pollachi Highway',
            'city': 'Coimbatore',
            'district': 'Coimbatore',
            'state': 'Tamil Nadu',
            'pincode': '641032',
            'latitude': '10.9008',
            'longitude': '76.9942',
            'official_phone': '+91 422 2930 216',
            'official_email': 'info@hit.edu.in',
            'website': 'https://hit.edu.in',
            'emergency_contact': '+91 422 2611833'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)

        db.session.expire_all()
        loc = CollegeLocation.query.first()
        self.assertIsNotNone(loc)
        self.assertAlmostEqual(loc.latitude, 10.9008, places=4)
        self.assertAlmostEqual(loc.longitude, 76.9942, places=4)

    def test_student_blocked_from_admin_crud_endpoints(self):
        # Login as Student
        self.client.post('/login/STUDENT', data={'username': '25CSE001', 'password': 'HIT3210'})

        # Try to post to department creation
        res = self.client.post('/admin/departments', data={'code': 'HACK', 'name': 'Hack Dept'})
        self.assertIn(res.status_code, [302, 403])

        db.session.expire_all()
        hack_dept = Department.query.filter_by(code='HACK').first()
        self.assertIsNone(hack_dept)

    def test_admin_dashboard_kpi_cards_and_navigation(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})
        res = self.client.get('/admin/dashboard')
        self.assertEqual(res.status_code, 200)

        # Verify all KPI card links are present in the response HTML
        self.assertIn(b'/admin/students', res.data)
        self.assertIn(b'/admin/faculty', res.data)
        self.assertIn(b'/admin/hods', res.data)
        self.assertIn(b'/admin/departments', res.data)
        self.assertIn(b'/admin/students?filter_type=low_attn', res.data)
        self.assertIn(b'/admin/users', res.data)
        self.assertIn(b'recentActivityModal', res.data)

        # Verify all 6 portal cards are present
        self.assertIn(b'Student Management', res.data)
        self.assertIn(b'Faculty Management', res.data)
        self.assertIn(b'HOD Management', res.data)
        self.assertIn(b'Department Management', res.data)
        self.assertIn(b'Profile Synchronization Hub', res.data)
        self.assertIn(b'College Location & GPS', res.data)

    def test_admin_low_attendance_filter_query_params(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})

        # Test filter_type=low_attn
        res1 = self.client.get('/admin/students?filter_type=low_attn')
        self.assertEqual(res1.status_code, 200)
        self.assertIn(b'Low Attn (&lt;75%)', res1.data)

        # Test attendance=below-75 query param
        res2 = self.client.get('/admin/students?attendance=below-75')
        self.assertEqual(res2.status_code, 200)
        self.assertIn(b'Low Attn (&lt;75%)', res2.data)

    def test_admin_user_account_management_and_toggle(self):
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})

        # Get users page
        res = self.client.get('/admin/users')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'User Account Security & Access Management', res.data)
        self.assertIn(b'admin', res.data)

        # Find a non-admin user
        user = User.query.filter(User.username != 'admin').first()
        self.assertIsNotNone(user)
        orig_status = user.is_active

        # Toggle user status
        res_toggle = self.client.post(f'/admin/user/toggle/{user.id}', follow_redirects=True)
        self.assertEqual(res_toggle.status_code, 200)

        db.session.expire_all()
        user_after = User.query.get(user.id)
        self.assertEqual(user_after.is_active, not orig_status)

        # Toggle back
        self.client.post(f'/admin/user/toggle/{user.id}', follow_redirects=True)
        db.session.expire_all()
        user_restored = User.query.get(user.id)
        self.assertEqual(user_restored.is_active, orig_status)

if __name__ == '__main__':
    unittest.main()

