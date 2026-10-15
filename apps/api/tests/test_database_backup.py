"""Private snapshot/restore drills in temporary storage only, never real accounts."""
import copy
import importlib.util
from pathlib import Path
import tempfile
import unittest
from sqlalchemy import select,text,create_engine
from skillsmap.repositories.database import Database
from skillsmap.models.entities import User,SessionToken
from alembic import command

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('backup_tool',ROOT/'scripts/release/database_backup.py')
tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)


class DatabaseBackupTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.source=Path(self.directory.name)/'source.sqlite'
        self.db=Database('sqlite:///'+self.source.as_posix());self.addCleanup(self.db.engine.dispose)
        with self.db.engine.begin() as connection:
            config=tool.migration_config();config.attributes['connection']=connection
            command.upgrade(config,'head')
            connection.execute(User.__table__.insert(),[dict(id='synthetic-user',username='synthetic',password_hash='synthetic-hash')])
            connection.execute(SessionToken.__table__.insert(),[dict(token_hash='synthetic-session',user_id='synthetic-user',csrf='synthetic-csrf',expires_at=9999999999)])

    def test_restore_exact_business_rows_new_database_and_invalidate_sessions(self):
        value=tool.snapshot_engine(self.db.engine)
        restored=Path(self.directory.name)/'restored.sqlite'
        counts=tool.restore_new_sqlite(value,restored)
        self.assertEqual(counts['users'],1)
        engine=create_engine('sqlite:///'+restored.as_posix());self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            self.assertEqual(connection.execute(select(User.__table__)).mappings().all(),value['tables']['users'])
            self.assertEqual(connection.execute(text('SELECT count(*) FROM sessions')).scalar(),0)
            self.assertEqual(connection.execute(text('PRAGMA integrity_check')).scalar(),'ok')
        self.assertEqual(tool.snapshot_engine(self.db.engine)['tables'],value['tables'])

    def test_existing_target_never_overwritten(self):
        original=self.source.read_bytes()
        with self.assertRaises(FileExistsError):tool.restore_new_sqlite(tool.snapshot_engine(self.db.engine),self.source)
        self.assertEqual(self.source.read_bytes(),original)

    def test_tamper_wrong_schema_and_unknown_tables_rejected_before_target_created(self):
        original=tool.snapshot_engine(self.db.engine)
        for kind in ('tamper','version','table'):
            value=copy.deepcopy(original)
            if kind=='tamper':value['tables']['users'][0]['username']='changed'
            elif kind=='version':value['migration']='future'
            else:value['tables']['unexpected']=[]
            target=Path(self.directory.name)/(kind+'.sqlite')
            with self.assertRaises(ValueError):tool.restore_new_sqlite(value,target)
            self.assertFalse(target.exists())

    def test_invalid_foreign_key_rolls_back_new_target_and_original_untouched(self):
        value=tool.snapshot_engine(self.db.engine)
        value['tables']['goal_conversations']=[dict(id='invalid',owner_id='missing',version=1,status='draft',data={},updated_at='synthetic')]
        value['sha256']=tool.checksum(value['tables'])
        target=Path(self.directory.name)/'invalid.sqlite'
        with self.assertRaises(Exception):tool.restore_new_sqlite(value,target)
        self.assertFalse(target.exists())
        self.assertEqual(tool.snapshot_engine(self.db.engine)['tables']['users'],value['tables']['users'])

    def test_legacy_inventories_restore_without_modifying_source_or_erasing_history(self):
        original=tool.snapshot_engine(self.db.engine)
        for revision,missing in [('0003',tool.AGENT_TABLES|tool.REVIEW_TABLES),
                                 ('0004',tool.AGENT_TABLES|{'rule_practices'}),
                                 ('0004',tool.AGENT_TABLES|{'candidate_reviews'}),
                                 ('0005',tool.AGENT_TABLES)]:
            with self.subTest(revision=revision,missing=missing):
                old=copy.deepcopy(original);old['migration']=revision
                for name in missing|tool.MEMORY_TABLES|tool.EVIDENCE_TABLES|tool.WIKI_TABLES|tool.SPRINT_TABLES:old['tables'].pop(name)
                old['sha256']=tool.checksum(old['tables'])
                before=copy.deepcopy(old)
                target=Path(self.directory.name)/('legacy-'+str(len(list(Path(self.directory.name).glob('legacy*'))))+'.sqlite')
                tool.restore_new_sqlite(old,target)
                self.assertEqual(old,before)
                engine=create_engine('sqlite:///'+target.as_posix())
                try:
                    restored=tool.snapshot_engine(engine)
                    self.assertEqual(restored['migration'],'0010')
                    self.assertEqual(restored['tables']['users'],old['tables']['users'])
                finally:engine.dispose()

    def test_ambiguous_0004_inventory_rejected(self):
        old=tool.snapshot_engine(self.db.engine);old['migration']='0004'
        for name in tool.AGENT_TABLES|tool.REVIEW_TABLES|tool.MEMORY_TABLES|tool.EVIDENCE_TABLES|tool.WIKI_TABLES|tool.SPRINT_TABLES:old['tables'].pop(name)
        old['sha256']=tool.checksum(old['tables'])
        with self.assertRaises(ValueError):tool.validate_snapshot(old)


if __name__=='__main__':unittest.main()
