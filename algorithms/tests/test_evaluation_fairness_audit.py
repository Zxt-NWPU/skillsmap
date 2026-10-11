from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms"))

from evaluation.fairness_audit import audit_extended_acceptance_report  # noqa: E402


class FairnessAuditTests(unittest.TestCase):
    def test_pairs_cached_methods_but_keeps_authored_invariants_out_of_ground_truth(self) -> None:
        report = {
            "model": "glm-4.5-air",
            "search_calls": 0,
            "label_origin": "repository-authored state invariants; domain labels pending independent human review",
            "actual_model_call_attempts": 1,
            "calls": [{"status": "success", "input_tokens": 20, "output_tokens": 10, "elapsed_seconds": 0.2}],
            "token_totals": {"input_tokens": 20, "output_tokens": 10},
            "metrics": {
                "rules_full_history": {"passed": 1, "total": 1},
                "rules_last_turn_only": {"passed": 0, "total": 1},
                "bounded_glm_full_history": {"passed": 1, "total": 1},
            },
            "rows": [
                {"case_id": "turn-family-a", "method": "rules_full_history", "checks": {"ok": True}},
                {"case_id": "turn-family-a", "method": "rules_last_turn_only", "checks": {"ok": False}},
                {"case_id": "turn-family-a", "method": "bounded_glm_full_history", "input": {"turns": []}, "checks": {"ok": True, "real_provider_succeeded": True}},
            ],
            "domain_cases": [{
                "case_id": "graph-a",
                "candidate": {"operations": [], "validation": {"structural": "passed", "semantic": "pending"}},
                "review_package": {"decision_template": [{"claim_id": "c1", "decision": None}, {"claim_id": "c2", "decision": None}]},
                "domain_quality": "pending_human_annotation",
            }],
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            audited = audit_extended_acceptance_report(path)

        self.assertEqual("historical_evidence_audited", audited["status"])
        self.assertEqual("historical_cache_only", audited["audit_kind"])
        self.assertFalse(audited["freshly_rerun"])
        goal = audited["goal_understanding"]
        self.assertTrue(goal["same_case_ids_across_methods"])
        self.assertFalse(goal["model_output_is_ground_truth"])
        self.assertEqual(0, goal["human_expert_label_count"])
        self.assertFalse(goal["input_and_budget_fairness"]["per_method_inputs_persisted"])
        self.assertFalse(goal["model_cost"]["per_turn_cost_attributed"])
        model_method = goal["methods"]["bounded_glm_full_history"]
        self.assertEqual(1, model_method["provider_success_rows"])
        self.assertEqual(0, model_method["provider_failure_or_fallback_rows"])
        self.assertTrue(model_method["reported_aggregate_has_only_provider_success_outputs"])
        graph = audited["graph_candidate_review"]
        self.assertEqual((1, 1), (graph["structural_validation"]["numerator"], graph["structural_validation"]["denominator"]))
        self.assertEqual("not_run", graph["body_claim_review"]["status"])
        self.assertEqual(0, graph["body_claim_review"]["submitted_decisions"])
        self.assertEqual(2, graph["body_claim_review"]["claim_decision_slots"])

    def test_missing_or_invalid_cached_report_is_never_reported_as_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "absent.json"
            self.assertEqual("not_run", audit_extended_acceptance_report(path)["status"])
            path.write_text("{bad", encoding="utf-8")
            self.assertEqual("invalid_report", audit_extended_acceptance_report(path)["status"])

    def test_unpaired_methods_are_flagged(self) -> None:
        report = {
            "metrics": {},
            "rows": [
                {"case_id": "a", "method": "rules_full_history"},
                {"case_id": "b", "method": "rules_last_turn_only"},
                {"case_id": "a", "method": "bounded_glm_full_history"},
            ],
            "domain_cases": [],
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            audited = audit_extended_acceptance_report(path)
        self.assertEqual("invalid_report", audited["status"])
        self.assertFalse(audited["goal_understanding"]["same_case_ids_across_methods"])

    def test_timeout_fallback_skeleton_is_not_counted_as_model_generation_success(self) -> None:
        report = {
            "metrics": {"bounded_glm_full_history": {"passed": 1, "total": 1}},
            "rows": [
                {"case_id": "a", "method": "rules_full_history"},
                {"case_id": "a", "method": "rules_last_turn_only"},
                {
                    "case_id": "a",
                    "method": "bounded_glm_full_history",
                    "checks": {"real_provider_succeeded": False},
                    "output": {"mode": "safe_fallback_skeleton"},
                },
            ],
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            audited = audit_extended_acceptance_report(path)

        model_method = audited["goal_understanding"]["methods"]["bounded_glm_full_history"]
        self.assertEqual(0, model_method["provider_success_rows"])
        self.assertEqual(1, model_method["provider_failure_or_fallback_rows"])
        self.assertFalse(model_method["reported_aggregate_has_only_provider_success_outputs"])
        self.assertEqual(
            "fallback_or_failed_rows_are_not_model_generation_success",
            model_method["provider_success_interpretation"],
        )


if __name__ == "__main__":
    unittest.main()
