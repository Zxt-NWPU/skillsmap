"""Offline checks for the single WorkBuddy acceptance route and accounting."""
from copy import deepcopy
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import importlib.util

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "goal_quality_acceptance_identity", ROOT / "algorithms/evaluation/run_goal_quality_acceptance.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class SyntheticResponse:
    status = 200

    def __init__(self):
        self.body = json.dumps({
            "choices": [{"message": {"content": '{"suggestions": {}, "questions": []}'},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 5},
        }).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit=-1):
        return self.body


class GoalAcceptanceProviderIdentityTests(unittest.TestCase):
    def test_full_round_not_configured_preflight_records_selected_identity_without_calls(self):
        settings = runner.Settings("sqlite:///:memory:", ai_enabled=False,
            algorithm_adapter="member_b_live", ai_provider="workbuddy")
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with patch.object(runner, "_report_path", return_value=folder), \
                 patch.object(runner.Settings, "environment", return_value=settings), \
                 patch.object(runner.AIRuntime, "chat", side_effect=AssertionError("no model")), \
                 patch.object(runner.AIRuntime, "_post", side_effect=AssertionError("no network")):
                self.assertEqual(runner.run_full_rounds(), 2)
            report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "blocked_not_configured")
            self.assertEqual(report["provider"], "workbuddy")
            self.assertEqual(report["model"], "deepseek-v4.1-flash")
            self.assertEqual(report["calls"], [])

    def run_synthetic_request(self):
        with tempfile.TemporaryDirectory() as temporary:
            captured = []

            def transport(request, timeout):
                captured.append({
                    "endpoint": request.full_url,
                    "payload": json.loads(request.data.decode("utf-8")),
                    "timeout": timeout,
                })
                return SyntheticResponse()

            settings = runner.Settings(
                database_url="sqlite:///:memory:", ai_enabled=True,
                algorithm_adapter="member_b_live", ai_provider="workbuddy",
                workbuddy_api_key="synthetic-workbuddy-key",
                ai_lock_path=str(Path(temporary) / "synthetic.lock"))
            runtime = runner.AIRuntime(settings, opener=transport)
            content, usage = runtime.chat([{"role": "user", "content": "identity probe"}], json_mode=True)
            self.assertEqual(content, '{"suggestions": {}, "questions": []}')
            self.assertEqual(usage, {"input_tokens": 11, "output_tokens": 5})
            self.assertEqual(len(captured), 1, "synthetic transport must not retry")
            request = captured[0]
            report_identity = runner.runtime_identity(runtime)
            request_identity = runner.provider_request_identity(runtime, request["endpoint"], request["payload"])
            return report_identity, request_identity, request

    def test_workbuddy_request_and_report_use_deepseek_v41_identity(self):
        report, request_identity, request = self.run_synthetic_request()
        self.assertEqual(report["provider"], "workbuddy")
        self.assertEqual(report["model"], "deepseek-v4.1-flash")
        self.assertEqual(request["payload"]["model"], "deepseek-v4.1-flash")
        self.assertEqual(request_identity["provider"], "workbuddy")
        self.assertTrue(request_identity["identity_matches_runtime"])
        self.assertEqual(request["endpoint"], "http://127.0.0.1:8787/v1/chat/completions")

    def test_workbuddy_acceptance_rejects_native_identity_and_mismatched_search(self):
        for provider in ('glm','deepseek'):
            runtime=runner.AIRuntime(runner.Settings('sqlite:///:memory:',ai_provider=provider))
            with self.assertRaises(ValueError):runner.runtime_identity(runtime)
        for provider in ('tavily','deepseek'):
            with self.assertRaises(ValueError):runner.Settings('sqlite:///:memory:',ai_provider='workbuddy',search_provider=provider)

    def test_unexpected_model_or_endpoint_identity_is_detected(self):
        _report, _request_identity, request = self.run_synthetic_request()
        settings = runner.Settings("sqlite:///:memory:", ai_enabled=True,
            algorithm_adapter="member_b_live", ai_provider="workbuddy", workbuddy_api_key="synthetic")
        runtime = runner.AIRuntime(settings)
        payload = deepcopy(request["payload"])
        payload["model"] = "glm-4.5-air"
        identity = runner.provider_request_identity(runtime, request["endpoint"], payload)
        self.assertFalse(identity["identity_matches_runtime"])
        with self.assertRaises(runner.UnexpectedModelIdentityError):
            runner.assert_expected_request_identity(runtime, request["endpoint"], payload)
        bad_endpoint = "https://api.deepseek.com/chat/completions"
        self.assertFalse(runner.provider_request_identity(
            runtime, bad_endpoint, request["payload"])["identity_matches_runtime"])

    def test_failure_fallback_bad_identity_and_synthetic_transport_never_count_as_real(self):
        call = {"status": "transport_success", "transport_kind": "real_network",
                "provider": "workbuddy", "model": "deepseek-v4.1-flash",
                "expected_model": "deepseek-v4.1-flash",
                "actual_output_raw": '{"suggestions": {}, "questions": []}'}
        request = {"status": "http_response_received", "transport_kind": "real_network",
                   "provider": "workbuddy", "model": "deepseek-v4.1-flash",
                   "transport_started": True, "identity_matches_runtime": True}
        self.assertTrue(runner.real_model_output_valid_and_used([call], [request]))
        self.assertFalse(runner.real_model_output_valid_and_used([{**call, "status": "transport_failed"}], [request]))
        self.assertFalse(runner.real_model_output_valid_and_used(
            [call], [request], ["目标模型暂不可用；已保留规则结果。 "]))
        self.assertFalse(runner.real_model_output_valid_and_used(
            [{**call, "transport_kind": "synthetic_transport"}],
            [{**request, "transport_kind": "synthetic_transport"}]))
        self.assertFalse(runner.real_model_output_valid_and_used(
            [call], [{**request, "identity_matches_runtime": False}]))


if __name__ == "__main__":
    unittest.main()
