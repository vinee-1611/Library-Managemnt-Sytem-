from flask import Blueprint, render_template, request, flash, redirect, url_for
from flask_login import login_required, current_user
from models import db
from models.user import User, AdminProfile
from models.system import AuditLog
from routes.decorators import super_admin_required
from services.notification_service import audit_log

admin_users_bp = Blueprint('admin_users', __name__, url_prefix='/admin/users')

ROLES = ('super_admin', 'librarian')


@admin_users_bp.route('/')
@login_required
@super_admin_required
def index():
    role_filter = request.args.get('role', '').strip()
    q = request.args.get('q', '').strip()

    query = User.query.filter(User.role.in_(ROLES))
    if role_filter in ROLES:
        query = query.filter(User.role == role_filter)
    if q:
        search = f'%{q}%'
        query = query.filter(db.or_(User.username.ilike(search), User.email.ilike(search)))
    users = query.order_by(User.created_at.desc()).all()
    return render_template('admin/users.html', users=users, role_filter=role_filter, q=q)


@admin_users_bp.route('/add', methods=['GET', 'POST'])
@login_required
@super_admin_required
def add():
    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        role = request.form.get('role', 'librarian')
        password = request.form.get('password', '').strip()

        if not full_name or not username or not email:
            flash('Full name, username and email are required.', 'error')
            return render_template('admin/user_add.html', form=request.form), 400
        if role not in ROLES:
            role = 'librarian'
        if not password or len(password) < 6:
            flash('Password must be at least 6 characters.', 'error')
            return render_template('admin/user_add.html', form=request.form), 400
        if User.query.filter_by(username=username).first():
            flash(f'Username "{username}" is already taken.', 'error')
            return render_template('admin/user_add.html', form=request.form), 400
        if User.query.filter_by(email=email).first():
            flash(f'Email "{email}" is already registered.', 'error')
            return render_template('admin/user_add.html', form=request.form), 400

        try:
            new_user = User(username=username, email=email, role=role)
            new_user.set_password(password)
            db.session.add(new_user)
            db.session.flush()
            db.session.add(AdminProfile(
                user_id=new_user.id, full_name=full_name,
                phone=phone or None, department='Library'
            ))
            db.session.commit()
            audit_log(current_user, 'User added', 'user', new_user.id,
                      f'Added {full_name} as {role}')
            flash(f'{role.replace("_", " ").title()} account created for {full_name}.', 'success')
            return redirect(url_for('admin_users.index'))
        except Exception as e:
            db.session.rollback()
            flash(f'Unable to create account: {str(e)}', 'error')
            return render_template('admin/user_add.html', form=request.form), 400

    return render_template('admin/user_add.html', form={})


@admin_users_bp.route('/<int:user_id>/edit', methods=['GET', 'POST'])
@login_required
@super_admin_required
def edit(user_id):
    user = User.query.get_or_404(user_id)
    if user.role not in ROLES:
        flash('Cannot manage student accounts here.', 'error')
        return redirect(url_for('admin_users.index'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        full_name = request.form.get('full_name', '').strip()
        phone = request.form.get('phone', '').strip()
        role = request.form.get('role', user.role)

        if not full_name:
            flash('Full name is required.', 'error')
            return render_template('admin/user_edit.html', user=user), 400
        if role not in ROLES:
            role = user.role
        if email and User.query.filter(User.email == email, User.id != user.id).first():
            flash(f'Email "{email}" is already in use.', 'error')
            return render_template('admin/user_edit.html', user=user), 400
        if role != 'super_admin' and current_user.id == user.id:
            flash('You cannot demote your own account.', 'error')
            return render_template('admin/user_edit.html', user=user), 400

        user.email = email
        user.role = role
        profile = user.admin_profile
        if profile:
            profile.full_name = full_name
            profile.phone = phone or None
        elif full_name:
            db.session.add(AdminProfile(user_id=user.id, full_name=full_name, phone=phone or None))
        db.session.commit()
        audit_log(current_user, 'User updated', 'user', user.id,
                  f'Updated {full_name}')
        flash('Account updated.', 'success')
        return redirect(url_for('admin_users.index'))

    return render_template('admin/user_edit.html', user=user)


@admin_users_bp.route('/<int:user_id>/toggle', methods=['POST'])
@login_required
@super_admin_required
def toggle(user_id):
    user = User.query.get_or_404(user_id)
    if user.role not in ROLES:
        flash('Cannot manage student accounts here.', 'error')
        return redirect(url_for('admin_users.index'))
    if current_user.id == user.id:
        flash('You cannot deactivate your own account.', 'error')
        return redirect(url_for('admin_users.index'))
    user.is_active_user = not user.is_active_user
    db.session.commit()
    audit_log(current_user, 'User status changed', 'user', user.id,
              f'Active: {user.is_active_user}')
    flash(f'Account {"activated" if user.is_active_user else "deactivated"}.', 'success')
    return redirect(url_for('admin_users.index'))


@admin_users_bp.route('/<int:user_id>/reset-password', methods=['POST'])
@login_required
@super_admin_required
def reset_password(user_id):
    user = User.query.get_or_404(user_id)
    if user.role not in ROLES:
        flash('Cannot manage student accounts here.', 'error')
        return redirect(url_for('admin_users.index'))
    new_password = request.form.get('new_password', '').strip()
    if not new_password or len(new_password) < 6:
        flash('Password must be at least 6 characters.', 'error')
        return redirect(url_for('admin_users.index'))
    user.set_password(new_password)
    db.session.commit()
    audit_log(current_user, 'User password reset', 'user', user.id,
              f'Password reset for {user.username}')
    flash('Password reset successfully.', 'success')
    return redirect(url_for('admin_users.index'))


@admin_users_bp.route('/<int:user_id>/activity')
@login_required
@super_admin_required
def activity(user_id):
    user = User.query.get_or_404(user_id)
    if user.role not in ROLES:
        flash('Cannot manage student accounts here.', 'error')
        return redirect(url_for('admin_users.index'))
    page = request.args.get('page', 1, type=int)
    pagination = AuditLog.query.filter_by(user_id=user.id)\
        .order_by(AuditLog.timestamp.desc())\
        .paginate(page=page, per_page=20, error_out=False)
    return render_template('admin/user_activity.html', user=user, logs=pagination.items,
                           pagination=pagination)