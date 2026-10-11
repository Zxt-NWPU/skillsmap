"""Per-case behavioral audit fixture tests; no report artifacts are written."""

from __future__ import annotations

import unittest

from evaluation.run_memory_benchmark import POLICIES, evaluate_fixture, run_capability_scope_experiment


class MemoryBenchmarkFixtureTests(unittest.TestCase):
    def test_every_case_contains_real_inputs_and_all_policies_use_identical_input(self):
        result = evaluate_fixture()
        self.assertEqual(result["case_count"], 13)
        self.assertTrue(result["same_input_per_policy_verified"])
        for case in result["cases"]:
            self.assertTrue(case["raw_event_id_refs"])
            self.assertEqual(set(case["policies"]), set(POLICIES))
            signatures = {case["policies"][name]["input_signature"] for name in POLICIES}
            self.assertEqual(len(signatures), 1)
            for policy in case["policies"].values():
                self.assertEqual(policy["raw_event_id_refs"], case["raw_event_id_refs"])
                self.assertIn("current_targets", policy)
                self.assertIn("history", policy)
                self.assertIn("failure_reasons", policy)

    def test_scope_ledger_reuses_exact_event_once_and_keeps_correction_and_rollback_history(self):
        result = evaluate_fixture()
        cases = {case["case_id"]: case for case in result["cases"]}
        shared = cases["memory-cross-goal-narrow-transfer"]["policies"]["scope_evidence_ledger"]
        self.assertEqual(shared["history"]["event_history_rows"], 1)
        self.assertEqual(
            [target["event_refs"] for target in shared["current_targets"]],
            [["evt-form-labels"], ["evt-form-labels"], []],
        )
        correction = cases["memory-later-correction"]["policies"]["scope_evidence_ledger"]
        self.assertEqual(set(correction["history"]["retained_event_ids"]), {"event-old", "event-correction"})
        self.assertEqual(correction["history"]["superseded_event_ids"], ["event-old"])
        rollback = cases["memory-graph-rollback-preserves-evidence"]["policies"]["scope_evidence_ledger"]
        self.assertIn("evt-pre-rollback", rollback["history"]["retained_event_ids"])

    def test_benchmark_does_not_mark_synthetic_cases_as_predictive_evidence(self):
        result = evaluate_fixture()
        self.assertIn("not predictive accuracy", result["interpretation"])
        self.assertFalse(result["bkt"]["enabled"])

    def test_failure_protocol_splits_current_method_from_weak_baselines(self):
        result = evaluate_fixture()
        self.assertIn("summary", result)
        self.assertIn("cases", result)
        self.assertIn("policy_names", result)
        for case in result["cases"]:
            for policy in case["policies"].values():
                self.assertIn("failure_reasons", policy)
        self.assertEqual(result["report_version"], "member-b-memory-report-v2")
        self.assertEqual(result["current_method"], "scope_evidence_ledger")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["failures"], [])
        self.assertTrue(result["baseline_failures"])
        self.assertTrue(all(item["policy"] != "scope_evidence_ledger" for item in result["baseline_failures"]))

    def test_scope_ablation_runs_isolated_one_factor_axes_and_preserves_positive_controls(self):
        result = run_capability_scope_experiment()

        self.assertEqual("completed", result["status"])
        self.assertTrue(result["isolated_worker_process"])
        self.assertEqual(0, result["model_calls"])
        self.assertEqual(0, result["search_calls"])
        self.assertEqual(0, result["database_calls"])
        self.assertEqual(0, result["worker_retries"])
        self.assertEqual({"coverage", "depth", "context", "identity", "explicit_mapping"}, set(result["ablations"]))
        for axis, report in result["ablations"].items():
            self.assertEqual(report["case_count"], report["passed_case_count"], axis)
            self.assertEqual(0, report["failed_case_count"], axis)
            self.assertTrue(report["one_factor_change_only"], axis)
        coverage = {case["case_id"]: case for case in result["ablations"]["coverage"]["cases"]}
        self.assertEqual("unknown", coverage["coverage-local-evidence-to-complete-target"]["observed"]["baseline_target_state"])
        self.assertEqual("verified_independent", coverage["coverage-complete-evidence-to-local-target"]["observed"]["baseline_target_state"])
        pipeline = result["pipeline"]
        self.assertEqual("measured", pipeline["status"])
        self.assertGreaterEqual(pipeline["case_count"], 13)
        self.assertTrue(pipeline["all_same_graph_version"])
        self.assertTrue(pipeline["all_consumers_received_same_ledger_and_graph_object"])
        self.assertTrue(all(pipeline["lifecycle_requirements"].values()))
        self.assertEqual("measured_pass", pipeline["stale_version_case"]["status"])


if __name__ == "__main__":
    unittest.main()
