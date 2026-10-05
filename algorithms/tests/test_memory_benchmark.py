"""Per-case behavioral audit fixture tests; no report artifacts are written."""

from __future__ import annotations

import unittest

from evaluation.run_memory_benchmark import POLICIES, evaluate_fixture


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


if __name__ == "__main__":
    unittest.main()
