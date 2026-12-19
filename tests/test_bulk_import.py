import unittest
import os
import sys
import io
import pandas as pd
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student
from services.import_service import process_student_import_file, commit_student_import
from services.student_service import permanently_delete_student

class TestBulkImport(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.temp_files = []

    def tearDown(self):
        for f in self.temp_files:
            if os.path.exists(f):
                os.remove(f)
        self.app_context.pop()

    def test_csv_import_and_unbound_local_regression(self):
        """Regression test for UnboundLocalError bug during section resolution."""
        csv_content = """Register Number,Student Name,Department,Year,Section,WhatsApp
25IMPORT001,Import Test Student 1,CSE,2,A,9876543210
25IMPORT002,Import Test Student 2,CSE,2,B,9876543211
"""
        csv_path = 'temp_test_import.csv'
        with open(csv_path, 'w') as f:
            f.write(csv_content)
        self.temp_files.append(csv_path)

        summary, err = process_student_import_file(csv_path)
        self.assertIsNone(err)
        self.assertIsNotNone(summary)
        self.assertEqual(summary['total_rows'], 2)
        self.assertEqual(summary['valid_count'], 2)

        # Commit import
        count, commit_errs = commit_student_import(summary['valid_records'])
        self.assertEqual(count, 2)

        # Verify DB insertion
        st1 = Student.query.filter_by(register_no='25IMPORT001').first()
        st2 = Student.query.filter_by(register_no='25IMPORT002').first()
        self.assertIsNotNone(st1)
        self.assertIsNotNone(st2)

        # Cleanup
        permanently_delete_student(st1.id)
        permanently_delete_student(st2.id)

    def test_missing_required_columns(self):
        csv_content = """InvalidHeader1,InvalidHeader2
Val1,Val2
"""
        csv_path = 'temp_test_invalid.csv'
        with open(csv_path, 'w') as f:
            f.write(csv_content)
        self.temp_files.append(csv_path)

        summary, err = process_student_import_file(csv_path)
        self.assertIsNotNone(err)
        self.assertIn('Missing required columns', err)

    def test_xlsx_import(self):
        df = pd.DataFrame([{
            'Register Number': '25XLSX001',
            'Student Name': 'Excel Import Student',
            'Department': 'CSE',
            'Year': 2,
            'Section': 'A',
            'WhatsApp': '9876543210'
        }])
        xlsx_path = 'temp_test_import.xlsx'
        df.to_excel(xlsx_path, index=False)
        self.temp_files.append(xlsx_path)

        summary, err = process_student_import_file(xlsx_path)
        self.assertIsNone(err)
        self.assertEqual(summary['valid_count'], 1)

        count, _ = commit_student_import(summary['valid_records'])
        self.assertEqual(count, 1)

        st = Student.query.filter_by(register_no='25XLSX001').first()
        self.assertIsNotNone(st)
        permanently_delete_student(st.id)

    def test_complete_fields_and_academic_fallback(self):
        csv_content = """SNO,REG NO,STUDENT NAME,AADHAR NO,STUDENT  D O B,GENDER,QUOTA,Blood group,COMMUNITY,DAY/HOS,WHATS APP NO,PER  NO,FATHER NAME,F MOB NO,MOTHER  NAME,M  MOB NO,ADDRESS  LINE NO 1,ADDRESS  LINE NO  2,ADDRESS  LINE 3,ADDRESS LINE 4,ADDRESS LINE 5,PINCODE,Attn %,cgpa
1,25COMP001,Complete Student,123456789012,2005-06-15,Female,Government,B+,BC,Hosteller,9876502001,9876502002,Father User,9876502003,Mother User,9876502004,Line 1,Line 2,Line 3,Line 4,Line 5,641032,91.5,8.25
"""
        csv_path = 'temp_test_complete.csv'
        with open(csv_path, 'w') as f:
            f.write(csv_content)
        self.temp_files.append(csv_path)

        summary, err = process_student_import_file(csv_path, academic_defaults={
            'department': 'CSE', 'year': '2', 'section': 'A'
        })
        self.assertIsNone(err)
        self.assertEqual(summary['valid_count'], 1)
        record = summary['valid_records'][0]
        self.assertEqual(record['aadhaar_no'], '123456789012')
        self.assertEqual(record['attendance_percentage'], 91.5)
        self.assertEqual(record['cgpa'], 8.25)
        self.assertEqual(record['address_line_5'], 'Line 5')

    def test_admin_can_download_student_import_templates(self):
        self.client.post('/login/ADMIN', data={
            'username': 'admin',
            'password': 'admin123'
        })

        dashboard = self.client.get('/admin/dashboard')
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'Create Faculty', dashboard.data)
        self.assertIn(b'Assign HOD', dashboard.data)
        self.assertIn(b'User Accounts', dashboard.data)
        self.assertIn(b'Bulk Import Students', dashboard.data)

        students_page = self.client.get('/admin/students')
        self.assertEqual(students_page.status_code, 200)
        self.assertIn(b'Bulk Import CSV / Excel', students_page.data)
        self.assertIn(b'/admin/import-students', students_page.data)

        page = self.client.get('/admin/import-students')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'Complete Student Information Import', page.data)
        self.assertIn(b'Download CSV Template', page.data)
        self.assertIn(b'Download Excel Template', page.data)

        csv_response = self.client.get('/admin/import-students/template/csv')
        self.assertEqual(csv_response.status_code, 200)
        csv_sheet = pd.read_csv(io.BytesIO(csv_response.data))
        self.assertIn('REG NO', list(csv_sheet.columns))
        self.assertIn('AADHAR NO', list(csv_sheet.columns))
        self.assertIn('ATTENDANCE PERCENTAGE', list(csv_sheet.columns))
        self.assertEqual(csv_sheet.iloc[0]['REG NO'], '25CSE101')

        xlsx_response = self.client.get('/admin/import-students/template/xlsx')
        self.assertEqual(xlsx_response.status_code, 200)
        xlsx_sheet = pd.read_excel(io.BytesIO(xlsx_response.data))
        self.assertEqual(list(xlsx_sheet.columns), list(csv_sheet.columns))
        self.assertEqual(xlsx_sheet.iloc[0]['DEPARTMENT'], 'CSE')

if __name__ == '__main__':
    unittest.main()
