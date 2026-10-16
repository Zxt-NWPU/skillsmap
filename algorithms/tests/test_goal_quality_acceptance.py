"""The acceptance runner must not confuse state updates with public proposals."""
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("goal_quality_acceptance", ROOT / "algorithms/evaluation/run_goal_quality_acceptance.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class GoalQualityAcceptanceTests(unittest.TestCase):
    def cases(self):
        return json.loads(runner.FIXTURE.read_text(encoding="utf-8"))["frozen_model_cases"]

    def output(self, case):
        snapshot = runner.snapshot_for(case["messages"])
        output = runner.propose_goal_fields({"base_conversation_version": snapshot["base_version"],
            "draft_spec": snapshot["draft"], "field_state": snapshot["field_state"],
            "turns": (snapshot["old"] or {}).get("turns", []), "current_message": snapshot["current_message"]})
        return snapshot, output

    def test_domain_switch_uses_saved_state_updates_and_does_not_mutate_old_draft(self):
        case = next(c for c in self.cases() if "domain-change" in c["case_id"])
        snapshot, output = self.output(case)
        self.assertEqual(snapshot["draft"]["domain"], "网页开发")
        self.assertTrue(runner.mechanical_checks(case, output)["old_domain_fields_invalidated"])
        bad = deepcopy(output)
        bad["field_state_updates"]["spec.current_level"]["status"] = "explicit"
        self.assertFalse(runner.mechanical_checks(case, bad)["old_domain_fields_invalidated"])

    def test_unicode_offsets_fail_when_shifted_after_emoji(self):
        case = next(c for c in self.cases() if "emoji" in c["case_id"])
        _, output = self.output(case)
        self.assertTrue(runner.mechanical_checks(case, output)["source_offsets_resolve"])
        bad = deepcopy(output)
        evidence = bad["clarification"]["field_proposals"][0]["evidence"][0]
        evidence["start"] += 1
        self.assertFalse(runner.mechanical_checks(case, bad)["source_offsets_resolve"])

    def test_all_frozen_cases_check_mechanics_without_claiming_semantic_accuracy(self):
        for case in self.cases():
            with self.subTest(case=case["case_id"]):
                _, output = self.output(case)
                self.assertTrue(all(runner.mechanical_checks(case, output).values()))

    def test_full_round_call_ceiling_covers_every_frozen_message(self):
        cases = self.cases()
        self.assertEqual(runner.validate_full_round_plan(cases), sum(len(case["messages"]) for case in cases))
        self.assertEqual(runner.validate_full_round_plan(cases), 13)
        self.assertEqual(set(runner.SYNTHETIC_ADOPTION_PLAN), {case["case_id"] for case in cases})

    def test_single_frozen_case_continuation_keeps_original_case_and_call_cap(self):
        cases = self.cases()
        case_id = "live-chinese-emoji-and-repeated-quote"
        selected = runner.select_frozen_cases(cases, [case_id])
        self.assertEqual([row["case_id"] for row in selected], [case_id])
        self.assertEqual(runner.validate_full_round_plan(selected), 1)
        self.assertEqual(selected[0], next(row for row in cases if row["case_id"] == case_id))
        with self.assertRaises(ValueError):
            runner.select_frozen_cases(cases, ["unknown-case"])

    def test_synthetic_adoption_is_explicit_and_never_accepts_unlisted_paths(self):
        proposals = [
            {"field_path": "spec.title", "status": "suggested", "operation": "set", "value": "建议标题"},
            {"field_path": "spec.purpose", "status": "explicit", "operation": "set", "value": "用户用途"},
        ]
        original = deepcopy(proposals)
        no_action, no_log = runner.adoption_patch(proposals, [], {})
        self.assertEqual(no_action, {})
        self.assertEqual(no_log, [])
        chosen, log = runner.adoption_patch(proposals, ["spec.title", "spec.domain"], {})
        self.assertEqual(chosen, {"title": "建议标题"})
        self.assertEqual(log[0]["status"], "accepted_by_predeclared_script")
        self.assertEqual(log[0]["actor"], "synthetic_test_user")
        self.assertEqual(log[1]["reason"], "path_not_proposed_in_this_turn")
        self.assertEqual(proposals, original)

    def test_full_round_record_keeps_calls_adoption_and_failure_details(self):
        round_row = {"turn_index": 1}
        calls = [{"case_id": "case", "turn_index": 1, "status": "transport_failed",
                  "error_type": "TimeoutError", "input_tokens": None, "output_tokens": None}]
        requests = [{"case_id": "case", "turn_index": 1, "status": "http_request_failed",
                     "transport_started": True, "model": "deepseek-v4.1-flash"}]
        runner.attach_round_records(round_row, calls, requests)
        runner.record_synthetic_adoption(round_row, ["spec.title"], [
            {"field_path": "spec.title", "status": "not_applied", "reason": "turn_failed_before_adoption"}], {})
        self.assertEqual(round_row["actual_model_call_count_for_turn"], 1)
        self.assertEqual(round_row["actual_model_calls"][0]["error_type"], "TimeoutError")
        self.assertEqual(round_row["actual_provider_http_request_count_for_turn"], 1)
        self.assertEqual(round_row["actual_provider_request_attempt_count_for_turn"], 1)
        self.assertEqual(round_row["predeclared_synthetic_adoption_action"]["actions"][0]["reason"],
                         "turn_failed_before_adoption")
        self.assertFalse(round_row["predeclared_synthetic_adoption_action"]["automatic_model_adoption"])

    def test_budget_blocked_provider_row_is_not_counted_as_sent_request(self):
        round_row = {}
        runner.attach_round_records(round_row, [], [{"status": "budget_blocked_before_transport",
                                                     "transport_started": False}])
        self.assertEqual(round_row["provider_request_record_count_for_turn"], 1)
        self.assertEqual(round_row["actual_provider_request_attempt_count_for_turn"], 0)
        self.assertEqual(round_row["budget_blocked_provider_request_count_for_turn"], 1)

    def test_missing_token_usage_remains_unknown(self):
        self.assertEqual(runner.aggregate_token_usage([{"input_tokens": 12, "output_tokens": None}]),
                         {"input_tokens": None, "output_tokens": None, "complete": False})

    def test_isolated_migrations_use_explicit_temp_connection_not_runtime_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "isolated.sqlite"
            with patch.object(runner.Settings, "environment",
                              side_effect=AssertionError("migration must use injected temp database")):
                runner.upgrade_isolated_database("sqlite:///" + database.as_posix())
            connection = sqlite3.connect(database)
            try:
                tables = {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                connection.close()
        self.assertIn("users", tables)

    def test_offline_default_never_loads_settings_or_calls_provider(self):
        with tempfile.TemporaryDirectory() as temporary:
            report_folder = Path(temporary) / "offline-report"
            def report_path(_prefix):
                report_folder.mkdir()
                return report_folder
            with patch.object(runner, "_report_path", side_effect=report_path), \
                 patch.object(runner.Settings, "environment", side_effect=AssertionError("must not read environment")), \
                 patch.object(runner.AIRuntime, "chat", side_effect=AssertionError("must not call model")), \
                 patch.object(runner.AIRuntime, "_post", side_effect=AssertionError("must not send HTTP")), \
                 patch.object(runner.AIRuntime, "search", side_effect=AssertionError("must not search")):
                self.assertEqual(runner.run(), 0)
            report = json.loads((report_folder / "report.json").read_text(encoding="utf-8"))
            self.assertIsNone(report["provider"])
            self.assertIsNone(report["model"])
            self.assertEqual(report["actual_model_requests"], 0)
            self.assertEqual(report["real_model_success_count"], 0)
            self.assertEqual(report["token_totals"]["input_tokens"], None)

    def test_live_auth_or_quota_failure_stops_later_cases(self):
        from skillsmap.core.config import Settings
        from skillsmap.core.errors import ApiFailure
        from skillsmap.integrations.ai_provider import AIRuntime

        settings = Settings("sqlite://", enable_mock=False, algorithm_adapter="member_b_live",
                            ai_enabled=True, ai_provider="workbuddy", workbuddy_api_key="synthetic")
        with tempfile.TemporaryDirectory() as temporary:
            report_folder = Path(temporary) / "run"
            report_folder.mkdir()
            settings=replace(settings,ai_budget_path=str(Path(temporary)/'synthetic-budget.sqlite'))
            def report_path(_prefix):
                return report_folder

            class FailingService:
                def __init__(self, selected_settings):
                    self.runtime = AIRuntime(selected_settings)

                def clarify(self, _snapshot):
                    self.runtime.chat([{"role": "user", "content": "synthetic"}], json_mode=True)

            failure = ApiFailure("RATE_LIMITED", "safe", 429, stage="text", reason="quota")
            with patch.object(runner, "_report_path", side_effect=report_path), \
                 patch.object(runner.Settings, "environment", return_value=settings), \
                 patch.object(runner, "GoalConversationService", FailingService), \
                 patch.object(AIRuntime, "_post", side_effect=failure) as send:
                self.assertEqual(runner.run(live=True), 1)

            report = json.loads((report_folder / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(send.call_count, 1)
        self.assertEqual(report["terminal_stop_reason"], "quota")
        self.assertEqual(report["actual_model_call_attempts"], 1)
        self.assertEqual(report["actual_provider_request_attempts"], 1)
        self.assertEqual(report["real_model_success_count"], 0)
        self.assertEqual(report["model_failure_count"], 1)
        self.assertEqual(report["not_attempted_after_stop_count"], len(self.cases()) - 1)
        self.assertTrue(all(row.get("status") == "not_attempted_after_terminal_failure"
                            for row in report["rows"][1:]))
