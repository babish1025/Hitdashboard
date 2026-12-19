"""expand student, parent, address and academic profile records

Revision ID: 5f7a4d2c91e8
Revises: 45c87f12d9a1
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa
import base64
import hashlib
from cryptography.fernet import Fernet
from config import Config


revision = '5f7a4d2c91e8'
down_revision = '45c87f12d9a1'
branch_labels = None
depends_on = None


PROFILE_COLUMNS = {
    'subjects': [
        sa.Column('regulation', sa.String(length=40), nullable=True),
        sa.Column('batch', sa.Integer(), nullable=True),
        sa.Column('academic_year_id', sa.Integer(), sa.ForeignKey('academic_years.id'), nullable=True),
    ],
    'students': [
        sa.Column('roll_no', sa.String(length=50), nullable=True),
        sa.Column('regulation', sa.String(length=40), nullable=True),
        sa.Column('pan_no', sa.String(length=255), nullable=True),
        sa.Column('caste', sa.String(length=80), nullable=True),
        sa.Column('cut_off_mark', sa.Float(), nullable=True),
        sa.Column('stay_with', sa.String(length=120), nullable=True),
        sa.Column('residential_address', sa.Text(), nullable=True),
        sa.Column('mode_of_transport', sa.String(length=100), nullable=True),
        sa.Column('boarding_point', sa.String(length=150), nullable=True),
        sa.Column('hostel_block', sa.String(length=80), nullable=True),
        sa.Column('student_status', sa.String(length=30), nullable=True),
    ],
    'student_education': [
        sa.Column('subject_group', sa.String(length=150), nullable=True),
        sa.Column('medium', sa.String(length=80), nullable=True),
    ],
    'student_parents': [
        sa.Column('father_qualification', sa.String(length=150), nullable=True),
        sa.Column('father_organization', sa.String(length=180), nullable=True),
        sa.Column('father_annual_income', sa.Numeric(12, 2), nullable=True),
        sa.Column('father_email', sa.String(length=150), nullable=True),
        sa.Column('mother_qualification', sa.String(length=150), nullable=True),
        sa.Column('mother_organization', sa.String(length=180), nullable=True),
        sa.Column('mother_annual_income', sa.Numeric(12, 2), nullable=True),
        sa.Column('mother_email', sa.String(length=150), nullable=True),
        sa.Column('guardian_qualification', sa.String(length=150), nullable=True),
        sa.Column('guardian_occupation', sa.String(length=100), nullable=True),
        sa.Column('guardian_organization', sa.String(length=180), nullable=True),
        sa.Column('guardian_annual_income', sa.Numeric(12, 2), nullable=True),
        sa.Column('guardian_email', sa.String(length=150), nullable=True),
        sa.Column('primary_guardian', sa.String(length=20), nullable=True),
    ],
    'student_addresses': [
        sa.Column('post_office', sa.String(length=120), nullable=True),
        sa.Column('country', sa.String(length=80), nullable=True),
    ],
    'marks': [
        sa.Column('target_marks', sa.Float(), nullable=True),
        sa.Column('internal_marks', sa.Float(), nullable=True),
        sa.Column('ese_grade', sa.String(length=10), nullable=True),
        sa.Column('passing_month_year', sa.String(length=30), nullable=True),
        sa.Column('serial_number', sa.Integer(), nullable=True),
    ],
    'semester_results': [
        sa.Column('attendance_percentage', sa.Float(), nullable=True),
        sa.Column('class_rank', sa.Integer(), nullable=True),
        sa.Column('academic_remarks', sa.Text(), nullable=True),
    ],
}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    for table, columns in PROFILE_COLUMNS.items():
        if table not in tables:
            continue
        existing = {column['name'] for column in sa.inspect(bind).get_columns(table)}
        missing = [column for column in columns if column.name not in existing]
        if missing:
            with op.batch_alter_table(table) as batch:
                for column in missing:
                    batch.add_column(column)

    if 'students' in tables:
        student_columns = {column['name']: column for column in sa.inspect(bind).get_columns('students')}
        identifier_widening = {
            name: column['type']
            for name, column in student_columns.items()
            if name in ('aadhaar_no', 'pan_no') and getattr(column['type'], 'length', None) != 255
        }
        if identifier_widening:
            with op.batch_alter_table('students') as batch:
                for name, existing_type in identifier_widening.items():
                    batch.alter_column(name, existing_type=existing_type, type_=sa.String(length=255), existing_nullable=True)
        encryption_key = Config.IDENTIFIER_ENCRYPTION_KEY
        derived_key = base64.urlsafe_b64encode(hashlib.sha256(str(encryption_key).encode('utf-8')).digest())
        cipher = Fernet(derived_key)
        rows = bind.execute(sa.text('SELECT id, aadhaar_no, pan_no FROM students')).mappings().all()
        for row in rows:
            updates = {}
            for column in ('aadhaar_no', 'pan_no'):
                value = row.get(column)
                if value and not str(value).startswith('enc:v1:'):
                    updates[column] = 'enc:v1:' + cipher.encrypt(str(value).strip().encode('utf-8')).decode('ascii')
            if updates:
                bind.execute(sa.text(
                    'UPDATE students SET aadhaar_no = :aadhaar_no, pan_no = :pan_no WHERE id = :student_id'
                ), {
                    'aadhaar_no': updates.get('aadhaar_no', row.get('aadhaar_no')),
                    'pan_no': updates.get('pan_no', row.get('pan_no')),
                    'student_id': row['id'],
                })

    if 'student_goals' not in tables:
        op.create_table(
            'student_goals',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.id'), nullable=False, unique=True),
            sa.Column('personal_goal', sa.Text(), nullable=True),
            sa.Column('academic_goal', sa.Text(), nullable=True),
            sa.Column('target_percentage', sa.Float(), nullable=True),
            sa.Column('target_cgpa', sa.Float(), nullable=True),
            sa.Column('career_objective', sa.Text(), nullable=True),
            sa.Column('placement_goal', sa.Text(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
        )
    if 'student_hostel_history' not in tables:
        op.create_table(
            'student_hostel_history',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.id'), nullable=False),
            sa.Column('academic_year', sa.String(length=20), nullable=False),
            sa.Column('hostel_name', sa.String(length=100), nullable=True),
            sa.Column('hostel_block', sa.String(length=80), nullable=True),
            sa.Column('room_no', sa.String(length=50), nullable=True),
            sa.Column('start_date', sa.Date(), nullable=True),
            sa.Column('end_date', sa.Date(), nullable=True),
            sa.Column('updated_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_student_hostel_history_student_id', 'student_hostel_history', ['student_id'])
    if 'student_counselling_records' not in tables:
        op.create_table(
            'student_counselling_records',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.id'), nullable=False),
            sa.Column('semester', sa.Integer(), nullable=False),
            sa.Column('test', sa.String(length=20), nullable=True),
            sa.Column('reason', sa.Text(), nullable=True),
            sa.Column('corrective_action', sa.Text(), nullable=True),
            sa.Column('target_in_next_test', sa.String(length=80), nullable=True),
            sa.Column('signature_path', sa.String(length=255), nullable=True),
            sa.Column('signature_date', sa.Date(), nullable=True),
            sa.Column('tutor_remarks', sa.Text(), nullable=True),
            sa.Column('created_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )
        op.create_index('ix_student_counselling_records_student_id', 'student_counselling_records', ['student_id'])
    if 'student_import_history' not in tables:
        op.create_table(
            'student_import_history',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('performed_by_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=True),
            sa.Column('performed_by', sa.String(length=100), nullable=False),
            sa.Column('role', sa.String(length=20), nullable=False),
            sa.Column('scope_data', sa.Text(), nullable=True),
            sa.Column('total_rows', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('imported_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('updated_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('skipped_duplicates', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('failed_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('created_at', sa.DateTime(), nullable=False),
        )


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in ('student_import_history', 'student_counselling_records', 'student_hostel_history', 'student_goals'):
        if table in tables:
            op.drop_table(table)
    for table, columns in reversed(list(PROFILE_COLUMNS.items())):
        if table not in tables:
            continue
        existing = {column['name'] for column in sa.inspect(bind).get_columns(table)}
        names = [column.name for column in columns if column.name in existing]
        if names:
            with op.batch_alter_table(table) as batch:
                for name in names:
                    batch.drop_column(name)
