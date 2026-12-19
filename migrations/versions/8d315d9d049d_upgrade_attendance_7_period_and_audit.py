"""upgrade_attendance_7_period_and_audit

Revision ID: 8d315d9d049d
Revises: 
Create Date: 2026-12-15 22:33:13.585027

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '8d315d9d049d'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if 'attendance_sessions' in tables:
        cols = {c['name'] for c in inspector.get_columns('attendance_sessions')}
        with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
            if 'period_number' not in cols:
                batch_op.add_column(sa.Column('period_number', sa.Integer(), nullable=False, server_default='1'))
            if 'academic_year_id' not in cols:
                batch_op.add_column(sa.Column('academic_year_id', sa.Integer(), nullable=True))
            if 'semester' not in cols:
                batch_op.add_column(sa.Column('semester', sa.Integer(), nullable=True))
            if 'updated_at' not in cols:
                batch_op.add_column(sa.Column('updated_at', sa.DateTime(), nullable=True))

        indexes = {i['name'] for i in inspector.get_indexes('attendance_sessions')}
        uniques = {u['name'] for u in inspector.get_unique_constraints('attendance_sessions')}
        fks = {fk['name'] for fk in inspector.get_foreign_keys('attendance_sessions') if fk.get('name')}
        with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
            if 'uq_attendance_session_period' in indexes and 'uq_attendance_session_period' not in uniques:
                batch_op.drop_index('uq_attendance_session_period')
            if 'uq_attendance_session_period' not in uniques:
                batch_op.create_unique_constraint(
                    'uq_attendance_session_period',
                    ['date', 'department_id', 'year_id', 'section_id', 'subject_id', 'period_number']
                )
            if 'fk_attendance_sessions_academic_year_id' not in fks:
                batch_op.create_foreign_key(
                    'fk_attendance_sessions_academic_year_id',
                    'academic_years', ['academic_year_id'], ['id']
                )

    if 'attendance_records' in tables:
        cols = {c['name'] for c in inspector.get_columns('attendance_records')}
        with op.batch_alter_table('attendance_records', schema=None) as batch_op:
            if 'created_at' not in cols:
                batch_op.add_column(sa.Column('created_at', sa.DateTime(), nullable=True))
            if 'updated_at' not in cols:
                batch_op.add_column(sa.Column('updated_at', sa.DateTime(), nullable=True))

        indexes = {i['name'] for i in inspector.get_indexes('attendance_records')}
        uniques = {u['name'] for u in inspector.get_unique_constraints('attendance_records')}
        with op.batch_alter_table('attendance_records', schema=None) as batch_op:
            if 'uq_attendance_record_session_student' in indexes and 'uq_attendance_record_session_student' not in uniques:
                batch_op.drop_index('uq_attendance_record_session_student')
            if 'uq_attendance_record_session_student' not in uniques:
                batch_op.create_unique_constraint(
                    'uq_attendance_record_session_student', ['session_id', 'student_id']
                )

    if 'attendance_audit_logs' not in tables:
        op.create_table(
            'attendance_audit_logs',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.id'), nullable=False),
            sa.Column('session_id', sa.Integer(), sa.ForeignKey('attendance_sessions.id'), nullable=False),
            sa.Column('record_id', sa.Integer(), sa.ForeignKey('attendance_records.id'), nullable=True),
            sa.Column('previous_status', sa.String(length=20), nullable=False),
            sa.Column('updated_status', sa.String(length=20), nullable=False),
            sa.Column('updated_by_user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
            sa.Column('reason', sa.String(length=255), nullable=False),
            sa.Column('corrected_at', sa.DateTime(), nullable=False),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if 'attendance_audit_logs' in tables:
        op.drop_table('attendance_audit_logs')

    if 'attendance_sessions' in tables:
        fks = {fk['name'] for fk in inspector.get_foreign_keys('attendance_sessions') if fk.get('name')}
        uniques = {u['name'] for u in inspector.get_unique_constraints('attendance_sessions')}
        with op.batch_alter_table('attendance_sessions', schema=None) as batch_op:
            if 'fk_attendance_sessions_academic_year_id' in fks:
                batch_op.drop_constraint('fk_attendance_sessions_academic_year_id', type_='foreignkey')
            if 'uq_attendance_session_period' in uniques:
                batch_op.drop_constraint('uq_attendance_session_period', type_='unique')

    if 'attendance_records' in tables:
        uniques = {u['name'] for u in inspector.get_unique_constraints('attendance_records')}
        with op.batch_alter_table('attendance_records', schema=None) as batch_op:
            if 'uq_attendance_record_session_student' in uniques:
                batch_op.drop_constraint('uq_attendance_record_session_student', type_='unique')
