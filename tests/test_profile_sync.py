import unittest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student, Faculty, User
from services.student_service import update_student, upload_student_photo, delete_student_photo
from services.faculty_service import update_faculty, upload_faculty_photo, delete_faculty_photo

class TestProfileSynchronization(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_student_profile_sync(self):
        # Admin edits student profile
        stud = Student.query.filter_by(register_no='25CSE001').first()
        self.assertIsNotNone(stud)

        update_student(stud.id, {
            'name': 'Babish K Synchronized',
            'whatsapp': '9876500000',
            'blood_group': 'B+'
        })

        db.session.expire_all()
        # Login as Student and fetch dashboard
        self.client.post('/login/STUDENT', data={'username': '25CSE001', 'password': 'HIT3210'})
        res = self.client.get('/student/dashboard')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Babish K Synchronized', res.data)

    def test_faculty_profile_sync(self):
        # Admin edits faculty profile
        fac = Faculty.query.filter_by(faculty_id_code='FAC002').first()
        self.assertIsNotNone(fac)

        update_faculty(fac.id, {
            'name': 'Prof. Priya Raman Synchronized',
            'mobile': '9842199999',
            'qualification': 'M.E., Ph.D. (IIT)'
        })

        db.session.expire_all()
        # Login as Faculty and fetch profile page
        self.client.post('/login/FACULTY', data={'username': 'FAC002', 'password': 'faculty123'})
        res = self.client.get('/faculty/profile')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Prof. Priya Raman Synchronized', res.data)
        self.assertIn(b'M.E., Ph.D. (IIT)', res.data)

    def test_hod_profile_sync(self):
        # Admin edits HOD profile
        hod = Faculty.query.filter_by(is_hod=True).first()
        self.assertIsNotNone(hod)

        update_faculty(hod.id, {
            'name': 'Dr. Arun Kumar Senior HOD',
            'specialization': 'Cloud & High Performance Computing'
        })

        db.session.expire_all()
        # Login as HOD and fetch profile page
        self.client.post('/login/HOD', data={'username': hod.faculty_id_code, 'password': 'faculty123'})
        res = self.client.get('/hod/profile')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Dr. Arun Kumar Senior HOD', res.data)
        self.assertTrue(
            b'Cloud &amp; High Performance Computing' in res.data or
            b'Cloud & High Performance Computing' in res.data
        )

    def test_photo_upload_and_removal(self):
        fac = Faculty.query.filter_by(faculty_id_code='FAC002').first()
        self.assertIsNotNone(fac)

        # Upload Photo
        upload_faculty_photo(fac.id, 'uploads/profiles/fac_test.jpg')
        db.session.expire_all()
        fac_check = Faculty.query.get(fac.id)
        self.assertEqual(fac_check.photo_path, 'uploads/profiles/fac_test.jpg')

        # Remove Photo
        delete_faculty_photo(fac.id)
        db.session.expire_all()
        fac_check2 = Faculty.query.get(fac.id)
        self.assertIsNone(fac_check2.photo_path)

if __name__ == '__main__':
    unittest.main()
