"""Add evidence workflows without rewriting existing histories."""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def _create_evidence_tables():
    if "formal_checks" not in sa.inspect(op.get_bind()).get_table_names():
        _create_formal_checks()
    if "capability_transfers" not in sa.inspect(op.get_bind()).get_table_names():
        _create_capability_transfers()


def _create_formal_checks():
    op.create_table("formal_checks",
        sa.Column("id", sa.String(160), primary_key=True),
        sa.Column("owner_id", sa.String(160), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("goal_id", sa.String(160), sa.ForeignKey("goals.id"), nullable=False),
        sa.Column("observer_id", sa.String(160), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False))
    for name in ("owner_id", "goal_id", "observer_id"):
        op.create_index("ix_formal_checks_" + name, "formal_checks", [name])


def _create_capability_transfers():
    op.create_table("capability_transfers",
        sa.Column("id", sa.String(160), primary_key=True),
        sa.Column("owner_id", sa.String(160), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_goal_id", sa.String(160), sa.ForeignKey("goals.id"), nullable=False),
        sa.Column("target_goal_id", sa.String(160), sa.ForeignKey("goals.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.String(64), nullable=False))
    for name in ("owner_id", "source_goal_id", "target_goal_id"):
        op.create_index("ix_capability_transfers_" + name, "capability_transfers", [name])


def downgrade():
    raise RuntimeError("Evidence histories must be restored from a backup, not dropped")


def _published_migration(name):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("_compat_" + name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def upgrade():
    """Reconcile the two previously used 0006/0007 database shapes.

    Never stamp over missing tables. Old B sessions move losslessly into their
    separate table; A sessions and learner histories stay in place.
    """
    import json
    connection = op.get_bind()
    expected = {
        "agent_conversations": {"id", "owner_id", "goal_id", "version", "data", "updated_at"},
        "agent_runs": {"id", "owner_id", "conversation_id", "request_hash", "status", "data", "updated_at"},
        "user_memories": {"id", "owner_id", "status", "version", "data", "updated_at"},
        "formal_checks": {"id", "owner_id", "goal_id", "observer_id", "status", "data", "updated_at"},
        "capability_transfers": {"id", "owner_id", "source_goal_id", "target_goal_id", "status", "data", "updated_at"},
        "bounded_agent_conversations": {"id", "owner_id", "goal_id", "version", "data", "updated_at"},
    }
    inspector = sa.inspect(connection)
    present = set(inspector.get_table_names())
    if "agent_conversations" not in present:
        raise RuntimeError("Unknown 0007 database: agent_conversations is missing")
    for name, columns in expected.items():
        if name in present and {x["name"] for x in inspector.get_columns(name)} != columns:
            raise RuntimeError("Unknown historical table shape: " + name)
    if "agent_runs" not in present:
        op.create_table("agent_runs",
            sa.Column("id",sa.String(160),primary_key=True),
            sa.Column("owner_id",sa.String(160),sa.ForeignKey("users.id"),nullable=False),
            sa.Column("conversation_id",sa.String(160),sa.ForeignKey("agent_conversations.id"),nullable=False),
            sa.Column("request_hash",sa.String(64),nullable=False),
            sa.Column("status",sa.String(32),nullable=False),
            sa.Column("data",sa.JSON(),nullable=False),
            sa.Column("updated_at",sa.String(64),nullable=False))
        for name in ("owner_id","conversation_id","status"):
            op.create_index("ix_agent_runs_"+name,"agent_runs",[name])
    if "user_memories" not in present:
        _published_migration("0007_personal_memory").upgrade()
    _create_evidence_tables()
    if "bounded_agent_conversations" not in present:
        op.create_table("bounded_agent_conversations",
            sa.Column("id",sa.String(160),primary_key=True),
            sa.Column("owner_id",sa.String(160),sa.ForeignKey("users.id"),nullable=False),
            sa.Column("goal_id",sa.String(160),sa.ForeignKey("goals.id"),nullable=True),
            sa.Column("version",sa.Integer(),nullable=False),
            sa.Column("data",sa.JSON(),nullable=False),
            sa.Column("updated_at",sa.String(64),nullable=False))
        for name in ("owner_id","goal_id"):
            op.create_index("ix_bounded_agent_conversations_"+name,"bounded_agent_conversations",[name])
    metadata=sa.MetaData()
    old=sa.Table("agent_conversations",metadata,autoload_with=connection)
    target=sa.Table("bounded_agent_conversations",metadata,autoload_with=connection)
    runs=sa.Table("agent_runs",metadata,autoload_with=connection)
    for row in connection.execute(sa.select(old)).mappings():
        payload=row["data"]
        if isinstance(payload,str):payload=json.loads(payload)
        if "active_action" not in payload and "last_job_id" not in payload:
            continue
        if any("actions" in m for m in payload.get("messages",[])) or payload.get("autonomous") is not None:
            raise RuntimeError("Ambiguous historical Agent record; restore backup for manual review")
        if connection.execute(sa.select(runs.c.id).where(runs.c.conversation_id==row["id"])).first():
            raise RuntimeError("Bounded session unexpectedly has autonomous run references")
        existing=connection.execute(sa.select(target).where(target.c.id==row["id"])).mappings().first()
        values=dict(row);values["data"]=payload
        if existing is None:
            connection.execute(target.insert().values(**values))
        elif dict(existing)!=values:
            raise RuntimeError("Bounded history collision")
        copied=connection.execute(sa.select(target).where(target.c.id==row["id"])).mappings().one()
        if dict(copied)!=values:
            raise RuntimeError("History copy verification failed")
        connection.execute(old.delete().where(old.c.id==row["id"]))
