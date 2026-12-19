import unittest
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Role, User, Department, Student, Faculty, Year, Section

class TestDatabaseModels(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_role_and_user_creation(self):
        role = Role.query.filter_by(name='TEST_ROLE').first()
        if not role:
            role = Role(name='TEST_ROLE', description='Test Role')
            db.session.add(role)
            db.session.commit()

        user = User.query.filter_by(username='testuser').first()
        if not user:
            user = User(username='testuser', password_hash='hash123', role_id=role.id)
            db.session.add(user)
            db.session.commit()

        fetched_user = User.query.filter_by(username='testuser').first()
        self.assertIsNotNone(fetched_user)
        self.assertEqual(fetched_user.role.name, 'TEST_ROLE')

    def test_department_and_student_relationship(self):
        role = Role.query.filter_by(name='STUDENT').first()
        if not role:
            role = Role(name='STUDENT', description='Student')
            db.session.add(role)
            db.session.commit()
        
        dept = Department.query.filter_by(code='CSE_TEST').first()
        if not dept:
            dept = Department(code='CSE_TEST', name='Computer Science Test')
            db.session.add(dept)
            db.session.commit()

        yr = Year.query.filter_by(year_number=2).first()
        sec = Section.query.filter_by(section_name='A').first()

        user = User.query.filter_by(username='25CSE999').first()
        if not user:
            user = User(username='25CSE999', password_hash='hash123', role_id=role.id)
            db.session.add(user)
            db.session.commit()

        student = Student.query.filter_by(register_no='25CSE999').first()
        if not student:
            student = Student(
                user_id=user.id,
                register_no='25CSE999',
                name='Test Student',
                department_id=dept.id,
                year_id=yr.id,
                section_id=sec.id
            )
            db.session.add(student)
            db.session.commit()

        fetched_student = Student.query.filter_by(register_no='25CSE999').first()
        self.assertIsNotNone(fetched_student)
        self.assertEqual(fetched_student.department.code, 'CSE_TEST')
        self.assertEqual(fetched_student.year.year_name, 'II Year')
        self.assertEqual(fetched_student.section.section_name, 'A')

if __name__ == '__main__':
    unittest.main()
