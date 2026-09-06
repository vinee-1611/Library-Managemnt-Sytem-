import csv
import io
import os
import logging
import json
import re
from datetime import datetime
from flask import current_app
from models import db
from models.user import User
from models.student import Student
from models.book import Book, BookCopy
from models.system import ImportHistory

logger = logging.getLogger(__name__)


def _parse_file(file_storage):
    filename = file_storage.filename or ''
    ext = os.path.splitext(filename)[1].lower() if filename else ''
    if ext not in ('.csv', '.xlsx', '.xls'):
        return None, f'Unsupported file type: {ext}. Use CSV or Excel.'

    if ext == '.csv':
        file_storage.seek(0)
        raw = file_storage.read()
        if len(raw) > 16 * 1024 * 1024:
            return None, 'File too large'
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                text = raw.decode('latin-1')
            except Exception:
                return None, 'Unable to decode file'
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
        return rows, None
    else:
        try:
            import openpyxl
            if ext == '.xls':
                return None, 'Old .xls format not supported, convert to .xlsx or .csv'
            file_storage.seek(0)
            wb = openpyxl.load_workbook(file_storage, read_only=True, data_only=True)
            ws = wb.active
            headers = [str(c.value).strip() for c in next(ws.iter_rows(min_row=1, max_row=1))]
            rows = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                row_dict = {}
                for idx, header in enumerate(headers):
                    val = row[idx] if idx < len(row) else None
                    row_dict[header] = '' if val is None else str(val)
                rows.append(row_dict)
            wb.close()
            return rows, None
        except ImportError:
            return None, 'openpyxl not installed for Excel import'
        except Exception as e:
            return None, f'Excel parse error: {str(e)}'


def _normalize_headers(rows):
    if not rows:
        return rows
    normalized = []
    for row in rows:
        new_row = {}
        for k, v in row.items():
            key = re.sub(r'[^a-zA-Z0-9]+', '_', (k or '')).strip('_').lower()
            new_row[key] = v
        normalized.append(new_row)
    return normalized


def import_students(file_storage, user):
    rows_raw, error = _parse_file(file_storage)
    if error:
        return {'status': 'error', 'message': error}
    rows = _normalize_headers(rows_raw)
    if not rows:
        return {'status': 'error', 'message': 'File is empty or has no data rows'}

    total = len(rows)
    successful = 0
    failed = 0
    errors = []

    for idx, row in enumerate(rows, start=2):
        student_id = row.get('student_id') or row.get('sid') or row.get('id') or row.get('roll_no')
        roll_number = row.get('roll_number') or row.get('roll_no') or row.get('student_id')
        name = row.get('name') or row.get('full_name') or row.get('student_name')
        email = row.get('email')
        mobile = row.get('mobile') or row.get('mobile_number') or row.get('phone')
        department = row.get('department') or row.get('dept') or ''
        branch = row.get('branch') or department
        program = row.get('program') or row.get('course') or ''
        year = row.get('year') or ''
        section = row.get('section') or ''
        id_card_barcode = row.get('id_card_barcode') or row.get('student_barcode') or row.get('barcode') or ''
        admission_no = row.get('admission_no') or row.get('admission_number') or row.get('reg_no') or ''

        if not student_id or not roll_number or not name:
            failed += 1
            errors.append(f'Row {idx}: Missing required fields (student_id, roll_number, name)')
            continue

        if Student.query.filter_by(student_id=str(student_id)).first():
            failed += 1
            errors.append(f'Row {idx}: Student ID {student_id} already exists')
            continue

        if Student.query.filter_by(roll_number=str(roll_number)).first():
            failed += 1
            errors.append(f'Row {idx}: Roll number {roll_number} already exists')
            continue

        if email and Student.query.filter_by(email=email).first():
            failed += 1
            errors.append(f'Row {idx}: Email {email} already in use')
            continue

        if email and User.query.filter_by(email=email).first():
            failed += 1
            errors.append(f'Row {idx}: Email {email} already registered')
            continue

        if id_card_barcode and Student.query.filter_by(id_card_barcode=str(id_card_barcode)).first():
            failed += 1
            errors.append(f'Row {idx}: ID Card Barcode {id_card_barcode} already exists')
            continue

        username = roll_number
        if User.query.filter_by(username=username).first():
            username = f'{username}_{student_id}'

        password = student_id
        try:
            new_user = User(
                username=str(username),
                email=email or f'{student_id}@placeholder.local',
                role='student'
            )
            new_user.set_password(password)
            db.session.add(new_user)
            db.session.flush()

            new_student = Student(
                user_id=new_user.id,
                student_id=str(student_id),
                roll_number=str(roll_number),
                full_name=str(name),
                department=department or 'General',
                branch=branch,
                program=program or None,
                year=year,
                section=section,
                email=email or f'{student_id}@placeholder.local',
                mobile=mobile or '',
                id_card_barcode=str(id_card_barcode) if id_card_barcode else None,
                admission_no=str(admission_no) if admission_no else None,
                status='active'
            )
            db.session.add(new_student)
            db.session.flush()
            successful += 1
        except Exception as e:
            db.session.rollback()
            failed += 1
            errors.append(f'Row {idx}: {str(e)}')

    db.session.commit()

    history = ImportHistory(
        file_name=file_storage.filename,
        import_type='student',
        imported_by=user.id,
        total_rows=total,
        successful=successful,
        failed=failed,
        error_details=json.dumps(errors) if errors else None
    )
    db.session.add(history)
    db.session.commit()

    return {
        'status': 'success',
        'total': total,
        'successful': successful,
        'failed': failed,
        'errors': errors
    }


