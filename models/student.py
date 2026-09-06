from datetime import datetime
from models import db


class Student(db.Model):
    __tablename__ = 'students'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    student_id = db.Column(db.String(50), unique=True, nullable=False, index=True)
    roll_number = db.Column(db.String(50), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(150), nullable=False)
    department = db.Column(db.String(100), nullable=False)
    branch = db.Column(db.String(100))
    program = db.Column(db.String(100))
    year = db.Column(db.String(20))
    section = db.Column(db.String(20))
    email = db.Column(db.String(120), nullable=False, index=True)
    mobile = db.Column(db.String(20), index=True)
    id_card_barcode = db.Column(db.String(50), unique=True, index=True, nullable=True)
    admission_no = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(20), default='active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    loans = db.relationship('Loan', backref='student', lazy=True)

    @property
    def active_loans(self):
        return [l for l in self.loans if l.status in ('issued', 'overdue')]

    @property
    def active_loan_count(self):
        return len(self.active_loans)

    @property
    def overdue_loans(self):
        return [l for l in self.loans if l.status == 'overdue']

    @property
    def has_overdue(self):
        return len(self.overdue_loans) > 0

    @property
    def outstanding_fines(self):
        return sum(f.amount for f in self.fines if f.payment_status == 'pending')

    @property
    def display_name(self):
        return self.full_name or self.roll_number
