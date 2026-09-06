from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify
from flask_login import login_required, current_user
from models import db
from models.book import Book, BookCopy
from models.student import Student
from models.loan import Loan, ExtensionRequest
from models.fine import Fine
from models.system import SystemSetting
from routes.decorators import admin_required
from services.notification_service import notification_service, audit_log
from datetime import datetime, timedelta

transactions_bp = Blueprint('transactions', __name__, url_prefix='/admin')


def _get_setting_float(key, default):
    return float(SystemSetting.get(key, default))


def _get_setting_int(key, default):
    return int(SystemSetting.get(key, default))


def _find_student(identifier):
    if not identifier:
        return None
    return (Student.query.filter_by(student_id=identifier).first()
            or Student.query.filter_by(roll_number=identifier).first()
            or Student.query.filter_by(id_card_barcode=identifier).first())


def _resolve_book_copy(barcode_or_code):
    """Resolve a physical copy by barcode, or by book code (any available copy)."""
    if not barcode_or_code:
        return None
    copy = BookCopy.query.filter_by(barcode=barcode_or_code).first()
    if copy:
        return copy
    book = Book.query.filter_by(book_code=barcode_or_code).first()
    if book:
        available = next((c for c in book.copies
                          if c.status == 'available' and not c.current_loan), None)
        if available:
            return available
        return book.copies[0] if book.copies else None
    return None


@transactions_bp.route('/issue', methods=['GET', 'POST'])
@login_required
@admin_required
def issue():
    student = None
    book_copy = None
    loan_period = _get_setting_int('loan_period', 15)
    max_books = _get_setting_int('max_books', 3)

    if request.method == 'POST':
        student_id_or_barcode = request.form.get('student_identifier', '').strip()
        book_barcode = request.form.get('book_barcode', '').strip()

        student = _find_student(student_id_or_barcode)
        if student_id_or_barcode and not student:
            flash('Student not found. Check the ID, roll number, or barcode.', 'error')

        book_copy = _resolve_book_copy(book_barcode)
        if book_barcode and not book_copy:
            flash('Book not found for this barcode or book code.', 'error')

        if student and book_copy:
            due_date = None
            due_date_str = request.form.get('due_date', '')
            if due_date_str:
                try:
                    due_date = datetime.strptime(due_date_str, '%Y-%m-%d')
                except ValueError:
                    due_date = None
            if not due_date:
                due_date = datetime.utcnow() + timedelta(days=loan_period)

            result = _perform_issue(student, book_copy, due_date, current_user)
            if result['success']:
                flash(result['message'], 'success')
                return redirect(url_for('transactions.manage'))
            else:
                flash(result['message'], 'error')

    return render_template('admin/issue.html', student=student,
                           book_copy=book_copy, loan_period=loan_period,
                           max_books=max_books)


