from datetime import datetime, timedelta
from models import db
from models.loan import Loan
from models.system import SystemSetting


def send_due_reminders():
    from flask import current_app
    from services.notification_service import notification_service
    from models.student import Student

    reminder_days = int(SystemSetting.get('reminder_days', 2))
    now = datetime.utcnow()
    cutoff = now + timedelta(days=reminder_days)

    loans = Loan.query.filter(Loan.status.in_(['issued']), Loan.due_date <= cutoff).all()
    sent = 0
    for loan in loans:
        if loan.days_remaining == 0 or loan.days_remaining <= reminder_days:
            student = loan.student
            book = loan.book_copy.book
            subject = 'Book Due Soon'
            message = f'The book "{book.title}" is due on {loan.due_date.strftime("%d-%m-%Y")}. Please return it before the due date.'
            notification_service.log_web(student, 'due_reminder', subject, message)
            try:
                notification_service.send_email(
                    student, subject, message,
                    notification_type='due_reminder'
                )
            except Exception:
                pass
            sent += 1
    db.session.commit()
    return sent


def calculate_overdues():
    loans = Loan.query.filter(Loan.status.in_(['issued'])).all()
    count = 0
    for loan in loans:
        if loan.is_overdue:
            loan.status = 'overdue'
            count += 1
    db.session.commit()
    return count


def update_ai_newsletter():
    from services.newsletter_service import newsletter_service
    result = newsletter_service.update_newsletter()
    return result


def run_all_jobs():
    reminders = send_due_reminders()
    overdue = calculate_overdues()
    newsletter = update_ai_newsletter()
    return {'reminders': reminders, 'overdue_marked': overdue, 'newsletter': newsletter}


if __name__ == '__main__':
    from app import app
    with app.app_context():
        result = run_all_jobs()
        print(f'Jobs complete: {result}')