def import_books(file_storage, user):
    rows_raw, error = _parse_file(file_storage)
    if error:
        return {'status': 'error', 'message': error}
    rows = _normalize_headers(rows_raw)
    if not rows:
        return {'status': 'error', 'message': 'File is empty or has no data rows'}

    total = len(rows)
    successful = 0
    failed = 0
    errors = []
    books_created = 0
    copies_created = 0

    for idx, row in enumerate(rows, start=2):
        title = row.get('title') or row.get('book_title') or row.get('book')
        author = row.get('author') or row.get('authors') or row.get('author_name')
        isbn = row.get('isbn') or ''
        book_code = row.get('book_code') or row.get('code') or row.get('call_number')
        barcode = row.get('barcode') or ''
        category = row.get('category') or row.get('subject')
        subject = row.get('subject') or category
        department = row.get('department') or ''
        publisher = row.get('publisher') or ''
        edition = row.get('edition') or ''
        shelf = row.get('shelf') or row.get('shelf_number') or ''
        rack = row.get('rack') or row.get('rack_number') or ''
        total_copies = 1
        try:
            copies_val = row.get('total_copies') or row.get('copies') or '1'
            total_copies = max(1, int(float(copies_val)))
        except (ValueError, TypeError):
            total_copies = 1

        if not title or not author:
            failed += 1
            errors.append(f'Row {idx}: Missing title or author')
            continue

        if book_code and Book.query.filter_by(book_code=str(book_code)).first():
            failed += 1
            errors.append(f'Row {idx}: Book code {book_code} already exists')
            continue

        try:
            book = Book(
                book_code=str(book_code or f'BK{idx}'),
                title=str(title),
                author=str(author),
                isbn=str(isbn) if isbn else None,
                publisher=publisher or None,
                edition=edition or None,
                category=category or None,
                subject=subject or None,
                department=department or None,
                shelf_number=shelf or None,
                rack_number=rack or None,
                total_copies=total_copies,
                available_copies=total_copies,
                status='active'
            )
            db.session.add(book)
            db.session.flush()

            for copy_num in range(1, total_copies + 1):
                if barcode:
                    bar = str(barcode)
                    if copy_num > 1:
                        bar = f'{bar}-{copy_num}'
                else:
                    bar = f'BOOK-{book.book_code or book.id}-{copy_num:04d}'
                try:
                    copy = BookCopy(
                        book_id=book.id,
                        barcode=bar,
                        status='available',
                        shelf_number=shelf or None,
                        rack_number=rack or None
                    )
                    db.session.add(copy)
                    db.session.flush()
                    copies_created += 1
                except Exception as ce:
                    db.session.rollback()
                    failed += 1
                    errors.append(f'Row {idx}: Duplicate barcode {bar}')
                    break

            successful += 1
            books_created += 1
        except Exception as e:
            db.session.rollback()
            failed += 1
            errors.append(f'Row {idx}: {str(e)}')

    db.session.commit()

    history = ImportHistory(
        file_name=file_storage.filename,
        import_type='book',
        imported_by=user.id,
        total_rows=total,
        successful=successful,
        failed=failed,
        error_details=json.dumps(errors) if errors else None
    )
    db.session.add(history)
    db.session.commit()

    return {
        'status': 'success',
        'total': total,
        'successful': successful,
        'failed': failed,
        'books_created': books_created,
        'copies_created': copies_created,
        'errors': errors
    }