def _perform_issue(student, book_copy, due_date, user):
    fine_per_day = _get_setting_float('fine_per_day', 5.0)
    max_fine = _get_setting_float('max_fine', 500.0)
    max_books = _get_setting_int('max_books', 3)

    if book_copy.status != 'available':
        return {'success': False, 'message': f'Book is currently {book_copy.status}. Unavailable for issue.'}

    active_loans = [l for l in student.loans if l.status in ('issued', 'overdue')]
    if len(active_loans) >= max_books:
        return {'success': False, 'message': f'Student has reached maximum loan limit ({max_books} books).'}

    if any(l.status == 'overdue' for l in student.loans):
        return {'success': False, 'message': 'Student has overdue books. Please return them before issuing.'}

    if student.outstanding_fines > 0:
        return {'success': False, 'message': f'Student has outstanding fines of ₹{student.outstanding_fines:.2f}.'}

    if student.status != 'active':
        return {'success': False, 'message': 'Student account is not active.'}

    duplicate = Loan.query.filter_by(book_copy_id=book_copy.id, status='issued').first()
    if duplicate:
        return {'success': False, 'message': 'This physical book is already issued.'}

    try:
        if due_date <= datetime.utcnow():
            return {'success': False, 'message': 'Due date must be in the future.'}

        book_copy.status = 'issued'
        book = book_copy.book
        book.available_copies = max(0, book.available_copies - 1)
        book.total_copies = len(book.copies)

        loan = Loan(
            student_id=student.id,
            book_copy_id=book_copy.id,
            issued_at=datetime.utcnow(),
            due_date=due_date,
            status='issued',
            issued_by=user.id,
            extension_count=0,
            notes=''
        )
        db.session.add(loan)
        db.session.commit()

        loan_id = loan.id
        db.session.expire_all()

        audit_log(user, 'Book issued', 'loan', loan_id,
                  f'{student.full_name} issued {book.title} barcode {book_copy.barcode}')
        notification_service.log_web(
            student, 'book_issued',
            'Book Issued',
            f'"{book.title}" has been issued. Due date: {due_date.strftime("%d-%m-%Y")}.'
        )
        try:
            notification_service.send_email(
                student, 'Book Issued',
                f'Book "{book.title}" issued. Due date {due_date.strftime("%d-%m-%Y")}.',
                notification_type='book_issued'
            )
        except Exception:
            pass

        return {'success': True, 'message': f'Book "{book.title}" issued successfully to {student.full_name}.'}
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'message': f'Unable to issue book: {str(e)}'}


@transactions_bp.route('/return', methods=['GET', 'POST'])
@login_required
@admin_required
def return_book_view():
    book_copy = None
    loan = None
    fine_amount = 0

    if request.method == 'POST':
        barcode = request.form.get('book_barcode', '').strip()
        book_copy = BookCopy.query.filter_by(barcode=barcode).first()
        if not book_copy:
            book = Book.query.filter_by(book_code=barcode).first()
            if book:
                for c in book.copies:
                    if c.current_loan:
                        book_copy = c
                        break
        if not book_copy:
            flash('Book not found for this barcode or code.', 'error')
        else:
            loan = Loan.query.filter_by(
                book_copy_id=book_copy.id, status='issued'
            ).first()
            if not loan:
                loan = Loan.query.filter_by(
                    book_copy_id=book_copy.id, status='overdue'
                ).first()
            if not loan:
                flash('No active loan found for this book.', 'error')
            else:
                fine_per_day = _get_setting_float('fine_per_day', 5.0)
                max_fine = _get_setting_float('max_fine', 500.0)
                grace = _get_setting_int('grace_period', 0)
                days_overdue = (datetime.utcnow() - loan.due_date).days - grace
                if days_overdue > 0:
                    fine_amount = min(days_overdue * fine_per_day, max_fine)

        if loan and request.form.get('confirm') == '1':
            result = _perform_return(loan, current_user)
            flash(result['message'], 'success' if result['success'] else 'error')
            return redirect(url_for('transactions.manage'))

    return render_template('admin/return.html', book_copy=book_copy,
                           loan=loan, fine_amount=fine_amount)


def _perform_return(loan, user):
    try:
        book_copy = loan.book_copy
        book = book_copy.book

        fine_per_day = _get_setting_float('fine_per_day', 5.0)
        max_fine = _get_setting_float('max_fine', 500.0)
        grace = _get_setting_int('grace_period', 0)

        now = datetime.utcnow()
        days_overdue = (now - loan.due_date).days - grace
        fine_amount = min(days_overdue * fine_per_day, max_fine) if days_overdue > 0 else 0

        loan.returned_at = now
        loan.returned_by = user.id
        loan.status = 'returned'

        book_copy.status = 'available'
        book.available_copies += 1
        db.session.add(book)

        if fine_amount > 0:
            existing_fine = Fine.query.filter_by(loan_id=loan.id).first()
            if not existing_fine:
                fine = Fine(
                    student_id=loan.student_id,
                    loan_id=loan.id,
                    fine_type='overdue',
                    amount=fine_amount,
                    reason=f'Overdue by {days_overdue} days',
                    payment_status='pending',
                    recorded_by=user.id,
                    created_at=now
                )
                db.session.add(fine)

        db.session.commit()
        loan_id = loan.id
        db.session.expire_all()

        audit_log(user, 'Book returned', 'loan', loan_id,
                  f'{loan.student.full_name} returned {book.title}')
        notification_service.log_web(
            loan.student, 'book_returned',
            'Book Returned',
            f'"{book.title}" has been returned successfully.'
        )

        message = f'Book "{book.title}" returned successfully.'
        if fine_amount > 0:
            message += f' Overdue fine of ₹{fine_amount:.2f} applied.'
        return {'success': True, 'message': message}
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'message': f'Return failed: {str(e)}'}


