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
    from routes.admin_users import admin_users_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(books_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(librarian_bp)
    app.register_blueprint(admin_users_bp)

    register_error_handlers(app)
    register_context_processors(app)

    @app.before_request
    def verify_csrf():
        from services.csrf import validate_token
        validate_token()

    with app.app_context():
        import os
    os.makedirs(os.path.join(app.instance_path), exist_ok=True)
    db.create_all()
        _auto_migrate(db.engine)
        seed_demo_data()

    return app


def _auto_migrate(engine):
    """Add columns introduced after the schema was first created.

    db.create_all() only creates missing tables; it never alters existing
    tables. For databases created before these columns existed, add them here
    so the running schema matches the models.
    """
    from sqlalchemy import inspect as sa_inspect, text

    inspector = sa_inspect(engine)
    existing_student_cols = {
        c['name'] for c in inspector.get_columns('students')
    } if inspector.has_table('students') else set()

    student_additions = {
        'program': 'VARCHAR(100)',
        'id_card_barcode': 'VARCHAR(50)',
        'admission_no': 'VARCHAR(50)',
    }
    for col, dtype in student_additions.items():
        if col not in existing_student_cols:
            db.session.execute(text(f'ALTER TABLE students ADD COLUMN {col} {dtype}'))

    if 'id_card_barcode' not in existing_student_cols:
        db.session.execute(text(
            'CREATE UNIQUE INDEX IF NOT EXISTS ix_students_id_card_barcode '
            'ON students (id_card_barcode)'
        ))

    db.session.commit()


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

    from models.system import SystemSetting
    from models.user import User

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

    if not User.query.filter_by(username='admin').first():
        _seed_demo_users()

    _seed_demo_books()


def _seed_demo_users():
    from models.user import User, AdminProfile
    from models.student import Student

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

    db.session.commit()


def _seed_demo_books():
    from models.book import Book, BookCopy

    demo_books = [
        # Programming
        ('PY001', 'Learning Python', 'Mark Lutz', '9781449355739', 'Programming', 'Python', 'CS'),
        ('PY002', 'Python Crash Course', 'Eric Matthes', '9781593279288', 'Programming', 'Python', 'CS'),
        ('PY003', 'Fluent Python', 'Luciano Ramalho', '9781491946008', 'Programming', 'Python', 'CS'),
        ('PR001', 'The C Programming Language', 'Kernighan & Ritchie', '9780131103627', 'Programming', 'C Programming', 'CS'),
        ('PR002', 'Head First Java', 'Kathy Sierra', '9780596009205', 'Programming', 'Java Programming', 'CS'),
        ('PR003', 'Introduction to Algorithms', 'Thomas Cormen', '9780262033848', 'Programming', 'Algorithms', 'CS'),
        ('WEB001', 'JavaScript: The Good Parts', 'Douglas Crockford', '9780596517748', 'Programming', 'Web Development', 'CS'),
        # Databases
        ('DB001', 'Database Management Systems', 'Raghu Ramakrishnan', '9780072465631', 'Database', 'Databases', 'CS'),
        ('DB002', 'SQL in 10 Minutes', 'Ben Forta', '9780135182796', 'Database', 'SQL', 'CS'),
        # Artificial Intelligence, Machine Learning, Deep Learning, Data Science
        ('AI001', 'Artificial Intelligence: A Modern Approach', 'Stuart Russell', '9780134610993', 'AI', 'Artificial Intelligence', 'CS'),
        ('AI002', 'Artificial Intelligence', 'Elaine Rich', '9780070522633', 'AI', 'Artificial Intelligence', 'CS'),
        ('ML001', 'Machine Learning', 'Tom Mitchell', '9780070428072', 'AI', 'Machine Learning', 'CS'),
        ('ML002', 'Pattern Recognition and Machine Learning', 'Christopher Bishop', '9780387310732', 'AI', 'Machine Learning', 'CS'),
        ('ML003', 'Hands-On Machine Learning with Scikit-Learn, Keras & TensorFlow', 'Aurelien Geron', '9781492032649', 'AI', 'Machine Learning', 'CS'),
        ('ML004', 'Introduction to Machine Learning with Python', 'Andreas Muller', '9781449369415', 'AI', 'Machine Learning', 'CS'),
        ('DL001', 'Deep Learning', 'Ian Goodfellow', '9780262035613', 'AI', 'Deep Learning', 'CS'),
        ('DL002', 'Deep Learning with Python', 'Francois Chollet', '9781617294433', 'AI', 'Deep Learning', 'CS'),
        ('DL003', 'Practical Deep Learning for Coders', 'Jeremy Howard', '9781680456264', 'AI', 'Deep Learning', 'CS'),
        ('DS001', 'Data Structures and Algorithms in Python', 'Michael Goodrich', '9781118290279', 'Programming', 'Data Structures', 'CS'),
        ('DS002', 'Data Science from Scratch', 'Joel Grus', '9781491901427', 'AI', 'Data Science', 'CS'),
        ('DS003', 'Introduction to Statistical Learning', 'Gareth James', '9781461471370', 'AI', 'Data Science', 'CS'),
        # Operating Systems
        ('OS001', 'Operating System Concepts', 'Abraham Silberschatz', '9781118063330', 'OS', 'Operating Systems', 'CS'),
        ('OS002', 'Modern Operating Systems', 'Andrew Tanenbaum', '9780133591620', 'OS', 'Operating Systems', 'CS'),
        # Networking & System Networking
        ('CN001', 'Computer Networks', 'Andrew Tanenbaum', '9780132126953', 'Networking', 'Computer Networks', 'CS'),
        ('NET001', 'Computer Networking: A Top-Down Approach', 'Kurose & Ross', '9780133594140', 'Networking', 'System Networking', 'CS'),
        ('NET002', 'TCP/IP Illustrated, Vol 1: The Protocols', 'W. Richard Stevens', '9780321336316', 'Networking', 'System Networking', 'CS'),
        ('NET003', 'Data Communications and Networking', 'Behrouz Forouzan', '9780072967753', 'Networking', 'System Networking', 'CS'),
        ('NET004', 'Cryptography and Network Security', 'William Stallings', '9780134444284', 'Networking', 'Network Security', 'CS'),
        ('NET005', 'Cloud Computing: Concepts, Technology & Architecture', 'Thomas Erl', '9780133387520', 'Networking', 'Cloud Computing', 'CS'),
        # Cybersecurity
        ('SEC001', 'The Web Application Hacker\'s Handbook', 'Dafydd Stuttard', '9781118026472', 'Networking', 'Cybersecurity', 'CS'),
        # Electronics & Electrical
        ('ELT001', 'Digital Design', 'M. Morris Mano', '9780134549897', 'Electronics', 'Digital Electronics', 'ECE'),
        ('ELT002', 'Microprocessor Architecture and Programming', 'Ramesh Gaonkar', '9788188829088', 'Electronics', 'Microprocessors', 'ECE'),
        ('ELT003', 'Electric Circuits', 'James Nilsson', '9780134746968', 'Electrical', 'Circuit Analysis', 'EEE'),
        # Mechanical
        ('MEC001', 'Engineering Thermodynamics', 'P.K. Nag', '9780070260658', 'Mechanical', 'Thermodynamics', 'ME'),
        ('MEC002', 'Strength of Materials', 'R.K. Bansal', '9788131808131', 'Mechanical', 'Solid Mechanics', 'ME'),
        ('MEC003', 'Theory of Machines', 'S.S. Rattan', '9780070144774', 'Mechanical', 'Kinematics', 'ME'),
        # Civil
        ('CIV001', 'Concrete Technology', 'M.L. Gambhir', '9780070151062', 'Civil', 'Concrete Technology', 'CE'),
        ('CIV002', 'Surveying, Vol 1', 'B.C. Punmia', '9788170088530', 'Civil', 'Surveying', 'CE'),
        # Physics & Chemistry
        ('PHY001', 'Concepts of Physics, Vol 1', 'H.C. Verma', '9788177091878', 'Physics', 'Classical Mechanics', 'PH'),
        ('PHY002', 'Fundamentals of Physics', 'Halliday, Resnick & Walker', '9781118230725', 'Physics', 'General Physics', 'PH'),
        ('CHM001', 'Organic Chemistry', 'Morrison & Boyd', '9788120344433', 'Chemistry', 'Organic Chemistry', 'CH'),
        ('CHM002', 'Atkins\' Physical Chemistry', 'Peter Atkins', '9780199697403', 'Chemistry', 'Physical Chemistry', 'CH'),
        # Mathematics
        ('MATH001', 'Higher Engineering Mathematics', 'B.S. Grewal', '9788174091955', 'Mathematics', 'Engineering Mathematics', 'MA'),
        ('MATH002', 'Advanced Engineering Mathematics', 'Erwin Kreyszig', '9780470458365', 'Mathematics', 'Engineering Mathematics', 'MA'),
        # Management, Economics & Finance
        ('MGT001', 'Principles of Management', 'P.C. Tripathi', '9780070583610', 'Management', 'Management', 'MBA'),
        ('MGT002', 'Marketing Management', 'Philip Kotler', '9789332585621', 'Management', 'Marketing', 'MBA'),
        ('MGT003', 'Financial Management', 'I.M. Pandey', '9788125937142', 'Management', 'Finance', 'MBA'),
        ('ECO001', 'Engineering Economics', 'William Sullivan', '9780132779289', 'Economics', 'Engineering Economics', 'MBA'),
        # English Literature & General Reading
        ('ENG001', 'Pride and Prejudice', 'Jane Austen', '9780141439518', 'Literature', 'English Literature', 'GEN'),
        ('ENG002', '1984', 'George Orwell', '9780451524935', 'Literature', 'English Literature', 'GEN'),
        ('ENG003', 'To Kill a Mockingbird', 'Harper Lee', '9780061120084', 'Literature', 'English Literature', 'GEN'),
        ('GEN001', 'Wings of Fire', 'A.P.J. Abdul Kalam', '9788173711466', 'General', 'Biography', 'GEN'),
        ('GEN002', 'Think and Grow Rich', 'Napoleon Hill', '9781585424337', 'General', 'Self Improvement', 'GEN'),
        ('GEN003', 'Atomic Habits', 'James Clear', '9780735211292', 'General', 'Self Improvement', 'GEN'),
    ]
    shelves = {
        'Programming': ('A-1', 'R-1'), 'Database': ('A-2', 'R-1'), 'AI': ('A-3', 'R-1'),
        'OS': ('A-4', 'R-2'), 'Networking': ('B-1', 'R-2'), 'Electronics': ('B-2', 'R-3'),
        'Electrical': ('B-3', 'R-3'), 'Mechanical': ('C-1', 'R-4'), 'Civil': ('C-2', 'R-4'),
        'Physics': ('D-1', 'R-5'), 'Chemistry': ('D-2', 'R-5'), 'Mathematics': ('E-1', 'R-6'),
        'Management': ('F-1', 'R-7'), 'Economics': ('F-2', 'R-7'),
        'Literature': ('G-1', 'R-8'), 'General': ('G-2', 'R-8'),
    }
    for code, title, author, isbn, cat, subject, dept in demo_books:
        if Book.query.filter_by(book_code=code).first():
            continue
        shelf, rack = shelves.get(cat, ('A-1', 'R-1'))
        book = Book(
            book_code=code, title=title, author=author, isbn=isbn,
            category=cat, subject=subject, department=dept,
            total_copies=2, available_copies=2,
            shelf_number=shelf, rack_number=rack, status='active'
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