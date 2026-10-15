"""Private logical snapshot; restore only to a newly created SQLite database.

No provider calls, raw URLs, config values or row contents are logged. Snapshot
files contain personal data/password hashes and belong in ignored private storage.
"""
from copy import deepcopy
import argparse
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, select, text, inspect
from skillsmap.core.config import Settings
from skillsmap.models.entities import Base

MAX_BYTES = 64 * 1024 * 1024
MAX_ROWS = 100000
MEMORY_TABLES={"user_memories"}
AGENT_TABLES={"agent_conversations","agent_runs"}
REVIEW_TABLES={"candidate_reviews","rule_practices"}


EVIDENCE_TABLES={"formal_checks", "capability_transfers", "bounded_agent_conversations"}
WIKI_TABLES={'wiki_documents','wiki_revisions'}
SPRINT_TABLES={'learning_sprints'}


def compatible_inventory(revision, names):
    expected=set(Base.metadata.tables)
    wiki=WIKI_TABLES
    legacy=expected-EVIDENCE_TABLES-wiki-SPRINT_TABLES
    if revision=='0010':valid=names==expected
    elif revision=='0009':valid=names==expected-SPRINT_TABLES
    elif revision=="0008":valid=names==expected-wiki-SPRINT_TABLES
    elif revision=="0007":
        valid=names in (legacy, legacy-MEMORY_TABLES-{"agent_runs"}|{"formal_checks","capability_transfers"})
    elif revision=="0006":valid=names in (legacy-MEMORY_TABLES, legacy-MEMORY_TABLES-{"agent_runs"})
    elif revision=="0005":valid=names==legacy-MEMORY_TABLES-AGENT_TABLES
    elif revision=="0004":
        present=names & REVIEW_TABLES
        valid=bool(present) and names==(legacy-MEMORY_TABLES-AGENT_TABLES-REVIEW_TABLES)|present
    elif revision=="0003":valid=names==legacy-MEMORY_TABLES-AGENT_TABLES-REVIEW_TABLES
    else:valid=False
    if not valid:raise ValueError("Unsupported migration/table inventory")
    return names


def migration_config():
    config = Config()
    config.set_main_option("script_location", str(ROOT / "apps/api/migrations"))
    return config


