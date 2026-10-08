"""New A/B flows against an explicitly selected dedicated PostgreSQL test DB."""
import json
from pathlib import Path
import sys
from sqlalchemy import select, func

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'apps/api/tests'))
import test_request_reliability as reliability
import test_candidate_review_workflow as reviews
import test_goal_field_workflow as fields
import test_job_outcomes as jobs
from test_business_api import PostgresFixture
from skillsmap.core.config import Settings
from skillsmap.models.entities import Goal, Patch, CandidateReviewRecord
from skillsmap.repositories.database import Database
from skillsmap.services.candidate_reviews import public_summary
from scripts.release.database_backup import snapshot_engine, restore_new_sqlite


class PostgresRequestReliabilityTests(reliability.RequestReliabilityTests,PostgresFixture):
    def initialize(self,url,directory,*,create_tables=False):
        jobs.JobOutcomeCases.initialize(self,self.url,directory)


class PostgresCandidateReviewTests(reviews.CandidateReviewWorkflowTests,PostgresFixture):
    def initialize(self,url,directory,*,create_tables=False):
        jobs.JobOutcomeCases.initialize(self,self.url,directory)

    def test_private_pg_snapshot_restores_to_new_sqlite_with_signed_review(self):
        value=self.generate()
        snapshot=snapshot_engine(self.app.state.db.engine)
        target=Path(self.directory.name)/'new.sqlite'
        counts=restore_new_sqlite(snapshot,target)
        restored=Database('sqlite:///'+target.as_posix())
        try:
            with restored.transaction() as session:
                review=public_summary(session,session.get(Patch,value['patch_id']),
                                      session.get(Goal,self.goal['goal_id']),self.dependencies)
                self.assertTrue(review['binding_valid'])
                self.assertEqual(review['status'],'passed')
                self.assertEqual(session.scalar(select(func.count()).select_from(CandidateReviewRecord)),counts['candidate_reviews'])
            after=snapshot_engine(restored.engine)
            for name,rows in snapshot['tables'].items():
                if name in ('sessions','auth_attempts'):
                    self.assertEqual(after['tables'][name],[])
                else:
                    canonical=lambda values:sorted(json.dumps(r,sort_keys=True,ensure_ascii=False) for r in values)
                    self.assertEqual(canonical(rows),canonical(after['tables'][name]),name)
        finally:
            restored.close()


class PostgresGoalFieldTests(fields.GoalFieldWorkflowTests,PostgresFixture):
    setUp=PostgresFixture.setUp
    tearDown=PostgresFixture.tearDown

    def settings(self):
        return Settings(self.url,run_worker=False,algorithm_adapter='member_b_offline')
