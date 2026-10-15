"""Persistent learning sprint, constraints and original route snapshot."""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = depends_on = None


def upgrade():
    op.create_table('learning_sprints',
        sa.Column('id', sa.String(160), primary_key=True),
        sa.Column('owner_id', sa.String(160), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('goal_id', sa.String(160), sa.ForeignKey('goals.id'), nullable=False, unique=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.String(64), nullable=False))
    op.create_index('ix_learning_sprints_owner_id', 'learning_sprints', ['owner_id'])


def downgrade():
    raise RuntimeError('Restore a backup instead of deleting learning sprint history')
