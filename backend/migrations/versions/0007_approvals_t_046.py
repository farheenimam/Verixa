"""approvals: the audit of the three human gates; test_runs.approval_id links a run to its Run Now press (T-046)

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-21 13:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'approvals',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('repo', sa.String(length=200), nullable=False),
        sa.Column('pr_number', sa.Integer(), nullable=False),
        sa.Column('head_sha', sa.String(length=64), nullable=True),
        sa.Column('gate', sa.String(length=10), nullable=False),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('state', sa.String(length=20), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_approvals_pr', 'approvals', ['project_id', 'pr_number', 'created_at'], unique=False)
    with op.batch_alter_table('test_runs') as batch:
        batch.add_column(sa.Column('approval_id', sa.Integer(), nullable=True))
        batch.create_index('ix_test_runs_approval_id', ['approval_id'], unique=False)
        batch.create_foreign_key('fk_test_runs_approval_id', 'approvals', ['approval_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    with op.batch_alter_table('test_runs') as batch:
        batch.drop_constraint('fk_test_runs_approval_id', type_='foreignkey')
        batch.drop_index('ix_test_runs_approval_id')
        batch.drop_column('approval_id')
    op.drop_index('ix_approvals_pr', table_name='approvals')
    op.drop_table('approvals')
