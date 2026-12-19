from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from config import Config, normalize_database_url
from database.models import db


def setup_db(app):
    """Configure the database, using an isolated in-memory SQLite database for tests."""
    if app.config.get('TESTING'):
        test_uri = app.config.get('TEST_DATABASE_URI') or 'sqlite:///:memory:'
        app.config['SQLALCHEMY_DATABASE_URI'] = test_uri
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {}
        app.config['DB_ENGINE_TYPE'] = 'SQLite Memory (Testing)'
        db.init_app(app)
        return app

    target_uri = normalize_database_url(
        app.config.get('SQLALCHEMY_DATABASE_URI') or Config.SQLALCHEMY_DATABASE_URI
    )
    if target_uri.startswith('postgresql'):
        engine_options = {
            'pool_pre_ping': True,
            'pool_recycle': 300,
            'connect_args': {
                'connect_timeout': 10,
                'keepalives': 1,
                'keepalives_idle': 30,
                'keepalives_interval': 10,
                'keepalives_count': 5,
            },
        }
        probe_engine = create_engine(target_uri, **engine_options)
        try:
            with probe_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            probe_engine.dispose()
            if not app.config.get('SQLITE_FALLBACK_ON_DB_ERROR', True):
                raise RuntimeError(
                    "PostgreSQL is unavailable. Check DATABASE_URL and network/DNS settings, "
                    "or enable SQLITE_FALLBACK_ON_DB_ERROR for local development."
                ) from exc

            target_uri = app.config.get('SQLITE_FALLBACK_URI') or Config.SQLITE_URI
            app.config['SQLALCHEMY_DATABASE_URI'] = target_uri
            app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {}
            app.config['DB_ENGINE_TYPE'] = 'SQLite Fallback'
            print(
                "[Database Warning] PostgreSQL connection failed. Check DATABASE_URL and "
                "network/DNS settings. Using local SQLite; changes will not sync to Neon."
            )
        else:
            probe_engine.dispose()
            app.config['SQLALCHEMY_DATABASE_URI'] = target_uri
            app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options
            app.config['DB_ENGINE_TYPE'] = 'PostgreSQL (Neon)'
            print("[Database] PostgreSQL (Neon) connection verified successfully.")

        db.init_app(app)
    else:
        app.config['SQLALCHEMY_DATABASE_URI'] = target_uri
        app.config['DB_ENGINE_TYPE'] = 'SQLite'
        db.init_app(app)

    return app
