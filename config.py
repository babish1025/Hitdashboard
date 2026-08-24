import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'hit-smart-academic-dashboard-secret-2026-superkey')
    
    # MySQL Database Settings
    DB_HOST = os.environ.get('DB_HOST', 'localhost')
    DB_PORT = int(os.environ.get('DB_PORT', 3307))
    DB_USER = os.environ.get('DB_USER', 'root')
    DB_PASSWORD = os.environ.get('DB_PASSWORD', '')
    DB_NAME = os.environ.get('DB_NAME', 'hit_academic_db')
    
    # Primary MySQL Connection URI
    MYSQL_URI = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"
    
    # SQLite Fallback URI for dev/testing when MySQL is offline
    SQLITE_URI = "sqlite:///" + os.path.join(os.path.abspath(os.path.dirname(__file__)), 'hit_academic_db.sqlite')
    
    # Default to MySQL
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', MYSQL_URI)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Upload settings
    UPLOAD_FOLDER = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max file upload
    
    # HITECH Branding & Metadata
    COLLEGE_NAME = "Hindusthan Institute of Technology"
    COLLEGE_SHORT = "HITECH"
    APP_NAME = "HIT Smart Academic Dashboard"
    COLLEGE_ADDRESS = "Othakkalmandapam, Coimbatore, Tamil Nadu 641032"
