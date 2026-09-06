from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify
from flask_login import login_required, current_user
from models import db
from models.book import Book
from models.book import BookCopy
from models.student import Student
from models.loan import Loan
from models.fine import Fine
from models.notification import Notification
from models.newsletter import NewsletterArticle
from models.system import SystemSetting, ImportHistory, AuditLog
from routes.decorators import admin_required
from services.notification_service import audit_log, notification_service
from services.newsletter_service import newsletter_service
from datetime import datetime, timedelta

librarian_bp = Blueprint('librarian', __name__, url_prefix='/admin')


@librarian_bp.route('/')
@login_required
@admin_required
def dashboard():
    total_books = Book.query.filter_by(status='active').count()
    total_copies = sum(b.total_copies for b in Book.query.all())
    available_copies = sum(b.available_copies for b in Book.query.all())
    total_students = Student.query.count()
    active_students = Student.query.filter_by(status='active').count()

    issued_loans = Loan.query.filter_by(status='issued').count()
    overdue_loans = Loan.query.filter_by(status='overdue').count()
    returned_loans = Loan.query.filter_by(status='returned').count()

    today = datetime.utcnow().date()
    today_start = datetime(today.year, today.month, today.day)
    today_issues = Loan.query.filter(Loan.issued_at >= today_start).count()
    today_returns = Loan.query.filter(Loan.returned_at >= today_start).count()

    outstanding_fines = db.session.query(db.func.coalesce(db.func.sum(Fine.amount), 0))\
        .filter(Fine.payment_status == 'pending').scalar() or 0

    recent_loans = Loan.query.order_by(Loan.issued_at.desc()).limit(5).all()
    recent_imports = ImportHistory.query.order_by(ImportHistory.date.desc()).limit(5).all()

    return render_template('admin/dashboard.html',
                           total_books=total_books,
                           total_copies=total_copies,
                           available_copies=available_copies,
                           issued_copies=issued_loans,
                           overdue_loans=overdue_loans,
                           returned_loans=returned_loans,
                           total_students=total_students,
                           active_students=active_students,
                           today_issues=today_issues,
                           today_returns=today_returns,
                           outstanding_fines=outstanding_fines,
                           recent_loans=recent_loans,
                           recent_imports=recent_imports)


@librarian_bp.route('/search')
@login_required
@admin_required
def search():
    query = request.args.get('q', '').strip()
    results = {'students': [], 'books': [], 'copies': [], 'loans': []}
    if query:
        search = f'%{query}%'

        students = (Student.query.filter(db.or_(
            Student.full_name.ilike(search),
            Student.student_id.ilike(search),
            Student.roll_number.ilike(search),
            Student.id_card_barcode.ilike(search),
            Student.email.ilike(search)
        )).limit(10).all())
        results['students'] = [{
            'student': s,
            'active': len(s.active_loans),
            'overdue': len(s.overdue_loans),
            'dues': s.outstanding_fines
        } for s in students]

        books = (Book.query.filter(db.or_(
            Book.title.ilike(search),
            Book.author.ilike(search),
            Book.book_code.ilike(search),
            Book.isbn.ilike(search)
        )).limit(10).all())
        results['books'] = books

        copies = BookCopy.query.filter(BookCopy.barcode.ilike(search)).limit(10).all()
        results['copies'] = copies

        active_loans = (Loan.query
                        .join(Student, Loan.student_id == Student.id)
                        .join(BookCopy, Loan.book_copy_id == BookCopy.id)
                        .filter(Loan.status.in_(['issued', 'overdue']))
                        .filter(db.or_(
                            Student.full_name.ilike(search),
                            Student.roll_number.ilike(search),
                            Student.student_id.ilike(search),
                            BookCopy.barcode.ilike(search)
                        ))
                        .limit(15)
                        .all())
        results['loans'] = active_loans

    return render_template('admin/search.html', query=query, results=results)


@librarian_bp.route('/notifications')
@login_required
@admin_required
def notifications():
    notif_list = Notification.query.order_by(Notification.created_at.desc()).all()
    return render_template('admin/notifications.html', notifications=notif_list)


