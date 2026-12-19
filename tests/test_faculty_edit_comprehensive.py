import os
import io
import unittest
from datetime import date, datetime
from run import create_app
from database.models import db, Faculty, User, Role, Department, Student
from services.faculty_service import update_faculty

class TestFacultyEditComprehensive(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.client = self.app.test_client()

        # Ensure FAC005 exists in the isolated test DB
        if not Faculty.query.filter_by(faculty_id_code='FAC005').first():
            role = Role.query.filter_by(name='FACULTY').first()
            dept = Department.query.filter_by(code='CSE').first()
            user = User(username='FAC005', password_hash='hash123', role_id=role.id)
            db.session.add(user)
            db.session.commit()
            fac = Faculty(
                user_id=user.id,
                faculty_id_code='FAC005',
                name='Prof. Test Faculty 5',
                email='fac005@hit.edu.in',
                mobile='9842100005',
                department_id=dept.id,
                designation='Assistant Professor',
                is_active=True
            )
            db.session.add(fac)
            db.session.commit()

    def tearDown(self):
        self.app_context.pop()

    def test_01_update_all_missing_faculty_fields_fac005(self):
        """Test updating all new faculty fields on FAC005 and verifying persistence."""
        fac = Faculty.query.filter_by(faculty_id_code='FAC005').first()
        self.assertIsNotNone(fac, "FAC005 faculty record must exist.")

        initial_id = fac.id
        initial_code = fac.faculty_id_code

        update_data = {
            'name': 'Dr. Babish K',
            'faculty_id_code': 'HACKED_ID',  # Should be ignored (read-only)
            'dob': '1985-06-15',
            'gender': 'Male',
            'blood_group': 'B+',
            'email': 'babish.updated@hit.edu.in',
            'mobile': '9876543210',
            'whatsapp': '9876543210',
            'department_id': fac.department_id,
            'designation': 'Associate Professor',
            'qualification': 'Ph.D., M.Tech (CSE)',
            'specialization': 'Cloud Computing & Cyber Security',
            'experience': '12 Years',
            'joining_date': '2018-08-01',
            'district': 'Coimbatore',
            'state': 'Tamil Nadu',
            'pincode': '641032',
            'communication_address': 'HIT Staff Quarters, Block C-302, Pollachi Highway, Coimbatore',
            'is_active': '1'
        }

        success, msg = update_faculty(fac.id, update_data)
        self.assertTrue(success, f"Update failed: {msg}")

        # Reload from DB
        db.session.expire_all()
        updated_fac = Faculty.query.get(initial_id)

        # Assert all fields updated properly
        self.assertEqual(updated_fac.name, 'Dr. Babish K')
        self.assertEqual(updated_fac.faculty_id_code, initial_code, "Faculty ID code must remain read-only.")
        self.assertEqual(updated_fac.dob, date(1985, 6, 15))
        self.assertEqual(updated_fac.gender, 'Male')
        self.assertEqual(updated_fac.blood_group, 'B+')
        self.assertEqual(updated_fac.email, 'babish.updated@hit.edu.in')
        self.assertEqual(updated_fac.mobile, '9876543210')
        self.assertEqual(updated_fac.whatsapp, '9876543210')
        self.assertEqual(updated_fac.designation, 'Associate Professor')
        self.assertEqual(updated_fac.qualification, 'Ph.D., M.Tech (CSE)')
        self.assertEqual(updated_fac.specialization, 'Cloud Computing & Cyber Security')
        self.assertEqual(updated_fac.experience, '12 Years')
        self.assertEqual(updated_fac.joining_date, date(2018, 8, 1))
        self.assertEqual(updated_fac.district, 'Coimbatore')
        self.assertEqual(updated_fac.state, 'Tamil Nadu')
        self.assertEqual(updated_fac.pincode, '641032')
        self.assertEqual(updated_fac.communication_address, 'HIT Staff Quarters, Block C-302, Pollachi Highway, Coimbatore')
        self.assertTrue(updated_fac.is_active)

    def test_02_status_synchronization_with_user_account(self):
        """Test that deactivating/reactivating faculty syncs with user login account."""
        fac = Faculty.query.filter_by(faculty_id_code='FAC005').first()
        self.assertIsNotNone(fac)

        # Deactivate
        ok, msg = update_faculty(fac.id, {'is_active': '0'})
        self.assertTrue(ok)
        db.session.expire_all()
        fac_check = Faculty.query.get(fac.id)
        self.assertFalse(fac_check.is_active)
        if fac_check.user:
            self.assertFalse(fac_check.user.is_active)

        # Reactivate
        ok2, msg2 = update_faculty(fac.id, {'is_active': '1'})
        self.assertTrue(ok2)
        db.session.expire_all()
        fac_check2 = Faculty.query.get(fac.id)
        self.assertTrue(fac_check2.is_active)
        if fac_check2.user:
            self.assertTrue(fac_check2.user.is_active)

    def test_03_photo_upload_retention_and_removal(self):
        """Test photo upload, preserving photo when none uploaded, and photo removal."""
        fac = Faculty.query.filter_by(faculty_id_code='FAC005').first()
        self.assertIsNotNone(fac)

        # 1. Upload mock photo
        class MockFile:
            def __init__(self, filename, content=b'fake image data'):
                self.filename = filename
                self.content = content
                self.bio = io.BytesIO(content)

            def seek(self, offset, whence=0):
                return self.bio.seek(offset, whence)

            def tell(self):
                return self.bio.tell()

            def save(self, path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'wb') as f:
                    f.write(self.content)

        photo = MockFile('test_faculty_photo.jpg', b'dummy_jpeg_binary_data')
        ok, msg = update_faculty(fac.id, {'name': fac.name}, photo_file=photo)
        self.assertTrue(ok, f"Photo upload failed: {msg}")

        db.session.expire_all()
        fac_with_photo = Faculty.query.get(fac.id)
        self.assertIsNotNone(fac_with_photo.photo_path)
        self.assertTrue(fac_with_photo.photo_path.startswith('uploads/profiles/faculty_FAC005_'))

        saved_path = fac_with_photo.photo_path

        # 2. Update other fields without photo - old photo must be preserved
        ok2, msg2 = update_faculty(fac.id, {'experience': '15 Years'}, photo_file=None)
        self.assertTrue(ok2)
        db.session.expire_all()
        fac_preserved = Faculty.query.get(fac.id)
        self.assertEqual(fac_preserved.photo_path, saved_path, "Photo must be preserved when no replacement uploaded.")

        # 3. Remove photo
        ok3, msg3 = update_faculty(fac.id, {'remove_photo': '1'})
        self.assertTrue(ok3)
        db.session.expire_all()
        fac_no_photo = Faculty.query.get(fac.id)
        self.assertIsNone(fac_no_photo.photo_path, "Photo must be cleared when remove_photo is requested.")

    def test_04_validation_rules(self):
        """Test server-side validation for PIN code, email, phone, past date of birth, etc."""
        fac = Faculty.query.filter_by(faculty_id_code='FAC005').first()
        self.assertIsNotNone(fac)

        # Invalid PIN code (not 6 digits)
        ok, msg = update_faculty(fac.id, {'pincode': '12345'})
        self.assertFalse(ok)
        self.assertIn("PIN code must be exactly 6 digits", msg)

        # Invalid Email format
        ok, msg = update_faculty(fac.id, {'email': 'invalid-email-address'})
        self.assertFalse(ok)
        self.assertIn("valid email address", msg)

        # Invalid Mobile number (too short)
        ok, msg = update_faculty(fac.id, {'mobile': '123'})
        self.assertFalse(ok)
        self.assertIn("valid 10-digit mobile number", msg)

        # Future Date of Birth
        ok, msg = update_faculty(fac.id, {'dob': '2099-01-01'})
        self.assertFalse(ok)
        self.assertIn("valid past date", msg)

        # Non-existent department
        ok, msg = update_faculty(fac.id, {'department_id': 999999})
        self.assertFalse(ok)
        self.assertIn("department does not exist", msg)

    def test_05_student_and_other_records_untouched(self):
        """Confirm that student records and other faculty records remain unchanged."""
        students_count_before = Student.query.count()
        faculties_count_before = Faculty.query.count()

        fac1 = Faculty.query.filter_by(faculty_id_code='FAC001').first()
        fac1_orig_name = fac1.name if fac1 else None

        # Update FAC005
        fac5 = Faculty.query.filter_by(faculty_id_code='FAC005').first()
        if fac5:
            update_faculty(fac5.id, {'district': 'Coimbatore', 'state': 'Tamil Nadu'})

        students_count_after = Student.query.count()
        faculties_count_after = Faculty.query.count()

        self.assertEqual(students_count_before, students_count_after)
        self.assertEqual(faculties_count_before, faculties_count_after)

        if fac1:
            fac1_after = Faculty.query.filter_by(faculty_id_code='FAC001').first()
            self.assertEqual(fac1_orig_name, fac1_after.name)

if __name__ == '__main__':
    unittest.main()
