import os
from datetime import datetime
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

load_dotenv()


def get_college_now():
    """Return current timezone-aware datetime in the college's configured local timezone."""
    tz_name = os.environ.get('COLLEGE_TIMEZONE', 'Asia/Kolkata')
    return datetime.now(ZoneInfo(tz_name))


def get_college_today():
    """Return current local date in the college's configured timezone."""
    return get_college_now().date()


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs so SQLAlchemy uses the installed psycopg2 driver."""
    if not url:
        return url
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'hit-smart-academic-dashboard-secret-2026-superkey')
    IDENTIFIER_ENCRYPTION_KEY = os.environ.get('IDENTIFIER_ENCRYPTION_KEY') or SECRET_KEY

    # Use PostgreSQL when configured; otherwise keep local development self-contained.
    _sqlite_dir = '/tmp' if os.environ.get('VERCEL') else os.path.abspath(os.path.dirname(__file__))
    SQLITE_URI = "sqlite:///" + os.path.join(_sqlite_dir, 'hit_academic_db.sqlite')
    POSTGRES_URI = os.environ.get('DATABASE_URL') or os.environ.get('POSTGRES_URL')
    SQLALCHEMY_DATABASE_URI = normalize_database_url(POSTGRES_URI or SQLITE_URI)
    _default_fallback = 'false' if os.environ.get('VERCEL') else 'true'
    SQLITE_FALLBACK_ON_DB_ERROR = os.environ.get(
        'SQLITE_FALLBACK_ON_DB_ERROR', _default_fallback
    ).strip().lower() in {'1', 'true', 'yes', 'on'}
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Upload settings
    UPLOAD_FOLDER = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'uploads')
    # Multipart framing and metadata sit outside the document's 16 MB file limit.
    MAX_CONTENT_LENGTH = 17 * 1024 * 1024
    SUPABASE_URL = os.environ.get('SUPABASE_URL', '').rstrip('/')
    SUPABASE_SERVICE_ROLE_KEY = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '')
    SUPABASE_STUDENT_DOCUMENTS_BUCKET = os.environ.get('SUPABASE_STUDENT_DOCUMENTS_BUCKET', 'student-documents')

    # HITECH Branding & Metadata
    COLLEGE_NAME = "Hindusthan Institute of Technology"
    COLLEGE_SHORT = "HITECH"
    APP_NAME = "HIT Smart Academic Dashboard"
    COLLEGE_ADDRESS = "Othakkalmandapam, Coimbatore, Tamil Nadu 641032"
    COLLEGE_TIMEZONE = os.environ.get('COLLEGE_TIMEZONE', 'Asia/Kolkata')
    ATTENDANCE_PERIODS = 7
    ATTENDANCE_MIN_PERCENTAGE = 75.0
