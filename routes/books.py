from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify, send_file
from flask_login import login_required, current_user
from models import db
from models.book import Book, BookCopy
from routes.decorators import admin_required
from services.notification_service import audit_log
from services.import_service import import_books, import_students
from services.barcode_service import generate_barcode_image, generate_next_barcode
from io import BytesIO

books_bp = Blueprint('books', __name__, url_prefix='/admin/books')


@books_bp.route('/')
@login_required
@admin_required
def index():
    query = request.args.get('q', '').strip()
    status = request.args.get('status', '')
    category = request.args.get('category', '')
    page = request.args.get('page', 1, type=int)
    per_page = 15

    book_query = Book.query
    if query:
        search = f'%{query}%'
        book_query = book_query.filter(
            db.or_(
                Book.title.ilike(search),
                Book.author.ilike(search),
                Book.book_code.ilike(search),
                Book.isbn.ilike(search)
            )
        )
    if status:
        book_query = book_query.filter(Book.status == status)
    if category:
        book_query = book_query.filter(Book.category == category)

    pagination = book_query.order_by(Book.title).paginate(page=page, per_page=per_page, error_out=False)
    categories = [c[0] for c in db.session.query(Book.category).distinct().filter(Book.category.isnot(None)).order_by(Book.category)]
    return render_template('admin/books.html', books=pagination.items,
                           pagination=pagination, query=query, status=status,
                           category=category, categories=categories)


@books_bp.route('/add', methods=['GET', 'POST'])
@login_required
@admin_required
def add():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        author = request.form.get('author', '').strip()
        book_code = request.form.get('book_code', '').strip()
        isbn = request.form.get('isbn', '').strip()
        total_copies = request.form.get('total_copies', 1, type=int)
        if total_copies < 1:
            total_copies = 1

        if not title or not author:
            flash('Title and Author are required.', 'error')
            return render_template('admin/book_form.html')

        if book_code and Book.query.filter_by(book_code=book_code).first():
            flash(f'Book code {book_code} already exists.', 'error')
            return render_template('admin/book_form.html')

        book = Book(
            book_code=book_code or f'BK{int(db.session.query(db.func.max(Book.id)).scalar() or 0) + 1:04d}',
            title=title,
            author=author,
            isbn=isbn or None,
            publisher=request.form.get('publisher', '').strip() or None,
            edition=request.form.get('edition', '').strip() or None,
            category=request.form.get('category', '').strip() or None,
            subject=request.form.get('subject', '').strip() or None,
            department=request.form.get('department', '').strip() or None,
            language=request.form.get('language', '').strip() or None,
            publication_year=request.form.get('publication_year', '').strip() or None,
            description=request.form.get('description', '').strip() or None,
            shelf_number=request.form.get('shelf_number', '').strip() or None,
            rack_number=request.form.get('rack_number', '').strip() or None,
            location=request.form.get('location', '').strip() or None,
            total_copies=total_copies,
            available_copies=total_copies,
            status='active'
        )
        db.session.add(book)
        db.session.flush()

        for i in range(1, total_copies + 1):
            barcode = f'BOOK-{book.book_code}-{i:04d}'
            copy = BookCopy(
                book_id=book.id,
                barcode=barcode,
                status='available',
                shelf_number=book.shelf_number,
                rack_number=book.rack_number
            )
            db.session.add(copy)

        db.session.commit()
        audit_log(current_user, 'Book added', 'book', book.id, f'"{book.title}" by {book.author}')
        flash('Book and physical copies added successfully.', 'success')
        return redirect(url_for('books.index'))

    return render_template('admin/book_form.html', book=None)


@books_bp.route('/<int:book_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit(book_id):
    book = Book.query.get_or_404(book_id)
    if request.method == 'POST':
        book.title = request.form.get('title', book.title).strip()
        book.author = request.form.get('author', book.author).strip()
        book.isbn = request.form.get('isbn', '').strip() or None
        book.publisher = request.form.get('publisher', '').strip() or None
        book.edition = request.form.get('edition', '').strip() or None
        book.category = request.form.get('category', '').strip() or None
        book.subject = request.form.get('subject', '').strip() or None
        book.department = request.form.get('department', '').strip() or None
        book.language = request.form.get('language', '').strip() or None
        book.publication_year = request.form.get('publication_year', '').strip() or None
        book.description = request.form.get('description', '').strip() or None
        book.shelf_number = request.form.get('shelf_number', '').strip() or None
        book.rack_number = request.form.get('rack_number', '').strip() or None
        book.location = request.form.get('location', '').strip() or None
        db.session.commit()
        audit_log(current_user, 'Book updated', 'book', book.id, f'Updated "{book.title}"')
        flash('Book updated successfully.', 'success')
        return redirect(url_for('books.index'))
    return render_template('admin/book_form.html', book=book)


@books_bp.route('/<int:book_id>/toggle-status', methods=['POST'])
@login_required
@admin_required
def toggle_status(book_id):
    book = Book.query.get_or_404(book_id)
    book.status = 'archived' if book.status == 'active' else 'active'
    db.session.commit()
    audit_log(current_user, 'Book status changed', 'book', book.id, f'Status: {book.status}')
    return redirect(url_for('books.index'))


@books_bp.route('/<int:book_id>/copies')
@login_required
@admin_required
def copies(book_id):
    book = Book.query.get_or_404(book_id)
    return render_template('admin/book_copies.html', book=book)


@books_bp.route('/<int:book_id>/copies/add', methods=['POST'])
@login_required
@admin_required
def add_copy(book_id):
    book = Book.query.get_or_404(book_id)
    count = request.form.get('count', 1, type=int)
    if count < 1:
        count = 1
    for _ in range(count):
        barcode = generate_next_barcode(book)
        copy = BookCopy(
            book_id=book.id,
            barcode=barcode,
            status='available',
            shelf_number=book.shelf_number,
            rack_number=book.rack_number
        )
        db.session.add(copy)
        book.total_copies += 1
        book.available_copies += 1
    db.session.commit()
    audit_log(current_user, 'Book copies added', 'book', book.id, f'Added {count} copies')
    flash(f'Added {count} physical copy/copies.', 'success')
    return redirect(url_for('books.copies', book_id=book.id))


@books_bp.route('/barcode/<int:copy_id>/print')
@login_required
@admin_required
def barcode_print(copy_id):
    copy = BookCopy.query.get_or_404(copy_id)
    book = copy.book
    output = generate_barcode_image(copy.barcode, book.title, book.book_code)
    if not output:
        flash('python-barcode not installed. Install it for barcode printing.', 'error')
        return redirect(url_for('books.copies', book_id=book.id))
    return send_file(output, mimetype='image/png', as_attachment=True,
                     download_name=f'Barcode-{copy.barcode}.png')


@books_bp.route('/import', methods=['GET', 'POST'])
@login_required
@admin_required
def import_books_view():
    if request.method == 'POST':
        file = request.files.get('file')
        if not file or not file.filename:
            flash('Please select a file to import.', 'error')
            return redirect(url_for('books.import_books_view'))
        result = import_books(file, current_user)
        if result['status'] == 'error':
            flash(result['message'], 'error')
        else:
            flash(f"Imported {result['successful']} of {result['total']} books "
                  f"({result['failed']} failed). {result.get('copies_created', 0)} copies created.", 'success')
            if result['failed']:
                for err in result['errors'][:10]:
                    flash(err, 'error')
        return redirect(url_for('books.import_books_view'))
    return render_template('admin/book_import.html')