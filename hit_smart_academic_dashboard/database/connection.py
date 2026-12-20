import mysql.connector
from sqlalchemy import create_engine, text
from config import Config
from database.models import db

_mysql_status_cached = None

def init_mysql_database():
    """Attempt to create the MySQL database if it does not exist and verify engine execution."""
    global _mysql_status_cached
    if _mysql_status_cached is not None:
        return _mysql_status_cached

    try:
        conn = mysql.connector.connect(
            host=Config.DB_HOST,
            port=Config.DB_PORT,
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            connect_timeout=1
        )
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {Config.DB_NAME} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
        conn.commit()
        cursor.close()
        conn.close()

        # Test SQLAlchemy engine execution & schema query
        engine = create_engine(Config.MYSQL_URI, connect_args={'connect_timeout': 1})
        with engine.connect() as test_conn:
            test_conn.execute(text("SELECT 1"))
            test_conn.execute(text("DESCRIBE roles"))

        print(f"[Database] MySQL Database '{Config.DB_NAME}' verified on {Config.DB_HOST}:{Config.DB_PORT}.")
        _mysql_status_cached = True
        return True
    except Exception as e:
        print(f"[Database Warning] MySQL connection unavailable on {Config.DB_HOST}:{Config.DB_PORT} ({e}). Using SQLite fallback.")
        _mysql_status_cached = False
        return False

def setup_db(app):
    """Initialize database connection with MySQL primary target and SQLite fallback."""
    if app.config.get('TESTING'):
        if not app.config.get('SQLALCHEMY_DATABASE_URI'):
            app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        app.config['DB_ENGINE_TYPE'] = 'SQLite Memory (Testing)'
    else:
        mysql_ready = False
        try:
            mysql_ready = init_mysql_database()
        except Exception:
            mysql_ready = False

        if mysql_ready:
            app.config['SQLALCHEMY_DATABASE_URI'] = Config.MYSQL_URI
            app.config['DB_ENGINE_TYPE'] = 'MySQL'
        else:
            app.config['SQLALCHEMY_DATABASE_URI'] = Config.SQLITE_URI
            app.config['DB_ENGINE_TYPE'] = 'SQLite Fallback'
            print(f"[Database] Using SQLite Fallback database at {Config.SQLITE_URI}")

    db.init_app(app)
    return app
