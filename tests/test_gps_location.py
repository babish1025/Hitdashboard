import unittest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, CollegeLocation
from services.location_service import get_college_location, update_college_location

class TestGPSLocationAndPermissions(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_admin_gps_access(self):
        # Login as Admin
        self.client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})
        res_page = self.client.get('/admin/gps')
        self.assertEqual(res_page.status_code, 200)

        res_api = self.client.get('/api/college-location')
        self.assertEqual(res_api.status_code, 200)
        data = res_api.get_json()
        self.assertTrue(data['success'])
        self.assertEqual(data['college_name'], 'Hindusthan Institute of Technology')

    def test_faculty_gps_access(self):
        # Login as Faculty
        self.client.post('/login/FACULTY', data={'username': 'FAC002', 'password': 'faculty123'})
        res_page = self.client.get('/faculty/gps')
        self.assertEqual(res_page.status_code, 200)

        res_api = self.client.get('/api/college-location')
        self.assertEqual(res_api.status_code, 200)
        data = res_api.get_json()
        self.assertTrue(data['success'])

    def test_hod_gps_access(self):
        # Login as HOD
        self.client.post('/login/HOD', data={'username': 'FAC001', 'password': 'faculty123'})
        res_page = self.client.get('/hod/gps')
        self.assertEqual(res_page.status_code, 200)

        res_api = self.client.get('/api/college-location')
        self.assertEqual(res_api.status_code, 200)
        data = res_api.get_json()
        self.assertTrue(data['success'])

    def test_student_gps_forbidden(self):
        # Login as Student
        self.client.post('/login/STUDENT', data={'username': '25CSE001', 'password': 'HIT3210'})

        # Student cannot access /admin/gps
        res_admin_gps = self.client.get('/admin/gps')
        self.assertEqual(res_admin_gps.status_code, 403)

        # Student cannot access /faculty/gps
        res_fac_gps = self.client.get('/faculty/gps')
        self.assertEqual(res_fac_gps.status_code, 403)

        # Student cannot access /hod/gps
        res_hod_gps = self.client.get('/hod/gps')
        self.assertEqual(res_hod_gps.status_code, 403)

        # Student cannot access /api/college-location
        res_api = self.client.get('/api/college-location')
        self.assertEqual(res_api.status_code, 403)

        # Student cannot access /api/college-contact
        res_contact = self.client.get('/api/college-contact')
        self.assertEqual(res_contact.status_code, 403)

    def test_unauthenticated_gps_access(self):
        # No login
        res_page = self.client.get('/admin/gps')
        self.assertIn(res_page.status_code, [302, 401])

        res_api = self.client.get('/api/college-location')
        self.assertIn(res_api.status_code, [302, 401])

    def test_coordinate_validation(self):
        # Invalid Latitude > 90
        success, err = update_college_location({'latitude': 105.0, 'longitude': 76.99})
        self.assertFalse(success)
        self.assertIn('between -90.0 and 90.0', err)

        # Invalid Longitude < -180
        success, err = update_college_location({'latitude': 10.9, 'longitude': -200.0})
        self.assertFalse(success)
        self.assertIn('between -180.0 and 180.0', err)

        # Valid Coordinates
        success, msg = update_college_location({'latitude': 10.9008, 'longitude': 76.9942})
        self.assertTrue(success)

if __name__ == '__main__':
    unittest.main()
