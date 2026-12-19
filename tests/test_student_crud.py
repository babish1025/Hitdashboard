import unittest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student
from services.student_service import (
    create_student, update_student, soft_delete_student, restore_student, permanently_delete_student
)

class TestStudentCRUD(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_create_student_and_duplicate_prevention(self):
        data = {
            'register_no': '25TEST888',
            'name': 'Test Student CRUD',
            'department_id': 1,
            'year_id': 2,
            'section_id': 1,
            'whatsapp': '9876543210',
            'dob': '2005-05-15'
        }
        stud, err = create_student(data)
        self.assertIsNotNone(stud)
        self.assertIsNone(err)
        self.assertEqual(stud.register_no, '25TEST888')

        # Test duplicate register number prevention
        dup_stud, dup_err = create_student(data)
        self.assertIsNone(dup_stud)
        self.assertIn('already exists', dup_err)

        # Cleanup
        permanently_delete_student(stud.id)

    def test_soft_delete_and_restore(self):
        data = {
            'register_no': '25TEST777',
            'name': 'Test Student Trash',
            'department_id': 1,
            'year_id': 2,
            'section_id': 1,
            'whatsapp': '9876543210',
            'dob': '2005-05-15'
        }
        stud, _ = create_student(data)
        self.assertIsNotNone(stud)

        # Soft Delete
        soft_delete_student(stud.id)
        fetched = Student.query.get(stud.id)
        self.assertTrue(fetched.is_deleted)

        # Restore
        restore_student(stud.id)
        fetched_after = Student.query.get(stud.id)
        self.assertFalse(fetched_after.is_deleted)

        # Cleanup
        permanently_delete_student(stud.id)

if __name__ == '__main__':
    unittest.main()
