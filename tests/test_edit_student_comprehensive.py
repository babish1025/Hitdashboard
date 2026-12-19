import unittest
import os
import sys
import json
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from run import create_app
from database.models import db, User, Role, Student, StudentAddress, StudentParent, Department, Year, Section

class TestComprehensiveEditStudent(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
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

    def test_01_modal_markup_and_script_included(self):
        """Verify 6-tab Edit Student modal and JS asset exist in admin students page."""
        self.set_admin_session()
        res = self.client.get('/admin/students')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')

        self.assertIn('id="masterEditStudentModal"', html)
        self.assertIn('student-edit-modal.js', html)
        self.assertIn('tab-btn-edit-basic', html)
        self.assertIn('tab-btn-edit-contact', html)
        self.assertIn('tab-btn-edit-address', html)
        self.assertIn('tab-btn-edit-academic', html)
        self.assertIn('tab-btn-edit-review', html)
        self.assertIn('openMasterEditStudentModal', html)
        self.assertIn('name="aadhaar_no"', html)
        self.assertIn('name="comm_door"', html)
        self.assertIn('name="perm_door"', html)
        self.assertIn('name="father_name"', html)
        self.assertIn('communication and permanent addresses', html)

    def test_add_student_form_saves_aadhaar_and_communication_address(self):
        """New-student form details appear in the data used by the student view."""
        self.set_admin_session()
        department = Department.query.filter_by(code='CSE').first()
        year = Year.query.filter_by(year_number=2).first()
        section = Section.query.filter_by(section_name='A').first()
        register_no = '31ADDDETAIL001'

        response = self.client.post('/admin/students', data={
            'register_no': register_no,
            'name': 'Full Details Student',
            'department_id': str(department.id),
            'degree': 'B.E.',
            'admission_year': '2025',
            'academic_year_label': '2025-2026',
            'year_id': str(year.id),
            'semester': '3',
            'section_id': str(section.id),
            'student_type': 'Day Scholar',
            'enrollment_status': 'Active Enrolled',
            'dob': '2005-01-15',
            'gender': 'Female',
            'mobile': '9876501234',
            'whatsapp': '9876501234',
            'aadhaar_no': '123456789012',
            'father_name': 'Parent Name',
            'comm_door': '12/A',
            'comm_city': 'Coimbatore',
            'comm_district': 'Coimbatore',
            'comm_state': 'Tamil Nadu',
            'comm_pincode': '641004',
            'same_as_comm': 'true'
        })
        self.assertEqual(response.status_code, 200)

        student = Student.query.filter_by(register_no=register_no).first()
        self.assertIsNotNone(student)
        self.assertEqual(student.aadhaar_no, '123456789012')
        self.assertEqual(student.parents.father_name, 'Parent Name')
        communication = next(
            address for address in student.addresses
            if address.address_type == 'COMMUNICATION'
        )
        self.assertEqual(communication.city, 'Coimbatore')
        self.assertEqual(communication.pincode, '641004')

        details_response = self.client.get(
            f'/api/admin/students/{student.id}/full-details'
        )
        self.assertEqual(details_response.status_code, 200)
        details = details_response.get_json()
        self.assertEqual(details['personal']['aadhaar_masked'], 'XXXX XXXX 9012')
        self.assertEqual(details['address']['communication']['city'], 'Coimbatore')

    def test_register_number_is_editable_and_updates_login_username(self):
        """Changing the register number through the edit form updates the linked login."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        self.assertIsNotNone(student)

        page = self.client.get('/admin/students')
        html = page.data.decode('utf-8')
        register_input = next(
            line for line in html.splitlines() if 'id="edit_register_no"' in line
        )
        self.assertNotIn('readonly', register_input)

        new_register_no = f"31EDIT{student.id:03d}"
        response = self.client.post(
            f'/api/admin/students/{student.id}/edit',
            data={'register_no': new_register_no}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(student.register_no, new_register_no)
        self.assertEqual(student.user.username, new_register_no)

    def test_02_edit_student_all_fields_success(self):
        """Verify API successfully updates all fields across 6 tabs in one transaction."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        self.assertIsNotNone(student)
        st_id = student.id

        # Preserve initial attendance & CGPA to test integrity
        initial_cgpa = student.cgpa

        payload = {
            'name': 'Aravind Kumar Upgraded',
            'register_no': student.register_no,
            'dob': '2004-05-15',
            'gender': 'Male',
            'blood_group': 'O+',
            'community': 'BC',
            'quota': 'Management',
            'student_type': 'Hosteller',
            'hostel_name': 'Kaveri Hostel Block B',
            'room_no': '408',
            'native_place': 'Madurai',
            'aadhaar_no': '987654321098',
            'mobile': '9876543210',
            'whatsapp': '9876543210',
            'email': 'aravind.upgraded@hitech.ac.in',
            'father_name': 'Mr. Kumarasamy',
            'father_occupation': 'Business',
            'father_mobile': '9842100001',
            'father_whatsapp': '9842100001',
            'mother_name': 'Mrs. Lakshmi',
            'mother_occupation': 'Teacher',
            'mother_mobile': '9842100002',
            'guardian_name': 'Mr. Sundaram',
            'guardian_relation': 'Uncle',
            'guardian_mobile': '9842100003',
            'comm_door': '45/B',
            'comm_street': 'Gandhi Nagar 2nd Street',
            'comm_area': 'Peelamedu',
            'comm_village': 'Peelamedu',
            'comm_city': 'Coimbatore',
            'comm_taluk': 'Coimbatore South',
            'comm_district': 'Coimbatore',
            'comm_state': 'Tamil Nadu',
            'comm_pincode': '641004',
            'same_as_comm': 'true',
            'department_id': str(student.department_id),
            'degree': 'B.E.',
            'admission_year': '2025',
            'academic_year_label': '2025-2026',
            'year_id': str(student.year_id),
            'semester': '2',
            'section_id': str(student.section_id),
            'admission_no': 'ADM2025999',
            'admission_date': '2025-08-10',
            'admission_category': 'Regular',
            'college_id_card': 'HIT25999',
            'status': 'Active Enrolled'
        }

        res = self.client.post(f'/api/admin/students/{st_id}/edit', data=payload)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['success'])

        # Verify in database
        updated_student = Student.query.get(st_id)
        self.assertEqual(updated_student.name, 'Aravind Kumar Upgraded')
        self.assertEqual(str(updated_student.dob), '2004-05-15')
        self.assertEqual(updated_student.blood_group, 'O+')
        self.assertEqual(updated_student.student_type, 'Hosteller')
        self.assertEqual(updated_student.hostel_name, 'Kaveri Hostel Block B')
        self.assertEqual(updated_student.room_no, '408')
        self.assertEqual(updated_student.native_place, 'Madurai')
        self.assertEqual(updated_student.aadhaar_no, '987654321098')
        self.assertEqual(updated_student.mobile, '9876543210')
        self.assertEqual(updated_student.email, 'aravind.upgraded@hitech.ac.in')
        self.assertEqual(updated_student.admission_no, 'ADM2025999')
        self.assertEqual(updated_student.college_id_card, 'HIT25999')

        # Verify parents
        self.assertIsNotNone(updated_student.parents)
        self.assertEqual(updated_student.parents.father_name, 'Mr. Kumarasamy')
        self.assertEqual(updated_student.parents.mother_name, 'Mrs. Lakshmi')
        self.assertEqual(updated_student.parents.guardian_name, 'Mr. Sundaram')

        # Verify addresses
        comm = next((a for a in updated_student.addresses if a.address_type == 'COMMUNICATION'), None)
        perm = next((a for a in updated_student.addresses if a.address_type == 'PERMANENT'), None)
        self.assertIsNotNone(comm)
        self.assertIsNotNone(perm)
        self.assertEqual(comm.door_no, '45/B')
        self.assertEqual(comm.pincode, '641004')
        self.assertEqual(perm.door_no, '45/B')
        self.assertEqual(perm.pincode, '641004')

        # Verify CGPA was not modified or overwritten
        self.assertEqual(updated_student.cgpa, initial_cgpa)

    def test_03_validation_rejections(self):
        """Verify invalid inputs (invalid Aadhaar, phone, PIN, duplicate reg) are rejected safely."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        self.assertIsNotNone(student)

        # Invalid Aadhaar (< 12 digits)
        res_aadh = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'name': 'Test Validation',
            'aadhaar_no': '12345'
        })
        self.assertEqual(res_aadh.status_code, 400)
        self.assertIn('12 digits', res_aadh.get_json()['message'])

        # Invalid Phone (< 10 digits)
        res_phone = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'name': 'Test Validation',
            'mobile': '123'
        })
        self.assertEqual(res_phone.status_code, 400)
        self.assertIn('10 digits', res_phone.get_json()['message'])

        # Invalid PIN (< 6 digits)
        res_pin = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'name': 'Test Validation',
            'comm_pincode': '12'
        })
        self.assertEqual(res_pin.status_code, 400)
        self.assertIn('6 digits', res_pin.get_json()['message'])

    def test_04_full_details_api_returns_all_updated_fields(self):
        """Verify get_student_full_profile_details returns updated records for Details Modal and Edit Modal."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        res = self.client.get(f'/api/admin/students/{student.id}/full-details')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()

        self.assertIn('student', data)
        self.assertIn('personal', data)
        self.assertIn('family', data)
        self.assertIn('contact', data)
        self.assertIn('address', data)
        self.assertIn('academic', data)
        self.assertIn('attendance', data)
        self.assertIn('timetable', data)
        self.assertIn('marksheets', data)

    def test_05_css_dual_theme_styling_present(self):
        """Verify CSS contains .edit-student-modal styling for both Light and Dark modes."""
        css_path = os.path.join(os.path.dirname(__file__), '..', 'static', 'css', 'theme-light.css')
        with open(css_path, 'r', encoding='utf-8') as f:
            css = f.read()

        self.assertIn('html[data-theme="light"] .edit-student-modal', css)
        self.assertIn('html[data-theme="dark"] .edit-student-modal', css)

    def test_06_change_only_student_name(self):
        """1. Changing only the student name."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        new_name = "Kavitha R Renamed"
        res = self.client.post(f'/api/admin/students/{student.id}/edit', data={'name': new_name})
        self.assertEqual(res.status_code, 200)
        updated = Student.query.get(student.id)
        self.assertEqual(updated.name, new_name)

    def test_07_change_personal_and_contact_fields(self):
        """2 & 3. Changing personal-detail and contact fields."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        res = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'blood_group': 'AB+',
            'native_place': 'Salem',
            'mobile': '9876543211',
            'email': 'kavitha.test@hit.edu.in'
        })
        self.assertEqual(res.status_code, 200)
        updated = Student.query.get(student.id)
        self.assertEqual(updated.blood_group, 'AB+')
        self.assertEqual(updated.native_place, 'Salem')
        self.assertEqual(updated.mobile, '9876543211')
        self.assertEqual(updated.email, 'kavitha.test@hit.edu.in')

    def test_08_address_sync_same_and_different(self):
        """4, 5, 6, 7. Changing addresses with same_as_comm enabled and disabled."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()

        # Same as communication address enabled
        res_same = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'comm_door': '10-A',
            'comm_street': 'Anna Nagar',
            'comm_city': 'Chennai',
            'comm_district': 'Chennai',
            'comm_pincode': '600040',
            'same_as_comm': 'true'
        })
        self.assertEqual(res_same.status_code, 200)
        updated = Student.query.get(student.id)
        comm = next((a for a in updated.addresses if a.address_type == 'COMMUNICATION'), None)
        perm = next((a for a in updated.addresses if a.address_type == 'PERMANENT'), None)
        self.assertEqual(comm.door_no, '10-A')
        self.assertEqual(perm.door_no, '10-A')
        self.assertEqual(perm.city, 'Chennai')
        self.assertEqual(perm.pincode, '600040')

        # Different addresses with switch disabled
        res_diff = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'comm_door': '10-A',
            'comm_pincode': '600040',
            'perm_door': '99-Z',
            'perm_street': 'South Cross Road',
            'perm_city': 'Madurai',
            'perm_district': 'Madurai',
            'perm_pincode': '625001'
        })
        self.assertEqual(res_diff.status_code, 200)
        updated2 = Student.query.get(student.id)
        comm2 = next((a for a in updated2.addresses if a.address_type == 'COMMUNICATION'), None)
        perm2 = next((a for a in updated2.addresses if a.address_type == 'PERMANENT'), None)
        self.assertEqual(comm2.door_no, '10-A')
        self.assertEqual(perm2.door_no, '99-Z')
        self.assertEqual(perm2.city, 'Madurai')
        self.assertEqual(perm2.pincode, '625001')

    def test_09_save_without_changing_any_values(self):
        """8. Saving without changing any values."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        res = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'name': student.name,
            'register_no': student.register_no
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['success'])

    def test_10_optional_fields_blank(self):
        """10. Saving while optional fields are blank."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        res = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'name': student.name,
            'guardian_name': '',
            'guardian_relation': '',
            'guardian_mobile': ''
        })
        self.assertEqual(res.status_code, 200)
        updated = Student.query.get(student.id)
        if updated.parents:
            self.assertIsNone(updated.parents.guardian_name)

    def test_11_edit_one_student_others_unchanged(self):
        """12. Editing one student and confirming no other student changes."""
        self.set_admin_session()
        students = Student.query.filter_by(is_deleted=False).limit(2).all()
        if len(students) >= 2:
            st1, st2 = students[0], students[1]
            st2_orig_name = st2.name
            st2_orig_mobile = st2.mobile

            res = self.client.post(f'/api/admin/students/{st1.id}/edit', data={
                'name': 'Updated Specific Student'
            })
            self.assertEqual(res.status_code, 200)

            st1_fresh = Student.query.get(st1.id)
            st2_fresh = Student.query.get(st2.id)
            self.assertEqual(st1_fresh.name, 'Updated Specific Student')
            self.assertEqual(st2_fresh.name, st2_orig_name)
            self.assertEqual(st2_fresh.mobile, st2_orig_mobile)

    def test_12_masked_aadhaar_preserved(self):
        """Masked Aadhaar text like XXXX XXXX 1234 never replaces real stored Aadhaar."""
        self.set_admin_session()
        student = Student.query.filter_by(is_deleted=False).first()
        student.aadhaar_no = '123456789012'
        db.session.commit()

        # Submit masked Aadhaar text
        res = self.client.post(f'/api/admin/students/{student.id}/edit', data={
            'name': student.name,
            'aadhaar_no': 'XXXX XXXX 9012'
        })
        self.assertEqual(res.status_code, 200)
        updated = Student.query.get(student.id)
        self.assertEqual(updated.aadhaar_no, '123456789012')

    def test_13_save_button_markup_and_handlers(self):
        """Verify save button has correct id, type, and form association in HTML and JS."""
        self.set_admin_session()
        res = self.client.get('/admin/students')
        html = res.data.decode('utf-8')
        self.assertIn('id="btn_save_student_changes"', html)
        self.assertIn('id="masterEditStudentForm"', html)

        js_path = os.path.join(os.path.dirname(__file__), '..', 'static', 'js', 'student-edit-modal.js')
        with open(js_path, 'r', encoding='utf-8') as f:
            js = f.read()
        self.assertIn('submitMasterEditStudent', js)
        self.assertIn('/api/admin/students/', js)
        self.assertIn('btn_save_student_changes', js)

if __name__ == '__main__':
    unittest.main()
