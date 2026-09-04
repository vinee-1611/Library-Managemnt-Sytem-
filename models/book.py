from datetime import datetime
from models import db


class Book(db.Model):
    __tablename__ = 'books'

    id = db.Column(db.Integer, primary_key=True)
    book_code = db.Column(db.String(50), unique=True, nullable=False, index=True)
    title = db.Column(db.String(300), nullable=False, index=True)
    author = db.Column(db.String(200), nullable=False, index=True)
    isbn = db.Column(db.String(20), index=True)
    publisher = db.Column(db.String(200))
    edition = db.Column(db.String(50))
    category = db.Column(db.String(100), index=True)
    subject = db.Column(db.String(200))
    department = db.Column(db.String(100), index=True)
    language = db.Column(db.String(50))
    publication_year = db.Column(db.String(10))
    description = db.Column(db.Text)
    total_copies = db.Column(db.Integer, default=1)
    available_copies = db.Column(db.Integer, default=1)
    shelf_number = db.Column(db.String(20))
    rack_number = db.Column(db.String(20))
    location = db.Column(db.String(100))
    status = db.Column(db.String(20), default='active')
    date_added = db.Column(db.DateTime, default=datetime.utcnow)

    copies = db.relationship('BookCopy', backref='book', lazy=True, cascade='all, delete-orphan')

    @property
    def is_available(self):
        return self.available_copies > 0

    @property
    def issued_copies_count(self):
        return self.total_copies - self.available_copies


class BookCopy(db.Model):
    __tablename__ = 'book_copies'

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id'), nullable=False, index=True)
    barcode = db.Column(db.String(50), unique=True, nullable=False, index=True)
    status = db.Column(db.String(20), default='available', index=True)
    shelf_number = db.Column(db.String(20))
    rack_number = db.Column(db.String(20))
    condition_notes = db.Column(db.Text)
    date_added = db.Column(db.DateTime, default=datetime.utcnow)

    loans = db.relationship('Loan', backref='book_copy', lazy=True)

    @property
    def current_loan(self):
        active = [l for l in self.loans if l.status in ('issued', 'overdue')]
        return active[0] if active else None
