import os
import sys
from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect
from config import Config
from database.models import db
from database.connection import setup_db
from database.init_db import seed_database

migrate = Migrate()
csrf = CSRFProtect()

# Import Blueprints
from routes.auth import auth_bp
from routes.admin import admin_bp
from routes.hod import hod_bp
from routes.faculty import faculty_bp
from routes.student import student_bp
from routes.api import api_bp
from routes.documents import documents_bp

def create_app(config_override=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_override:
        app.config.update(config_override)
    if app.config.get('TESTING') and 'WTF_CSRF_ENABLED' not in (config_override or {}):
        app.config['WTF_CSRF_ENABLED'] = False

    # Setup database with PostgreSQL (Neon) primary target
    app = setup_db(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    cors_origins = [o.strip() for o in os.environ.get('CORS_ORIGINS', '').split(',') if o.strip()]
    if cors_origins:
        CORS(app, origins=cors_origins, supports_credentials=True)

    # Register Blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(hod_bp)
    app.register_blueprint(faculty_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(documents_bp)

    # Seed Database on Startup (with retry for Neon serverless cold-start)
    with app.app_context():
        try:
            seed_database()
        except Exception as exc:
            from sqlalchemy.exc import OperationalError
            if isinstance(exc, OperationalError):
                db.session.remove()
                db.engine.dispose()
                seed_database()
            else:
                raise

    return app

if os.environ.get('FLASK_TESTING') == '1' or 'unittest' in sys.modules:
    app = create_app({'TESTING': True})
else:
    app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print("================================================================")
    print("HIT Smart Academic Dashboard is running!")
    print(f"Web Portal URL: http://localhost:{port}/")
    print("College: Hindusthan Institute of Technology (HITECH)")
    print("================================================================")
    app.run(host='0.0.0.0', port=port, debug=True)