@transactions_bp.route('/transactions')
@login_required
@admin_required
def manage():
    status = request.args.get('status', '')
    query = request.args.get('q', '')
    page = request.args.get('page', 1, type=int)
    per_page = 15

    loan_query = Loan.query
    if status in ('issued', 'overdue', 'returned', 'lost', 'damaged'):
        loan_query = loan_query.filter(Loan.status == status)
    if query:
        search = f'%{query}%'
        loan_query = loan_query.join(Student).filter(
            db.or_(
                Student.full_name.ilike(search),
                Student.student_id.ilike(search),
                Student.roll_number.ilike(search)
            )
        )
    pagination = loan_query.order_by(Loan.issued_at.desc())\
        .paginate(page=page, per_page=per_page, error_out=False)

    counts = {
        'issued': Loan.query.filter_by(status='issued').count(),
        'overdue': Loan.query.filter_by(status='overdue').count(),
        'returned': Loan.query.filter_by(status='returned').count()
    }
    return render_template('admin/transactions.html', loans=pagination.items,
                           pagination=pagination, query=query, status=status, counts=counts)


@transactions_bp.route('/extensions')
@login_required
@admin_required
def extensions():
    requests = ExtensionRequest.query.order_by(ExtensionRequest.created_at.desc()).all()
    return render_template('admin/extensions.html', requests=requests)


@transactions_bp.route('/extensions/<int:extension_id>/respond', methods=['POST'])
@login_required
@admin_required
def extension_respond(extension_id):
    ext = ExtensionRequest.query.get_or_404(extension_id)
    action = request.form.get('action')
    if action == 'approve':
        loan = ext.loan
        ext.status = 'approved'
        ext.approved_by = current_user.id
        ext.approval_date = datetime.utcnow()
        if loan and loan.status in ('issued', 'overdue'):
            loan.due_date = ext.new_due_date
            loan.status = 'issued'
            loan.extension_count = (loan.extension_count or 0) + 1
            message = f'Extension approved. New due date: {ext.new_due_date.strftime("%d-%m-%Y")}'
            notification_service.log_web(loan.student, 'extension_approved', 'Extension Approved', message)
            try:
                notification_service.send_email(
                    loan.student, 'Extension Approved',
                    message, notification_type='extension_approved'
                )
            except Exception:
                pass
        db.session.commit()
        audit_log(current_user, 'Extension approved', 'extension', ext.id)
        flash('Extension approved.', 'success')
    elif action == 'reject':
        ext.status = 'rejected'
        ext.approved_by = current_user.id
        ext.approval_date = datetime.utcnow()
        db.session.commit()
        audit_log(current_user, 'Extension rejected', 'extension', ext.id)
        flash('Extension request rejected.', 'success')
    return redirect(url_for('transactions.extensions'))


@transactions_bp.route('/overdue')
@login_required
@admin_required
def overdue():
    loans = [l for l in Loan.query.filter(Loan.status == 'issued').all() if l.is_overdue]
    for loan in loans:
        if loan.status == 'issued':
            loan.status = 'overdue'
    db.session.commit()
    overdue_loans = Loan.query.filter_by(status='overdue').all()
    return render_template('admin/overdue.html', loans=overdue_loans)


@transactions_bp.route('/dues')
@login_required
@admin_required
def dues():
    fines = Fine.query.order_by(Fine.created_at.desc()).all()
    return render_template('admin/dues.html', fines=fines)


