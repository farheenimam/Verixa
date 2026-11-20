"""test_runs, test_results, evidence: Test Agent runs with paths to their evidence on disk (T-061)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-21 01:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'test_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=64), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=True),
        sa.Column('repo', sa.String(length=200), nullable=True),
        sa.Column('pr_number', sa.Integer(), nullable=True),
        sa.Column('head_sha', sa.String(length=64), nullable=True),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('environment', sa.String(length=32), nullable=False),
        sa.Column('base_url', sa.String(length=500), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('deployment', sa.String(length=20), nullable=True),
        sa.Column('staging_commit', sa.String(length=64), nullable=True),
        sa.Column('evidence_dir', sa.String(length=500), nullable=False),
        sa.Column('triggered_by', sa.Integer(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id'),
    )
    op.create_index('ix_test_runs_pr', 'test_runs', ['project_id', 'pr_number', 'created_at'], unique=False)
    op.create_table(
        'test_results',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.Integer(), nullable=False),
        sa.Column('test_id', sa.String(length=300), nullable=False),
        sa.Column('title', sa.String(length=500), nullable=False),
        sa.Column('file', sa.String(length=300), nullable=False),
        sa.Column('line', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('classification', sa.String(length=24), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['run_id'], ['test_runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_test_results_run_id'), 'test_results', ['run_id'], unique=False)
    op.create_table(
        'evidence',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('result_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('path', sa.String(length=500), nullable=False),
        sa.Column('redacted', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['result_id'], ['test_results.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_evidence_result_id'), 'evidence', ['result_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_evidence_result_id'), table_name='evidence')
    op.drop_table('evidence')
    op.drop_index(op.f('ix_test_results_run_id'), table_name='test_results')
    op.drop_table('test_results')
    op.drop_index('ix_test_runs_pr', table_name='test_runs')
    op.drop_table('test_runs')
