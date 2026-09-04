import io
import os
from models.book import BookCopy
from models import db


def generate_barcode_image(barcode_value, book_title='', book_code='', college_name='College Library'):
    try:
        from barcode import Code128
        from barcode.writer import ImageWriter
        output = io.BytesIO()
        writer = ImageWriter()
        writer.set_options({
            'module_width': 0.3,
            'module_height': 8.0,
            'font_size': 10,
            'text_distance': 3,
            'quiet_zone': 2,
        })
        code = Code128(barcode_value, writer=writer)
        code.write(output)
        output.seek(0)
        return output
    except ImportError:
        return None


def generate_next_barcode(book):
    existing = BookCopy.query.filter(
        BookCopy.barcode.like(f'BOOK-{book.book_code}-%')
    ).order_by(BookCopy.id.desc()).first()
    if existing:
        try:
            last_num = int(existing.barcode.split('-')[-1])
            next_num = last_num + 1
        except (ValueError, IndexError):
            next_num = 1
    else:
        next_num = 1
    return f'BOOK-{book.book_code}-{next_num:04d}'


def lookup_barcode(barcode):
    return BookCopy.query.filter_by(barcode=barcode).first()


def validate_barcode_format(barcode):
    if not barcode or not barcode.strip():
        return False
    return len(barcode.strip()) >= 3
