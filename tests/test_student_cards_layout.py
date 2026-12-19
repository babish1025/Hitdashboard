import unittest
import os
import sys
from html.parser import HTMLParser

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from run import create_app
from database.models import User, Student

class CardStructureParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.card_depths = []
        self.current_card_level = 0
        self.max_card_nesting = 0
        self.cards_found = 0
        self.in_cards_row = False
        self.cards_row_depth = None

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        classes = attrs_dict.get('class', '').split()

        self.stack.append((tag, classes))
        depth = len(self.stack)

        if tag == 'div' and 'row' in classes and 'g-3' in classes and not self.in_cards_row:
            self.in_cards_row = True
            self.cards_row_depth = depth

        if tag == 'div' and 'entity-card' in classes:
            self.cards_found += 1
            self.current_card_level += 1
            if self.current_card_level > self.max_card_nesting:
                self.max_card_nesting = self.current_card_level

    def handle_endtag(self, tag):
        if self.stack:
            last_tag, last_classes = self.stack.pop()
            if last_tag == 'div' and 'entity-card' in last_classes:
                self.current_card_level -= 1
            if self.in_cards_row and len(self.stack) < self.cards_row_depth:
                self.in_cards_row = False

class TestStudentCardsLayout(unittest.TestCase):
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

    def test_01_cards_are_siblings_not_nested(self):
        """Verify that all student cards are direct siblings inside the row and NOT nested."""
        self.set_admin_session()
        res = self.client.get('/admin/students')
        self.assertEqual(res.status_code, 200)

        html = res.data.decode('utf-8')
        self.assertIn('class="student-management-page"', html)

        parser = CardStructureParser()
        parser.feed(html)

        total_students_count = Student.query.filter_by(is_deleted=False).count()
        self.assertEqual(parser.cards_found, total_students_count, f"Found {parser.cards_found} cards for {total_students_count} active students")
        self.assertEqual(parser.max_card_nesting, 1, f"Max nesting depth of entity-card must be 1 (meaning no card is nested inside another). Found: {parser.max_card_nesting}")

    def test_02_icon_sizes_and_classes_scoped(self):
        """Verify icon sizing classes and scoped styles exist."""
        self.set_admin_session()
        res = self.client.get('/admin/students')
        html = res.data.decode('utf-8')

        self.assertIn('page-title-icon', html)
        self.assertIn('.student-management-page .page-title-icon', html)
        self.assertIn('.student-management-page .entity-card .bi', html)

if __name__ == '__main__':
    unittest.main()
