"""Real HTTP/transaction/explicit migrations; disposable SQLite, no model/network."""
import copy
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings
from skillsmap.services.goal_conversations import GoalConversationService

SPEC = dict(title="学习摄影", domain="摄影", purpose="制作作品集", current_level="零基础",
    boundary=dict(included_topics=["曝光与构图"], excluded_topics=["商业棚拍"], target_depth="application", notes="验收为完成三张作品"),
    explanation_preference="用例子说明")


class GoalConversationCases:
    def login(self, client):
        csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
        response = client.post("/api/v1/auth/register", json={"username": "draft_" + uuid.uuid4().hex[:18], "password": "Synthetic-password-2026"}, headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["csrf_token"]

    def write(self, path, body, key=None, client=None):
        client = client or self.client
        csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
        return client.post("/api/v1" + path, json=body, headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf, "Idempotency-Key": key or uuid.uuid4().hex})

    def start(self, spec=None):
        body = {"message": "想学摄影，不会拍摄", "draft_spec": spec or {}}
        r = self.write("/goal-conversations", body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_partial_goal_does_not_invent_facts_or_write_formal_goal(self):
        draft = self.start()
        self.assertEqual(draft["draft_spec"], {})
        self.assertEqual(draft["mode"], "rules")
        self.assertFalse(draft["turns"][-1]["clarification"]["ready_to_confirm"])
        self.assertLessEqual(len(draft["turns"][-1]["clarification"]["questions"]), 3)
        self.assertEqual(self.client.get("/api/v1/goals").json(), [])
        self.assertEqual(self.client.get("/api/v1/learner-events").json()["items"], [])

    def test_continue_refresh_and_confirm_idempotent_atomic(self):
        draft = self.start({"title": SPEC["title"]})
        path = "/goal-conversations/" + draft["conversation_id"]
        turn = {"base_conversation_version": 1, "message": "补充确认稿", "draft_spec": SPEC}
        response = self.write(path + "/turns", turn, "same-turn")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["conversation_version"], 2)
        self.assertEqual(self.write(path + "/turns", turn, "same-turn").json(), response.json())
        self.assertEqual(len(self.client.get("/api/v1" + path).json()["turns"]), 2)
        self.assertTrue(response.json()["turns"][-1]["clarification"]["ready_to_confirm"])
        self.assertEqual(self.client.get("/api/v1/goals").json(), [])
        confirm = {"base_conversation_version": 2, "spec": SPEC}
        goal = self.write(path + "/confirm", confirm, "same-confirm")
        self.assertEqual(goal.status_code, 200, goal.text)
        self.assertEqual(goal.json()["status"], "confirmed")
        self.assertEqual(goal.json()["graph_version"], 0)
        self.assertEqual(self.write(path + "/confirm", confirm, "same-confirm").json(), goal.json())
        self.assertEqual(len(self.client.get("/api/v1/goals").json()), 1)
        self.assertEqual(self.client.get("/api/v1/goal-conversations").json(), [])
        self.assertEqual(self.write(path + "/confirm", confirm).status_code, 409)

    def test_ownership_csrf_and_identity_spoofing(self):
        draft = self.start()
        path = "/goal-conversations/" + draft["conversation_id"]
        other = TestClient(self.app, client=(uuid.uuid4().hex, 50000))
        self.login(other)
        self.assertEqual(other.get("/api/v1/goal-conversations").json(), [])
        self.assertEqual(other.get("/api/v1" + path).status_code, 404)
        self.assertEqual(self.write(path + "/turns", dict(base_conversation_version=1, message="越权", draft_spec={}), client=other).status_code, 404)
        self.assertEqual(self.write(path + "/confirm", dict(base_conversation_version=1, spec=SPEC), client=other).status_code, 404)
        self.assertEqual(self.client.post("/api/v1/goal-conversations", json={"message": "bad", "draft_spec": {}}, headers={"Idempotency-Key": "csrf-missing"}).status_code, 403)
        self.assertEqual(self.write("/goal-conversations", dict(message="bad", draft_spec={}, owner_id="another-owner")).status_code, 422)
        other.close()

    def test_old_version_and_same_key_different_body(self):
        draft = self.start()
        path = "/goal-conversations/" + draft["conversation_id"]
        body = dict(base_conversation_version=1, message="补充", draft_spec={"current_level": "不会拍摄"})
        self.assertEqual(self.write(path + "/turns", body, "key").status_code, 200)
        self.assertEqual(self.write(path + "/turns", body).status_code, 409)
        self.assertEqual(self.write(path + "/turns", {**body, "message": "不同内容"}, "key").status_code, 409)
        self.assertEqual(len(self.client.get("/api/v1" + path).json()["turns"]), 2)

    def test_incomplete_confirmation_preserves_draft(self):
        draft = self.start()
        path = "/goal-conversations/" + draft["conversation_id"]
        spec = copy.deepcopy(SPEC)
        spec["boundary"]["target_depth"] = "unspecified"
        self.assertEqual(self.write(path + "/confirm", dict(base_conversation_version=1, spec=spec)).status_code, 422)
        self.assertEqual(self.client.get("/api/v1" + path).json(), draft)
        self.assertEqual(self.client.get("/api/v1/goals").json(), [])

    def test_clear_previously_supplied_field_remains_unknown(self):
        draft = self.start(SPEC)
        path = "/goal-conversations/" + draft["conversation_id"]
        response = self.write(path + "/turns", dict(base_conversation_version=1, message="我撤回之前对基础的说明", draft_spec={"current_level": ""}))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["draft_spec"]["current_level"], "")
        self.assertFalse(response.json()["turns"][-1]["clarification"]["ready_to_confirm"])

    def test_completed_retry_does_not_repeat_inference(self):
        body = dict(message="学摄影", draft_spec={})
        self.assertEqual(self.write("/goal-conversations", body, "request").status_code, 200)
        with patch.object(GoalConversationService, "clarify", side_effect=AssertionError("duplicate inference")):
            self.assertEqual(self.write("/goal-conversations", body, "request").status_code, 200)

    def test_concurrent_turns_one_winner_without_transaction_during_inference(self):
        draft = self.start()
        path = "/goal-conversations/" + draft["conversation_id"]
        barrier = Barrier(2)
        original = GoalConversationService.clarify
        def clarify(service, snapshot):
            barrier.wait(10)
            # Both calls reached inference: SQLite BEGIN IMMEDIATE is not held here.
            return original(service, snapshot)
        body = dict(base_conversation_version=1, message="继续交流", draft_spec={})
        with patch.object(GoalConversationService, "clarify", clarify), ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda i: self.write(path + "/turns", body, f"parallel-{i}"), range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [200, 409])
        self.assertEqual(len(self.client.get("/api/v1" + path).json()["turns"]), 2)

    def test_context_and_turn_limits_preserve_existing_draft(self):
        draft = self.start()
        path = "/goal-conversations/" + draft["conversation_id"]
        for i in range(19):
            r = self.write(path + "/turns", dict(base_conversation_version=i+1, message="继续", draft_spec={}))
            self.assertEqual(r.status_code, 200, r.text)
        r = self.write(path + "/turns", dict(base_conversation_version=20, message="继续", draft_spec={}))
        self.assertEqual(r.status_code, 422)
        self.assertEqual(len(self.client.get("/api/v1" + path).json()["turns"]), 20)

    def test_model_budget_and_failure_still_expose_rule_questions(self):
        from skillsmap_algorithms.graph_generation import provider as p
        class FailingProvider:
            def clarify(self, request):
                raise TimeoutError("synthetic provider timeout")
        service = GoalConversationService(Settings(self.url, run_worker=False, algorithm_adapter="member_b_model"))
        with patch.dict(os.environ, {p.ENV_TIMEOUT: "60", p.ENV_RETRIES: "3", p.ENV_BUDGET: "8"}), patch.object(p, "provider_from_environment", return_value=FailingProvider()) as factory:
            result = service.clarify({"message": "想学摄影，不会拍摄", "draft": {}})
        configured = factory.call_args.args[0]
        self.assertEqual(configured[p.ENV_TIMEOUT], "8")
        self.assertEqual(configured[p.ENV_RETRIES], "0")
        self.assertEqual(configured[p.ENV_BUDGET], "1")
        self.assertEqual(result["mode"], "model")
        self.assertFalse(result["clarification"]["ready_to_confirm"])
        self.assertTrue(result["clarification"]["warnings"])
        self.assertTrue(result["clarification"]["questions"])

    def test_live_clarification_is_single_bounded_text_call_without_search(self):
        from skillsmap.integrations.ai_provider import AIRuntime
        service = GoalConversationService(Settings(self.url, run_worker=False,
            algorithm_adapter="member_b_live", ai_enabled=True, glm_api_key="synthetic-glm", ai_timeout_seconds=60))
        captured = []
        def failing_chat(runtime, messages, **kwargs):
            captured.append((runtime.settings.ai_timeout_seconds, kwargs))
            raise TimeoutError("synthetic only")
        with patch.object(AIRuntime, "chat", failing_chat), patch.object(AIRuntime, "search", side_effect=AssertionError("Clarification must not search")):
            result = service.clarify({"message": "想学摄影", "draft": {}})
        self.assertEqual(captured, [(8, {"json_mode": True, "max_tokens": 6000})])
        self.assertEqual(result["mode"], "model")
        self.assertFalse(result["clarification"]["ready_to_confirm"])
        self.assertTrue(result["clarification"]["warnings"])
        self.assertTrue(result["clarification"]["questions"])

    def test_live_missing_config_is_explicit_and_does_not_call_or_save(self):
        from skillsmap.core.errors import ApiFailure
        from skillsmap.integrations.ai_provider import AIRuntime
        service = GoalConversationService(Settings(self.url, run_worker=False, algorithm_adapter="member_b_live"))
        with patch.object(AIRuntime, "chat", side_effect=AssertionError("disabled")), self.assertRaises(ApiFailure) as error:
            service.clarify({"message": "想学摄影", "draft": {}})
        self.assertEqual(error.exception.status, 503)
        self.assertEqual(self.client.get("/api/v1/goal-conversations").json(), [])


class GoalConversationTests(GoalConversationCases, unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.url = "sqlite:///" + (Path(self.temp.name) / "conversations.db").as_posix()
        with patch.dict(os.environ, {"SKILLSMAP_DATABASE_URL": self.url}):
            command.upgrade(Config(str(ROOT / "apps/api/alembic.ini")), "head")
        self.app = create_app(Settings(self.url, run_worker=False))
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.login(self.client)

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()


if __name__ == "__main__":
    unittest.main()
