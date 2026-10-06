"""Actual HTTP/PostgreSQL bridge tests; inputs and reviews are synthetic."""

import copy
import sys
import time
from sqlalchemy import select, func
from test_business_api import PostgresFixture, ROOT, SPEC
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.models.entities import Job, Patch, GraphVersion, LearnerEvent
from skillsmap.services.jobs import run_once

sys.path.insert(0, str(ROOT / "apps/api/tests"))
from test_member_b_adapter import SyntheticProvider, materials, reviews
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter


class MemberBIntegrationTests(PostgresFixture):
    def goal(self):
        spec = copy.deepcopy(SPEC)
        # The injected synthetic provider covers this one-node target only.
        spec["boundary"]["included_topics"] = [spec["title"]]
        return super().goal(spec)

    def settings(self):
        return Settings(self.url, enable_mock=False, run_worker=False,
                        algorithm_adapter="member_b_offline")

    def test_mode_health_auth_and_pending_survive_restart(self):
        validate(self.client.get("/api/v1/health").json(), "Health")
        auth = self.client.get("/api/v1/auth/session").json()
        validate(auth, "AuthSession")
        self.assertEqual(auth["algorithm_mode"], "member_b_offline")
        goal = self.goal()
        proposal = self.candidate(goal, expected_status="degraded")
        self.assertEqual(proposal["validation"]["semantic"], "pending")
        self.assertEqual(proposal["content_status"], "source_missing")
        self.assertTrue(proposal["warnings"])
        self.assertEqual(self.accept(goal, proposal).json()["code"], "INVALID_GRAPH")
        self.assertEqual(self.client.get("/api/v1/goals/" + goal["goal_id"] + "/graph").status_code, 404)
        from skillsmap.api.application import create_app
        from fastapi.testclient import TestClient
        with TestClient(create_app(self.settings())) as client:
            client.cookies.update(self.client.cookies)
            restored = client.get("/api/v1/patches/" + proposal["patch_id"])
            self.assertEqual(restored.json()["validation"]["semantic"], "pending")
        with self.app.state.db.transaction() as session:
            job = session.scalar(select(Job).where(Job.goal_id == goal["goal_id"]))
            self.assertIn("graph-generation-pipeline", job.payload["algorithm_method_version"])
            self.assertEqual(job.payload["algorithm_mode"], "member_b_offline")
            self.assertEqual(session.scalar(select(func.count()).select_from(GraphVersion)
                                          .where(GraphVersion.goal_id == goal["goal_id"])), 0)
        rejected = self.write("/patches/" + proposal["patch_id"] + "/reject",
                              dict(base_goal_version=goal["goal_version"], base_graph_version=0,
                                   acknowledge_warnings=False))
        self.assertEqual(rejected.status_code, 200)

    def queue_initial(self, goal, **options):
        response = self.write("/goals/" + goal["goal_id"] + "/generation-jobs",
                              dict(base_goal_version=goal["goal_version"], base_graph_version=0), **options)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def test_bad_candidate_and_exception_publish_no_patch(self):
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        goal = self.goal()
        for broken in (False, True):
            queued = self.queue_initial(goal)
            class InvalidAdapter:
                def propose(inner, payload):
                    if broken:
                        raise RuntimeError("synthetic-secret-never-returned")
                    candidate = MemberBAlgorithmAdapter().propose(payload)
                    candidate["validation"]["semantic"] = "failed"
                    return candidate
            run_once(self.app.state.db, InvalidAdapter(), self.app.state.settings)
            result = self.client.get("/api/v1/jobs/" + queued["job_id"]).json()
            validate(result, "Job")
            self.assertEqual(result["status"], "failed")
            self.assertIsNone(result["result_patch_id"])
            self.assertNotIn("synthetic-secret", str(result))
        with self.app.state.db.transaction() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Patch)
                                          .where(Patch.goal_id == goal["goal_id"])), 0)

    def test_snapshot_mismatch_is_rejected(self):
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        goal = self.goal()
        queued = self.queue_initial(goal)
        class WrongAdapter:
            def propose(inner, payload):
                candidate = MemberBAlgorithmAdapter().propose(payload)
                candidate["base_goal_version"] += 1
                return candidate
        run_once(self.app.state.db, WrongAdapter(), self.app.state.settings)
        result = self.client.get("/api/v1/jobs/" + queued["job_id"]).json()
        self.assertEqual(result["error"]["code"], "INVALID_GRAPH")

    def test_browser_cannot_inject_review_and_queue_is_idempotent(self):
        import uuid
        goal = self.goal()
        key = uuid.uuid4().hex
        first = self.queue_initial(goal, key=key)
        second = self.queue_initial(goal, key=key)
        self.assertEqual(first["job_id"], second["job_id"])
        response = self.write("/goals/" + goal["goal_id"] + "/generation-jobs",
                              dict(base_goal_version=goal["goal_version"], base_graph_version=0,
                                   reviewed_claims=[{"status": "supported"}]))
        self.assertEqual(response.status_code, 422)
        run_once(self.app.state.db, settings=self.app.state.settings)
        self.assertEqual(self.client.get("/api/v1/jobs/" + first["job_id"]).json()["status"], "degraded")

    def test_queued_mode_cannot_silently_turn_into_mock(self):
        goal = self.goal()
        queued = self.queue_initial(goal)
        # A mock-configured worker still uses the queue's captured member-B mode.
        run_once(self.app.state.db, settings=Settings(self.url, run_worker=False))
        job = self.client.get("/api/v1/jobs/" + queued["job_id"]).json()
        patch = self.client.get("/api/v1/patches/" + job["result_patch_id"]).json()
        self.assertEqual(patch["content_status"], "source_missing")

    def test_reviewed_synthetic_candidate_and_missing_expansion_preserve_learning(self):
        goal = self.goal()
        queued = self.queue_initial(goal)
        adapter = MemberBAlgorithmAdapter(generation_provider=SyntheticProvider(),
                                          materials_resolver=materials, review_resolver=reviews)
        run_once(self.app.state.db, adapter, self.app.state.settings)
        job = self.client.get("/api/v1/jobs/" + queued["job_id"]).json()
        proposal = self.client.get("/api/v1/patches/" + job["result_patch_id"]).json()
        self.assertEqual(proposal["validation"]["semantic"], "passed")
        saved = self.accept(goal, proposal)
        self.assertEqual(saved.status_code, 200, saved.text)
        graph = saved.json()
        node = graph["nodes"][0]
        response = self.write("/learner-events", dict(goal_id=goal["goal_id"], node_id=node["node_id"],
                              scope=node["scope"], note="合成学习记录", occurred_at="2026-10-04T01:00:00Z",
                              supersedes_event_id=None))
        self.assertEqual(response.status_code, 201, response.text)
        body = dict(base_goal_version=goal["goal_version"], base_graph_version=1,
                    kind="expand", node_id=node["node_id"], instruction="细分目标",
                    source_goal_id=None, target_graph_version=None)
        queued = self.write("/goals/" + goal["goal_id"] + "/patch-proposals", body).json()
        run_once(self.app.state.db, settings=self.app.state.settings)
        failed = self.client.get("/api/v1/jobs/" + queued["job_id"]).json()
        self.assertEqual(failed["error"]["code"], "SOURCE_INSUFFICIENT")
        self.assertEqual(self.client.get("/api/v1/goals/" + goal["goal_id"] + "/graph").json(), graph)
        with self.app.state.db.transaction() as session:
            self.assertIsNotNone(session.get(LearnerEvent, response.json()["event_id"]))

    def test_embedded_worker_runs_without_mock_enabled(self):
        from skillsmap.api.application import create_app
        from fastapi.testclient import TestClient
        goal = self.goal()
        with TestClient(create_app(Settings(self.url, enable_mock=False, run_worker=True,
                                           algorithm_adapter="member_b_offline"))) as client:
            client.cookies.update(self.client.cookies)
            response = self.write("/goals/" + goal["goal_id"] + "/generation-jobs",
                                  dict(base_goal_version=goal["goal_version"], base_graph_version=0),
                                  client=client)
            self.assertEqual(response.status_code, 202, response.text)
            for _ in range(100):
                result = client.get("/api/v1/jobs/" + response.json()["job_id"]).json()
                if result["status"] not in ("queued", "running"):
                    break
                time.sleep(0.02)
            self.assertEqual(result["status"], "degraded", result)
            self.assertTrue(result["warnings"])
