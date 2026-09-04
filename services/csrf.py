import secrets
from flask import session, request, abort


def generate_token():
    if '__csrf_token' not in session:
        session['__csrf_token'] = secrets.token_hex(32)
    return session['__csrf_token']


def validate_token():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        token = request.form.get('__csrf', '') or request.headers.get('X-CSRF-Token', '')
        expected = session.get('__csrf_token')
        if not expected or not token or not secrets.compare_digest(token, expected):
            abort(400)
