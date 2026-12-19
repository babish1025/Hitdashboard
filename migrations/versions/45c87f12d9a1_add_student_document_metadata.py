"""add metadata required by the private student document vault

Revision ID: 45c87f12d9a1
Revises: 8d315d9d049d
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa


revision = '45c87f12d9a1'
down_revision = '8d315d9d049d'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if 'student_documents' not in inspector.get_table_names():
        return

    existing = {column['name'] for column in inspector.get_columns('student_documents')}
    new_columns = [
        sa.Column('category', sa.String(length=80), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('file_size', sa.BigInteger(), nullable=True),
        sa.Column('mime_type', sa.String(length=100), nullable=True),
        sa.Column('file_format', sa.String(length=12), nullable=True),
        sa.Column('sha256', sa.String(length=64), nullable=True),
        sa.Column('storage_provider', sa.String(length=20), nullable=True),
    ]
    missing = [column for column in new_columns if column.name not in existing]
    if missing:
        with op.batch_alter_table('student_documents') as batch:
            for column in missing:
                batch.add_column(column)

    indexes = {index['name'] for index in sa.inspect(bind).get_indexes('student_documents')}
    if 'ix_student_documents_sha256' not in indexes:
        op.create_index('ix_student_documents_sha256', 'student_documents', ['sha256'], unique=False)


def downgrade():
    bind = op.get_bind()
    if 'student_documents' not in sa.inspect(bind).get_table_names():
        return
    indexes = {index['name'] for index in sa.inspect(bind).get_indexes('student_documents')}
    if 'ix_student_documents_sha256' in indexes:
        op.drop_index('ix_student_documents_sha256', table_name='student_documents')
    existing = {column['name'] for column in sa.inspect(bind).get_columns('student_documents')}
    with op.batch_alter_table('student_documents') as batch:
        for name in ('storage_provider', 'sha256', 'file_format', 'mime_type', 'file_size', 'description', 'category'):
            if name in existing:
                batch.drop_column(name)
