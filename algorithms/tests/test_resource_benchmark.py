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

from evaluation.run_resource_benchmark import (  # noqa: E402
    ABLATION_NAME,
    BASELINE_NAME,
    DIFFICULTY_ABLATION_NAME,
    RANKER_NAME,
    evaluate_fixture,
    _historical_frozen_reference,
    resource_metrics,
    validate_fixture,
)
from evaluation import run_resource_benchmark as resource_module


class ResourceBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(
            (ROOT / "data" / "fixtures" / "member-b-resource-ranking-v2.json").read_text(encoding="utf-8")
        )

    def test_fixture_uses_family_disjoint_splits_and_author_simulated_labels(self):
        self.assertEqual([], validate_fixture(self.fixture))
        cases = self.fixture["cases"]
        self.assertGreaterEqual(sum(item["split"] == "development" for item in cases), 3)
        self.assertGreaterEqual(sum(item["split"] == "validation" for item in cases), 2)
        self.assertGreaterEqual(sum(item["split"] == "holdout" for item in cases), 3)
        provenance = self.fixture["label_provenance"]
        self.assertEqual("author_simulated_expected_relevance", provenance["kind"])
        self.assertEqual(0, provenance["independent_expert_labels"])
        self.assertEqual(0, provenance["human_learning_outcomes"])

    def test_each_method_receives_the_same_production_admitted_candidate_pool(self):
        result = evaluate_fixture(self.fixture, ("development", "validation"))
        self.assertEqual(0, result["failure_count"])
        self.assertEqual(5, len(result["cases"]))
        for case in result["cases"]:
            self.assertTrue(case["same_candidate_pool_for_all_methods"], case["case_id"])
            expected_ids = set(case["eligible_candidate_ids"])
            for method in (RANKER_NAME, BASELINE_NAME, ABLATION_NAME):
                actual_ids = {item["resource"]["resource_id"] for item in case["methods"][method]["items"]}
                self.assertEqual(expected_ids, actual_ids, case["case_id"])
                self.assertEqual(case["input_sha256"], case["methods"][method]["input_sha256"])
                self.assertEqual(case["common_candidate_pool_sha256"], case["methods"][method]["candidate_pool_sha256"])

    def test_ablation_changes_only_coverage_weight_and_can_change_order(self):
        result = evaluate_fixture(self.fixture, ("development", "validation"))
        observed_order_change = False
        for case in result["cases"]:
            current = case["methods"][RANKER_NAME]
            ablated = case["methods"][ABLATION_NAME]
            self.assertEqual(current["rejected"], ablated["rejected"])
            self.assertEqual("scope_coverage_weight", ablated["intervention"]["factor"])
            self.assertEqual(current["method_version"], ablated["method_version"])
            current_ids = [item["resource"]["resource_id"] for item in current["items"]]
            ablated_ids = [item["resource"]["resource_id"] for item in ablated["items"]]
            observed_order_change = observed_order_change or current_ids != ablated_ids
            self.assertEqual(current["input_sha256"], ablated["input_sha256"])
            self.assertEqual(current["candidate_pool_sha256"], ablated["candidate_pool_sha256"])
        self.assertTrue(observed_order_change)

    def test_metric_helper_separates_raw_and_eligible_denominators(self):
        ranked = [{"resource": {"resource_id": "admitted-relevant"}}]
        labels = {
            "rejected-relevant": {"grade": 3, "reason": "synthetic inaccessible label"},
            "admitted-relevant": {"grade": 2, "reason": "synthetic accessible label"},
        }
        metrics = resource_metrics(ranked, labels, {"admitted-relevant"}, top_k=5)
        self.assertEqual(2, metrics["raw_positive_label_denominator"])
        self.assertEqual(1, metrics["eligible_positive_label_denominator"])
        self.assertEqual(0.5, metrics["raw_candidate"]["recall_at_k"]["value"])
        self.assertEqual(1.0, metrics["eligible_pool"]["recall_at_k"]["value"])
        self.assertAlmostEqual(0.33735197, metrics["raw_candidate"]["ndcg_at_k"]["value"])
        self.assertEqual(1.0, metrics["eligible_pool"]["ndcg_at_k"]["value"])
        empty = resource_metrics([], {}, set(), top_k=5)
        self.assertEqual("not_applicable", empty["raw_candidate"]["precision_at_k"]["status"])
        self.assertEqual("not_applicable", empty["raw_candidate"]["recall_at_k"]["status"])
        self.assertEqual("not_applicable", empty["raw_candidate"]["ndcg_at_k"]["status"])

    def test_cost_and_quality_limits_are_explicit(self):
        result = evaluate_fixture(self.fixture, ("development", "validation"))
        self.assertEqual(len(result["cases"]), result["cutoff_diagnostic"]["eligible_pool_fully_selected_cases"])
        self.assertEqual(0, result["cutoff_diagnostic"]["ranking_order_can_change_precision_or_recall_cases"])
        self.assertEqual(0, result["cost"]["model_calls"])
        self.assertEqual(0, result["cost"]["search_calls"])
        self.assertEqual(0, result["cost"]["http_requests"])
        self.assertEqual("not_measured", result["cost"]["token_cost"]["status"])
        self.assertEqual("not_measured", result["cost"]["monetary_cost"]["status"])
        self.assertEqual(0, result["label_status"]["independent_expert_labels"])
        self.assertEqual(0, result["label_status"]["human_learning_outcomes"])

    def test_split_filter_runs_only_requested_development_cases(self):
        result = evaluate_fixture(self.fixture, ("development",))
        self.assertEqual(["development"], result["selected_splits"])
        self.assertTrue(all(case["split"] == "development" for case in result["cases"]))
        self.assertNotIn("peer_experiment_results", result)
        self.assertEqual(0, result["failure_count"])

    def test_prior_frozen_core_loss_is_retained_as_historical_not_current_evidence(self):
        stored = {'resource_ranking': {'methods': {
            RANKER_NAME: {'method_version': 'resource-ranking-transparent-match-0.2.0',
                          'metrics': {'ndcg_at_k': {'value': 0.7754252658}}},
            BASELINE_NAME: {'metrics': {'ndcg_at_k': {'value': 0.8238126308}}}}}}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / 'synthetic-history.json'
            with patch.object(resource_module, 'REPO_ROOT', root), patch.object(resource_module, 'HISTORICAL_CORE_REPORT_PATH', path):
                self.assertEqual(_historical_frozen_reference()['status'], 'not_run')
                path.write_text(json.dumps(stored), encoding='utf-8')
                reference = _historical_frozen_reference()
        self.assertEqual("historical_reference_not_rerun", reference["status"])
        self.assertEqual("resource-ranking-transparent-match-0.2.0", reference["method_versions"][RANKER_NAME])
        current = reference["ndcg_at_k"][RANKER_NAME]["value"]
        baseline = reference["ndcg_at_k"][BASELINE_NAME]["value"]
        self.assertAlmostEqual(0.7754252658, current)
        self.assertAlmostEqual(0.8238126308, baseline)
        self.assertGreater(baseline, current)

    def test_v3_families_are_disjoint_and_ranking_pool_exceeds_frozen_top_k(self):
        fixture = json.loads(
            (ROOT / "data" / "fixtures" / "member-b-resource-ranking-v3.json").read_text(encoding="utf-8")
        )
        self.assertEqual([], validate_fixture(fixture))
        self.assertEqual("3.0.0", fixture["dataset_version"])
        self.assertEqual("author_simulated_expected_relevance", fixture["label_provenance"]["kind"])
        self.assertEqual(0, fixture["label_provenance"]["independent_expert_labels"])
        self.assertEqual(0, fixture["label_provenance"]["human_learning_outcomes"])
        ranking_cases = [case for case in fixture["cases"] if case.get("case_role", "ranking") == "ranking"]
        self.assertEqual(6, len(ranking_cases))
        self.assertTrue(all(case["top_k"] == 5 for case in ranking_cases))
        self.assertTrue(all(len({item["resource"]["resource_id"] for item in case["resources"]}) > case["top_k"] for case in ranking_cases))
        self.assertEqual(2, sum(case.get("case_role") == "boundary" for case in fixture["cases"]))

    def test_v3_methods_share_admitted_pool_and_report_denominators_without_scoring_boundaries(self):
        fixture = json.loads(
            (ROOT / "data" / "fixtures" / "member-b-resource-ranking-v3.json").read_text(encoding="utf-8")
        )
        result = evaluate_fixture(fixture)
        self.assertEqual(0, result["failure_count"])
        self.assertEqual(6, result["cutoff_diagnostic"]["ranking_case_denominator"])
        self.assertEqual(6, result["cutoff_diagnostic"]["ranking_order_can_change_precision_or_recall_cases"])
        self.assertEqual(2, result["cutoff_diagnostic"]["boundary_case_count"])
        self.assertEqual(6, result["paired_comparisons"]["transparent_vs_simple_baseline"]["eligible_pool"]["ndcg_at_k"]["paired_case_denominator"])
        methods = (RANKER_NAME, BASELINE_NAME, ABLATION_NAME, DIFFICULTY_ABLATION_NAME)
        for case in result["cases"]:
            self.assertTrue(case["same_candidate_pool_for_all_methods"], case["case_id"])
            if case["case_role"] == "ranking":
                self.assertGreater(case["eligible_candidate_count"], 5, case["case_id"])
            for method in methods:
                output = case["methods"][method]
                self.assertEqual(case["input_sha256"], output["input_sha256"])
                self.assertEqual(case["common_candidate_pool_sha256"], output["candidate_pool_sha256"])
                self.assertEqual(set(case["eligible_candidate_ids"]), {item["resource"]["resource_id"] for item in output["items"]})
                for view in ("raw_candidate", "eligible_pool"):
                    for metric in ("precision_at_k", "recall_at_k", "ndcg_at_k"):
                        value = case["metrics"][method][view][metric]
                        self.assertIn(value["status"], {"measured", "not_applicable"})
                        self.assertIn("numerator", value)
                        self.assertIn("denominator", value)
            if case["case_role"] == "boundary":
                for method in methods:
                    self.assertEqual("not_applicable", case["metrics"][method]["eligible_pool"]["ndcg_at_k"]["status"])
        self.assertEqual(0, result["cost"]["model_calls"])
        self.assertEqual(0, result["cost"]["search_calls"])
        self.assertEqual(0, result["cost"]["http_requests"])

    def test_v4_has_diverse_family_disjoint_cases_with_more_than_top_k_admitted_resources(self):
        fixture = json.loads(
            (ROOT / "data" / "fixtures" / "member-b-resource-ranking-v4.json").read_text(encoding="utf-8")
        )
        self.assertEqual([], validate_fixture(fixture))
        self.assertEqual("4.0.0", fixture["dataset_version"])
        self.assertEqual("frozen_before_first_v4_result", fixture["status"])
        self.assertEqual(6, sum(case["case_role"] == "ranking" for case in fixture["cases"]))
        self.assertEqual(2, sum(case["case_role"] == "boundary" for case in fixture["cases"]))
        ranking_cases = [case for case in fixture["cases"] if case["case_role"] == "ranking"]
        self.assertEqual(6, len({tuple(case["feature_coverage"]) for case in ranking_cases}))
        self.assertEqual(6, len({tuple(sorted(item["grade"] for item in case["relevance"].values())) for case in ranking_cases}))
        family_splits = {}
        for case in fixture["cases"]:
            family = case["case_family"]
            previous = family_splits.setdefault(family, case["split"])
            self.assertEqual(previous, case["split"], family)
            for candidate in case["resources"]:
                self.assertIn(".example.invalid/", candidate["resource"]["url"])
        self.assertTrue(all(len({item["resource"]["resource_id"] for item in case["resources"]}) > case["top_k"] for case in fixture["cases"] if case["case_role"] == "ranking"))
        features = {feature for case in fixture["cases"] for feature in case.get("feature_coverage", [])}
        self.assertTrue({"explicit_node_mapping", "title_only_collision", "partial_and_full_scope", "foundation_evidence", "difficulty_preference", "unknown_difficulty", "duplicate_and_unavailable"}.issubset(features))

    def test_v4_runs_pairwise_with_common_filtered_pool_and_separate_empty_boundaries(self):
        fixture = json.loads(
            (ROOT / "data" / "fixtures" / "member-b-resource-ranking-v4.json").read_text(encoding="utf-8")
        )
        result = evaluate_fixture(fixture)
        self.assertEqual("measured", result["run_status"])
        self.assertEqual(0, result["failure_count"])
        self.assertEqual(6, result["cutoff_diagnostic"]["ranking_case_denominator"])
        self.assertEqual(6, result["cutoff_diagnostic"]["ranking_order_can_change_precision_or_recall_cases"])
        self.assertEqual(2, result["cutoff_diagnostic"]["boundary_case_count"])
        self.assertEqual(6, result["paired_comparisons"]["transparent_vs_simple_baseline"]["eligible_pool"]["ndcg_at_k"]["paired_case_denominator"])
        methods = (RANKER_NAME, BASELINE_NAME, ABLATION_NAME, DIFFICULTY_ABLATION_NAME)
        for case in result["cases"]:
            self.assertTrue(case["same_candidate_pool_for_all_methods"], case["case_id"])
            if case["case_role"] == "ranking":
                self.assertGreater(case["eligible_candidate_count"], case["input_snapshot"]["top_k"], case["case_id"])
            for method in methods:
                self.assertEqual(case["input_sha256"], case["methods"][method]["input_sha256"])
                self.assertEqual(case["common_candidate_pool_sha256"], case["methods"][method]["candidate_pool_sha256"])
                for metric_view in case["metrics"][method].values():
                    if not isinstance(metric_view, dict):
                        continue
                    for metric in metric_view.values():
                        if isinstance(metric, dict) and "denominator" in metric:
                            self.assertGreaterEqual(metric["denominator"], 0)
            if case["case_role"] == "boundary":
                self.assertEqual(0, case["eligible_candidate_count"])
                self.assertEqual("not_applicable", case["metrics"][RANKER_NAME]["eligible_pool"]["ndcg_at_k"]["status"])
        self.assertEqual(0, result["cost"]["model_calls"])
        self.assertEqual(0, result["cost"]["search_calls"])
        self.assertEqual(0, result["cost"]["http_requests"])


if __name__ == "__main__":
    unittest.main()
