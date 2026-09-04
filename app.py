import os
import logging
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()

from flask import Flask, render_template
from flask_migrate import Migrate

from config import config
from models import db, login_manager
from services.email_service import email_service
from services.notification_service import notification_service
from services.newsletter_service import newsletter_service


def create_app(config_name=None):
    config_name = config_name or os.environ.get('FLASK_ENV', 'development')
    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config['default']))

    db.init_app(app)
    migrate = Migrate(app, db)
    login_manager.init_app(app)

    email_service.init_app(app)

    from routes.main import main_bp
    from routes.auth import auth_bp
    from routes.student import student_bp
    from routes.books import books_bp
    from routes.students import students_bp
    from routes.transactions import transactions_bp
    from routes.librarian import librarian_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(books_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(librarian_bp)

    register_error_handlers(app)
    register_context_processors(app)

    @app.before_request
    def verify_csrf():
        from services.csrf import validate_token
        validate_token()

    with app.app_context():
        db.create_all()
        seed_demo_data()

    return app


def register_error_handlers(app):
    @app.errorhandler(400)
    def bad_request(e):
        return render_template('errors/400.html'), 400

    @app.errorhandler(401)
    def unauthorized(e):
        return render_template('errors/401.html'), 401

    @app.errorhandler(403)
    def forbidden(e):
        return render_template('errors/403.html'), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        db.session.rollback()
        return render_template('errors/500.html'), 500


def register_context_processors(app):
    import json

    @app.context_processor
    def inject_globals():
        from models.system import SystemSetting
        try:
            app_name = SystemSetting.get('library_name', 'College Library')
        except Exception:
            app_name = 'College Library'
        return {
            'app_name': app_name,
            'now': datetime.utcnow(),
            'current_year': datetime.utcnow().year,
            'csrf_token': generate_csrf_token()
        }

    @app.template_filter('from_json')
    def from_json_filter(value, default=None):
        try:
            import json
            return json.loads(value) if value else default
        except Exception:
            return default


def generate_csrf_token():
    import secrets
    from flask import session
    if '__csrf_token' not in session:
        session['__csrf_token'] = secrets.token_hex(32)
    return session['__csrf_token']


def seed_demo_data():
    """Create demo data ONLY in development (non-production database)."""
    if os.environ.get('DATABASE_URL') and 'postgres' in os.environ.get('DATABASE_URL', ''):
        return
    if os.environ.get('FLASK_ENV') == 'production':
        return
    if os.environ.get('SEED_DEMO') == '0':
        return

    from models.user import User, AdminProfile
    from models.student import Student
    from models.book import Book, BookCopy
    from models.system import SystemSetting

    defaults = {
        'library_name': 'College Library',
        'loan_period': '15',
        'max_books': '3',
        'reminder_days': '2',
        'fine_per_day': '5.0',
        'max_fine': '500.0',
        'grace_period': '0',
        'email_enabled': 'false',
        'sms_enabled': 'false',
        'newsletter_enabled': 'true',
    }
    for key, value in defaults.items():
        if not SystemSetting.query.filter_by(key=key).first():
            SystemSetting.set(key, value)

    if User.query.filter_by(username='admin').first():
        return

    admin = User(username='admin', email='admin@college.edu', role='super_admin')
    admin.set_password('admin123')
    db.session.add(admin)
    db.session.flush()
    db.session.add(AdminProfile(
        user_id=admin.id, full_name='System Administrator', department='Administration'
    ))

    librarian = User(username='librarian', email='librarian@college.edu', role='librarian')
    librarian.set_password('library123')
    db.session.add(librarian)
    db.session.flush()
    db.session.add(AdminProfile(
        user_id=librarian.id, full_name='Library Incharge', department='Library'
    ))

    demo_students = [
        ('STU001', 'RN001', 'Aarav Sharma', 'Computer Science', 'CSE', '3rd', 'A', 'aarav@college.edu', '9876543210'),
        ('STU002', 'RN002', 'Priya Patel', 'Electronics', 'ECE', '2nd', 'B', 'priya@college.edu', '9876543211'),
        ('STU003', 'RN003', 'Rahul Verma', 'Mechanical', 'ME', '4th', 'A', 'rahul@college.edu', '9876543212'),
        ('STU004', 'RN004', 'Ananya Gupta', 'Computer Science', 'CSE', '1st', 'C', 'ananya@college.edu', '9876543213'),
        ('STU005', 'RN005', 'Vikram Singh', 'Civil', 'CE', '3rd', 'B', 'vikram@college.edu', '9876543214'),
    ]
    for sid, roll, name, dept, branch, year, section, email, mobile in demo_students:
        user = User(username=roll, email=email, role='student')
        user.set_password(sid)
        db.session.add(user)
        db.session.flush()
        db.session.add(Student(
            user_id=user.id, student_id=sid, roll_number=roll,
            full_name=name, department=dept, branch=branch,
            year=year, section=section, email=email, mobile=mobile, status='active'
        ))

    demo_books = [
        ('PY001', 'Learning Python', 'Mark Lutz', '9781449355739', 'Programming', 'Python', 'CS'),
        ('DB001', 'Database Management Systems', 'Raghu Ramakrishnan', '9780072465631', 'Database', 'Databases', 'CS'),
        ('AI001', 'Artificial Intelligence: A Modern Approach', 'Stuart Russell', '9780134610993', 'AI', 'Artificial Intelligence', 'CS'),
        ('OS001', 'Operating System Concepts', 'Abraham Silberschatz', '9781118063330', 'OS', 'Operating Systems', 'CS'),
        ('DS001', 'Data Structures and Algorithms', 'Thomas Cormen', '9780262033848', 'Programming', 'Data Structures', 'CS'),
        ('CN001', 'Computer Networks', 'Andrew Tanenbaum', '9780132126953', 'Networking', 'Computer Networks', 'CS'),
    ]
    for code, title, author, isbn, cat, subject, dept in demo_books:
        if Book.query.filter_by(book_code=code).first():
            continue
        book = Book(
            book_code=code, title=title, author=author, isbn=isbn,
            category=cat, subject=subject, department=dept,
            total_copies=2, available_copies=2,
            shelf_number='A-1', rack_number='R-1', status='active'
        )
        db.session.add(book)
        db.session.flush()
        for i in range(1, 3):
            db.session.add(BookCopy(
                book_id=book.id, barcode=f'BOOK-{code}-{i:04d}', status='available'
            ))

    db.session.commit()


app = create_app()

if __name__ == '__main__':
    host = os.environ.get('HOST', '0.0.0.0')
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_ENV', 'development') != 'production'
    app.run(host=host, port=port, debug=debug)