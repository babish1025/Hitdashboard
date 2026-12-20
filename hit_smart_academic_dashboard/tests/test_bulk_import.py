import unittest
import os
import sys
import pandas as pd
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import db, Student
from services.import_service import process_student_import_file, commit_student_import
from services.student_service import permanently_delete_student

class TestBulkImport(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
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

if __name__ == '__main__':
    unittest.main()
