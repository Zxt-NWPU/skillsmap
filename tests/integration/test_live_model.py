"""Explicit opt-in: synthetic HTTP goal -> queue -> real model -> PostgreSQL candidate."""
import os
import unittest
from sqlalchemy import select
from test_business_api import PostgresFixture
from skillsmap.core.config import Settings
from skillsmap.models.entities import Job


@unittest.skipUnless(os.getenv("SKILLSMAP_LIVE_MODEL_TEST") == "1", "Live model tests require explicit opt-in")
class LiveModelTests(PostgresFixture):
    def settings(self):
        return Settings(self.url, enable_mock=False, run_worker=False, algorithm_adapter="member_b_model")

    def test_model_candidate_is_stored_pending_and_cannot_overwrite_graph(self):
        goal = self.goal({"title":"理解 Python 列表", "domain":"Python", "purpose":"写列表遍历示例",
                          "current_level":"会变量", "explanation_preference":"示例",
                          "boundary":{"included_topics":["列表"],"excluded_topics":["模型训练"],
                                      "target_depth":"basic","notes":"只覆盖列表"}})
        candidate = self.candidate(goal)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        with self.app.state.db.transaction() as session:
            job = session.scalar(select(Job).where(Job.goal_id == goal["goal_id"]))
            execution = job.payload["model_execution"]
            self.assertGreater(execution["shape_valid_drafts"], 0)
            self.assertGreaterEqual(execution["calls_used"], 1)
            self.assertEqual(job.payload["algorithm_mode"], "member_b_model")
        self.assertEqual(self.accept(goal, candidate).json()["code"], "INVALID_GRAPH")
        self.assertEqual(self.client.get("/api/v1/goals/" + goal["goal_id"] + "/graph").status_code, 404)
        again = self.client.get("/api/v1/patches/" + candidate["patch_id"]).json()
        self.assertEqual(again["validation"]["semantic"], "pending")
