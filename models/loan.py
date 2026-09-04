from datetime import datetime
from models import db


class Loan(db.Model):
    __tablename__ = 'loans'

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    book_copy_id = db.Column(db.Integer, db.ForeignKey('book_copies.id'), nullable=False, index=True)
    issued_at = db.Column(db.DateTime, default=datetime.utcnow)
    due_date = db.Column(db.DateTime, nullable=False, index=True)
    returned_at = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='issued', index=True)
    issued_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    returned_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    extension_count = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text)

    issued_by_user = db.relationship('User', foreign_keys=[issued_by])
    returned_by_user = db.relationship('User', foreign_keys=[returned_by])
    fine = db.relationship('Fine', backref='loan', uselist=False, lazy=True)
    extensions = db.relationship('ExtensionRequest', backref='loan', lazy=True)

    @property
    def is_overdue(self):
        if self.status == 'returned':
            return False
        return datetime.utcnow() > self.due_date

    @property
    def days_overdue(self):
        if not self.is_overdue:
            return 0
        delta = datetime.utcnow() - self.due_date
        return delta.days

    @property
    def days_remaining(self):
        if self.status == 'returned':
            return 0
        delta = self.due_date - datetime.utcnow()
        return max(0, delta.days)

    @property
    def book(self):
        return self.book_copy.book if self.book_copy else None


class ExtensionRequest(db.Model):
    __tablename__ = 'extension_requests'

    id = db.Column(db.Integer, primary_key=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), nullable=False, index=True)
    requested_by = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False)
    old_due_date = db.Column(db.DateTime, nullable=False)
    new_due_date = db.Column(db.DateTime, nullable=False)
    reason = db.Column(db.Text)
    status = db.Column(db.String(20), default='pending', index=True)
    approved_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    approval_date = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    requested_by_student = db.relationship('Student', foreign_keys=[requested_by])
    approved_by_user = db.relationship('User', foreign_keys=[approved_by])