@librarian_bp.route('/notifications/send', methods=['GET', 'POST'])
@login_required
@admin_required
def send_notification():
    if request.method == 'POST':
        student_id_input = request.form.get('student_id', '').strip()
        subject = request.form.get('subject', '').strip()
        message = request.form.get('message', '').strip()
        channel = request.form.get('channel', 'web')

        if not subject or not message:
            flash('Subject and message are required.', 'error')
            return render_template('admin/send_notification.html')

        students = []
        if student_id_input:
            student = (Student.query.filter_by(student_id=student_id_input).first()
                       or Student.query.filter_by(roll_number=student_id_input).first())
            if student:
                students = [student]
            else:
                flash('Student not found.', 'error')
                return render_template('admin/send_notification.html')
        else:
            students = Student.query.filter_by(status='active').all()

        sent_count = 0
        for student in students:
            if channel in ('email', 'both'):
                ok, _ = notification_service.send_email(student, subject, message, notification_type='announcement')
                if ok:
                    sent_count += 1
            if channel in ('sms', 'both'):
                ok, _ = notification_service.send_sms(student, subject, message, notification_type='announcement')
                if ok:
                    sent_count += 1
            if channel == 'web':
                notification_service.log_web(student, 'announcement', subject, message)
                sent_count += 1

        db.session.expire_all()
        audit_log(current_user, 'Notification sent', 'notification', None,
                  f'To {len(students)} students, channel: {channel}')
        flash(f'Notification sent to {sent_count} recipients.', 'success')
        return redirect(url_for('librarian.notifications'))

    return render_template('admin/send_notification.html',
                           students_count=Student.query.filter_by(status='active').count())


@librarian_bp.route('/reports')
@login_required
@admin_required
def reports():
    type_param = request.args.get('type', 'books')
    report_data = {}

    if type_param == 'books':
        categories = []
        for row in db.session.query(Book.category, db.func.count(Book.id))\
                .group_by(Book.category).all():
            categories.append({'category': row[0], 'count': row[1]})

        status_books = {
            'active': Book.query.filter_by(status='active').count(),
            'archived': Book.query.filter_by(status='archived').count()
        }

        lost_copies = BookCopy.query.filter_by(status='lost').count()
        damaged_copies = BookCopy.query.filter_by(status='damaged').count()

        report_data = {
            'total_books': Book.query.count(),
            'active_books': status_books['active'],
            'archived': status_books['archived'],
            'categories': categories,
            'lost': lost_copies,
            'damaged': damaged_copies
        }
    elif type_param == 'students':
        students_overdue = len([l for l in Loan.query.all() if l.status == 'overdue'])
        report_data = {
            'total': Student.query.count(),
            'active': Student.query.filter_by(status='active').count(),
            'inactive': Student.query.filter_by(status='inactive').count(),
            'students_overdue': students_overdue,
            'departments': [
                {'dept': d, 'count': c}
                for d, c in db.session.query(Student.department, db.func.count(Student.id))
                .group_by(Student.department).all()
            ]
        }
    elif type_param == 'transactions':
        from collections import Counter
        today = datetime.utcnow()
        month_start = datetime(today.year, today.month, 1)
        report_data = {
            'total': Loan.query.count(),
            'issued': Loan.query.filter_by(status='issued').count(),
            'overdue': Loan.query.filter_by(status='overdue').count(),
            'returned': Loan.query.filter_by(status='returned').count(),
            'this_month_issued': Loan.query.filter(Loan.issued_at >= month_start).count(),
            'this_month_returned': Loan.query.filter(Loan.returned_at >= month_start).count(),
        }
    elif type_param == 'financial':
        report_data = {
            'outstanding': db.session.query(db.func.coalesce(db.func.sum(Fine.amount), 0))\
                .filter(Fine.payment_status == 'pending').scalar() or 0,
            'paid': db.session.query(db.func.coalesce(db.func.sum(Fine.amount), 0))\
                .filter(Fine.payment_status == 'paid').scalar() or 0,
            'waived': db.session.query(db.func.coalesce(db.func.sum(Fine.amount), 0))\
                .filter(Fine.payment_status == 'waived').scalar() or 0,
            'pending_count': Fine.query.filter_by(payment_status='pending').count(),
            'paid_count': Fine.query.filter_by(payment_status='paid').count(),
            'waived_count': Fine.query.filter_by(payment_status='waived').count()
        }

    return render_template('admin/reports.html', type_param=type_param, report_data=report_data)


