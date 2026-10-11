"""Authenticated local-rule practice and candidate checks; no external calls."""
import copy
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import timestamp
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.models.entities import Base, User, Goal, GraphVersion, Patch, LearnerEvent, RulePractice


class RulePracticeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings("sqlite:///" + (Path(self.temp.name) / "rules.sqlite").as_posix(),
                                 run_worker=False, algorithm_adapter="member_b_offline")
        self.app = create_app(self.settings)
        Base.metadata.create_all(self.app.state.db.engine)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.login(self.client, "rule_owner")
        self.model = patch.object(AIRuntime, "chat", side_effect=AssertionError("Rules must not call a model"))
        self.search = patch.object(AIRuntime, "search", side_effect=AssertionError("Rules must not search"))
        self.model.start(); self.search.start()
        self.addCleanup(self.model.stop); self.addCleanup(self.search.stop)

    def login(self, client, username):
        csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
        response = client.post("/api/v1/auth/register", json={"username": username, "password": "Synthetic-password-2026"},
                               headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 200, response.text)

    def write(self, path, body, key=None, client=None):
        client = client or self.client
        csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
        return client.post("/api/v1" + path, json=body, headers={"Origin": "http://127.0.0.1:5173",
                          "X-CSRF-Token": csrf, "Idempotency-Key": key or uuid.uuid4().hex})

    def start(self, template="check-math-vector-dot", **extra):
        response = self.write("/rule-practices", {"template_id": template, "goal_id": None, "node_id": None, **extra})
        self.assertEqual(response.status_code, 201, response.text)
        validate(response.json(), "RulePractice")
        return response.json()

    def test_catalog_hides_keys_and_checks_include_multiple_domains(self):
        value = self.client.get("/api/v1/rule-practices/catalog").json()
        self.assertEqual(len(value), 29)
        self.assertIn("check-sql-null-predicate", {item["check_id"] for item in value})
        self.assertNotIn("criteria", str(value))
        self.assertNotIn("correct_answer", str(value))
        self.assertNotIn("accepted_answers", str(value))

    def test_score_persists_but_does_not_certify_mastery_or_write_events(self):
        practice = self.start()
        id = practice["practice_id"]
        answer = {"answer": "11.0", "help_used": "none_reported"}
        result = self.write(f"/rule-practices/{id}/answers", answer, "same-answer")
        self.assertEqual(result.status_code, 200, result.text)
        value = result.json()
        self.assertEqual(value["outcome"]["result"], "passed")
        self.assertEqual(value["outcome"]["independence"], "unknown")
        self.assertEqual(value["outcome"]["coverage"], ["two-dimensional-dot-product"])
        self.assertEqual(value["outcome"]["check_id"], id)
        self.assertEqual(self.write(f"/rule-practices/{id}/answers", answer, "same-answer").json(), value)
        self.assertEqual(self.write(f"/rule-practices/{id}/answers", answer).status_code, 409)
        self.assertEqual(self.client.get("/api/v1/rule-practices").json()[0], value)
        self.assertEqual(self.client.get("/api/v1/learner-events").json()["items"], [])
        with self.app.state.db.transaction() as s:
            self.assertEqual(s.scalar(select(func.count()).select_from(RulePractice)), 1)
            self.assertEqual(s.scalar(select(func.count()).select_from(LearnerEvent)), 0)

    def test_help_decline_and_invalid_answer_do_not_fabricate_independence(self):
        practice = self.start()
        id = practice["practice_id"]
        result = self.write(f"/rule-practices/{id}/answers", {"answer": "12", "help_used": "tutor"}).json()
        self.assertEqual(result["outcome"]["result"], "failed")
        self.assertEqual(result["outcome"]["independence"], "assisted")
        declined = self.start()
        path = f"/rule-practices/{declined['practice_id']}/decline"
        self.assertEqual(self.write(path, {}).json()["check"]["status"], "declined")
        self.assertEqual(self.write(path, {}).json()["check"]["status"], "declined")
        bad = self.start()
        value = self.write(f"/rule-practices/{bad['practice_id']}/answers", {"answer": "__import__('os')", "help_used": "unknown"}).json()
        self.assertEqual(value["outcome"]["result"], "inconclusive")

    def test_browser_cannot_supply_rubric_score_or_trusted_observation(self):
        value = self.start()
        for field in ("score", "private_rubric", "trusted_observation", "outcome", "user_id"):
            response = self.write(f"/rule-practices/{value['practice_id']}/answers", {"answer": "11", "help_used": "none_reported", field: True})
            self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get(f"/api/v1/rule-practices/{value['practice_id']}").json()["check"]["status"], "offered")

    def test_changed_rubric_cannot_reinterpret_an_old_practice_scope(self):
        from skillsmap.services.rule_practice import algorithm
        engine = algorithm()
        value = self.start()
        newer = copy.deepcopy(engine._OBJECTIVE_CHECKS["check-math-vector-dot"])
        newer["rubric_version"] = "objective-rules-v2"
        newer["scope"]["coverage"] = ["different-new-scope"]
        with patch.dict(engine._OBJECTIVE_CHECKS, {"check-math-vector-dot": newer}):
            response = self.write(f"/rule-practices/{value['practice_id']}/answers", {"answer": "11", "help_used": "none_reported"})
        self.assertEqual(response.status_code, 200, response.text)
        outcome = response.json()["outcome"]
        self.assertEqual(outcome["result"], "inconclusive")
        self.assertEqual(outcome["coverage"], ["two-dimensional-dot-product"])
        self.assertEqual(outcome["rubric_version"], value["check"]["rubric_version"])

    def test_other_account_and_guest_cannot_read_or_answer_saved_practice(self):
        value = self.start()
        with TestClient(self.app) as other:
            self.login(other, "rule_other")
            path = f"/rule-practices/{value['practice_id']}"
            self.assertEqual(other.get("/api/v1" + path).status_code, 404)
            self.assertEqual(self.write(path + "/answers", {"answer": "11", "help_used": "none_reported"}, client=other).status_code, 404)
            self.assertEqual(other.get("/api/v1/rule-practices").json(), [])
        with TestClient(self.app) as guest:
            self.assertEqual(guest.get("/api/v1/rule-practices").status_code, 401)

    def seed_graph_and_patch(self):
        from skillsmap.services.rule_practice import algorithm
        scope = algorithm().get_public_checks("check-math-vector-dot")[0]["scope"]
        goal_id, node_id, patch_id = [str(uuid.uuid4()) for _ in range(3)]
        node = {"node_id": node_id, "title": "向量点积", "description": "向量点积", "kind": "goal", "scope": scope, "evidence_refs": []}
        spec = dict(title="向量点积", domain="数学", purpose="计算向量点积", current_level="零基础", explanation_preference="举例", boundary=dict(included_topics=scope["coverage"], excluded_topics=[], target_depth="basic", notes="无排除项"))
        graph = dict(goal_id=goal_id, goal_version=1, graph_version=1, nodes=[node], edges=[], sources=[], content_status="source_missing", warnings=[])
        with self.app.state.db.transaction() as s:
            owner = s.scalar(select(User).where(User.username == "rule_owner"))
            s.add(Goal(id=goal_id, owner_id=owner.id, goal_version=1, graph_version=1, status="confirmed", confirmed_at=timestamp(), created_at=timestamp(), spec=spec))
            s.flush()
            s.add(GraphVersion(id=goal_id + ":1", goal_id=goal_id, version=1, data=graph, created_at=timestamp()))
            data = dict(patch_id=patch_id, goal_id=goal_id, status="proposed", created_at=timestamp(), base_goal_version=1, base_graph_version=1, kind="manual",
                        operations=[{"op": "update_node", "value": {**node, "description": "更清晰的点积说明"}}], sources=[], source_versions=[], node_mappings=[], reason="澄清说明",
                        validation={"structural": "passed", "semantic": "pending", "issues": []}, content_status="source_missing", warnings=[], orphaned_node_ids=[])
            validate(data, "GraphPatch")
            s.add(Patch(id=patch_id, owner_id=owner.id, goal_id=goal_id, status="proposed", data=data))
        return goal_id, node_id, patch_id

    def test_goal_scope_binding_and_stale_goal_preserve_practice_scope(self):
        goal, node, _ = self.seed_graph_and_patch()
        value = self.start(goal_id=goal, node_id=node)
        self.assertEqual(value["scope_match"], "matched")
        with self.app.state.db.transaction() as s:
            s.get(Goal, goal).goal_version = 2
        result = self.write(f"/rule-practices/{value['practice_id']}/answers", {"answer": "11", "help_used": "none_reported"}).json()
        self.assertEqual(result["scope_match"], "unmatched")
        self.assertEqual(result["goal_version"], 1)
        self.assertEqual(result["check"]["scope"], value["check"]["scope"])

    def test_patch_rules_cannot_authorize_publication_and_respect_ownership(self):
        goal, node, patch_id = self.seed_graph_and_patch()
        response = self.client.get(f"/api/v1/patches/{patch_id}/rule-review")
        self.assertEqual(response.status_code, 200, response.text)
        value = response.json()
        validate(value, "RuleReview")
        self.assertEqual(value["structural"], "passed")
        self.assertEqual(value["semantic"], "pending")
        self.assertFalse(value["authorized_for_publication"])
        with TestClient(self.app) as other:
            self.login(other, "patch_other")
            self.assertEqual(other.get(f"/api/v1/patches/{patch_id}/rule-review").status_code, 404)


if __name__ == "__main__":
    unittest.main()
