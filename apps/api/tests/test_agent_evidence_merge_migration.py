"""Validate published A and former local B schemas using disposable databases."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import tempfile
import unittest

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, select, text

from skillsmap.core.config import ROOT
from skillsmap.models.entities import (
    AgentConversation, BoundedAgentConversation, CapabilityTransfer, FormalCheck,
    Goal, LearnerEvent, User, UserMemory,
)


class AgentEvidenceMergeMigrationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.engine = create_engine("sqlite:///" + (Path(directory.name) / "merge.sqlite").as_posix())
        self.addCleanup(self.engine.dispose)

    def config(self, connection):
        config = Config(str(ROOT / "apps/api/alembic.ini"))
        config.attributes["connection"] = connection
        return config

    def historical_database(self, connection, variant):
        config = self.config(connection)
        command.upgrade(config, "0006")
        at = "2026-10-10T00:00:00Z"
        connection.execute(User.__table__.insert(), dict(id="owner", username="synthetic", password_hash="synthetic"))
        connection.execute(Goal.__table__.insert(), dict(id="goal", owner_id="owner", spec={}, created_at=at))
        connection.execute(LearnerEvent.__table__.insert(), dict(id="event", owner_id="owner", goal_id="goal", recorded_at=at,
            data=dict(kind="self_report", note="我练完了列表")))
        data = dict(messages=[], active_action=None, last_job_id=None) if variant == "b" else dict(messages=[], autonomous=True)
        connection.execute(AgentConversation.__table__.insert(), dict(id="thread", owner_id="owner", goal_id="goal", version=3, data=data, updated_at=at))
        if variant == "a":
            command.upgrade(config, "0007")
        else:
            # Exact former B 0006 lacked runs; its 0007 added checks/transfers.
            connection.exec_driver_sql("DROP TABLE agent_runs")
            FormalCheck.__table__.create(connection)
            CapabilityTransfer.__table__.create(connection)
            connection.execute(FormalCheck.__table__.insert(), dict(id="check", owner_id="owner", goal_id="goal",
                status="offered", observer_id=None, data={"literal_answer": "keep this"}, updated_at=at))
            connection.execute(text("UPDATE alembic_version SET version_num='0007'"))
        return deepcopy(data)

    def check_historical_path(self, variant):
        with self.engine.begin() as connection:
            data = self.historical_database(connection, variant)
            originals = {table.name: connection.execute(select(table)).mappings().all()
                         for table in (User.__table__, Goal.__table__, LearnerEvent.__table__)}
            command.upgrade(self.config(connection), "head")
            self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")), "0009")
            for table in (User.__table__, Goal.__table__, LearnerEvent.__table__):
                self.assertEqual(connection.execute(select(table)).mappings().all(), originals[table.name])
            a = connection.execute(select(AgentConversation.__table__)).mappings().all()
            b = connection.execute(select(BoundedAgentConversation.__table__)).mappings().all()
            self.assertEqual((len(a), len(b)), (1, 0) if variant == "a" else (0, 1))
            row = (a or b)[0]
            self.assertEqual(row["data"], data)
            self.assertEqual(row["version"], 3)
            if variant == "b":
                self.assertEqual(connection.scalar(select(FormalCheck.data)), {"literal_answer": "keep this"})
            self.assertEqual(connection.scalar(select(UserMemory.data))["content"], "我练完了列表")
            command.upgrade(self.config(connection), "head")
            self.assertEqual(connection.scalar(text("PRAGMA integrity_check")), "ok")

    def test_published_a_0007(self):
        self.check_historical_path("a")

    def test_previous_b_0007(self):
        self.check_historical_path("b")

    def test_unknown_historical_shape_rejected_before_copy(self):
        with self.engine.begin() as connection:
            self.historical_database(connection, "b")
            connection.exec_driver_sql("ALTER TABLE formal_checks ADD COLUMN unexpected TEXT")
        with self.assertRaisesRegex(RuntimeError, "Unknown historical table shape"):
            with self.engine.begin() as connection:
                command.upgrade(self.config(connection), "head")
        self.assertNotIn("bounded_agent_conversations", inspect(self.engine).get_table_names())
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT version_num FROM alembic_version")), "0007")

    def test_legacy_b_snapshot_restores_to_its_own_namespace(self):
        path = ROOT / "scripts/release/database_backup.py"
        spec = importlib.util.spec_from_file_location("merge_backup", path)
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        with self.engine.begin() as connection:
            data = self.historical_database(connection, "b")
        original = tool.snapshot_engine(self.engine)
        source = deepcopy(original)
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "restored.sqlite"
            tool.restore_new_sqlite(source, destination)
            engine = create_engine("sqlite:///" + destination.as_posix())
            try:
                with engine.connect() as connection:
                    self.assertIsNone(connection.scalar(select(AgentConversation.id)))
                    self.assertEqual(connection.scalar(select(BoundedAgentConversation.data)), data)
                    self.assertEqual(connection.scalar(select(FormalCheck.data)), {"literal_answer": "keep this"})
            finally:
                engine.dispose()
        self.assertEqual(source, original)
