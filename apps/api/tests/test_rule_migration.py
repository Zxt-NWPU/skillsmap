"""Verify additive 0003 -> 0004 migration preserves existing business records."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, func
from skillsmap.core.config import ROOT
from skillsmap.models.entities import User, Goal, LearnerEvent, RulePractice
from skillsmap.repositories.database import Database
from skillsmap.core.errors import timestamp


class RuleMigrationTests(unittest.TestCase):
    def test_upgrade_preserves_existing_user_goal_and_event(self):
        with tempfile.TemporaryDirectory() as temp:
            url = "sqlite:///" + (Path(temp) / "upgrade.sqlite").as_posix()
            with patch.dict(os.environ, {"SKILLSMAP_DATABASE_URL": url, "SKILLSMAP_ENV": "development"}):
                config = Config(str(ROOT / "apps/api/alembic.ini"))
                command.upgrade(config, "0003")
                db = Database(url)
                try:
                    with db.transaction() as s:
                        s.add(User(id="old-user", username="migration_user", password_hash="synthetic-not-login")); s.flush()
                        s.add(Goal(id="old-goal", owner_id="old-user", spec={"synthetic": True}, goal_version=1, graph_version=0, status="draft", created_at=timestamp())); s.flush()
                        s.add(LearnerEvent(id="old-event", owner_id="old-user", goal_id="old-goal", data={"synthetic": True, "note": "preserve exactly"}, recorded_at=timestamp()))
                    command.upgrade(config, "head")
                    self.assertIn("rule_practices", inspect(db.engine).get_table_names())
                    with db.transaction() as s:
                        for model in (User, Goal, LearnerEvent):
                            self.assertEqual(s.scalar(select(func.count()).select_from(model)), 1)
                        self.assertEqual(s.get(LearnerEvent, "old-event").data["note"], "preserve exactly")
                        self.assertEqual(s.scalar(select(func.count()).select_from(RulePractice)), 0)
                finally:
                    db.close()


if __name__ == "__main__":
    unittest.main()
