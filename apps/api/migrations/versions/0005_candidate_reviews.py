"""Converge published B practice-0004 and unpublished A review-0004.

B's published 0004 stays unchanged. A's original script is retained privately
in the checkpoint/handoff; already-applied A schema is recognized explicitly.
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = depends_on = None

SHAPES = {
    "candidate_reviews": {
        "strings": {"patch_id": 160, "owner_id": 160, "checked_at": 64},
        "nullable": set(), "pk": ["patch_id"],
        "refs": {("patch_id", "patches", "id"), ("owner_id", "users", "id")},
    },
    "rule_practices": {
        "strings": {"id": 160, "owner_id": 160, "goal_id": 160, "status": 32, "updated_at": 64},
        "nullable": {"goal_id"}, "pk": ["id"],
        "refs": {("owner_id", "users", "id"), ("goal_id", "goals", "id")},
    },
}


def validate_existing(inspector, name):
    shape = SHAPES[name]
    columns = {item["name"]: item for item in inspector.get_columns(name)}
    valid = set(columns) == {*shape["strings"], "data"}
    for field, length in shape["strings"].items():
        kind = columns.get(field, {}).get("type")
        valid &= isinstance(kind, sa.String) and kind.length == length
    valid &= isinstance(columns.get("data", {}).get("type"), sa.JSON)
    valid &= all(item["nullable"] == (field in shape["nullable"]) for field, item in columns.items())
    valid &= inspector.get_pk_constraint(name)["constrained_columns"] == shape["pk"]
    refs = {(fk["constrained_columns"][0], fk["referred_table"], fk["referred_columns"][0])
            for fk in inspector.get_foreign_keys(name)
            if len(fk["constrained_columns"]) == len(fk["referred_columns"]) == 1}
    valid &= refs == shape["refs"]
    valid &= any(index["name"] == "ix_" + name + "_owner_id"
                 and index["column_names"] == ["owner_id"] and not index["unique"]
                 for index in inspector.get_indexes(name))
    if not valid:
        raise RuntimeError("Unexpected " + name + " schema; explicit review required before migration")


def upgrade():
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names()) & SHAPES.keys()
    if not existing:
        raise RuntimeError("0004 has neither recognized table; refuse ambiguous migration")
    # Validate all existing tables before any DDL. Never stamp unverified shapes.
    for name in existing:
        validate_existing(inspector, name)
    if "rule_practices" not in existing:
        op.create_table("rule_practices",
            sa.Column("id", sa.String(160), primary_key=True),
            sa.Column("owner_id", sa.String(160), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("goal_id", sa.String(160), sa.ForeignKey("goals.id"), nullable=True),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.String(64), nullable=False))
        op.create_index("ix_rule_practices_owner_id", "rule_practices", ["owner_id"])
    if "candidate_reviews" not in existing:
        op.create_table("candidate_reviews",
            sa.Column("patch_id", sa.String(160), sa.ForeignKey("patches.id"), primary_key=True),
            sa.Column("owner_id", sa.String(160), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("checked_at", sa.String(64), nullable=False))
        op.create_index("ix_candidate_reviews_owner_id", "candidate_reviews", ["owner_id"])


def downgrade():
    raise RuntimeError("Review/practice history removal requires an explicitly reviewed backup")
