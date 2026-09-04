import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask import current_app, render_template

logger = logging.getLogger(__name__)


class EmailService:
    def __init__(self, app=None):
        self.app = app
        if app:
            self.init_app(app)

    def init_app(self, app):
        self.app = app

    def _is_configured(self):
        server = self.app.config.get('MAIL_SERVER')
        username = self.app.config.get('MAIL_USERNAME')
        return bool(server and username)

    def send(self, to_email, subject, html_body, text_body=None):
        if not self.app or not self._is_configured():
            logger.warning('Email service not fully configured, skipping')
            return False, 'Email service not configured'

        msg = MIMEMultipart('alternative')
        from_addr = self.app.config.get('MAIL_FROM') or self.app.config.get('MAIL_USERNAME')
        msg['From'] = from_addr
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(text_body or 'Please view this email with HTML support.', 'plain'))
        msg.attach(MIMEText(html_body, 'html'))

        try:
            server = smtplib.SMTP(
                self.app.config.get('MAIL_SERVER'),
                self.app.config.get('MAIL_PORT', 587)
            )
            server.starttls()
            server.login(
                self.app.config.get('MAIL_USERNAME'),
                self.app.config.get('MAIL_PASSWORD')
            )
            server.sendmail(from_addr, [to_email], msg.as_string())
            server.quit()
            logger.info(f'Email sent to {to_email}: {subject}')
            return True, 'Email sent'
        except Exception as e:
            logger.error(f'Email send failed to {to_email}: {str(e)}')
            return False, str(e)


email_service = EmailService()