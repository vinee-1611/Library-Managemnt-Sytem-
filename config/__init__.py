import os
from datetime import timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _resolve_db_uri(uri):
    """Resolve a relative sqlite:/// URI to an absolute path so it does not
    depend on the process working directory or Flask's instance folder."""
    if uri and uri.startswith('sqlite:///'):
        path = uri.split('sqlite:///', 1)[1]
        if not os.path.isabs(path):
            abs_path = os.path.join(BASE_DIR, path)
            uri = 'sqlite:///' + abs_path.replace(os.sep, '/')
    return uri


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    SQLALCHEMY_DATABASE_URI = _resolve_db_uri(
        os.environ.get('DATABASE_URL', 'sqlite:///instance/library.db'))
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PERMANENT_SESSION_LIFETIME = timedelta(hours=24)
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    ALLOWED_EXTENSIONS = {'csv', 'xlsx', 'xls'}

    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME', '')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD', '')
    MAIL_FROM = os.environ.get('MAIL_FROM', '')
    MAIL_USE_TLS = True

    SMS_PROVIDER = os.environ.get('SMS_PROVIDER', '')
    SMS_API_KEY = os.environ.get('SMS_API_KEY', '')
    SMS_API_SECRET = os.environ.get('SMS_API_SECRET', '')
    SMS_SENDER_ID = os.environ.get('SMS_SENDER_ID', '')

    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY', '')
    NEWS_API_KEY = os.environ.get('NEWS_API_KEY', '')

    DEFAULT_LOAN_PERIOD = 15
    DEFAULT_MAX_BOOKS = 3
    DEFAULT_FINE_PER_DAY = 5.0
    DEFAULT_MAX_FINE = 500.0
    DEFAULT_GRACE_PERIOD = 0
    DEFAULT_REMINDER_DAYS = 2


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = _resolve_db_uri(
        os.environ.get('DATABASE_URL', 'sqlite:///instance/library.db')
    )


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}
