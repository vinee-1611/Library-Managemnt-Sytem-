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


class ManualStudentAddTests(BaseCase):
    def test_admin_adds_student_manually(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/students/add').data)
        r = self.client.post('/admin/students/add', data={
            'student_id': 'STU101', 'roll_number': '23CSE101', 'full_name': 'New Student',
            'department': 'Computer Science', 'branch': 'CSE', 'year': '3', 'section': 'A',
            'email': 'new@college.edu', 'mobile': '9876500000',
            'id_card_barcode': 'STU23CSE101', 'account_status': 'active',
            '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'Student added successfully', r.data)
        with self.app.app_context():
            s = Student.query.filter_by(roll_number='23CSE101').first()
            self.assertIsNotNone(s)
            self.assertEqual(s.id_card_barcode, 'STU23CSE101')
            self.assertEqual(User.query.filter_by(username='23CSE101').count(), 1)

    def test_duplicate_roll_number_rejected(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/students/add').data)
        r = self.client.post('/admin/students/add', data={
            'student_id': 'STU102', 'roll_number': 'RN001', 'full_name': 'Dup Student',
            'department': 'CSE', '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'already exists', r.data)
        with self.app.app_context():
            self.assertIsNone(Student.query.filter_by(student_id='STU102').first())

    def test_student_lookup_by_barcode_api(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            s = Student.query.first()
            s.id_card_barcode = 'BARC-STU-001'
            db.session.commit()
        r = self.client.get('/admin/api/student-lookup?id=BARC-STU-001')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['found'], True)

    def test_student_lookup_by_roll_api(self):
        login(self.client, 'admin', 'admin123')
        r = self.client.get('/admin/api/student-lookup?id=RN001')
        self.assertEqual(r.get_json()['found'], True)

    def test_reset_student_password(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            s = Student.query.first()
        csrf = extract_csrf(self.client.get(f'/admin/students/{s.id}').data)
        r = self.client.post(f'/admin/students/{s.id}/reset-password',
                             data={'new_password': 'newpass123', '__csrf': csrf},
                             follow_redirects=True)
        self.assertIn(b'Password reset', r.data)
        with self.app.app_context():
            user = User.query.get(s.user_id)
            self.assertTrue(user.check_password('newpass123'))


class ManualBookAddTests(BaseCase):
    def test_add_book_with_barcode_prefix(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/books/add').data)
        r = self.client.post('/admin/books/add', data={
            'title': 'Python Programming', 'author': 'Example Author',
            'book_code': 'PY-001', 'isbn': '9781449355739',
            'barcode_prefix': 'PY001', 'total_copies': '2',
            '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'Book added successfully', r.data)
        with self.app.app_context():
            b = Book.query.filter_by(book_code='PY-001').first()
            self.assertIsNotNone(b)
            self.assertEqual(len(b.copies), 2)
            barcodes = sorted(c.barcode for c in b.copies)
            self.assertEqual(barcodes, ['PY001-0001', 'PY001-0002'])

    def test_duplicate_book_code_rejected(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/books/add').data)
        r = self.client.post('/admin/books/add', data={
            'title': 'Duplicate Code', 'author': 'A', 'book_code': 'PY001',
            'total_copies': '1', '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'already exists', r.data)

    def test_duplicate_barcode_rejected(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/books/add').data)
        r = self.client.post('/admin/books/add', data={
            'title': 'New Book', 'author': 'B', 'book_code': 'NEW1',
            'barcode_prefix': 'BOOK-PY001', 'total_copies': '1',
            '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'already exists', r.data)


class LookupApiTests(BaseCase):
    def test_book_code_lookup_api(self):
        login(self.client, 'admin', 'admin123')
        r = self.client.get('/admin/api/book-code-lookup?code=PY001')
        data = r.get_json()
        self.assertEqual(data['found'], True)
        self.assertEqual(len(data['copies']), 2)

    def test_book_search_api(self):
        login(self.client, 'admin', 'admin123')
        r = self.client.get('/admin/api/book-search?q=python')
        data = r.get_json()
        self.assertTrue(any(b['book_code'] == 'PY001' for b in data['books']))


class IssueByBookCodeTests(BaseCase):
    def test_issue_via_book_code(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/issue').data)
        r = self.client.post('/admin/issue', data={
            'student_identifier': 'RN001',
            'book_barcode': 'PY001',
            'due_date': '2026-09-20',
            '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'issued successfully', r.data)
        with self.app.app_context():
            self.assertEqual(Loan.query.count(), 1)

    def test_return_via_book_code(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            copy = BookCopy.query.first()
            student = Student.query.first()
        csrf = extract_csrf(self.client.get('/admin/issue').data)
        self.client.post('/admin/issue', data={
            'student_identifier': student.student_id,
            'book_barcode': copy.barcode, 'due_date': '2026-09-20', '__csrf': csrf,
        })
        csrf = extract_csrf(self.client.get('/admin/return').data)
        r = self.client.post('/admin/return', data={'book_barcode': 'PY001', '__csrf': csrf},
                             follow_redirects=True)
        self.assertIn(b'Loan Information', r.data)


class CopyStatusTests(BaseCase):
    def test_mark_copy_damaged_updates_available_count(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            copy = BookCopy.query.filter_by(status='available').first()
        csrf = extract_csrf(self.client.get(f'/admin/books/{copy.book_id}/copies').data)
        r = self.client.post(f'/admin/books/copies/{copy.id}/set-status',
                             data={'status': 'damaged', '__csrf': csrf},
                             follow_redirects=True)
        self.assertIn(b'status set to damaged', r.data)
        with self.app.app_context():
            self.assertEqual(BookCopy.query.get(copy.id).status, 'damaged')
            self.assertEqual(Book.query.get(copy.book_id).available_copies, 1)

    def test_restore_copy_to_available_increments(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            copy = BookCopy.query.filter_by(status='available').first()
        csrf = extract_csrf(self.client.get(f'/admin/books/{copy.book_id}/copies').data)
        self.client.post(f'/admin/books/copies/{copy.id}/set-status',
                         data={'status': 'lost', '__csrf': csrf})
        r = self.client.post(f'/admin/books/copies/{copy.id}/set-status',
                             data={'status': 'available', '__csrf': csrf},
                             follow_redirects=True)
        self.assertIn(b'status set to available', r.data)
        with self.app.app_context():
            self.assertEqual(Book.query.get(copy.book_id).available_copies, 2)


class GlobalSearchTests(BaseCase):
    def test_global_search_finds_student_and_copy(self):
        login(self.client, 'admin', 'admin123')
        r = self.client.get('/admin/search?q=RN001')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Demo Student', r.data)
        r2 = self.client.get('/admin/search?q=BOOK-PY001')
        self.assertEqual(r2.status_code, 200)


class AdminUserManagementTests(BaseCase):
    def test_super_admin_adds_librarian(self):
        login(self.client, 'admin', 'admin123')
        csrf = extract_csrf(self.client.get('/admin/users/add').data)
        r = self.client.post('/admin/users/add', data={
            'full_name': 'New Librarian', 'username': 'lib2',
            'email': 'lib2@test.edu', 'role': 'librarian', 'password': 'pass1234',
            '__csrf': csrf,
        }, follow_redirects=True)
        self.assertIn(b'Librarian account created', r.data)
        with self.app.app_context():
            self.assertEqual(User.query.filter_by(username='lib2').count(), 1)

    def test_librarian_cannot_access_user_management(self):
        login(self.client, 'librarian', 'library123')
        self.assertEqual(self.client.get('/admin/users/').status_code, 403)

    def test_deactivate_user(self):
        login(self.client, 'admin', 'admin123')
        with self.app.app_context():
            lib = User.query.filter_by(username='librarian').first()
        csrf = extract_csrf(self.client.get('/admin/users/').data)
        r = self.client.post(f'/admin/users/{lib.id}/toggle',
                             data={'__csrf': csrf}, follow_redirects=True)
        self.assertIn(b'deactivated', r.data)
        with self.app.app_context():
            self.assertFalse(User.query.get(lib.id).is_active_user)


class StudentExportTests(BaseCase):
    def test_student_export_csv(self):
        login(self.client, 'admin', 'admin123')
        r = self.client.get('/admin/students/export')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Student ID', r.data)
        self.assertIn(b'RN001', r.data)

    def test_book_export_csv(self):
        login(self.client, 'admin', 'admin123')
        r = self.client.get('/admin/books/export')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'PY001', r.data)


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