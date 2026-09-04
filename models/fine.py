from datetime import datetime
from models import db


class Fine(db.Model):
    __tablename__ = 'fines'

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    loan_id = db.Column(db.Integer, db.ForeignKey('loans.id'), unique=True)
    fine_type = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    reason = db.Column(db.Text)
    payment_status = db.Column(db.String(20), default='pending', index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    paid_at = db.Column(db.DateTime)
    waived_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    waive_reason = db.Column(db.Text)
    recorded_by = db.Column(db.Integer, db.ForeignKey('users.id'))

    student = db.relationship('Student', backref='fines')
    recorded_by_user = db.relationship('User', foreign_keys=[recorded_by])
    waived_by_user = db.relationship('User', foreign_keys=[waived_by])
