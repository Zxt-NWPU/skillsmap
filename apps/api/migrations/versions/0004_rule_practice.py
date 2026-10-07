"""Store local-rule practice separately from verified learner evidence."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("rule_practices",
        sa.Column("id", sa.String(160), primary_key=True),
        sa.Column("owner_id", sa.String(160), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("goal_id", sa.String(160), sa.ForeignKey("goals.id"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False))
    op.create_index("ix_rule_practices_owner_id", "rule_practices", ["owner_id"])


def downgrade():
    raise RuntimeError("Practice history deletion requires explicit backup and migration review")