@transactions_bp.route('/dues/<int:fine_id>/update', methods=['POST'])
@login_required
@admin_required
def update_fine(fine_id):
    fine = Fine.query.get_or_404(fine_id)
    new_status = request.form.get('status')
    reason = request.form.get('reason', '')
    if new_status in ('paid', 'waived', 'pending'):
        old_status = fine.payment_status
        fine.payment_status = new_status
        if new_status == 'paid':
            fine.paid_at = datetime.utcnow()
        if new_status == 'waived':
            fine.waived_by = current_user.id
            fine.waive_reason = reason
        db.session.commit()
        audit_log(current_user, 'Fine status changed', 'fine', fine.id,
                  f'{old_status} -> {new_status}')
        flash('Fine status updated.', 'success')
    return redirect(url_for('transactions.dues'))


@transactions_bp.route('/api/student-lookup')
@login_required
@admin_required
def api_student_lookup():
    identifier = request.args.get('id', '').strip()
    if not identifier:
        return jsonify({'found': False})
    student = _find_student(identifier)
    if not student:
        return jsonify({'found': False})
    return jsonify({
        'found': True,
        'id': student.id,
        'student_id': student.student_id,
        'name': student.full_name,
        'roll': student.roll_number,
        'barcode': student.id_card_barcode or '',
        'department': student.department,
        'year': student.year,
        'section': student.section,
        'email': student.email,
        'mobile': student.mobile,
        'status': student.status,
        'active_loans': len(student.active_loans),
        'overdue': len(student.overdue_loans),
        'outstanding': student.outstanding_fines
    })


@transactions_bp.route('/api/book-lookup')
@login_required
@admin_required
def api_book_lookup():
    barcode = request.args.get('barcode', '').strip()
    if not barcode:
        return jsonify({'found': False})
    copy = BookCopy.query.filter_by(barcode=barcode).first()
    if not copy:
        return jsonify({'found': False})
    book = copy.book
    return jsonify({
        'found': True,
        'copy_id': copy.id,
        'barcode': copy.barcode,
        'status': copy.status,
        'title': book.title,
        'author': book.author,
        'book_code': book.book_code,
        'isbn': book.isbn,
        'category': book.category,
        'shelf': copy.shelf_number or book.shelf_number,
        'rack': copy.rack_number or book.rack_number,
        'available_copies': book.available_copies,
        'total_copies': book.total_copies
    })


@transactions_bp.route('/api/book-code-lookup')
@login_required
@admin_required
def api_book_code_lookup():
    code = request.args.get('code', '').strip()
    if not code:
        return jsonify({'found': False})
    book = Book.query.filter_by(book_code=code).first()
    if not book:
        return jsonify({'found': False})
    copies = []
    for c in book.copies:
        copies.append({
            'copy_id': c.id,
            'barcode': c.barcode,
            'status': c.status,
            'shelf': c.shelf_number or book.shelf_number,
            'rack': c.rack_number or book.rack_number
        })
    return jsonify({
        'found': True,
        'book_id': book.id,
        'title': book.title,
        'author': book.author,
        'book_code': book.book_code,
        'available_copies': book.available_copies,
        'total_copies': book.total_copies,
        'copies': copies
    })


@transactions_bp.route('/api/book-search')
@login_required
@admin_required
def api_book_search():
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify({'books': []})
    search = f'%{q}%'
    books = (Book.query.filter(db.or_(
        Book.title.ilike(search),
        Book.author.ilike(search),
        Book.book_code.ilike(search),
        Book.isbn.ilike(search)
    )).order_by(Book.title).limit(15).all())
    results = []
    for book in books:
        results.append({
            'book_id': book.id,
            'title': book.title,
            'author': book.author,
            'book_code': book.book_code,
            'available_copies': book.available_copies,
            'total_copies': book.total_copies,
            'copies': [{
                'copy_id': c.id,
                'barcode': c.barcode,
                'status': c.status
            } for c in book.copies]
        })
    return jsonify({'books': results})