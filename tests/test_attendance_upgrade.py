import io
import os
import sys
import unittest
from datetime import date, timedelta
import openpyxl

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from run import create_app
from database.models import (
    db, Department, Year, Section, Subject, Faculty, Student, User,
    AttendanceSession, AttendanceRecord, AttendanceAuditLog, FacultySubjectAssignment
)
from services.attendance_service import (
    save_attendance_session, get_live_attendance_stats,
    get_student_overall_attendance, get_attendance_audit_history
)


class TestAttendanceUpgrade(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'TESTING': True})
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()

    def tearDown(self):
        self.ctx.pop()

    def login(self, role, username, password):
        return self.client.post(f'/login/{role}', data={
            'username': username,
            'password': password
        }, follow_redirects=False)

    def _next_monday(self):
        d = date(2026, 12, 14)  # Monday
        while d.weekday() == 6:
            d += timedelta(days=1)
        return d

    def _next_sunday(self):
        return date(2026, 12, 20)  # Sunday

    def test_01_faculty_can_mark_authorized_class_and_all_7_periods(self):
        """1 & 7: Faculty can mark attendance for authorized classes across all 7 periods."""
        self.login('FACULTY', 'FAC002', 'faculty123')
        cse = Department.query.filter_by(code='CSE').first()
        yr2 = Year.query.filter_by(year_number=2).first()
        sec_a = Section.query.filter_by(section_name='A').first()
        sub = Subject.query.filter_by(code='CS8592').first()
        students = Student.query.filter_by(
            department_id=cse.id, year_id=yr2.id, section_id=sec_a.id, is_deleted=False
        ).order_by(Student.register_no.asc()).all()
        self.assertGreaterEqual(len(students), 3)

        mon_str = self._next_monday().strftime('%Y-%m-%d')
        for period_num in range(1, 8):
            form_data = {
                'department_id': str(cse.id),
                'year_id': str(yr2.id),
                'section_id': str(sec_a.id),
                'subject_id': str(sub.id),
                'date': mon_str,
                'period_number': str(period_num),
                'action': 'save',
            }
            for idx, st in enumerate(students):
                form_data[f'status_{st.id}'] = 'ABSENT' if idx == 0 else 'PRESENT'

            res = self.client.post('/faculty/attendance', data=form_data, follow_redirects=True)
            self.assertEqual(res.status_code, 200)

        saved = AttendanceSession.query.filter_by(
            date=self._next_monday(), department_id=cse.id, year_id=yr2.id, section_id=sec_a.id, subject_id=sub.id
        ).all()
        self.assertEqual({s.period_number for s in saved}, {1, 2, 3, 4, 5, 6, 7})

    def test_02_faculty_cannot_mark_unauthorized_classes(self):
        """2: Faculty cannot mark attendance for unauthorized department, subject, or unassigned class."""
        self.login('FACULTY', 'FAC002', 'faculty123')
        ece = Department.query.filter_by(code='ECE').first()
        yr2 = Year.query.filter_by(year_number=2).first()
        sec_b = Section.query.filter_by(section_name='B').first()
        ece_sub = Subject.query.filter_by(code='EC8351').first()
        ece_stud = Student.query.filter_by(register_no='25ECE015').first()

        # Cross-department attempt must return 403
        res = self.client.post('/faculty/attendance', data={
            'department_id': str(ece.id),
            'year_id': str(yr2.id),
            'section_id': str(sec_b.id),
            'subject_id': str(ece_sub.id),
            'date': self._next_monday().strftime('%Y-%m-%d'),
            'period_number': '1',
            f'status_{ece_stud.id}': 'PRESENT'
        })
        self.assertEqual(res.status_code, 403)

        # Explicit FacultySubjectAssignment enforcement
        fac2 = Faculty.query.filter_by(faculty_id_code='FAC002').first()
        cse = Department.query.filter_by(code='CSE').first()
        sec_a = Section.query.filter_by(section_name='A').first()
        cs8592 = Subject.query.filter_by(code='CS8592').first()
        cs8591 = Subject.query.filter_by(code='CS8591').first()
        db.session.add(FacultySubjectAssignment(
            faculty_id=fac2.id, subject_id=cs8592.id, year_id=yr2.id, section_id=sec_a.id
        ))
        db.session.commit()

        cse_stud = Student.query.filter_by(register_no='25CSE001').first()
        res2 = self.client.post('/faculty/attendance', data={
            'department_id': str(cse.id),
            'year_id': str(yr2.id),
            'section_id': str(sec_a.id),
            'subject_id': str(cs8591.id),  # Not assigned to FAC002
            'date': self._next_monday().strftime('%Y-%m-%d'),
            'period_number': '1',
            f'status_{cse_stud.id}': 'PRESENT'
        })
        self.assertEqual(res2.status_code, 403)

    def test_03_admin_inspect_all_departments_and_hod_isolated(self):
        """3 & 4: Admin inspects all departments; HOD can inspect only their assigned department."""
        self.login('ADMIN', 'admin', 'admin123')
        res_adm = self.client.get('/admin/attendance')
        self.assertEqual(res_adm.status_code, 200)
        html_adm = res_adm.data.decode('utf-8')
        self.assertIn('CSE', html_adm)
        self.assertIn('ECE', html_adm)

        self.client.get('/logout')
        self.login('HOD', 'FAC001', 'faculty123')  # CSE HOD
        res_hod_ok = self.client.get('/hod/attendance')
        self.assertEqual(res_hod_ok.status_code, 200)
        self.assertIn('CSE', res_hod_ok.data.decode('utf-8'))

        ece = Department.query.filter_by(code='ECE').first()
        res_hod_forbid = self.client.get(f'/hod/attendance?department_id={ece.id}')
        self.assertEqual(res_hod_forbid.status_code, 403)

        res_api_forbid = self.client.get(f'/api/attendance/live-stats?department_id={ece.id}')
        self.assertEqual(res_api_forbid.status_code, 403)

    def test_04_student_isolation_and_read_only(self):
        """5 & 6: Student sees only own attendance and cannot modify attendance or download admin reports."""
        self.login('STUDENT', '25CSE001', 'HIT3210')
        res = self.client.get('/student/dashboard')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode('utf-8')
        self.assertIn('25CSE001', html)
        self.assertIn('Detailed Date &amp; Period-Wise Attendance History', html)
        self.assertNotIn('25CSE002', html)

        # Student blocked from modification & reports
        self.assertEqual(self.client.get('/faculty/attendance').status_code, 403)
        self.assertEqual(self.client.get('/hod/attendance').status_code, 403)
        self.assertEqual(self.client.get('/admin/attendance').status_code, 403)
        self.assertEqual(self.client.post('/api/attendance/correct-record', json={
            'record_id': 1, 'new_status': 'PRESENT', 'reason': 'Hack'
        }).status_code, 403)
        self.assertEqual(self.client.post('/documents/download-attendance-report', data={
            'att_date': self._next_monday().strftime('%Y-%m-%d'), 'format': 'csv'
        }).status_code, 403)

    def test_05_sunday_rejected_and_duplicate_prevented_and_existing_preserved(self):
        """8, 9, 10: Sunday rejected, duplicate session prevented, existing seeded records preserved."""
        # Existing seeded records remain accessible
        self.assertGreaterEqual(AttendanceSession.query.count(), 10)
        self.assertGreaterEqual(AttendanceRecord.query.count(), 20)

        cse = Department.query.filter_by(code='CSE').first()
        yr2 = Year.query.filter_by(year_number=2).first()
        sec_a = Section.query.filter_by(section_name='A').first()
        sub = Subject.query.filter_by(code='CS8591').first()
        fac = Faculty.query.filter_by(faculty_id_code='FAC001').first()
        stud = Student.query.filter_by(register_no='25CSE001').first()

        # Sunday entry rejected
        sun_sess, sun_err = save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id,
            self._next_sunday(), {stud.id: 'PRESENT'}, period_number=1
        )
        self.assertIsNone(sun_sess)
        self.assertIn('Sunday', sun_err)

        # Invalid period rejected
        bad_p_sess, bad_p_err = save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id,
            self._next_monday(), {stud.id: 'PRESENT'}, period_number=8
        )
        self.assertIsNone(bad_p_sess)
        self.assertIn('between 1 and 7', bad_p_err)

        # Save Monday Period 2 cleanly, then attempt duplicate
        s1, err1 = save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id,
            self._next_monday(), {stud.id: 'PRESENT'}, period_number=2
        )
        self.assertIsNotNone(s1, f"Unexpected error: {err1}")

        s_dup, err_dup = save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id,
            self._next_monday(), {stud.id: 'ABSENT'}, period_number=2
        )
        self.assertIsNone(s_dup)
        self.assertIn('already been recorded', err_dup)

    def test_06_percentages_corrections_audit_and_live_dashboard_stats(self):
        """11, 12, 13, 19: Math accuracy, corrections update stats, audit history logs changes, live API reflects updates."""
        cse = Department.query.filter_by(code='CSE').first()
        yr2 = Year.query.filter_by(year_number=2).first()
        sec_a = Section.query.filter_by(section_name='A').first()
        sub = Subject.query.filter_by(code='CS8591').first()
        fac = Faculty.query.filter_by(faculty_id_code='FAC001').first()
        students = Student.query.filter_by(
            department_id=cse.id, year_id=yr2.id, section_id=sec_a.id, is_deleted=False
        ).order_by(Student.register_no.asc()).all()

        tue = date(2026, 12, 15)  # Tuesday
        att_map = {
            students[0].id: 'PRESENT',
            students[1].id: 'ABSENT',
            students[2].id: 'PRESENT',
        }
        sess, err = save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id, tue, att_map, period_number=3
        )
        self.assertIsNone(err)

        # Verify live stats math: 2 present / 3 total = 66.67%, 1 absent / 3 total = 33.33%
        stats_before = get_live_attendance_stats(target_date=tue, dept_id=cse.id)
        self.assertEqual(stats_before['total_students'], 3)
        self.assertEqual(stats_before['present_students'], 2)
        self.assertEqual(stats_before['absent_students'], 1)
        self.assertAlmostEqual(stats_before['present_percentage'], 66.67, places=2)
        self.assertAlmostEqual(stats_before['absent_percentage'], 33.33, places=2)

        # Admin corrects students[1] from ABSENT -> PRESENT via API
        self.login('ADMIN', 'admin', 'admin123')
        target_rec = AttendanceRecord.query.filter_by(session_id=sess.id, student_id=students[1].id).first()
        res_corr = self.client.post('/api/attendance/correct-record', json={
            'record_id': target_rec.id,
            'new_status': 'PRESENT',
            'reason': 'Verified medical/OD pass'
        })
        self.assertEqual(res_corr.status_code, 200)
        self.assertTrue(res_corr.get_json()['success'])

        # Audit log recorded
        audits = get_attendance_audit_history(session_id=sess.id)
        self.assertEqual(len(audits), 1)
        self.assertEqual(audits[0]['previous_status'], 'ABSENT')
        self.assertEqual(audits[0]['updated_status'], 'PRESENT')
        self.assertEqual(audits[0]['reason'], 'Verified medical/OD pass')

        # Live stats API reflects correction (3/3 = 100%)
        res_live = self.client.get(f"/api/attendance/live-stats?date={tue.strftime('%Y-%m-%d')}&department_id={cse.id}")
        self.assertEqual(res_live.status_code, 200)
        live_json = res_live.get_json()
        self.assertEqual(live_json['present_students'], 3)
        self.assertEqual(live_json['absent_students'], 0)
        self.assertAlmostEqual(live_json['present_percentage'], 100.0, places=2)

        # Admin dashboard HTML shows live widget
        res_dash = self.client.get('/admin/dashboard')
        self.assertEqual(res_dash.status_code, 200)
        self.assertIn('Live Attendance Monitoring', res_dash.data.decode('utf-8'))

    def test_07_reports_pdf_excel_csv_and_daily_7_period_and_date_filtering(self):
        """14, 15, 16, 17, 18: PDF, Excel, CSV downloads, date filtering, and complete 7-period daily reports work."""
        cse = Department.query.filter_by(code='CSE').first()
        yr2 = Year.query.filter_by(year_number=2).first()
        sec_a = Section.query.filter_by(section_name='A').first()
        sub = Subject.query.filter_by(code='CS8591').first()
        fac = Faculty.query.filter_by(faculty_id_code='FAC001').first()
        students = Student.query.filter_by(
            department_id=cse.id, year_id=yr2.id, section_id=sec_a.id, is_deleted=False
        ).all()

        wed = date(2026, 12, 16)
        save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id,
            wed, {s.id: 'PRESENT' for s in students}, period_number=1
        )
        save_attendance_session(
            fac.id, cse.id, yr2.id, sec_a.id, sub.id,
            wed, {s.id: 'ABSENT' for s in students}, period_number=4
        )

        self.login('ADMIN', 'admin', 'admin123')
        wed_str = wed.strftime('%Y-%m-%d')

        # 1. PDF individual period report
        res_pdf = self.client.post('/documents/download-attendance-report', data={
            'att_date': wed_str, 'department_id': str(cse.id),
            'year_id': str(yr2.id), 'section_id': str(sec_a.id),
            'period_number': '1', 'report_mode': 'period', 'format': 'pdf'
        })
        self.assertEqual(res_pdf.status_code, 200)
        self.assertEqual(res_pdf.mimetype, 'application/pdf')
        self.assertTrue(res_pdf.data.startswith(b'%PDF-'))

        # 2. Excel complete daily 7-period report
        res_xlsx = self.client.post('/documents/download-attendance-report', data={
            'att_date': wed_str, 'department_id': str(cse.id),
            'year_id': str(yr2.id), 'section_id': str(sec_a.id),
            'report_mode': 'daily', 'format': 'excel'
        })
        self.assertEqual(res_xlsx.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(res_xlsx.data))
        ws = wb.active
        all_text = "\n".join(
            " ".join(str(c) for c in row if c is not None)
            for row in ws.iter_rows(values_only=True)
        )
        self.assertIn('Hindusthan Institute of Technology', all_text)
        self.assertIn('P1', all_text)
        self.assertIn('P7', all_text)
        self.assertIn('25CSE001', all_text)

        # 3. CSV daily report
        res_csv = self.client.post('/documents/download-attendance-report', data={
            'att_date': wed_str, 'department_id': str(cse.id),
            'year_id': str(yr2.id), 'section_id': str(sec_a.id),
            'report_mode': 'daily', 'format': 'csv'
        })
        self.assertEqual(res_csv.status_code, 200)
        csv_text = res_csv.data.decode('utf-8-sig')
        self.assertIn('Hindusthan Institute of Technology', csv_text)
        self.assertIn('P1,P2,P3,P4,P5,P6,P7', csv_text)
        self.assertIn('25CSE001', csv_text)

        # 4. Date-wise filtering in faculty history
        self.client.get('/logout')
        self.login('FACULTY', 'FAC001', 'faculty123')
        res_hist = self.client.get(f'/faculty/attendance/history?date={wed_str}&period_number=4')
        self.assertEqual(res_hist.status_code, 200)
        self.assertIn('Period 4', res_hist.data.decode('utf-8'))

        # 5. HOD blocked from downloading another department's report
        self.client.get('/logout')
        self.login('HOD', 'FAC003', 'faculty123')  # ECE HOD
        res_hod_dl = self.client.post('/documents/download-attendance-report', data={
            'att_date': wed_str, 'department_id': str(cse.id), 'format': 'csv'
        })
        self.assertEqual(res_hod_dl.status_code, 403)

    def test_08_csrf_enforcement_when_enabled(self):
        """Verify Flask-WTF CSRF protection rejects POST without valid token when enabled."""
        csrf_app = create_app({'TESTING': True, 'WTF_CSRF_ENABLED': True})
        csrf_client = csrf_app.test_client()
        res = csrf_client.post('/login/ADMIN', data={'username': 'admin', 'password': 'admin123'})
        self.assertEqual(res.status_code, 400)


if __name__ == '__main__':
    unittest.main()
