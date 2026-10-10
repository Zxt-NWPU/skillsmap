"""Persist account Agent conversations and idempotent runs."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None

def upgrade():
    op.create_table("agent_conversations",
        sa.Column("id",sa.String(160),primary_key=True),
        sa.Column("owner_id",sa.String(160),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("goal_id",sa.String(160),sa.ForeignKey("goals.id"),nullable=True),
        sa.Column("version",sa.Integer(),nullable=False),
        sa.Column("data",sa.JSON(),nullable=False),
        sa.Column("updated_at",sa.String(64),nullable=False))
    op.create_index("ix_agent_conversations_owner_id","agent_conversations",["owner_id"])
    op.create_table("agent_runs",
        sa.Column("id",sa.String(160),primary_key=True),
        sa.Column("owner_id",sa.String(160),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("conversation_id",sa.String(160),sa.ForeignKey("agent_conversations.id"),nullable=False),
        sa.Column("request_hash",sa.String(64),nullable=False),
        sa.Column("status",sa.String(32),nullable=False),
        sa.Column("data",sa.JSON(),nullable=False),
        sa.Column("updated_at",sa.String(64),nullable=False))
    for field in ("owner_id","conversation_id","status"):
        op.create_index("ix_agent_runs_"+field,"agent_runs",[field])

def downgrade():
    raise RuntimeError("Conversation history removal requires a reviewed backup")
