"""Dedicated LOCAL PostgreSQL schemas only; synthetic account evidence."""
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'apps/api/tests'))
import test_checks_and_transfers as workflow
import test_rule_practice as rule_fixture
from skillsmap.core.config import Settings as RealSettings
from skillsmap.models.entities import User,Goal,Patch,CandidateReviewRecord


class PostgresEvidenceWorkflow(workflow.EvidenceWorkflowTests):
    def setUp(self):
        raw=os.getenv('SKILLSMAP_TEST_DATABASE_URL','')
        if not raw:self.skipTest('Explicit dedicated PostgreSQL _tests database required')
        url=make_url(raw)
        if not url.drivername.startswith('postgresql') or url.host not in ('127.0.0.1','localhost','::1') or not (url.database or '').endswith('_tests'):
            self.fail('Refusing a non-local or non-test database')
        name='evidence_tests_'+uuid4().hex
        engine=create_engine(url);self.addCleanup(engine.dispose)
        with engine.begin() as c:c.execute(text('CREATE SCHEMA '+name))
        def cleanup():
            if not re.fullmatch(r'evidence_tests_[a-f0-9]{32}',name):raise RuntimeError('Invalid cleanup schema')
            with engine.begin() as c:c.execute(text('DROP SCHEMA '+name+' CASCADE'))
        self.addCleanup(cleanup)
        scoped=url.update_query_dict({'options':'-csearch_path='+name}).render_as_string(hide_password=False)
        migration=create_engine(scoped)
        try:
            with migration.begin() as c:
                config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['connection']=c
                command.upgrade(config,'head')
                self.assertEqual(c.execute(text('SELECT version_num FROM alembic_version')).scalar_one(),'0007')
        finally:migration.dispose()
        def settings(_ignored,**kwargs):return RealSettings(scoped,**kwargs)
        with patch.object(rule_fixture,'Settings',settings):
            super().setUp()

    def test_postgres_old_reviews_and_records_preserved_by_0007(self):
        url=make_url(os.environ['SKILLSMAP_TEST_DATABASE_URL'])
        name='migration_tests_'+uuid4().hex
        engine=create_engine(url)
        with engine.begin() as c:c.execute(text('CREATE SCHEMA '+name))
        scoped=create_engine(url.update_query_dict({'options':'-csearch_path='+name}))
        try:
            with scoped.begin() as c:
                config=Config(str(ROOT/'apps/api/alembic.ini'));config.attributes['connection']=c
                command.upgrade(config,'0006')
                c.execute(User.__table__.insert(),dict(id='u',username='migration_user',password_hash='synthetic'))
                c.execute(Goal.__table__.insert(),dict(id='g',owner_id='u',spec={'original':True},created_at='2026-10-09'))
                c.execute(Patch.__table__.insert(),dict(id='p',owner_id='u',goal_id='g',data={'original':True}))
                c.execute(CandidateReviewRecord.__table__.insert(),dict(patch_id='p',owner_id='u',data={'integrity':{'signature':'original-test-signature'}},checked_at='2026-10-09'))
                before={m.__tablename__:c.execute(m.__table__.select()).mappings().all() for m in (User,Goal,Patch,CandidateReviewRecord)}
                command.upgrade(config,'head')
                self.assertEqual(c.execute(text('SELECT version_num FROM alembic_version')).scalar_one(),'0007')
                for m in (User,Goal,Patch,CandidateReviewRecord):self.assertEqual(c.execute(m.__table__.select()).mappings().all(),before[m.__tablename__])
        finally:
            scoped.dispose()
            if not re.fullmatch(r'migration_tests_[a-f0-9]{32}',name):raise RuntimeError('Invalid cleanup schema')
            with engine.begin() as c:c.execute(text('DROP SCHEMA '+name+' CASCADE'))
            engine.dispose()


if __name__=='__main__':unittest.main()
