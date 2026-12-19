import unittest
import os
import sys
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from run import create_app
from database.models import User, Student

class TestStudentModalTheme(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def set_admin_session(self):
        admin_user = User.query.filter_by(username='admin').first()
        with self.client.session_transaction() as sess:
            sess['user_id'] = admin_user.id if admin_user else 1
            sess['username'] = 'admin'
            sess['role'] = 'ADMIN'

    def test_01_modal_markup_and_tabs(self):
        """Verify Student Management page contains all 6 modal tabs and essential IDs."""
        self.set_admin_session()
        resp = self.client.get('/admin/students')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')

        # Verify Modal exists
        self.assertIn('studentDetailsModal', html)
        self.assertIn('student-details-modal', html)

        # Verify 6 Tabs exist
        self.assertIn('tab-overview', html)
        self.assertIn('tab-personal', html)
        self.assertIn('tab-contact', html)
        self.assertIn('tab-academic', html)
        self.assertIn('tab-timetable', html)
        self.assertIn('tab-marksheets', html)

        # Verify Profile Card IDs
        self.assertIn('m_student_name', html)
        self.assertIn('m_student_reg', html)
        self.assertIn('m_residence_badge', html)
        self.assertIn('m_kpi_att', html)
        self.assertIn('m_kpi_cgpa', html)
        self.assertIn('m_btn_whatsapp', html)
        self.assertIn('m_btn_map', html)

        # Verify Aadhaar Vault
        self.assertIn('aadhaar-vault-box', html)
        self.assertIn('btnToggleAadhaarHeader', html)

    def test_02_css_theme_coverage(self):
        """Verify theme-light.css contains exhaustive Light and Dark rules for student-details-modal."""
        css_path = os.path.join(os.path.dirname(__file__), '..', 'static', 'css', 'theme-light.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()

        # Light Theme rules
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-content', css)
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-header', css)
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-profile-card', css)
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-section-card', css)
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-detail-pill', css)
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-nav-pills .nav-link', css)
        self.assertIn('html[data-theme="light"] .student-details-modal .modal-marksheet-card', css)
        self.assertIn('html[data-theme="light"] .student-details-modal table', css)
        self.assertIn('html[data-theme="light"] .student-details-modal #m_tt_today_container', css)
        self.assertIn('html[data-theme="light"] .student-details-modal #m_tt_weekly_tbody', css)

        # Dark Theme rules
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-content', css)
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-header', css)
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-profile-card', css)
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-section-card', css)
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-detail-pill', css)
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-nav-pills .nav-link', css)
        self.assertIn('html[data-theme="dark"] .student-details-modal .modal-marksheet-card', css)

    def test_03_student_details_api(self):
        """Verify API response for student details."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        self.assertIsNotNone(student)

        resp = self.client.get(f'/api/admin/students/{student.id}/full-details')
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data['success'])
        self.assertIn('student', data)
        self.assertIn('personal', data)
        self.assertIn('contact', data)
        self.assertIn('family', data)
        self.assertIn('address', data)
        self.assertIn('academic', data)
        self.assertIn('attendance', data)
        self.assertIn('timetable', data)
        self.assertIn('marksheets', data)

if __name__ == '__main__':
    unittest.main()
