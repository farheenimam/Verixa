"""tickets: the Jira ticket draft per real bug, waiting for gate 3, and its Jira key once filed (T-072, T-074)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'tickets',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('repo', sa.String(length=200), nullable=False),
        sa.Column('pr_number', sa.Integer(), nullable=True),
        sa.Column('head_sha', sa.String(length=64), nullable=True),
        sa.Column('run_id', sa.Integer(), nullable=False),
        sa.Column('test_id', sa.String(length=300), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('severity', sa.String(length=10), nullable=False),
        sa.Column('basis', sa.String(length=24), nullable=False),
        sa.Column('draft', sa.Text(), nullable=False),
        sa.Column('model', sa.String(length=120), nullable=True),
        sa.Column('state', sa.String(length=12), nullable=False),
        sa.Column('approval_id', sa.Integer(), nullable=True),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('jira_key', sa.String(length=40), nullable=True),
        sa.Column('jira_url', sa.String(length=500), nullable=True),
        sa.Column('filed_by', sa.String(length=20), nullable=True),
        sa.Column('filed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['run_id'], ['test_runs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['approval_id'], ['approvals.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'test_id', name='uq_tickets_run_test'),
    )
    op.create_index('ix_tickets_pr', 'tickets', ['project_id', 'pr_number', 'created_at'], unique=False)
    op.create_index('ix_tickets_run_id', 'tickets', ['run_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_tickets_run_id', table_name='tickets')
    op.drop_index('ix_tickets_pr', table_name='tickets')
    op.drop_table('tickets')
