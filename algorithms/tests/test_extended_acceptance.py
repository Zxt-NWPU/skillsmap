"""Offline guarantees for explicit WorkBuddy acceptance and its request cap."""
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import importlib.util
import json
import tempfile
from email.message import Message
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "extended_acceptance", ROOT / "algorithms/evaluation/run_extended_acceptance.py")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class ExtendedAcceptanceTests(unittest.TestCase):
    def test_request_option_callbacks_are_reported_without_breaking_json_persistence(self):
        def observe(_value):
            return None

        options = runner.report_request_options({
            "json_mode": True,
            "max_tokens": 16384,
            "reasoning_observer": observe,
            "headers": {"Authorization": "must-not-be-copied"},
            "runtime_object": object(),
        })
        encoded = json.dumps(options, ensure_ascii=False)
        self.assertEqual(options["json_mode"], True)
        self.assertEqual(options["max_tokens"], 16384)
        self.assertEqual(options["reasoning_observer"], {"kind": "callback", "name": "observe"})
        self.assertEqual(options["runtime_object"], {"kind": "omitted_non_json_option", "type": "object"})
        self.assertNotIn("Authorization", encoded)

    def test_selected_case_budget_counts_every_repair_slot(self):
        budget = runner.compute_call_budget(field_count=2, graph_count=1, graph_attempt_limit=6)
        self.assertEqual(budget["field_chat_attempts"], 2)
        self.assertEqual(budget["graph_chat_attempts"], 6)
        self.assertEqual(budget["maximum_model_chat_attempts"], 8)
        self.assertEqual(budget["maximum_model_http_requests"], 8)
        with self.assertRaises(runner.AcceptanceBudgetBlocked):
            runner.require_budget_slot(8, 8)

    def test_terminal_failures_stop_future_acceptance_io(self):
        from skillsmap.core.errors import ApiFailure
        from skillsmap.integrations.ai_provider import AIRequestCancelled

        self.assertEqual(runner.terminal_stop_reason(ApiFailure(
            "JOB_FAILED", "private", stage="text", reason="auth")), "auth")
        self.assertEqual(runner.terminal_stop_reason(ApiFailure(
            "RATE_LIMITED", "private", stage="text", reason="quota")), "quota")
        self.assertEqual(runner.terminal_stop_reason(AIRequestCancelled()), "cancelled")
        self.assertEqual(runner.terminal_stop_reason(
            runner.AcceptanceBudgetBlocked("private")), "budget_exhausted")

    def test_default_run_does_not_load_private_settings_or_touch_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            reports = Path(temporary) / "reports"
            with patch.object(runner, "REPORT_ROOT", reports), \
                 patch.object(runner.Settings, "environment", side_effect=AssertionError("must not load Settings")), \
                 patch.object(runner.AIRuntime, "chat", side_effect=AssertionError("must not call model")), \
                 patch.object(runner.AIRuntime, "_post", side_effect=AssertionError("must not issue HTTP")), \
                 patch.object(runner.AIRuntime, "search", side_effect=AssertionError("must not search")):
                code = runner.run(SimpleNamespace(live_fields=False, live_graphs=False,
                                                  sources=False, field_cases=None, graph_cases=None))
            report_path = next(reports.glob("*/report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(report["status"], "completed")
        self.assertIsNone(report["provider"])
        self.assertIsNone(report["model"])
        self.assertEqual(report["maximum_model_http_requests"], 0)
        self.assertEqual(report["actual_model_http_requests"], 0)
        self.assertEqual(report["search_calls"], 0)
        self.assertFalse(report["source_downloads_enabled"])

    def test_review_generation_identity_comes_from_provider_runtime(self):
        from skillsmap.core.config import Settings
        from skillsmap.integrations.ai_provider import AIRuntime, WorkBuddyGraphProvider

        runtime = AIRuntime(Settings("sqlite://", ai_provider="workbuddy"))
        self.assertEqual(runner.generation_identity(WorkBuddyGraphProvider(runtime)), {
            "provider_id": "workbuddy", "model": "deepseek-v4.1-flash"})

    def test_quota_failure_stops_remaining_model_cases_without_network(self):
        from skillsmap.core.config import Settings
        from skillsmap.core.errors import ApiFailure
        from skillsmap.integrations.ai_provider import AIRuntime

        settings = Settings("sqlite://", enable_mock=False, algorithm_adapter="member_b_live",
                            ai_enabled=True, ai_provider="workbuddy", workbuddy_api_key="synthetic")
        with tempfile.TemporaryDirectory() as temporary:
            report_root = Path(temporary) / "reports"
            settings=replace(settings,ai_budget_path=str(Path(temporary)/'synthetic-budget.sqlite'))

            class FailingService:
                def __init__(self, selected_settings):
                    self.runtime = AIRuntime(selected_settings)

                def clarify(self, _snapshot):
                    self.runtime.chat([{"role": "user", "content": "synthetic"}], json_mode=True)

            quota = ApiFailure("RATE_LIMITED", "safe", 429, stage="text", reason="quota")
            with patch.object(runner, "REPORT_ROOT", report_root), \
                 patch.object(runner.Settings, "environment", return_value=settings), \
                 patch("skillsmap.services.goal_conversations.GoalConversationService", FailingService), \
                 patch.object(AIRuntime, "_post", side_effect=quota) as send:
                code = runner.run(SimpleNamespace(live_fields=True, live_graphs=False, sources=False,
                    field_cases="negative,correction", graph_cases=None))
            report_path = next(report_root.glob("*/report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))

        self.assertEqual(code, 1)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(report["maximum_model_http_requests"], 2)
        self.assertEqual(report["actual_model_chat_attempts"], 1)
        self.assertEqual(report["actual_model_http_requests"], 1)
        self.assertEqual(report["abort_reason"], "quota")
        self.assertEqual(report["model_success_count"], 0)
        self.assertEqual(report["model_failure_count"], 1)
        self.assertEqual(report["rows"][-1]["status"], "not_attempted_after_terminal_failure")

    def test_four_pinned_sources_save_hashes_and_stable_body_locators(self):
        class FakeResponse:
            status = 200

            def __init__(self, url):
                self.url = url
                self.headers = Message()
                self.headers["Content-Type"] = "text/html; charset=utf-8"

            def geturl(self):
                return self.url

            def read(self, _limit):
                return b"<html><body><h1>Official guide</h1><p>Example body content.</p></body></html>"

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        class FakeOpener:
            def __init__(self):
                self.urls = []

            def open(self, request, timeout):
                self.urls.append((request.full_url, timeout))
                return FakeResponse(request.full_url)

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            report = {"source_http_requests": [], "budget_blocked_count": 0}
            opener = FakeOpener()
            materials, metadata = runner.snapshot_sources(folder, report, 4, opener=opener)
            evidence = json.loads((folder / "body-evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(len(opener.urls), 4)
        self.assertEqual([entry[1] for entry in opener.urls], [30] * 4)
        self.assertEqual(len(materials), 4)
        self.assertTrue(all(item["read_status"] == "full" for item in materials))
        self.assertTrue(all(item["body_text_sha256"] for item in metadata))
        self.assertTrue(all(snapshot["segments"] for snapshot in evidence["source_snapshots"]))
        self.assertEqual(report["source_http_requests"][-1]["status"], "response_received")

    def test_redirected_pinned_source_is_a_single_failed_attempt(self):
        class FakeResponse:
            status = 200
            headers = Message()

            def __init__(self, url):
                self.url = url

            def geturl(self):
                return self.url + "/redirected"

            def read(self, _limit):
                return b"<p>body</p>"

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        class FakeOpener:
            calls = 0

            def open(self, request, timeout):
                self.calls += 1
                return FakeResponse(request.full_url)

        with tempfile.TemporaryDirectory() as temporary:
            report = {"source_http_requests": [], "budget_blocked_count": 0}
            opener = FakeOpener()
            with self.assertRaisesRegex(ValueError, "redirected"):
                runner.snapshot_sources(Path(temporary), report, 4, opener=opener)
        self.assertEqual(opener.calls, 1)
        self.assertEqual(len(report["source_http_requests"]), 1)
        self.assertEqual(report["source_http_requests"][0]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
