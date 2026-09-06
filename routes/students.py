import re
from flask import Blueprint, render_template, request, flash, redirect, url_for
from flask_login import login_required, current_user
from models import db
from models.student import Student
from models.user import User
from models.book import BookCopy
from models.system import ImportHistory
from models.loan import Loan
from models.fine import Fine
from routes.decorators import admin_required
from services.notification_service import audit_log
from services.import_service import import_students

students_bp = Blueprint('students', __name__, url_prefix='/admin/students')


def _lookup_student(identifier):
    if not identifier:
        return None
    return (Student.query.filter_by(student_id=identifier).first()
            or Student.query.filter_by(roll_number=identifier).first()
            or Student.query.filter_by(id_card_barcode=identifier).first())


@students_bp.route('/')
@login_required
@admin_required
def index():
    query = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = 15

    student_query = Student.query
    if query:
        search = f'%{query}%'
        student_query = student_query.filter(
            db.or_(
                Student.full_name.ilike(search),
                Student.student_id.ilike(search),
                Student.roll_number.ilike(search),
                Student.id_card_barcode.ilike(search),
                Student.department.ilike(search),
                Student.email.ilike(search),
                Student.mobile.ilike(search)
            )
        )
    status_filter = request.args.get('status', '').strip()
    if status_filter in ('active', 'inactive', 'archived'):
        student_query = student_query.filter(Student.status == status_filter)
    pagination = student_query.order_by(Student.full_name).paginate(page=page, per_page=per_page, error_out=False)
    counts = {
        'active': Student.query.filter_by(status='active').count(),
        'inactive': Student.query.filter_by(status='inactive').count(),
        'archived': Student.query.filter_by(status='archived').count()
    }
    return render_template('admin/students.html', students=pagination.items,
                           pagination=pagination, query=query, status_filter=status_filter,
                           counts=counts)


