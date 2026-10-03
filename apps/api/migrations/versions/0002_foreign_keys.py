"""Ownership and goal reference integrity."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None
LINKS = [
    ("sessions", "user_id", "users"),
    ("goals", "owner_id", "users"),
    ("goal_revisions", "goal_id", "goals"),
    ("graph_versions", "goal_id", "goals"),
    ("patches", "owner_id", "users"),
    ("patches", "goal_id", "goals"),
    ("learner_events", "owner_id", "users"),
    ("learner_events", "goal_id", "goals"),
    ("view_states", "goal_id", "goals"),
    ("jobs", "owner_id", "users"),
    ("jobs", "goal_id", "goals"),
    ("idempotency_records", "owner_id", "users"),
]


def upgrade():
    for table, column, target in LINKS:
        with op.batch_alter_table(table) as batch:
            batch.create_foreign_key(
                "fk_" + table + "_" + column, target, [column], ["id"]
            )


def downgrade():
    for table, column, _ in reversed(LINKS):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint("fk_" + table + "_" + column, type_="foreignkey")
