from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, current_user, login_required
from models import db
from models.user import User, AdminProfile
from models.student import Student
from models.system import AuditLog
from services.notification_service import audit_log
from services import otp_service
from datetime import datetime

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(_home_for_user())

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        role = request.form.get('role', '').strip()
        user = User.query.filter(
            (User.username == username) | (User.email == username)
        ).first()

        if not user or not user.check_password(password):
            flash('Invalid username or password.', 'error')
            return render_template('auth/login.html', form=request.form)

        if not user.is_active_user:
            flash('This account has been deactivated. Contact the library admin.', 'error')
            return render_template('auth/login.html', form=request.form)

        if role and not _role_matches(user, role):
            flash(f'This is a {_role_label(user.role)} account. Please use the {_role_label(user.role)} tab to sign in.',
                  'error')
            return render_template('auth/login.html', form=request.form)

        login_user(user)
        user.last_login = datetime.utcnow()
        db.session.commit()
        audit_log(user, 'User logged in', 'user', user.id, None, request.remote_addr)
        flash(f'Welcome back, {user.username}!', 'success')
        return redirect(_home_for_user())

    return render_template('auth/login.html')


def _role_label(role):
    return {
        'super_admin': 'Admin',
        'librarian': 'Librarian',
        'student': 'Student',
    }.get(role, role)


def _role_matches(user, role):
    return (
        (role == 'super_admin' and user.is_super_admin)
        or (role == 'librarian' and user.is_librarian)
        or (role == 'student' and user.is_student)
    )


def _home_for_user():
    if current_user.is_super_admin or current_user.is_librarian:
        return url_for('librarian.dashboard')
    return url_for('student.dashboard')


@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(_home_for_user())

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        roll_number = request.form.get('roll_number', '').strip()
        department = request.form.get('department', '').strip()
        section = request.form.get('section', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        errors = _validate_signup(full_name, roll_number, department, email,
                                  password, confirm_password)

        if errors:
            for err in errors:
                flash(err, 'error')
            return render_template('auth/signup.html', form=request.form)

        # Mandatory email verification: generate an OTP and email it. Only
        # proceed to the OTP step if the email is actually sent.
        otp = otp_service.generate_otp()
        sent, reason = otp_service.send_email_otp(full_name, email, otp)
        if not sent:
            flash(reason or 'Could not send the verification OTP to your email.', 'error')
            return render_template('auth/signup.html', form=request.form)

        otp_service.store_pending(session, {
            'full_name': full_name,
            'roll_number': roll_number,
            'department': department,
            'section': section,
            'email': email,
            'password': password,
        }, otp)
        flash(f'A verification code has been sent to {email}. Please enter it to complete signup.', 'success')
        return redirect(url_for('auth.signup_verify'))

    return render_template('auth/signup.html')


@auth_bp.route('/signup/verify', methods=['GET', 'POST'])
def signup_verify():
    if current_user.is_authenticated:
        return redirect(_home_for_user())

    pending = otp_service.get_pending(session)

    if request.method == 'POST':
        if not pending:
            flash('Your signup session has expired. Please start over.', 'error')
            return redirect(url_for('auth.signup'))

        submitted = request.form.get('otp', '').strip()

        if otp_service.is_expired(pending):
            otp_service.clear_pending(session)
            flash('The verification code has expired. Please sign up again.', 'error')
            return redirect(url_for('auth.signup'))

        if not otp_service.submit_otp(pending, submitted):
            flash('Incorrect verification code. Please try again.', 'error')
            return render_template('auth/signup_verify.html',
                                   email=pending['data']['email'])

        # OTP verified — create the account
        data = pending['data']
        roll_number = data['roll_number']
        user = User(username=roll_number, email=data['email'], role='student')
        user.set_password(data['password'])
        db.session.add(user)
        db.session.flush()

        student = Student(
            user_id=user.id,
            student_id=f'STU{user.id:04d}',
            roll_number=roll_number,
            full_name=data['full_name'],
            department=data['department'],
            section=data.get('section'),
            email=data['email'],
            status='active'
        )
        db.session.add(student)
        db.session.commit()

        audit_log(user, 'Student self-registered (email verified)', 'student', student.id,
                  f'{data["full_name"]} ({roll_number})')
        otp_service.clear_pending(session)
        flash('Account created successfully. Please log in.', 'success')
        return redirect(url_for('auth.login'))

    if not pending:
        flash('Please start signup first.', 'error')
        return redirect(url_for('auth.signup'))

    return render_template('auth/signup_verify.html', email=pending['data']['email'])


@auth_bp.route('/signup/resend', methods=['POST'])
def signup_resend():
    pending = otp_service.get_pending(session)
    if not pending:
        flash('Your signup session has expired. Please start over.', 'error')
        return redirect(url_for('auth.signup'))

    data = pending['data']
    otp = otp_service.generate_otp()
    sent, reason = otp_service.send_email_otp(data['full_name'], data['email'], otp)
    if not sent:
        flash(reason or 'Could not resend the verification code.', 'error')
    else:
        otp_service.store_pending(session, data, otp)
        flash(f'A new verification code has been sent to {data["email"]}.', 'success')
    return redirect(url_for('auth.signup_verify'))


def _validate_signup(full_name, roll_number, department, email, password, confirm_password):
    errors = []

    if not full_name:
        errors.append('Full name is required.')
    if not roll_number:
        errors.append('Roll number is required.')
    if not department:
        errors.append('Department is required.')
    if not email or '@' not in email or '.' not in email:
        errors.append('A valid email address is required.')
    if len(password) < 6:
        errors.append('Password must be at least 6 characters.')
    if password != confirm_password:
        errors.append('Passwords do not match.')

    if not errors:
        existing_user = Student.query.filter(db.or_(
            Student.roll_number == roll_number,
            Student.email == email
        )).first()
        existing_username = User.query.filter_by(username=roll_number).first()
        existing_email = User.query.filter_by(email=email).first()

        if existing_user or existing_username:
            errors.append(f'An account already exists for roll number {roll_number}.')
        elif existing_email:
            errors.append(f'An account already exists for email {email}.')

    return errors


@auth_bp.route('/logout')
@login_required
def logout():
    audit_log(current_user, 'User logged out', 'user', current_user.id, None, request.remote_addr)
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('auth.login'))