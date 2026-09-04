"""Automated tests for the Library Management System.

Run with:
    python -m unittest tests.test_app
"""
import os
import re
import io
import unittest

os.environ['FLASK_ENV'] = 'testing'
os.environ['SEED_DEMO'] = '0'
os.environ['DATABASE_URL'] = 'sqlite:///instance/test_runner.db'

from app import app, db
from models.student import Student
from models.book import Book, BookCopy
from models.loan import Loan
from models.user import User
from models.system import ImportHistory
import services.otp_service as otp_service

TEST_DB = 'instance/test_runner.db'


def extract_csrf(html_bytes):
    text = html_bytes.decode('utf-8', errors='ignore') if isinstance(html_bytes, bytes) else str(html_bytes)
    m = re.search(r'data-token="([^"]+)"', text)
    if m:
        return m.group(1)
    m2 = re.search(r'__csrf" value="([^"]+)"', text)
    return m2.group(1) if m2 else ''


def login(client, username, password):
    csrf = extract_csrf(client.get('/login').data)
    return client.post('/login', data={'username': username, 'password': password, '__csrf': csrf},
                       follow_redirects=True)


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.ctx = app.app_context()
        self.ctx.push()
        # Reset the database completely for each test
        db.drop_all()
        db.create_all()
        self.seed()
        self.client = app.test_client()

    def seed(self):
        from models.user import User, AdminProfile
        from models.student import Student
        from models.book import Book, BookCopy
        from models.system import SystemSetting

        defaults = {'library_name': 'Test Library', 'loan_period': '15', 'max_books': '3',
                    'reminder_days': '2', 'fine_per_day': '5.0', 'max_fine': '500.0',
                    'grace_period': '0', 'email_enabled': 'false', 'sms_enabled': 'false',
                    'newsletter_enabled': 'true'}
        for k, v in defaults.items():
            if not SystemSetting.query.filter_by(key=k).first():
                SystemSetting.set(k, v)

        admin = User(username='admin', email='admin@test.edu', role='super_admin')
        admin.set_password('admin123')
        db.session.add(admin)
        db.session.flush()
        db.session.add(AdminProfile(user_id=admin.id, full_name='Admin'))

        lib = User(username='librarian', email='lib@test.edu', role='librarian')
        lib.set_password('library123')
        db.session.add(lib)
        db.session.flush()
        db.session.add(AdminProfile(user_id=lib.id, full_name='Librarian'))

        u = User(username='RN001', email='s@test.edu', role='student')
        u.set_password('STU001')
        db.session.add(u)
        db.session.flush()
        db.session.add(Student(user_id=u.id, student_id='STU001', roll_number='RN001',
                               full_name='Demo Student', department='CSE', email='s@test.edu', status='active'))

        book = Book(book_code='PY001', title='Learning Python', author='Mark Lutz',
                    total_copies=2, available_copies=2, status='active')
        db.session.add(book)
        db.session.flush()
        for i in range(1, 3):
            db.session.add(BookCopy(book_id=book.id, barcode=f'BOOK-PY001-{i:04d}', status='available'))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        self.ctx.pop()


class AuthTests(BaseCase):
    def test_home(self):
        self.assertEqual(self.client.get('/').status_code, 200)

    def test_admin_login(self):
        r = login(self.client, 'admin', 'admin123')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Dashboard', r.data)

    def test_student_login(self):
        r = login(self.client, 'RN001', 'STU001')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Welcome', r.data)

    def test_invalid_password(self):
        r = login(self.client, 'admin', 'wrong')
        self.assertIn(b'Invalid', r.data)

    def test_unauthorized_student_blocked_from_admin(self):
        login(self.client, 'RN001', 'STU001')
        r = self.client.get('/admin/')
        self.assertEqual(r.status_code, 403)


