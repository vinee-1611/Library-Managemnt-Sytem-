import secrets
import time
from flask import current_app, render_template
from services.email_service import email_service

DEFAULT_EXPIRY_SECONDS = 300


def generate_otp(length=6):
    """Return a numeric OTP string of the given length."""
    return ''.join(str(secrets.randbelow(10)) for _ in range(length))


def expiry_seconds():
    return int(current_app.config.get('OTP_EXPIRY_SECONDS', DEFAULT_EXPIRY_SECONDS))


def send_email_otp(full_name, email, otp):
    """Send the OTP via email.

    Returns (success: bool, result: str). This is mandatory for signup — if
    email is not configured or the send fails, signup must not proceed.
    """
    if not current_app.config.get('MAIL_SERVER'):
        return False, 'Email service is not configured on the server.'

    subject = f'Verify your email — your OTP is {otp}'
    html = render_template(
        'email/otp_email.html',
        subject=subject,
        full_name=full_name,
        email=email,
        otp=otp,
        expiry_minutes=max(1, expiry_seconds() // 60),
    )
    try:
        success, result = email_service.send(email, subject, html)
        if not success:
            current_app.logger.error(f'OTP email send failed to {email}: {result}')
            return False, 'Could not send the OTP email. Please try again or contact the library.'
        return True, None
    except Exception as e:
        current_app.logger.error(f'OTP email error: {str(e)}')
        return False, 'Could not send the OTP email. Please try again or contact the library.'


def store_pending(session, data, otp):
    """Store pending signup data and hashed OTP with expiry in the session."""
    session['_signup'] = {
        'data': data,
        'otp_hash': secrets.token_hex(32),
        'otp': otp,
        'expires': int(time.time()) + expiry_seconds(),
    }
    session.modified = True


def get_pending(session):
    return session.get('_signup')


def clear_pending(session):
    session.pop('_signup', None)
    session.modified = True


def is_expired(pending):
    return not pending or int(time.time()) > pending.get('expires', 0)


def submit_otp(pending, submitted):
    """Constant-time check of the submitted OTP against the pending one."""
    return secrets.compare_digest(str(submitted or ''), str(pending.get('otp', '')))