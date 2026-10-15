"""0010 must preserve old tables and allow original 0009 private backups."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from alembic import command
from sqlalchemy import inspect,select,text
from skillsmap.repositories.database import Database
from skillsmap.models.entities import User, Goal, LearningSprint
from test_goal_conversations import SPEC

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('sprint_backup',ROOT/'scripts/release/database_backup.py')
backup=importlib.util.module_from_spec(spec);spec.loader.exec_module(backup)


class SprintMigrationTests(unittest.TestCase):
    def test_0009_rows_and_backup_preserved_then_restore_upgrades_empty_sprint(self):
        with tempfile.TemporaryDirectory() as folder:
            db=Database('sqlite:///'+(Path(folder)/'old.db').as_posix())
            try:
                cfg=backup.migration_config()
                with db.engine.begin() as c:
                    cfg.attributes['connection']=c;command.upgrade(cfg,'0009')
                with db.transaction() as s:
                    s.add(User(id='u',username='synthetic',password_hash='not-a-real-password'));s.flush()
                    s.add(Goal(id='g',owner_id='u',goal_version=1,graph_version=0,spec=SPEC,status='draft',created_at='2026-10-15T00:00:00Z'))
                before=backup.snapshot_engine(db.engine);self.assertEqual(before['migration'],'0009')
                with db.engine.begin() as c:
                    cfg.attributes['connection']=c;command.upgrade(cfg,'head')
                after=backup.snapshot_engine(db.engine)
                self.assertEqual(after['migration'],'0010');self.assertEqual(after['tables']['learning_sprints'],[])
                for name,rows in before['tables'].items():self.assertEqual(after['tables'][name],rows)
                target=Path(folder)/'restored.db';backup.restore_new_sqlite(before,target)
                restored=Database('sqlite:///'+target.as_posix())
                try:
                    value=backup.snapshot_engine(restored.engine)
                    self.assertEqual(value['migration'],'0010');self.assertEqual(value['tables']['goals'],before['tables']['goals'])
                    self.assertEqual(value['tables']['learning_sprints'],[])
                finally:restored.close()
            finally:db.close()


if __name__=='__main__':unittest.main()
