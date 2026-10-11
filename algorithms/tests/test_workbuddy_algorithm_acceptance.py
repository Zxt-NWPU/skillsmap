import json
import http.client
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from algorithms.evaluation.run_workbuddy_algorithm_acceptance import (
    BudgetGateError,
    LiveBudget,
    aggregate_global_usage,
    allocate_remaining_budget,
    collect_prior_budget_usage,
    compare_graphs,
    graph_inventory,
    is_complete_real_candidate,
    offline_budget_plan,
    _revised_goal,
    strict_loopback_opener,
    MeteredProxy,
    terminal_workbuddy_failure_reason,
    load_resumable_graph_report,
    metered_runtime_post_scope,
)
from algorithms.evaluation import run_workbuddy_algorithm_acceptance as acceptance_runner


class WorkBuddyAcceptanceBudgetTests(unittest.TestCase):
    def make_budget(self, *, cap=60, source_cap=4, phase_caps=None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        report = Path(temporary.name) / "budget.json"
        return LiveBudget(
            report_path=report,
            model_cap=cap,
            source_cap=source_cap,
            phase_caps=phase_caps or {"goal_full_rounds": 2, "initial_graph_generation": 2},
        ), report

    def test_preflight_counts_frozen_turns_and_reserves_global_headroom(self):
        plan = offline_budget_plan(graph_attempts=6)
        self.assertEqual(plan["goal_turn_count"], 13)
        self.assertEqual(plan["maximum_model_attempts"], 55)
        self.assertEqual(plan["reserved_unallocated_model_attempts"], 5)
        self.assertEqual(plan["maximum_white_listed_body_download_attempts"], 4)
        self.assertEqual(plan["maximum_search_requests"], 0)
        self.assertEqual(plan["automatic_transport_retries"], 0)
        self.assertEqual(plan["maximum_concurrency"], 1)

    def test_single_case_continuation_reallocates_within_cumulative_global_cap(self):
        plan = offline_budget_plan(graph_attempts=6, goal_turn_cap=1)
        self.assertEqual(plan["goal_turn_count"], 13)
        self.assertEqual(plan["planned_goal_turn_count"], 1)
        self.assertEqual(plan["maximum_model_attempts"], 43)
        allocate_remaining_budget(plan, prior_model_attempts=13)
        self.assertEqual(plan["cumulative_task_model_attempt_ceiling"], 56)
        self.assertEqual(plan["model_attempt_phase_caps"], {
            "goal_full_rounds": 1, "initial_graph_generation": 18,
            "local_requirement_revisions": 12, "full_regeneration_controls": 12,
        })

    def test_selected_graph_only_continuation_has_bounded_remaining_stage_caps(self):
        plan = offline_budget_plan(graph_attempts=6, goal_turn_cap=0,
                                   graph_case_ids=("javascript-promise",))
        self.assertEqual(plan["graph_case_ids"], ["javascript-promise"])
        self.assertEqual(plan["planned_goal_turn_count"], 0)
        self.assertEqual(plan["maximum_model_attempts"], 14)
        allocate_remaining_budget(plan, prior_model_attempts=20)
        self.assertEqual(plan["cumulative_task_model_attempt_ceiling"], 34)

    def test_revision_only_resume_does_not_reallocate_initial_generation(self):
        plan = offline_budget_plan(graph_attempts=6, goal_turn_cap=0,
                                   graph_case_ids=("javascript-promise",), skip_initial_graph=True)
        self.assertEqual(plan["model_attempt_phase_caps"], {
            "goal_full_rounds": 0, "initial_graph_generation": 0,
            "local_requirement_revisions": 4, "full_regeneration_controls": 4,
        })
        self.assertEqual(plan["maximum_model_attempts"], 8)

    def test_revision_resume_accepts_only_saved_real_workbuddy_candidate(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            reports = workspace / "artifacts/reports/workbuddy-algorithm-run/extended-acceptance-run"
            reports.mkdir(parents=True)
            report_path = reports / "report.json"
            report_path.write_text(json.dumps({
                "provider": "workbuddy", "model": "deepseek-v4.1-flash", "live_enabled": True,
                "domain_cases": [{"case_id": "javascript-promise", "real_provider_success": True,
                    "review_status": "blocked", "generation_identity": {
                        "provider_id": "workbuddy", "model": "deepseek-v4.1-flash"},
                    "candidate": {"kind": "initial"}}],
            }), encoding="utf-8")
            (reports / "materials.json").write_text("[]", encoding="utf-8")
            (reports / "body-evidence.json").write_text("{}", encoding="utf-8")
            with patch.object(acceptance_runner, "ROOT", workspace):
                selected_path, case_ids = load_resumable_graph_report(report_path)
        self.assertEqual(selected_path, report_path.resolve())
        self.assertEqual(case_ids, ["javascript-promise"])

    def test_revision_runtime_post_is_wrapped_by_global_meter(self):
        from skillsmap.core.config import Settings
        from skillsmap.integrations.ai_provider import AIRuntime

        runtime = AIRuntime(Settings("sqlite://", ai_provider="workbuddy"))
        seen = []

        def wrapper(selected_runtime, endpoint, key, payload, **kwargs):
            seen.append((selected_runtime, endpoint, key, payload, kwargs))
            return {"ok": True}

        with metered_runtime_post_scope(wrapper):
            result = runtime._post("http://127.0.0.1:8787/v1/chat/completions", "synthetic",
                                  {"model": "deepseek-v4.1-flash"}, label="synthetic")
        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0][0], runtime)

    def test_graph_selection_rejects_unknown_or_duplicate_frozen_ids(self):
        for selected in (("other",), ("javascript-promise", "javascript-promise"), ()):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                offline_budget_plan(goal_turn_cap=0, graph_case_ids=selected)

    def test_model_opener_rejects_non_loopback_before_transport(self):
        class Request:
            full_url = "https://api.example.test/v1/chat/completions"

        with self.assertRaises(BudgetGateError):
            strict_loopback_opener(Request(), timeout=1)

    def test_plan_carries_prior_attempts_into_one_task_wide_cap(self):
        plan = offline_budget_plan(graph_attempts=6)
        allocate_remaining_budget(plan, prior_model_attempts=58)
        self.assertEqual(plan["maximum_model_attempts"], 2)
        self.assertEqual(plan["cumulative_task_model_attempt_ceiling"], 60)
        self.assertEqual(plan["model_attempt_phase_caps"]["goal_full_rounds"], 2)
        self.assertEqual(sum(plan["model_attempt_phase_caps"].values()), 2)

    def test_prior_run_ledgers_are_summed_for_task_wide_caps(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = root / "workbuddy-algorithm-one"
            second = root / "workbuddy-algorithm-two"
            first.mkdir(); second.mkdir()
            (first / "global-budget.json").write_text(json.dumps({
                "model_requests": [{"global_request_id": "model-001"}],
                "source_requests": [{"source_id": "py-lists"}],
            }), encoding="utf-8")
            (second / "global-budget.json").write_text(json.dumps({
                "model_requests": [{"global_request_id": "model-001"}],
                "source_requests": [],
            }), encoding="utf-8")
            prior = collect_prior_budget_usage(root)
        self.assertEqual(prior["prior_model_attempts"], 2)
        self.assertEqual(prior["prior_source_attempts"], 1)
        self.assertEqual(prior["prior_source_ids"], ["py-lists"])

    def test_source_attempt_from_prior_run_cannot_be_retried(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        budget = LiveBudget(report_path=Path(temporary.name) / "budget.json",
            model_cap=2, source_cap=3, phase_caps={"goal_full_rounds": 2},
            prior_source_attempts=1, prior_source_ids={"py-lists"})
        with self.assertRaises(BudgetGateError):
            budget.begin_source_request("py-lists", "https://docs.python.org/3/tutorial/datastructures.html")
        self.assertEqual(budget.source_requests, [])
        self.assertEqual(budget.blocked_actions[-1]["reason"], "source_already_attempted_in_prior_run")

    def test_source_download_does_not_clobber_model_phase(self):
        budget, _ = self.make_budget()
        budget.set_phase("initial_graph_generation", "python-containers")
        source_id = budget.begin_source_request(
            "py-lists", "https://docs.python.org/3/tutorial/datastructures.html"
        )
        self.assertEqual(source_id, "source-01")
        self.assertEqual(budget.phase, "initial_graph_generation")
        self.assertEqual(budget.source_requests[0]["model_phase_before_download"], "initial_graph_generation")

    def test_exhausted_global_budget_blocks_before_transport(self):
        budget, report = self.make_budget(cap=1, phase_caps={
            "goal_full_rounds": 1, "initial_graph_generation": 0,
        })
        budget.set_phase("goal_full_rounds")
        request_id = budget.begin_model_request(
            provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1",
            payload={"model": "deepseek-v4.1-flash", "api_key": "must-not-be-stored"},
        )
        budget.mark_local_started(request_id)
        budget.finish_model_request(request_id, status="response_received", elapsed_seconds=0.01)
        budget.set_phase("initial_graph_generation")
        with self.assertRaises(BudgetGateError):
            budget.begin_model_request(
                provider="workbuddy", model="deepseek-v4.1-flash",
                endpoint="http://127.0.0.1:8787/v1/chat/completions",
                base_url="http://127.0.0.1:8787/v1", payload={"model": "deepseek-v4.1-flash"},
            )
        saved = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(saved["actual_model_request_attempts"], 1)
        self.assertEqual(saved["actual_upstream_request_attempts"], 0)
        self.assertEqual(saved["blocked_actions"][-1]["reason"], "global_model_budget_exhausted")
        self.assertNotIn("must-not-be-stored", report.read_text(encoding="utf-8"))

    def test_unexpected_model_or_endpoint_is_recorded_and_never_sent(self):
        budget, report = self.make_budget()
        budget.set_phase("goal_full_rounds")
        with self.assertRaises(BudgetGateError):
            budget.begin_model_request(
                provider="deepseek", model="deepseek-v4.1-flash",
                endpoint="https://api.deepseek.com/v1/chat/completions",
                base_url="https://api.deepseek.com/v1", payload={},
            )
        saved = json.loads(report.read_text(encoding="utf-8"))
        row = saved["model_requests"][0]
        self.assertFalse(row["identity_matches_proxy_policy"])
        self.assertFalse(row["request_started"])
        self.assertFalse(row["transport_started"])
        self.assertEqual(row["local_proxy"]["status"], "blocked_identity")
        self.assertEqual(saved["actual_upstream_request_attempts"], 0)

    def test_request_body_model_mismatch_is_blocked_before_loopback(self):
        budget, report = self.make_budget()
        budget.set_phase("goal_full_rounds")
        with self.assertRaises(BudgetGateError):
            budget.begin_model_request(
                provider="workbuddy", model="deepseek-v4.1-flash",
                endpoint="http://127.0.0.1:8787/v1/chat/completions",
                base_url="http://127.0.0.1:8787/v1", payload={"model": "glm-4.5-air"},
            )
        saved = json.loads(report.read_text(encoding="utf-8"))
        row = saved["model_requests"][0]
        self.assertEqual(row["payload_model"], "glm-4.5-air")
        self.assertFalse(row["identity_matches_proxy_policy"])
        self.assertFalse(row["transport_started"])

    def test_source_download_cap_is_separate_and_hard(self):
        budget, report = self.make_budget(source_cap=1)
        budget.set_phase("initial_graph_generation")
        budget.begin_source_request("py-lists", "https://docs.python.org/3/tutorial/datastructures.html")
        with self.assertRaises(BudgetGateError):
            budget.begin_source_request("py-intro", "https://docs.python.org/3/tutorial/introduction.html")
        saved = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(saved["actual_source_download_attempts"], 1)
        self.assertEqual(saved["actual_model_request_attempts"], 0)

    def test_source_transport_is_counted_only_at_the_pinned_https_request(self):
        budget, report = self.make_budget(source_cap=1)
        budget.begin_source_request("py-lists", "https://docs.python.org/3/tutorial/datastructures.html")
        token = budget.begin_remote_request(
            host="docs.python.org", path="/3/tutorial/datastructures.html", method="GET"
        )
        budget.finish_remote_request(token, status="response_received", http_status=200, elapsed_seconds=0.02)
        saved = json.loads(report.read_text(encoding="utf-8"))
        self.assertTrue(saved["source_requests"][0]["transport_started"])
        self.assertTrue(saved["source_requests"][0]["upstream"]["transport_started"])
        self.assertEqual(saved["actual_source_download_attempts"], 1)

    def test_model_upstream_allows_only_workbuddy_chat_route(self):
        budget, report = self.make_budget()
        budget.set_phase("goal_full_rounds")
        request_id = budget.begin_model_request(
            provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1", payload={"model": "deepseek-v4.1-flash"},
        )
        token = budget.begin_remote_request(
            host="copilot.tencent.com", path="/v2/chat/completions", method="POST"
        )
        budget.finish_remote_request(token, status="response_received", http_status=200, elapsed_seconds=0.01)
        budget.finish_model_request(request_id, status="response_received", elapsed_seconds=0.02)
        saved = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(saved["actual_upstream_request_attempts"], 1)
        self.assertEqual(saved["upstream_requests"][0]["global_request_id"], request_id)

    def test_global_model_attempt_keeps_case_and_turn_context(self):
        budget, _ = self.make_budget(phase_caps={"goal_full_rounds": 1})
        budget.set_phase("goal_full_rounds")
        budget.set_case("frozen-case", 2)
        budget.begin_model_request(provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1", payload={"model":"deepseek-v4.1-flash"})
        self.assertEqual(budget.model_requests[0]["case_id"], "frozen-case")
        self.assertEqual(budget.model_requests[0]["turn_index"], 2)

    def test_metered_proxy_uses_injected_https_factory_without_global_class_patch(self):
        from skillsmap.integrations import workbuddy_proxy

        body = (b'data: {"choices":[{"delta":{"content":"synthetic-ok"}}]}\r\n\r\n'
                b'data: [DONE]\r\n\r\n')

        class SyntheticSocket:
            def sendall(self, _data):
                pass

            def settimeout(self, _value):
                pass

            def makefile(self, *_args, **_kwargs):
                head = b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n"
                return io.BytesIO(head + body)

            def close(self):
                pass

        budget, report = self.make_budget(phase_caps={"goal_full_rounds": 1})
        budget.set_phase("goal_full_rounds", "synthetic")
        request_id = budget.begin_model_request(
            provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1",
            payload={"model": "deepseek-v4.1-flash"},
        )
        meter = MeteredProxy(SimpleNamespace(ai_reasoning_timeout_seconds=1), budget)
        meter.module = workbuddy_proxy
        meter._patch_transport()
        try:
            with patch.object(http.client.HTTPSConnection, "connect",
                              lambda connection: setattr(connection, "sock", SyntheticSocket())), \
                    patch.object(workbuddy_proxy, "load_login", lambda _settings: {
                        "auth": {"accessToken": "synthetic-only"}, "account": {},
                    }), \
                    patch.object(workbuddy_proxy.time, "sleep", lambda _seconds: None):
                result = workbuddy_proxy.upstream_chat({
                    "model": "deepseek-v4.1-flash",
                    "messages": [{"role": "user", "content": "synthetic"}],
                }, meter.settings)
            budget.finish_model_request(request_id, status="response_received", elapsed_seconds=0.001,
                                        usage=result.get("usage"))
        finally:
            meter.stop()

        self.assertEqual(result["model"], "deepseek-v4.1-flash")
        self.assertEqual(result["choices"][0]["message"]["content"], "synthetic-ok")
        saved = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(saved["actual_upstream_request_attempts"], 1)
        self.assertEqual(saved["upstream_requests"][0]["status"], "response_received")

    def test_auth_quota_and_congestion_failures_stop_all_later_live_phases(self):
        class Failure(Exception):
            def __init__(self, *, reason=None, status=None, code=None):
                self.reason, self.status, self.code = reason, status, code

        cases = [
            (Failure(reason="auth"), "auth"),
            (Failure(reason="model_permission"), "model_permission"),
            (Failure(status=402), "quota"),
            (Failure(reason="busy"), "busy"),
            (Failure(status=429), "busy_or_quota"),
            (Failure(reason="invalid_output"), None),
        ]
        for error, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(terminal_workbuddy_failure_reason(error), expected)

    def test_single_network_failure_is_recorded_and_only_repeated_failure_stops(self):
        budget, _ = self.make_budget(cap=4, phase_caps={"goal_full_rounds": 4})
        budget.set_phase("goal_full_rounds")
        first = budget.begin_model_request(provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1", payload={"model":"deepseek-v4.1-flash"})
        budget.finish_model_request(first, status="transport_failed", elapsed_seconds=1,
                                    http_status=502, error=SimpleNamespace(code="JOB_FAILED", reason="network"))
        self.assertIsNone(budget.stop_reason)
        self.assertEqual(budget.consecutive_provider_network_failures, 1)
        second = budget.begin_model_request(provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1", payload={"model":"deepseek-v4.1-flash"})
        budget.finish_model_request(second, status="response_received", elapsed_seconds=1, http_status=200)
        self.assertEqual(budget.consecutive_provider_network_failures, 0)
        third = budget.begin_model_request(provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1", payload={"model":"deepseek-v4.1-flash"})
        budget.finish_model_request(third, status="transport_failed", elapsed_seconds=1,
                                    http_status=502, error=SimpleNamespace(code="JOB_FAILED", reason="network"))
        fourth = budget.begin_model_request(provider="workbuddy", model="deepseek-v4.1-flash",
            endpoint="http://127.0.0.1:8787/v1/chat/completions",
            base_url="http://127.0.0.1:8787/v1", payload={"model":"deepseek-v4.1-flash"})
        budget.finish_model_request(fourth, status="transport_failed", elapsed_seconds=1,
                                    http_status=502, error=SimpleNamespace(code="JOB_FAILED", reason="network"))
        self.assertEqual(budget.stop_reason, "persistent_provider_transport_failure")

    def test_token_totals_remain_unknown_when_any_provider_usage_is_missing(self):
        self.assertEqual(aggregate_global_usage([]), {
            "input_tokens": None, "output_tokens": None, "complete": False,
            "known_request_count": 0, "request_count": 0,
        })
        partial = aggregate_global_usage([
            {"input_tokens": 20, "output_tokens": 10},
            {"input_tokens": None, "output_tokens": None},
        ])
        self.assertIsNone(partial["input_tokens"])
        self.assertIsNone(partial["output_tokens"])
        self.assertFalse(partial["complete"])
        self.assertEqual(partial["known_request_count"], 1)


class WorkBuddyAcceptanceGraphAuditTests(unittest.TestCase):
    def test_revision_fixture_preserves_original_boundary_and_records_new_version(self):
        original = {"goal_version": 4, "spec": {"boundary": {
            "included_topics": ["列表遍历"], "excluded_topics": ["递归"]}}}
        revised, instruction = _revised_goal("python-containers", original)
        self.assertEqual(original["goal_version"], 4)
        self.assertEqual(original["spec"]["boundary"]["included_topics"], ["列表遍历"])
        self.assertEqual(revised["goal_version"], 5)
        self.assertEqual(revised["spec"]["boundary"]["included_topics"], ["列表遍历", "元组遍历"])
        self.assertEqual(revised["spec"]["boundary"]["excluded_topics"], ["递归"])
        self.assertIn("列表和字典", instruction)

    def test_graph_delta_is_structural_and_keeps_semantics_pending(self):
        before = {"nodes": [{"node_id": "n1", "name": "List"}], "edges": []}
        after = {"nodes": [{"node_id": "n1", "name": "List"},
                           {"node_id": "n2", "name": "Tuple"}],
                 "edges": [{"edge_id": "e1", "relation": "prerequisite"}]}
        delta = compare_graphs(before, after)
        inventory = graph_inventory(after, {"spec": {"boundary": {
            "included_topics": ["Tuple"], "excluded_topics": ["file IO"]}}})
        self.assertEqual(delta["nodes"]["added_ids"], ["n2"])
        self.assertEqual(delta["edges"]["added_ids"], ["e1"])
        self.assertIn("human", delta["review_boundary"])
        self.assertEqual(inventory["semantic_relation_review"], "pending_human_review")
        self.assertTrue(inventory["literal_scan_is_not_semantic_validation"])

    def test_candidate_needs_real_validated_transport_and_is_not_semantic_approval(self):
        class Provider:
            calls_used = 1
            last_error = None
            result_is_skeleton = False

        class Wrapped:
            last_failure = None

        candidate = {"validation": {"structural": "passed"}}
        request = [{"transport_started": True, "status": "response_received",
                    "identity_matches_runtime": True, "endpoint_matches_proxy": True}]
        self.assertTrue(is_complete_real_candidate(Provider(), Wrapped(), candidate, request))
        candidate["validation"]["semantic"] = "pending"
        self.assertEqual(candidate["validation"]["semantic"], "pending")
        Provider.result_is_skeleton = True
        self.assertFalse(is_complete_real_candidate(Provider(), Wrapped(), candidate, request))
        Provider.result_is_skeleton = False
        bad_request = [{**request[0], "status": "transport_failed"}]
        self.assertFalse(is_complete_real_candidate(Provider(), Wrapped(), candidate, bad_request))
        bad_request = [{**request[0], "endpoint_matches_proxy": False}]
        self.assertFalse(is_complete_real_candidate(Provider(), Wrapped(), candidate, bad_request))


if __name__ == "__main__":
    unittest.main()
