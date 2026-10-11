import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("agent_acceptance", ROOT / "algorithms/evaluation/run_agent_acceptance.py")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class AgentAcceptanceTests(unittest.TestCase):
    def test_offline_mode_does_not_load_settings_or_call_network(self):
        from skillsmap.integrations.ai_provider import AIRuntime

        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(runner, "ROOT", Path(temporary)), \
                 patch("skillsmap.core.config.Settings.environment", side_effect=AssertionError("offline must not load settings")), \
                 patch.object(AIRuntime, "chat", side_effect=AssertionError("offline must not call chat")), \
                 patch.object(AIRuntime, "_post", side_effect=AssertionError("offline must not call HTTP")), \
                 patch.object(AIRuntime, "search", side_effect=AssertionError("offline must not search")):
                self.assertEqual(runner.main([]), 0)
            report_path = next((Path(temporary) / "artifacts/reports").glob("*/report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))

        self.assertEqual(report["maximum_model_chat_calls"], 0)
        self.assertEqual(report["actual_model_call_attempts"], 0)
        self.assertIsNone(report["provider"])
        self.assertIsNone(report["model"])
        self.assertEqual(report["search_calls"], 0)

    def test_live_quota_failure_stops_and_never_retries_or_switches_model(self):
        from skillsmap.core.config import Settings
        from skillsmap.core.errors import ApiFailure
        from skillsmap.integrations.ai_provider import AIRuntime

        settings = Settings("sqlite://", enable_mock=False, algorithm_adapter="member_b_live",
                            ai_enabled=True, ai_provider="workbuddy", workbuddy_api_key="synthetic")

        class FailingService:
            def __init__(self, selected_settings, _business):
                self.runtime = AIRuntime(selected_settings)

            def decide(self, _context):
                self.runtime.chat([{"role": "user", "content": "synthetic"}], json_mode=True)

        quota = ApiFailure("RATE_LIMITED", "safe", 429, stage="text", reason="quota")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings = replace(settings, ai_lock_path=str(root / 'synthetic-ai.lock'))
            with patch.object(runner, "ROOT", root), \
                 patch.object(Settings, "environment", return_value=settings), \
                 patch("skillsmap.services.bounded_agent_conversations.AgentService", FailingService), \
                 patch.object(AIRuntime, "_post", side_effect=quota) as send:
                self.assertEqual(runner.main(["--live"]), 1)
            report_path = next((root / "artifacts/reports").glob("*/report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))

        self.assertEqual(report["runtime_identity"], {"provider_id": "workbuddy", "model": "deepseek-v4.1-flash"})
        self.assertEqual(report["maximum_model_chat_calls"], 8)
        self.assertEqual(report["actual_model_call_attempts"], 1)
        self.assertEqual(report["actual_provider_http_requests"], 1)
        self.assertEqual(report["terminal_stop_reason"], "quota")
        self.assertEqual(report["model_success_count"], 0)
        self.assertEqual(report["model_failure_count"], 1)
        self.assertEqual(report["not_attempted_after_stop_count"], 3)
        self.assertEqual(send.call_count, 1)
        self.assertTrue(all(row.get("terminal_stop_reason") == "quota"
                            for row in report["rows"] if row.get("status") == "not_attempted_after_terminal_failure"))


if __name__ == "__main__":
    unittest.main()