@librarian_bp.route('/reports/export', methods=['POST'])
@login_required
@admin_required
def export_report():
    type_param = request.form.get('type', 'books')
    import csv, io
    from flask import Response

    output = io.StringIO()
    writer = csv.writer(output)

    if type_param == 'books':
        writer.writerow(['Book Code', 'Title', 'Author', 'ISBN', 'Category', 'Total Copies', 'Available Copies', 'Status'])
        for b in Book.query.order_by(Book.title).all():
            writer.writerow([b.book_code, b.title, b.author, b.isbn, b.category,
                             b.total_copies, b.available_copies, b.status])
    elif type_param == 'students':
        writer.writerow(['Student ID', 'Roll Number', 'Name', 'Department', 'Email', 'Mobile', 'Status'])
        for s in Student.query.all():
            writer.writerow([s.student_id, s.roll_number, s.full_name, s.department,
                             s.email, s.mobile, s.status])
    elif type_param == 'transactions':
        writer.writerow(['Student', 'Book', 'Barcode', 'Issued At', 'Due Date', 'Returned At', 'Status'])
        for l in Loan.query.all():
            writer.writerow([l.student.full_name if l.student else '',
                             l.book_copy.book.title if l.book_copy and l.book_copy.book else '',
                             l.book_copy.barcode if l.book_copy else '',
                             l.issued_at, l.due_date, l.returned_at, l.status])
    elif type_param == 'financial':
        writer.writerow(['Student', 'Type', 'Amount', 'Status', 'Reason', 'Created'])
        for f in Fine.query.all():
            writer.writerow([f.student.full_name if f.student else '',
                             f.fine_type, f.amount, f.payment_status, f.reason, f.created_at])

    output.seek(0)
    return Response(output.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename=report_{type_param}.csv'})


@librarian_bp.route('/imports')
@login_required
@admin_required
def imports():
    history = ImportHistory.query.order_by(ImportHistory.date.desc()).all()
    return render_template('admin/imports.html', history=history)


@librarian_bp.route('/audit-logs')
@login_required
@admin_required
def audit_logs():
    page = request.args.get('page', 1, type=int)
    pagination = AuditLog.query.order_by(AuditLog.timestamp.desc())\
        .paginate(page=page, per_page=20, error_out=False)
    return render_template('admin/audit_logs.html', logs=pagination.items, pagination=pagination)


@librarian_bp.route('/newsletter', methods=['GET', 'POST'])
@login_required
@admin_required
def newsletter():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'refresh':
            result = newsletter_service.update_newsletter()
            flash(f'Newsletter updated: {result["added"]} new articles from {result["total"]} fetched.', 'success')
            return redirect(url_for('librarian.newsletter'))
        elif action == 'remove':
            article_id = request.form.get('article_id', type=int)
            article = NewsletterArticle.query.get(article_id)
            if article:
                article.is_active = False
                db.session.commit()
                flash('Article removed.', 'success')
            return redirect(url_for('librarian.newsletter'))
        elif action == 'feature':
            article_id = request.form.get('article_id', type=int)
            article = NewsletterArticle.query.get(article_id)
            if article:
                NewsletterArticle.query.filter_by(is_featured=True).update({'is_featured': False})
                article.is_featured = not article.is_featured
                db.session.commit()
                flash('Featured status updated.', 'success')
            return redirect(url_for('librarian.newsletter'))

    articles = NewsletterArticle.query.order_by(
        NewsletterArticle.is_featured.desc(),
        NewsletterArticle.published_date.desc()
    ).all()
    return render_template('admin/newsletter.html', articles=articles)


@librarian_bp.route('/settings', methods=['GET', 'POST'])
@login_required
@admin_required
def settings():
    if request.method == 'POST':
        settings_map = {
            'library_name': ('Library Name', 'Library Name for display'),
            'loan_period': ('15', 'Default loan period in days'),
            'max_books': ('3', 'Maximum books per student'),
            'reminder_days': ('2', 'Reminder before due date (days)'),
            'fine_per_day': ('5.0', 'Fine per overdue day'),
            'max_fine': ('500.0', 'Maximum fine amount'),
            'grace_period': ('0', 'Grace period in days'),
            'email_enabled': ('false', 'Email notifications enabled'),
            'sms_enabled': ('false', 'SMS notifications enabled'),
            'newsletter_enabled': ('true', 'AI Newsletter enabled')
        }
        for key, (default, desc) in settings_map.items():
            value = request.form.get(key)
            if value is None:
                value = default
            SystemSetting.set(key, value, desc, current_user.id)

        audit_log(current_user, 'Settings updated', 'system', None, 'Library settings changed')
        flash('Settings updated successfully.', 'success')
        return redirect(url_for('librarian.settings'))

    for key, (default, desc) in {
        'library_name': ('College Library', 'Library Name'),
        'loan_period': ('15', 'Default loan period in days'),
        'max_books': ('3', 'Maximum books per student'),
        'reminder_days': ('2', 'Reminder before due date (days)'),
        'fine_per_day': ('5.0', 'Fine per overdue day'),
        'max_fine': ('500.0', 'Maximum fine amount'),
        'grace_period': ('0', 'Grace period in days'),
        'email_enabled': ('false', 'Email enabled'),
        'sms_enabled': ('false', 'SMS enabled'),
        'newsletter_enabled': ('true', 'Newsletter enabled')
    }.items():
        if not SystemSetting.query.filter_by(key=key).first():
            SystemSetting.set(key, default, desc)

    settings = {s.key: s.value for s in SystemSetting.query.all()}
    return render_template('admin/settings.html', settings=settings)