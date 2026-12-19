import unittest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from run import create_app
from database.models import db, User, Role, Department, Faculty, Student, AttendanceRecord, AttendanceSession

class TestHodSummaryCards(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def login_as_user(self, username, role_name='HOD'):
        user = User.query.filter_by(username=username).first()
        self.assertIsNotNone(user, f"User {username} should exist")
        with self.client.session_transaction() as sess:
            sess['user_id'] = user.id
            sess['username'] = user.username
            sess['role'] = role_name
            sess['must_change_password'] = False
            if user.faculty_profile:
                sess['faculty_id'] = user.faculty_profile.id
                sess['department_id'] = user.faculty_profile.department_id
        return user

    def test_01_ece_hod_summary_cards(self):
        """Test summary cards for ECE HOD (FAC003)."""
        self.login_as_user('FAC003')
        resp = self.client.get('/hod/dashboard')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # Check department header
        self.assertIn('HOD Command Center · ECE', html)

        # 1. Total Students: 1 (25ECE015)
        self.assertIn('TOTAL STUDENTS', html)
        self.assertIn('<div class="kpi-value text-white">1</div>', html)

        # 2. Dept Faculty: 1 (FAC003)
        self.assertIn('DEPT FACULTY', html)
        self.assertIn('<div class="kpi-value text-white">1</div>', html)

        # 3. Avg Attendance: 0.0% (no attendance conducted for ECE active students)
        self.assertIn('AVG ATTENDANCE', html)
        self.assertIn('0.0%', html)

        # 4. Avg CGPA: 8.25
        self.assertIn('AVG CGPA', html)
        self.assertIn('8.25', html)

        # 5. Low Attendance: 0
        self.assertIn('LOW ATTENDANCE', html)
        self.assertIn('<div class="kpi-value text-danger">0</div>', html)

        # 6. High CGPA: 0 (8.25 < 8.5)
        self.assertIn('HIGH CGPA (&ge;8.5)', html)
        self.assertIn('<div class="kpi-value text-success">0</div>', html)

        # Check clickable link anchors
        self.assertIn('href="/hod/students"', html)
        self.assertIn('href="/hod/faculty"', html)
        self.assertIn('href="/hod/students?filter_type=low_attn"', html)
        self.assertIn('href="/hod/students?filter_type=high_cgpa"', html)
        self.assertIn('href="/hod/students?sort_by=cgpa_desc"', html)
        self.assertIn('kpi-clickable', html)

    def test_02_cse_hod_summary_cards(self):
        """Test summary cards for CSE HOD (FAC001)."""
        self.login_as_user('FAC001')
        resp = self.client.get('/hod/dashboard')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # Check department header
        self.assertIn('HOD Command Center · CSE', html)

        # 1. Total Students: 3
        self.assertIn('<div class="kpi-value text-white">3</div>', html)

        # 2. Dept Faculty: 2
        self.assertIn('<div class="kpi-value text-white">2</div>', html)

        # 3. Avg Attendance (computed from seeded records so it's weekday-independent)
        cse_dept = Department.query.filter_by(code='CSE').first()
        cse_students = Student.query.filter_by(
            department_id=cse_dept.id, is_deleted=False, is_discontinued=False
        ).all()
        att_pcts = []
        for s in cse_students:
            recs = AttendanceRecord.query.filter_by(student_id=s.id).all()
            if recs:
                pres = sum(1 for r in recs if r.status in ['PRESENT', 'OD'])
                att_pcts.append((pres / len(recs)) * 100.0)
        expected_avg_att = round(sum(att_pcts) / len(att_pcts), 1) if att_pcts else 0.0
        self.assertIn(f"{expected_avg_att:.1f}%", html)

        # 4. Avg CGPA: 8.18
        self.assertIn('8.18', html)

        # 5. Low Attendance: 1 (25CSE002 has 62.5% < 75%)
        self.assertIn('<div class="kpi-value text-danger">1</div>', html)

        # 6. High CGPA: 2 (25CSE001: 8.65, 25CSE003: 9.10)
        self.assertIn('<div class="kpi-value text-success">2</div>', html)

    def test_03_hod_students_filter_low_attendance(self):
        """Test clicking Low Attendance card filters students correctly."""
        self.login_as_user('FAC001')
        resp = self.client.get('/hod/students?filter_type=low_attn')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # Should only contain 25CSE002 (Arunachalam M) with low attendance
        self.assertIn('25CSE002', html)
        self.assertNotIn('25CSE001', html)
        self.assertNotIn('25CSE003', html)

    def test_04_hod_students_filter_high_cgpa(self):
        """Test clicking High CGPA card filters students correctly."""
        self.login_as_user('FAC001')
        resp = self.client.get('/hod/students?filter_type=high_cgpa')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # Should contain 25CSE001 and 25CSE003 (both >= 8.5)
        self.assertIn('25CSE001', html)
        self.assertIn('25CSE003', html)
        self.assertNotIn('25CSE002', html)

    def test_05_hod_students_sort_cgpa(self):
        """Test clicking Avg CGPA card sorts students descending."""
        self.login_as_user('FAC001')
        resp = self.client.get('/hod/students?sort_by=cgpa_desc')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # 25CSE003 (9.10) should appear before 25CSE001 (8.65) and 25CSE002 (6.80)
        pos_rahul = html.find('25CSE003')
        pos_babish = html.find('25CSE001')
        pos_arun = html.find('25CSE002')
        self.assertTrue(pos_rahul != -1 and pos_babish != -1 and pos_arun != -1)
        self.assertTrue(pos_rahul < pos_babish < pos_arun)

    def test_06_aids_hod_empty_states(self):
        """Test summary cards for AIDS HOD (FAC004) with no students."""
        self.login_as_user('FAC004')
        resp = self.client.get('/hod/dashboard')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # Check department header
        self.assertIn('HOD Command Center · AIDS', html)

        # 1. Total Students: 0
        self.assertIn('TOTAL STUDENTS', html)
        self.assertIn('<div class="kpi-value text-white">0</div>', html)

        # 2. Dept Faculty: 1
        self.assertIn('DEPT FACULTY', html)
        self.assertIn('<div class="kpi-value text-white">1</div>', html)

        # 3. Avg Attendance: 0.0%
        self.assertIn('AVG ATTENDANCE', html)
        self.assertIn('0.0%', html)

        # 4. Avg CGPA: 0.00
        self.assertIn('AVG CGPA', html)
        self.assertIn('0.00', html)

        # 5. Low Attendance: 0
        self.assertIn('LOW ATTENDANCE', html)
        self.assertIn('<div class="kpi-value text-danger">0</div>', html)

        # 6. High CGPA: 0
        self.assertIn('HIGH CGPA (&ge;8.5)', html)
        self.assertIn('<div class="kpi-value text-success">0</div>', html)

if __name__ == '__main__':
    unittest.main()

