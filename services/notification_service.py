import logging
from datetime import datetime
from flask import current_app, render_template
from models import db
from models.notification import Notification
from models.system import AuditLog
from services.email_service import email_service
from services.sms_service import SMSProviderFactory

logger = logging.getLogger(__name__)


class NotificationService:
    EMAIL_TEMPLATES = {}

    def send_email(self, student, subject, message, notification_type='notification', **context):
        if not student or not student.email:
            return False, 'No email address'
        if not current_app.config.get('MAIL_SERVER'):
            logger.info(f'Skipping email (not configured): {subject}')
            return True, 'Skipped - not configured'

        try:
            html = render_template('email/base_email.html', **context,
                                   subject=subject, message=message, student=student)
            success, result = email_service.send(student.email, subject, html)
            self._log_notification(student, notification_type, 'email', subject, message, success, result)
            return success, result
        except Exception as e:
            logger.error(f'Email notification error: {str(e)}')
            self._log_notification(student, notification_type, 'email', subject, message, False, str(e))
            return False, str(e)

    def send_sms(self, student, subject, message, notification_type='notification'):
        if not student or not student.mobile:
            return False, 'No mobile number'
        if not current_app.config.get('SMS_PROVIDER'):
            logger.info(f'SMS not configured, skipping {subject}')
            return True, 'SMS not configured'
        try:
            provider = SMSProviderFactory.create()
            if not provider:
                return False, 'No SMS provider'
            success, result = provider.send(student.mobile, message)
            self._log_notification(student, notification_type, 'sms', subject, message, success, result)
            return success, result
        except Exception as e:
            logger.error(f'SMS error: {str(e)}')
            self._log_notification(student, notification_type, 'sms', subject, message, False, str(e))
            return False, str(e)

    def notify(self, student, notification_type, channel, subject, message, **context):
        if channel == 'email':
            return self.send_email(student, subject, message, **context)
        elif channel == 'sms':
            return self.send_sms(student, subject, message)
        else:
            self._log_notification(student, notification_type, 'web', subject, message, True, 'Shown on dashboard')
            return True, 'Logged'

    def _log_notification(self, student, notification_type, channel, subject, message, success, result):
        notif = Notification(
            student_id=student.id if student else None,
            notification_type=notification_type,
            channel=channel,
            subject=subject,
            message=message,
            status='sent' if success else 'failed',
            failure_reason=None if success else result,
            sent_at=datetime.utcnow() if success else None
        )
        db.session.add(notif)
        db.session.commit()

    def log_web(self, student, notification_type, subject, message):
        notif = Notification(
            student_id=student.id,
            notification_type=notification_type,
            channel='web',
            subject=subject,
            message=message,
            status='sent',
            sent_at=datetime.utcnow()
        )
        db.session.add(notif)
        db.session.commit()


notification_service = NotificationService()


def audit_log(user, action, entity_type=None, entity_id=None, details=None, ip=None):
    try:
        entry = AuditLog(
            user_id=user.id if user else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            ip_address=ip
        )
        db.session.add(entry)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f'Audit log failed: {str(e)}')