@students_bp.route('/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add():
    form = request.form if request.method == 'POST' else {}
    if request.method == 'POST':
        student_id = form.get('student_id', '').strip()
        roll_number = form.get('roll_number', '').strip()
        full_name = form.get('full_name', '').strip()
        department = form.get('department', '').strip()
        branch = form.get('branch', '').strip()
        program = form.get('program', '').strip()
        year = form.get('year', '').strip()
        section = form.get('section', '').strip()
        email = form.get('email', '').strip()
        mobile = form.get('mobile', '').strip()
        id_card_barcode = form.get('id_card_barcode', '').strip()
        admission_no = form.get('admission_no', '').strip()
        account_status = form.get('account_status', 'active')
        password = form.get('password', '').strip()

        errors = []

        if not student_id:
            errors.append('Student ID is required.')
        if not roll_number:
            errors.append('Roll Number is required.')
        if not full_name:
            errors.append('Student Name is required.')
        if not department:
            errors.append('Department is required.')
        if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
            errors.append('Please enter a valid email address.')
        if mobile and not re.match(r'^[0-9+\-\s]{8,15}$', mobile):
            errors.append('Please enter a valid mobile number.')
        if id_card_barcode and len(id_card_barcode) < 3:
            errors.append('ID Card Barcode must be at least 3 characters.')

        if student_id and Student.query.filter_by(student_id=student_id).first():
            errors.append(f'A student with Student ID "{student_id}" already exists.')
        if roll_number and Student.query.filter_by(roll_number=roll_number).first():
            errors.append(f'A student with roll number "{roll_number}" already exists.')
        if email and Student.query.filter_by(email=email).first():
            errors.append(f'A student with email "{email}" already exists.')
        if email and User.query.filter_by(email=email).first():
            errors.append(f'{email} is already registered to another account.')
        if id_card_barcode:
            existing = (Student.query.filter_by(id_card_barcode=id_card_barcode).first()
                        or BookCopy.query.filter_by(barcode=id_card_barcode).first())
            if existing:
                errors.append(f'A student with ID Card Barcode "{id_card_barcode}" already exists.')

        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('admin/student_add.html', form=form), 400

        username = roll_number
        if User.query.filter_by(username=username).first():
            username = f'{roll_number}_{student_id}'

        try:
            new_user = User(
                username=username,
                email=email or f'{student_id}@placeholder.local',
                role='student'
            )
            default_password = password or student_id
            new_user.set_password(default_password)
            db.session.add(new_user)
            db.session.flush()

            new_student = Student(
                user_id=new_user.id,
                student_id=student_id,
                roll_number=roll_number,
                full_name=full_name,
                department=department,
                branch=branch or None,
                program=program or None,
                year=year or None,
                section=section or None,
                email=email or f'{student_id}@placeholder.local',
                mobile=mobile or None,
                id_card_barcode=id_card_barcode or None,
                admission_no=admission_no or None,
                status=account_status if account_status in ('active', 'inactive', 'archived') else 'active'
            )
            db.session.add(new_student)
            db.session.commit()
            student_id_out = new_student.id
            db.session.expire_all()

            audit_log(current_user, 'Student added', 'student', student_id_out,
                      f'{full_name} (roll: {roll_number})')
            flash('Student added successfully.', 'success')
            return redirect(url_for('students.detail', student_id=student_id_out))
        except Exception as e:
            db.session.rollback()
            flash(f'Unable to add student: {str(e)}', 'error')
            return render_template('admin/student_add.html', form=form), 400

    return render_template('admin/student_add.html', form=form)


@students_bp.route('/export')
@login_required
@admin_required
def export():
    import csv, io
    from flask import Response
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Student ID', 'Roll Number', 'Name', 'Department', 'Branch',
                     'Program', 'Year', 'Section', 'Email', 'Mobile',
                     'ID Card Barcode', 'Admission No', 'Status'])
    for s in Student.query.order_by(Student.roll_number).all():
        writer.writerow([s.student_id, s.roll_number, s.full_name, s.department,
                         s.branch, s.program, s.year, s.section, s.email,
                         s.mobile, s.id_card_barcode, s.admission_no, s.status])
    output.seek(0)
    return Response(output.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=students_export.csv'})


@students_bp.route('/<int:student_id>')
@login_required
@admin_required
def detail(student_id):
    student = Student.query.get_or_404(student_id)
    return render_template('admin/student_detail.html', student=student)


@students_bp.route('/<int:student_id>/toggle-status', methods=['POST'])
@login_required
@admin_required
def toggle_status(student_id):
    student = Student.query.get_or_404(student_id)
    student.status = 'active' if student.status in ('inactive', 'archived') else 'inactive'
    user = User.query.get(student.user_id)
    if user:
        user.is_active_user = student.status == 'active'
    db.session.commit()
    audit_log(current_user, 'Student status changed', 'student', student.id,
              f'{student.full_name} -> {student.status}')
    flash(f'Student {student.full_name} status set to {student.status}.', 'success')
    return redirect(url_for('students.detail', student_id=student.id))


@students_bp.route('/import', methods=['GET', 'POST'])
@login_required
@admin_required
def import_students_view():
    if request.method == 'POST':
        file = request.files.get('file')
        if not file or not file.filename:
            flash('Please select a file to import.', 'error')
            return redirect(url_for('students.import_students_view'))
        result = import_students(file, current_user)
        if result['status'] == 'error':
            flash(result['message'], 'error')
        else:
            flash(f"Imported {result['successful']} of {result['total']} students "
                  f"({result['failed']} failed).", 'success')
            if result['failed']:
                for err in result['errors'][:10]:
                    flash(err, 'error')
        return redirect(url_for('students.import_students_view'))
    return render_template('admin/student_import.html')


@students_bp.route('/<int:student_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit(student_id):
    student = Student.query.get_or_404(student_id)
    if request.method == 'POST':
        student.full_name = request.form.get('full_name', student.full_name).strip()
        student.department = request.form.get('department', student.department).strip()
        student.branch = request.form.get('branch', '').strip()
        student.program = request.form.get('program', '').strip()
        student.year = request.form.get('year', '').strip()
        student.section = request.form.get('section', '').strip()
        student.email = request.form.get('email', '').strip()
        student.mobile = request.form.get('mobile', '').strip()
        new_barcode = request.form.get('id_card_barcode', '').strip() or None
        student.admission_no = request.form.get('admission_no', '').strip() or None

        if new_barcode:
            clash = Student.query.filter(
                Student.id_card_barcode == new_barcode,
                Student.id != student.id
            ).first()
            if clash:
                flash(f'ID Card Barcode "{new_barcode}" belongs to another student.', 'error')
                return render_template('admin/student_edit.html', student=student)
        student.id_card_barcode = new_barcode
        db.session.commit()
        audit_log(current_user, 'Student updated', 'student', student.id,
                  f'Updated {student.full_name}')
        flash('Student record updated.', 'success')
        return redirect(url_for('students.detail', student_id=student.id))
    return render_template('admin/student_edit.html', student=student)


@students_bp.route('/<int:student_id>/reset-password', methods=['POST'])
@login_required
@admin_required
def reset_password(student_id):
    student = Student.query.get_or_404(student_id)
    user = User.query.get(student.user_id)
    new_password = request.form.get('new_password', '').strip()
    if not user:
        flash('No login account linked to this student.', 'error')
        return redirect(url_for('students.detail', student_id=student.id))
    if not new_password:
        flash('Enter a new password.', 'error')
        return redirect(url_for('students.detail', student_id=student.id))
    if len(new_password) < 4:
        flash('Password must be at least 4 characters.', 'error')
        return redirect(url_for('students.detail', student_id=student.id))
    user.set_password(new_password)
    db.session.commit()
    audit_log(current_user, 'Student password reset', 'student', student.id,
              f'Password reset for {student.full_name}')
    flash(f'Password reset for {student.full_name}.', 'success')
    return redirect(url_for('students.detail', student_id=student.id))


@students_bp.route('/<int:student_id>/archive', methods=['POST'])
@login_required
@admin_required
def archive(student_id):
    student = Student.query.get_or_404(student_id)
    student.status = 'archived'
    user = User.query.get(student.user_id)
    if user:
        user.is_active_user = False
    db.session.commit()
    audit_log(current_user, 'Student archived', 'student', student.id,
              f'Archived {student.full_name}')
    flash(f'Student {student.full_name} archived. History preserved.', 'success')
    return redirect(url_for('students.index'))