def checksum(tables):
    return hashlib.sha256(json.dumps(tables, sort_keys=True, ensure_ascii=False,
                                   separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def snapshot_engine(engine):
    # PG consistent snapshot, SQLite read transaction. Stop writers for the
    # operational drill; never read each table from independent transactions.
    if engine.dialect.name not in ("sqlite", "postgresql"):
        raise ValueError("Unsupported storage")
    with engine.connect() as connection:
        if engine.dialect.name == "postgresql":
            connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            if engine.dialect.name == "postgresql":
                connection.execute(text("SET TRANSACTION READ ONLY"))
            else:
                if not connection.connection.driver_connection.in_transaction:
                    connection.exec_driver_sql("BEGIN")
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            inspector=inspect(connection)
            names=set(inspector.get_table_names())-{"alembic_version"}
            compatible_inventory(revision,names)
            if revision=="0004":
                migration=ScriptDirectory.from_config(migration_config()).get_revision("0005").module
                for name in names & REVIEW_TABLES:migration.validate_existing(inspector,name)
            tables = {}
            total = 0
            for table in Base.metadata.sorted_tables:
                if table.name not in names:continue
                if set(item["name"] for item in inspector.get_columns(table.name))!=set(table.columns.keys()):
                    raise ValueError("Snapshot column shape mismatch")
                rows = connection.execute(select(table).limit(MAX_ROWS + 1)).mappings().all()
                total += len(rows)
                if total > MAX_ROWS:
                    raise ValueError("Snapshot row limit exceeded")
                tables[table.name] = [dict(row) for row in rows]
    value = dict(format="skillsmap.private-db", version=1, migration=revision,
                 created_at=datetime.now(timezone.utc).isoformat(), tables=tables, sha256=checksum(tables))
    if len(json.dumps(value, ensure_ascii=False).encode()) > MAX_BYTES:
        raise ValueError("Snapshot size limit exceeded")
    return value


def validate_snapshot(value):
    if (not isinstance(value, dict) or set(value) != {"format", "version", "migration", "created_at", "tables", "sha256"}
            or value["format"] != "skillsmap.private-db" or value["version"] != 1
            or value["migration"] not in {"0003","0004","0005","0006","0007","0008","0009","0010"}):
        raise ValueError("Unsupported snapshot")
    tables = value["tables"]
    if not isinstance(tables, dict):
        raise ValueError("Snapshot table inventory mismatch")
    compatible_inventory(value["migration"],set(tables))
    if checksum(tables) != value["sha256"]:
        raise ValueError("Snapshot checksum mismatch")
    total = 0
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:continue
        rows = tables[table.name]
        if not isinstance(rows, list):
            raise ValueError("Invalid rows")
        total += len(rows)
        if total > MAX_ROWS or any(not isinstance(row, dict) or set(row) != set(table.columns.keys()) for row in rows):
            raise ValueError("Snapshot row shape mismatch")
    # Add empty newly introduced tables only after validating the original checksum.
    expanded={name:deepcopy(tables.get(name,[])) for name in Base.metadata.tables}
    for row in list(expanded["agent_conversations"]):
        data=row["data"]
        if "active_action" in data or "last_job_id" in data:
            if any("actions" in m for m in data.get("messages",[])) or data.get("autonomous") is not None:
                raise ValueError("Ambiguous legacy Agent session")
            if any(r["conversation_id"]==row["id"] for r in expanded["agent_runs"]):
                raise ValueError("Unexpected autonomous references")
            if any(r["id"]==row["id"] for r in expanded["bounded_agent_conversations"]):
                raise ValueError("Duplicate bounded Agent session")
            expanded["bounded_agent_conversations"].append(row)
            expanded["agent_conversations"].remove(row)
    return expanded


def restore_new_sqlite(value, destination):
    tables = validate_snapshot(value)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive reservation: never overwrite an existing account database.
    with target.open("xb"):
        pass
    engine = None
    try:
        from skillsmap.repositories.database import Database
        db = Database("sqlite:///" + target.resolve().as_posix())
        engine = db.engine
        with engine.begin() as connection:
            config = migration_config()
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            for table in Base.metadata.sorted_tables:
                # New machine requires a fresh login. Do not resurrect sessions
                # or inherited auth rate limits; business records remain exact.
                if table.name in ("sessions", "auth_attempts"):
                    continue
                if tables[table.name]:
                    connection.execute(table.insert(), tables[table.name])
            if connection.exec_driver_sql("PRAGMA integrity_check").scalar_one() != "ok":
                raise ValueError("Restore integrity failed")
        return {name: len(rows) for name, rows in tables.items() if name not in ("sessions", "auth_attempts")}
    except Exception:
        if engine is not None:
            engine.dispose()
        target.unlink(missing_ok=True)  # exclusively created by this invocation
        raise
    finally:
        if engine is not None:
            engine.dispose()


def private_path(value, suffix):
    path = Path(value).resolve()
    if not path.is_relative_to((ROOT / "runtime/storage").resolve()) or path.suffix != suffix:
        raise ValueError("Use ignored runtime/storage paths with the required extension")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    backup = actions.add_parser("backup")
    backup.add_argument("--output", required=True)
    restore = actions.add_parser("restore-new-sqlite")
    restore.add_argument("--input", required=True)
    restore.add_argument("--target", required=True)
    args = parser.parse_args()
    try:
        if args.action == "backup":
            path = private_path(args.output, ".json")
            if path.exists():
                raise ValueError("Output already exists")
            engine = create_engine(Settings.environment().database_url)
            try:
                value = snapshot_engine(engine)
            finally:
                engine.dispose()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as output:
                json.dump(value, output, ensure_ascii=False, allow_nan=False)
            print("OK: private snapshot written; do not publish it")
        else:
            source, target = private_path(args.input, ".json"), private_path(args.target, ".sqlite")
            if source.stat().st_size > MAX_BYTES:
                raise ValueError("Snapshot too large")
            value = json.loads(source.read_text(encoding="utf-8"))
            counts = restore_new_sqlite(value, target)
            print("OK: restored new SQLite; fresh login required; workers not started; business rows=" + str(sum(counts.values())))
    except Exception as error:
        # Exception text can contain SQL parameters, connection URLs or rows.
        print("FAILED: " + type(error).__name__ + "; check storage/schema/size and use a NEW target; no existing database was overwritten")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
