from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import current_user, login_required
from models import db
from models.book import Book, BookCopy
from models.loan import Loan, ExtensionRequest
from models.student import Student
from models.fine import Fine
from models.notification import Notification
from models.newsletter import NewsletterArticle
from models.system import AuditLog
from routes.decorators import student_required
from services.newsletter_service import newsletter_service
from datetime import datetime, timedelta

student_bp = Blueprint('student', __name__, url_prefix='/student')


def _get_student():
    return Student.query.filter_by(user_id=current_user.id).first()


@student_bp.route('/')
@login_required
@student_required
def dashboard():
    student = _get_student()
    if not student:
        flash('No student record found for this account.', 'error')
        return redirect(url_for('auth.logout'))

    loans = Loan.query.filter_by(student_id=student.id).all()
    active_loans = [l for l in loans if l.status in ('issued', 'overdue')]
    overdue_loans = [l for l in loans if l.status == 'overdue']
    returned_loans = [l for l in loans if l.status == 'returned']
    fines = Fine.query.filter_by(student_id=student.id, payment_status='pending').all()
    outstanding = sum(f.amount for f in fines)
    notifications = Notification.query.filter_by(student_id=student.id)\
        .order_by(Notification.created_at.desc()).limit(8).all()
    newsletter = newsletter_service.get_latest(3)

    return render_template('student/dashboard.html',
                           student=student,
                           active_loans=active_loans,
                           overdue_loans=overdue_loans,
                           returned_loans=returned_loans,
                           outstanding=outstanding,
                           notifications=notifications,
                           newsletter=newsletter)


@student_bp.route('/search', methods=['GET'])
@login_required
@student_required
def search():
    query = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = 10

    books = []
    pagination = None
    if query:
        search_query = f'%{query}%'
        pagination = Book.query.filter(
            db.or_(
                Book.title.ilike(search_query),
                Book.author.ilike(search_query),
                Book.book_code.ilike(search_query),
                Book.isbn.ilike(search_query),
                Book.category.ilike(search_query),
                Book.subject.ilike(search_query),
                Book.publisher.ilike(search_query)
            )
        ).order_by(Book.title).paginate(page=page, per_page=per_page, error_out=False)
        books = pagination.items

    return render_template('student/search.html', query=query, books=books, pagination=pagination)


@student_bp.route('/book/<int:book_id>')
@login_required
@student_required
def book_detail(book_id):
    book = Book.query.get_or_404(book_id)
    copies = book.copies
    available = [c for c in copies if c.status == 'available']
    return render_template('student/book_detail.html', book=book,
                           available=available, total=len(copies))


@student_bp.route('/my-books')
@login_required
@student_required
def my_books():
    student = _get_student()
    loans = Loan.query.filter_by(student_id=student.id)\
        .order_by(Loan.issued_at.desc()).all()
    return render_template('student/my_books.html', student=student, loans=loans)


@student_bp.route('/account')
@login_required
@student_required
def my_account():
    student = _get_student()
    loans = Loan.query.filter_by(student_id=student.id).all()
    fines = Fine.query.filter_by(student_id=student.id).order_by(Fine.created_at.desc()).all()
    returns = [l for l in loans if l.status == 'returned']
    overdue = [l for l in loans if l.status == 'overdue']
    active = [l for l in loans if l.status in ('issued', 'overdue')]
    return render_template('student/account.html', student=student,
                           loans=loans, fines=fines, returns=returns,
                           overdue=overdue, active=active)


@student_bp.route('/extension/<int:loan_id>/request', methods=['POST'])
@login_required
@student_required
def request_extension(loan_id):
    student = _get_student()
    loan = Loan.query.get_or_404(loan_id)

    if loan.student_id != student.id:
        flash('You can only extend your own loans.', 'error')
        return redirect(url_for('student.my_books'))

    if loan.status not in ('issued',):
        flash('Extension is only available for active loans.', 'error')
        return redirect(url_for('student.my_books'))

    existing_pending = ExtensionRequest.query.filter_by(
        loan_id=loan.id, status='pending').first()
    if existing_pending:
        flash('An extension request is already pending for this book.', 'error')
        return redirect(url_for('student.my_books'))

    reason = request.form.get('reason', '')
    new_due_date = loan.due_date + timedelta(days=7)
    if reason.lower() == 'custom':
        days = request.form.get('days', 7, type=int)
        new_due_date = loan.due_date + timedelta(days=days)

    request_model = ExtensionRequest(
        loan_id=loan.id,
        requested_by=student.id,
        old_due_date=loan.due_date,
        new_due_date=new_due_date,
        reason=reason,
        status='pending'
    )
    db.session.add(request_model)
    db.session.commit()

    flash('Extension request submitted. The library incharge will review it.', 'success')
    return redirect(url_for('student.my_books'))


@student_bp.route('/notifications')
@login_required
@student_required
def notifications():
    student = _get_student()
    notif_list = Notification.query.filter_by(student_id=student.id)\
        .order_by(Notification.created_at.desc()).all()
    for n in notif_list:
        if not n.read:
            n.read = True
    db.session.commit()
    return render_template('student/notifications.html', notifications=notif_list)


@student_bp.route('/newsletter')
@login_required
@student_required
def newsletter():
    articles = newsletter_service.get_latest(30)
    return render_template('student/newsletter.html', articles=articles)


@student_bp.route('/api/search')
@login_required
def api_search():
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify([])
    search_query = f'%{query}%'
    books = Book.query.filter(
        db.or_(
            Book.title.ilike(search_query),
            Book.author.ilike(search_query),
            Book.book_code.ilike(search_query),
            Book.isbn.ilike(search_query)
        )
    ).limit(20).all()
    return jsonify([{
        'id': b.id,
        'title': b.title,
        'author': b.author,
        'code': b.book_code,
        'isbn': b.isbn,
        'available': b.is_available,
        'available_copies': b.available_copies,
        'total_copies': b.total_copies
    } for b in books])