from flask import Blueprint, render_template, request, flash, redirect, url_for
from flask_login import login_required, current_user
from models import db
from models.student import Student
from models.user import User
from models.system import ImportHistory
from routes.decorators import admin_required
from services.notification_service import audit_log
from services.import_service import import_students

students_bp = Blueprint('students', __name__, url_prefix='/admin/students')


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
                Student.department.ilike(search),
                Student.email.ilike(search)
            )
        )
    pagination = student_query.order_by(Student.full_name).paginate(page=page, per_page=per_page, error_out=False)
    return render_template('admin/students.html', students=pagination.items,
                           pagination=pagination, query=query)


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
    student.status = 'inactive' if student.status == 'active' else 'active'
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
        student.year = request.form.get('year', '').strip()
        student.section = request.form.get('section', '').strip()
        student.email = request.form.get('email', '').strip()
        student.mobile = request.form.get('mobile', '').strip()
        db.session.commit()
        audit_log(current_user, 'Student updated', 'student', student.id,
                  f'Updated {student.full_name}')
        flash('Student record updated.', 'success')
        return redirect(url_for('students.detail', student_id=student.id))
    return render_template('admin/student_edit.html', student=student)