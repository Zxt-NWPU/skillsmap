"""Exercise real pre-sync schema variants only in isolated temporary SQLite."""
from pathlib import Path
import tempfile
import unittest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, select, text
from skillsmap.core.config import ROOT
from skillsmap.models.entities import User, Goal, Patch, LearnerEvent, CandidateReviewRecord, RulePractice


class MergeMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.engine = create_engine('sqlite:///' + (Path(self.temp.name) / 'test.sqlite').as_posix())
        self.addCleanup(self.engine.dispose)

    def config(self, connection):
        config = Config(str(ROOT / 'apps/api/alembic.ini'))
        config.attributes['connection'] = connection
        return config

    def prepare(self, variant):
        with self.engine.begin() as c:
            command.upgrade(self.config(c), '0004' if variant == 'b' else '0003')
            c.execute(User.__table__.insert(), dict(id='owner', username='synthetic', password_hash='synthetic'))
            c.execute(Goal.__table__.insert(), dict(id='goal', owner_id='owner', spec={}, created_at='2026-10-08'))
            c.execute(Patch.__table__.insert(), dict(id='patch', owner_id='owner', goal_id='goal', data={'original': True}))
            c.execute(LearnerEvent.__table__.insert(), dict(id='event', owner_id='owner', goal_id='goal', data={'original': True}, recorded_at='2026-10-08'))
            if variant in ('a', 'both'):
                # Reproduce the exact schema/marker of A's previously executed
                # unpublished 0004; this fixture never stamps a real account DB.
                CandidateReviewRecord.__table__.create(c)
                c.execute(CandidateReviewRecord.__table__.insert(), dict(patch_id='patch', owner_id='owner', data={'integrity': {'signature': 'unchanged-original'}}, checked_at='2026-10-08'))
                c.execute(text("UPDATE alembic_version SET version_num='0004'"))
            if variant == 'both':
                RulePractice.__table__.create(c)
            if variant in ('b', 'both'):
                c.execute(RulePractice.__table__.insert(), dict(id='practice', owner_id='owner', goal_id='goal', data={'answer': 'preserve'}, updated_at='2026-10-08'))

    def check_upgrade(self, variant):
        self.prepare(variant)
        with self.engine.begin() as c:
            old = {model.__tablename__: c.execute(select(model.__table__)).mappings().all()
                   for model in (User, Goal, Patch, LearnerEvent, CandidateReviewRecord, RulePractice)
                   if model.__tablename__ in inspect(c).get_table_names()}
            command.upgrade(self.config(c), 'head')
            self.assertEqual(c.execute(text('SELECT version_num FROM alembic_version')).scalar_one(), '0005')
            self.assertTrue({'rule_practices', 'candidate_reviews'} <= set(inspect(c).get_table_names()))
            for model in (User, Goal, Patch, LearnerEvent, CandidateReviewRecord, RulePractice):
                name = model.__tablename__
                self.assertEqual(c.execute(select(model.__table__)).mappings().all(), old.get(name, []))
            command.upgrade(self.config(c), 'head')
            self.assertEqual(c.execute(text('PRAGMA integrity_check')).scalar_one(), 'ok')

    def test_new_0003(self): self.check_upgrade('new')
    def test_published_b_0004(self): self.check_upgrade('b')
    def test_previously_applied_a_0004(self): self.check_upgrade('a')
    def test_both_tables_existing(self): self.check_upgrade('both')

    def test_unrecognized_schema_refused_before_writes(self):
        self.prepare('a')
        with self.engine.begin() as c:
            c.execute(text('ALTER TABLE candidate_reviews ADD COLUMN unexpected TEXT'))
        with self.assertRaisesRegex(RuntimeError, 'Unexpected candidate_reviews'):
            with self.engine.begin() as c: command.upgrade(self.config(c), 'head')
        with self.engine.connect() as c:
            self.assertNotIn('rule_practices', inspect(c).get_table_names())
            self.assertEqual(c.execute(text('SELECT version_num FROM alembic_version')).scalar_one(), '0004')
            self.assertEqual(c.execute(text('SELECT count(*) FROM candidate_reviews')).scalar_one(), 1)

    def test_empty_0004_marker_refused(self):
        self.prepare('new')
        with self.engine.begin() as c: c.execute(text("UPDATE alembic_version SET version_num='0004'"))
        with self.assertRaisesRegex(RuntimeError, 'neither recognized table'):
            with self.engine.begin() as c: command.upgrade(self.config(c), 'head')
        self.assertNotIn('candidate_reviews', inspect(self.engine).get_table_names())

    def test_unique_head(self):
        with self.engine.connect() as c:
            scripts = ScriptDirectory.from_config(self.config(c))
            self.assertEqual(scripts.get_heads(), ['0005'])
