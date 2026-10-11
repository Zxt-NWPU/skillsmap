from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "algorithms"))
sys.path.insert(0, str(ROOT / "algorithms" / "src"))
sys.path.insert(0, str(ROOT / "algorithms" / "baselines"))

from evaluation.run_core_benchmark import (  # noqa: E402
    _run_expansion_comparison,
    _run_planning_integration,
    _run_planning_ranking_comparison,
    _run_resource_ranking,
    _read_reported_isolated_ablation,
)
from evaluation.run_memory_benchmark import run_capability_scope_experiment  # noqa: E402


class CoreMatchedBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = json.loads((ROOT / "data/fixtures/member-b-core-benchmark-v1.json").read_text(encoding="utf-8"))
        cls.config = json.loads((ROOT / "algorithms/configs/core-benchmark.json").read_text(encoding="utf-8"))

    def test_planning_ranking_shares_hard_filter_pool_and_all_three_budgets(self):
        integration = _run_planning_integration()
        result = _run_planning_ranking_comparison(self.inputs["planning_ranking_scenarios"], integration)

        self.assertEqual(6, result["scenario_count"])
        for case in result["cases"]:
            self.assertTrue(case["same_feasible_pool_for_all_methods"], case["scenario_id"])
            self.assertTrue(case["same_input_and_budget_for_all_methods"], case["scenario_id"])
            for method in case["methods"].values():
                self.assertEqual(case["candidate_action_ids"], method["candidate_action_ids"])
                self.assertEqual(case["budgets"], method["budget_selection"]["limits"])

    def test_expansion_ranking_changes_order_only_after_common_hard_projection(self):
        result = _run_expansion_comparison(
            self.inputs["planning_expansion"],
            self.config["comparison_budget"]["candidate_costs"],
        )
        comparison = result["same_constraint_ranking_comparison"]

        self.assertTrue(comparison["all_methods_received_same_candidate_pool"])
        self.assertTrue(comparison["all_methods_received_same_input_and_budget"])
        self.assertEqual(4, len(comparison["methods"]))
        self.assertTrue(all(item["elapsed_includes_shared_constraint_projection"] for item in comparison["methods"].values()))
        self.assertTrue(all(item["budget_selection"]["limits"] == result["budget"] for item in comparison["methods"].values()))

    def test_resource_match_baseline_and_ranker_use_same_available_candidate_pool(self):
        result = _run_resource_ranking(self.inputs["resource_ranking"])
        methods = result["methods"]
        current_ids = [item["resource"]["resource_id"] for item in methods["transparent_resource_ranker"]["items"]]
        baseline_ids = [item["resource"]["resource_id"] for item in methods["simple_explicit_mapping_scope_match"]["items"]]

        self.assertEqual(current_ids, result["same_eligible_candidate_ids"])
        self.assertEqual(set(current_ids), set(baseline_ids))
        self.assertEqual(len(current_ids), len(set(current_ids)))
        self.assertTrue(all(item["resource"]["verification_status"] != "unreachable"
            for method in methods.values() for item in method["items"]))
        unreachable_ids = {entry["resource_id"] for entry in methods["transparent_resource_ranker"]["rejected"]
            if "access_unreachable" in entry["issues"]}
        self.assertTrue(unreachable_ids)
        self.assertTrue(unreachable_ids.isdisjoint(current_ids))
        self.assertTrue(unreachable_ids.isdisjoint(baseline_ids))
        self.assertEqual(result["cost"]["network_calls"], 0)
        self.assertEqual("not_measured", result["cost"]["token_cost"]["status"])

    def test_core_adapter_promotes_only_a_complete_fresh_owner_ablation_report(self):
        scope_result = run_capability_scope_experiment()
        accepted = _read_reported_isolated_ablation(
            {"capability_scope_ablation": scope_result}, "capability_scope", owner="dialogue_2"
        )
        self.assertEqual("measured", accepted["status"])
        self.assertEqual(9, accepted["case_count"])
        self.assertEqual("measured", accepted["pipeline_status"])

        malformed = json.loads(json.dumps(scope_result))
        malformed["pipeline"]["all_same_graph_version"] = False
        rejected = _read_reported_isolated_ablation(
            {"capability_scope_ablation": malformed}, "capability_scope", owner="dialogue_2"
        )
        self.assertEqual("failed", rejected["status"])
        self.assertEqual("not_run", _read_reported_isolated_ablation({}, "capability_scope", owner="dialogue_2")["status"])

    def test_graph_comparison_probe_does_not_promote_an_unrun_ablation(self):
        probe_only = {"revision_methods": {"constrained_revision": {"erroneous_merge_rate": {"rate": 0.0}}}}
        self.assertEqual(
            "not_run",
            _read_reported_isolated_ablation(probe_only, "graph_identity_and_scope", owner="dialogue_1")["status"],
        )
        isolated = {"isolated_ablations": {"graph_identity_and_scope": {
            "status": "measured", "one_factor_change_only": True,
            "case_count": 4, "failed_case_count": 0,
        }}}
        accepted = _read_reported_isolated_ablation(isolated, "graph_identity_and_scope", owner="dialogue_1")
        self.assertEqual("measured", accepted["status"])

    def test_core_adapter_reads_graph_owners_paired_single_factor_schema(self):
        axis_factors = {
            "graph_identity_and_scope": "identity_scope_check",
            "graph_goal_boundary": "target_boundary_check",
            "graph_unrelated_change_penalty": "unrelated_change_penalty",
        }
        factors = {}
        for factor_id in axis_factors.values():
            factors[factor_id] = {
                "status": "measured_pass",
                "paired_case_count": 1,
                "failures": [],
                "case_results": [{
                    "factor_id": factor_id,
                    "input_sha256": "input-hash",
                    "candidate_pool_sha256": "pool-hash",
                    "same_input_and_candidate_pool_across_arms": True,
                    "budget_matched": True,
                    "arms": {
                        "all_checks_enabled": {
                            "external_model_requests": 0,
                            "search_requests": 0,
                            "actual_application_or_publication": False,
                        },
                        "one_factor_removed": {
                            "external_model_requests": 0,
                            "search_requests": 0,
                            "actual_application_or_publication": False,
                        },
                    },
                }],
            }
        report = {"single_factor_ablations": {
            "ablation_version": "graph-single-factor-isolated-v1",
            "status": "measured_pass",
            "source_kind": "hand_written_simulated",
            "dataset_sha256": "dataset-hash",
            "ranking_config_sha256": "config-hash",
            "factor_change_policy": "Each pair changes only the named filter.",
            "external_model_requests": 0,
            "search_requests": 0,
            "published_or_applied": False,
            "failures": [],
            "factors": factors,
        }}

        for axis_id in axis_factors:
            with self.subTest(axis_id=axis_id):
                measured = _read_reported_isolated_ablation(report, axis_id, owner="dialogue_1")
                self.assertEqual("measured", measured["status"])
                self.assertEqual(1, measured["case_count"])
                self.assertEqual(0, measured["failed_case_count"])
                self.assertTrue(measured["one_factor_change_only"])

        unsafe = json.loads(json.dumps(report))
        unsafe["single_factor_ablations"]["factors"]["identity_scope_check"]["case_results"][0]["budget_matched"] = False
        rejected = _read_reported_isolated_ablation(unsafe, "graph_identity_and_scope", owner="dialogue_1")
        self.assertEqual("failed", rejected["status"])


if __name__ == "__main__":
    unittest.main()
