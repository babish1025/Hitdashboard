import os
from flask import Flask,render_template, request, jsonify
from config import Config
from database.connection import setup_db
from database.init_db import seed_database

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

    # Setup database with MySQL primary target and SQLite fallback
    app = setup_db(app)

    # Register Blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(hod_bp)
    app.register_blueprint(faculty_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(documents_bp)

    # Seed Database on Startup
    with app.app_context():
        seed_database()

    return app

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print("================================================================")
    print("HIT Smart Academic Dashboard is running!")
    print(f"Web Portal URL: http://localhost:{port}/")
    print("College: Hindusthan Institute of Technology (HITECH)")
    print("================================================================")
    app.run(host='0.0.0.0', port=port, debug=True)
