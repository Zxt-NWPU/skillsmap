from __future__ import annotations

import json
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "algorithms"))
sys.path.insert(0, str(ROOT / "algorithms" / "src"))
sys.path.insert(0, str(ROOT / "algorithms" / "baselines"))

from evaluation.run_planning_benchmark import (  # noqa: E402
    ABLATION,
    CURRENT,
    GREEDY,
    evaluate_fixture,
    historical_six_case_diagnostic,
    validate_fixture,
)
from evaluation import run_planning_benchmark as planning_module


class PlanningBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(
            (ROOT / "data" / "fixtures" / "member-b-planning-ranking-v2.json").read_text(encoding="utf-8")
        )

    def test_v2_fixture_has_family_disjoint_splits_and_frozen_authored_labels(self):
        self.assertEqual([], validate_fixture(self.fixture))
        self.assertEqual("2.0.0", self.fixture["dataset_version"])
        self.assertEqual("author_simulated_expected_relevance", self.fixture["label_provenance"]["kind"])
        self.assertEqual(0, self.fixture["label_provenance"]["independent_expert_labels"])
        self.assertEqual(0, self.fixture["label_provenance"]["human_learning_outcomes"])
        families = {
            split: set(self.fixture["split_policy"][f"{split}_families"])
            for split in ("development", "validation", "holdout")
        }
        self.assertFalse(families["development"] & families["validation"])
        self.assertFalse(families["development"] & families["holdout"])
        self.assertFalse(families["validation"] & families["holdout"])
        self.assertEqual(7, len(self.fixture["scenarios"]))

    def test_route_selection_positive_cases_and_ranking_methods_are_exercised(self):
        result = evaluate_fixture(self.fixture)
        self.assertEqual("measured", result["run_status"], result["failures"])
        self.assertEqual(0, result["failure_count"])
        self.assertEqual(4, result["ranking_case_count"])
        self.assertEqual(2, result["route_case_count"])
        self.assertEqual(1, result["boundary_case_count"])
        self.assertEqual(0, result["cost"]["model_calls"])
        self.assertEqual(0, result["cost"]["search_calls"])
        self.assertEqual(0, result["cost"]["http_requests"])
        for case in result["cases"]:
            if case["case_role"] == "ranking":
                self.assertTrue(case["same_hard_filtered_candidate_pool_for_all_methods"], case["case_id"])
                self.assertTrue(case["same_input_and_budget_for_all_methods"], case["case_id"])
                for method_id in (CURRENT, GREEDY, ABLATION):
                    row = case["methods"][method_id]
                    self.assertEqual(case["input_sha256"], row["comparison_input_sha256"])
                    self.assertEqual(case["candidate_pool_sha256"], row["candidate_pool_sha256"])
                    self.assertEqual(case["input_snapshot"]["budgets"], row["budgets"])
                    self.assertTrue(row["budget_selection"]["compliant"])
        route = next(case for case in result["cases"] if case["case_id"] == "any-route-aggregate-budget")
        self.assertEqual(["route-b"], route["actual_feasible_frontier_node_ids"])
        self.assertEqual(route["expected_feasible_frontier_node_ids"], route["actual_feasible_frontier_node_ids"])
        positive = next(case for case in result["cases"] if case["case_id"] == "normal-prerequisite-with-short-check")
        self.assertTrue(any(row["selected_action_ids"] for row in positive["methods"].values()))
        self.assertEqual(4, result["paired_comparisons"]["transparent_vs_same_constraint_greedy"]["action_target_coverage"]["paired_case_denominator"])

    def test_old_six_case_tie_is_reported_as_historical_not_fresh(self):
        # A fresh clone intentionally excludes private raw run reports.
        # Exercise the parser against an explicit synthetic stored-history
        # fixture and separately test absent history instead of depending on
        # this workstation's artifacts.
        scenarios = ['actual-diagnostic-normal', 'goal-boundary-exclusion', 'insufficient-three-budget',
                     'independently-verified-capability', 'declined-diagnostic-fallback', 'high-risk-evidence-insufficient']
        stored = {'planning_same_constraints_ranking_comparison': {'cases': [dict(
            scenario_id=name, labels={'relevant_target_node_ids': ['foundation']},
            planner_projection_output={'actions': [dict(action_id='check-a', kind='check', target_node_id='foundation')]},
            methods={method: dict(selected_action_ids=['check-a']) for method in (CURRENT, GREEDY)}) for name in scenarios]}}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / 'synthetic-history.json'
            with patch.object(planning_module, 'REPO_ROOT', root):
                self.assertEqual(historical_six_case_diagnostic(path)['status'], 'not_run')
                path.write_text(json.dumps(stored), encoding='utf-8')
                diagnostic = historical_six_case_diagnostic(path)
        self.assertEqual("historical_case_diagnostic", diagnostic["status"])
        self.assertFalse(diagnostic["freshly_rerun"])
        self.assertEqual(6, diagnostic["case_count"])
        first = diagnostic["cases"][0]
        self.assertIn("methods", first)
        self.assertIn("cause_and_proxy_alignment", first)
        self.assertIn("selected_learning_node_ids", first["methods"][CURRENT])
        self.assertIn("missed_relevant_target_ids_by_learning_only", first["methods"][GREEDY])


if __name__ == "__main__":
    unittest.main()
