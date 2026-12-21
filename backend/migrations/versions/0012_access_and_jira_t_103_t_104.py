"""project_members (T-103), jira_boards and jira_tasks (T-104)

Revision ID: 0012
Revises: 0011
"""
import sqlalchemy as sa
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'project_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('invitee', sa.String(length=254), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('permissions', sa.Text(), nullable=False),
        sa.Column('is_open', sa.Boolean(), nullable=False),
        sa.Column('joined_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'invitee', name='uq_project_member'),
    )
    op.create_index('ix_project_members_invitee', 'project_members', ['invitee'])
    op.create_index('ix_project_members_user_id', 'project_members', ['user_id'])
    op.create_table(
        'jira_boards',
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('methodology', sa.String(length=10), nullable=False),
        sa.Column('statuses', sa.Text(), nullable=False),
        sa.Column('initial_status', sa.String(length=40), nullable=False),
        sa.Column('done_status', sa.String(length=40), nullable=False),
        sa.Column('auto_file', sa.Boolean(), nullable=False),
        sa.Column('auto_done', sa.Boolean(), nullable=False),
        sa.Column('sprint_field', sa.String(length=60), nullable=True),
        sa.Column('set_by', sa.Integer(), nullable=True),
        sa.Column('tried_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('synced_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['set_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('project_id'),
    )
    op.create_table(
        'jira_tasks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=60), nullable=False),
        sa.Column('summary', sa.String(length=300), nullable=False),
        sa.Column('kind', sa.String(length=60), nullable=False),
        sa.Column('is_epic', sa.Boolean(), nullable=False),
        sa.Column('module', sa.String(length=200), nullable=True),
        sa.Column('status_id', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=100), nullable=False),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('assignee', sa.String(length=200), nullable=True),
        sa.Column('sprint', sa.String(length=200), nullable=True),
        sa.Column('link', sa.String(length=200), nullable=True),
        sa.Column('verdict', sa.String(length=12), nullable=True),
        sa.Column('note', sa.String(length=500), nullable=True),
        sa.Column('checked_sha', sa.String(length=64), nullable=True),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('moved_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'key', name='uq_jira_task'),
    )


def downgrade() -> None:
    op.drop_table('jira_tasks')
    op.drop_table('jira_boards')
    op.drop_table('project_members')