class TransactionTests(BaseCase):
    def test_full_issue_return_flow(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            copy = BookCopy.query.first()
            student = Student.query.first()
        csrf = extract_csrf(self.client.get('/admin/issue').data)

        r = self.client.post('/admin/issue', data={
            'student_identifier': student.student_id,
            'book_barcode': copy.barcode,
            'due_date': '2026-09-20',
            '__csrf': csrf,
        }, follow_redirects=True)
        self.assertEqual(r.status_code, 200)

        with self.app.app_context():
            loan = Loan.query.filter_by(book_copy_id=copy.id).first()
            self.assertIsNotNone(loan)
            self.assertEqual(BookCopy.query.get(copy.id).status, 'issued')
            self.assertEqual(Book.query.get(copy.book_id).available_copies, 1)

            # Duplicate issue blocked
            active = Loan.query.filter_by(book_copy_id=copy.id, status='issued').count()
            self.assertEqual(active, 1)

        # Return
        csrf = extract_csrf(self.client.get('/admin/return').data)
        r = self.client.post('/admin/return', data={'book_barcode': copy.barcode, '__csrf': csrf},
                             follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        csrf = extract_csrf(r.data)
        r = self.client.post('/admin/return', data={'book_barcode': copy.barcode, 'confirm': '1', '__csrf': csrf},
                             follow_redirects=True)
        self.assertEqual(r.status_code, 200)

        with self.app.app_context():
            self.assertEqual(BookCopy.query.get(copy.id).status, 'available')
            self.assertEqual(Book.query.get(copy.book_id).available_copies, 2)


class StudentImportTests(BaseCase):
    def test_student_import_creates_records(self):
        login(self.client, 'admin', 'admin123')
        csv_data = "student_id,roll_number,name,email,department\nST500,RN500,Imported Student,imp@college.edu,CSE\n"
        csrf = extract_csrf(self.client.get('/admin/students/import').data)
        r = self.client.post('/admin/students/import', data={
            '__csrf': csrf,
            'file': (io.BytesIO(csv_data.encode()), 'students.csv'),
        }, content_type='multipart/form-data', follow_redirects=True)
        with self.app.app_context():
            self.assertEqual(Student.query.filter_by(student_id='ST500').count(), 1)
            self.assertEqual(User.query.filter_by(username='RN500').count(), 1)
            self.assertEqual(ImportHistory.query.count(), 1)


class BookImportTests(BaseCase):
    def test_book_import_creates_records(self):
        login(self.client, 'admin', 'admin123')
        csv_data = "book_code,title,author\nIMP1,Imported Book,Importer Author\n"
        csrf = extract_csrf(self.client.get('/admin/books/import').data)
        r = self.client.post('/admin/books/import', data={
            '__csrf': csrf,
            'file': (io.BytesIO(csv_data.encode()), 'books.csv'),
        }, content_type='multipart/form-data', follow_redirects=True)
        with self.app.app_context():
            book = Book.query.filter_by(book_code='IMP1').first()
            self.assertIsNotNone(book)
            self.assertEqual(ImportHistory.query.count(), 1)


class StudentSearchTests(BaseCase):
    def test_student_search(self):
        login(self.client, 'RN001', 'STU001')
        r = self.client.get('/student/search?q=python')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Learning Python', r.data)


class NewsLetterTests(BaseCase):
    def test_newsletter_pages(self):
        login(self.client, 'RN001', 'STU001')
        self.assertEqual(self.client.get('/student/newsletter').status_code, 200)
        self.assertEqual(self.client.get('/news').status_code, 200)

    def test_admin_newsletter_refresh(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/newsletter').data)
        r = self.client.post('/admin/newsletter', data={'action': 'refresh', '__csrf': csrf},
                             follow_redirects=True)
        self.assertEqual(r.status_code, 200)


class SignupTests(BaseCase):
    """Student self-registration with mandatory email OTP verification."""

    def setUp(self):
        super().setUp()
        self._sent = {}

        def fake_send(full_name, email, otp):
            self._sent['otp'] = otp
            self._sent['email'] = email
            return True, None

        otp_service.send_email_otp = fake_send

    def signup_form(self, roll='RN999', email='boot@test.edu'):
        csrf = extract_csrf(self.client.get('/signup').data)
        return {
            'full_name': 'Boot Student', 'roll_number': roll, 'department': 'ECE',
            'section': 'B', 'email': email, 'password': 'secret1',
            'confirm_password': 'secret1', '__csrf': csrf,
        }

    def test_signup_page_loads(self):
        r = self.client.get('/signup')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'full_name', r.data)
        self.assertIn(b'roll_number', r.data)

    def test_signup_requires_otp_before_account_created(self):
        r = self.client.post('/signup', data=self.signup_form(), follow_redirects=False)
        # Redirects to OTP verification
        self.assertEqual(r.status_code, 302)
        self.assertIn('/signup/verify', r.headers.get('Location', ''))
        # Account NOT created until OTP is verified
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(username='RN999').first())

    def test_signup_wrong_otp_rejected(self):
        self.client.post('/signup', data=self.signup_form(), follow_redirects=False)
        csrf = extract_csrf(self.client.get('/signup/verify').data)
        r = self.client.post('/signup/verify', data={'otp': '000000', '__csrf': csrf},
                             follow_redirects=True)
        self.assertIn(b'Incorrect', r.data)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(username='RN999').first())

    def test_signup_full_flow_creates_student(self):
        self.client.post('/signup', data=self.signup_form(), follow_redirects=False)
        otp = self._sent['otp']
        csrf = extract_csrf(self.client.get('/signup/verify').data)
        r = self.client.post('/signup/verify', data={'otp': otp, '__csrf': csrf},
                             follow_redirects=True)
        # Redirected to login
        self.assertIn(b'Sign in to continue', r.data)
        self.assertIn(b'Account created', r.data)
        with self.app.app_context():
            u = User.query.filter_by(username='RN999').first()
            self.assertIsNotNone(u)
            self.assertEqual(u.role, 'student')
            s = Student.query.filter_by(roll_number='RN999').first()
            self.assertIsNotNone(s)
            self.assertEqual(s.section, 'B')
            self.assertEqual(s.department, 'ECE')

    def test_signup_blocked_when_email_send_fails(self):
        def fake_fail(full_name, email, otp):
            return False, 'Email service is not configured on the server.'
        otp_service.send_email_otp = fake_fail
        r = self.client.post('/signup', data=self.signup_form(roll='RN998',
                                                              email='fail@test.edu'),
                             follow_redirects=True)
        # Stays on signup, no account created
        self.assertIn(b'Create your student account', r.data)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(username='RN998').first())

    def test_signup_rejects_duplicate(self):
        # Existing student RN001 already exists in seed
        r = self.client.post('/signup', data=self.signup_form(roll='RN001',
                                                              email='dup@test.edu'),
                             follow_redirects=True)
        self.assertIn(b'already exists', r.data)


if __name__ == '__main__':
    unittest.main()