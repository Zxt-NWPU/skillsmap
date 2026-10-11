import json
import unittest

from packages.contracts.api.validation import validate
from skillsmap_algorithms.graph_evolution.api import propose_revision, validate_revision
from algorithms.evaluation.run_graph_benchmark import (
    DEFAULT_ABLATION_FIXTURE,
    DEFAULT_FIXTURE,
    ReplayRevisionProvider,
    _candidate_pool,
    run_benchmark,
)


class GraphBenchmarkFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = json.loads(DEFAULT_FIXTURE.read_text(encoding="utf-8"))

    def test_cases_are_contract_shaped_and_callable(self):
        self.assertGreaterEqual(len(self.dataset["cases"]), 10)
        for case in self.dataset["cases"]:
            with self.subTest(case_id=case["case_id"]):
                validate(case["candidate"], "PatchCandidate")
                context = case["algorithm_input"]
                candidate = propose_revision(
                    context,
                    provider=ReplayRevisionProvider(_candidate_pool(case)),
                )
                report = validate_revision(context["graph"], candidate, context["goal"])
                self.assertEqual(report["structural"] == "passed", case["expected"]["structural_legal"])
                if case["expected"].get("semantic"):
                    self.assertEqual(report["semantic"], case["expected"]["semantic"])

    def test_provider_replay_uses_mock_marker_and_does_not_trust_model_claim(self):
        report = run_benchmark()
        replay = report["generation_replay"]
        self.assertEqual(len(replay), 2)
        for item in replay:
            self.assertTrue(item["expectations_met"])
            self.assertEqual(item["provider_kind"], "mock_replay")
            self.assertFalse(item["provider_claim_is_trusted"])
            self.assertEqual(item["semantic"], "pending")
        self.assertEqual({item["domain"] for item in replay}, {"open-domain", "运动数据分析"})

    def test_generation_materials_are_an_adapter_argument_not_contract_field(self):
        case = self.dataset["generation_replay_cases"][0]
        self.assertNotIn("materials", case["algorithm_input"])
        self.assertTrue(case["provider_materials"])

    def test_comparison_denominators_and_constrained_gate_effect(self):
        report = run_benchmark()
        methods = report["revision_methods"]
        for value in methods.values():
            self.assertEqual(value["case_count"], 10)
            self.assertEqual(value["structural_legal_rate"]["denominator"], 10)
            self.assertEqual(value["erroneous_merge_rate"]["denominator"], 3)
            self.assertTrue(value["candidate_budget"]["all_methods_same_candidate_pool"])
            self.assertEqual(value["candidate_budget"]["provider_calls"], 0)
            self.assertEqual(value["failure_cases"], [])
        constrained = methods["constrained_revision"]
        self.assertEqual(methods["ordinary_local_modification"]["dangerous_adoption"]["numerator"], 4)
        self.assertEqual(methods["schema_only"]["dangerous_adoption"]["numerator"], 4)
        self.assertEqual(methods["constraint_gate_only"]["correct_error_rejection"]["rate"], 1)
        self.assertEqual(constrained["correct_error_rejection"]["rate"], 1)
        self.assertEqual(constrained["dangerous_adoption"]["numerator"], 0)
        self.assertEqual(constrained["irrelevant_change_rate"]["rate"], 0)
        local_case = next(row for row in constrained["per_case"] if row["case_id"] == "graph-irrelevant-local-edit")
        self.assertEqual(local_case["chosen_candidate_index"], 1)
        self.assertEqual(local_case["irrelevant_touched_nodes"], [])
        self.assertEqual(constrained["positive_candidate_preview_selection"]["numerator"], 2)
        self.assertEqual(constrained["positive_candidate_preview_selection"]["denominator"], 2)
        self.assertEqual(constrained["automatic_acceptances_without_independent_review"], 0)
        self.assertEqual(report["whole_graph_regeneration"]["status"], "not_run")
        self.assertEqual(report["real_model_call"]["status"], "not_run")

    def test_single_factor_ablations_pair_inputs_and_keep_risk_separate_from_adoption(self):
        dataset = json.loads(DEFAULT_ABLATION_FIXTURE.read_text(encoding="utf-8"))
        report = run_benchmark()["single_factor_ablations"]
        self.assertEqual(report["dataset_sha256"], __import__("hashlib").sha256(
            DEFAULT_ABLATION_FIXTURE.read_bytes()
        ).hexdigest())
        self.assertEqual(report["random_seed"], dataset["seed"])
        self.assertEqual(report["external_model_requests"], 0)
        self.assertEqual(report["search_requests"], 0)
        self.assertFalse(report["published_or_applied"])
        self.assertEqual(set(report["factors"]), {
            "identity_scope_check", "target_boundary_check", "unrelated_change_penalty"
        })

        for factor_id, factor in report["factors"].items():
            with self.subTest(factor=factor_id):
                self.assertEqual(factor["status"], "measured_pass")
                self.assertEqual(factor["paired_case_count"], 1)
                self.assertEqual(factor["failures"], [])
                row = factor["case_results"][0]
                self.assertTrue(row["budget_matched"])
                self.assertTrue(row["same_input_and_candidate_pool_across_arms"])
                self.assertEqual(len(row["input_sha256"]), 64)
                self.assertEqual(len(row["candidate_pool_sha256"]), 64)
                self.assertEqual(row["arms"]["all_checks_enabled"]["local_provider_invocations"], 1)
                self.assertEqual(row["arms"]["one_factor_removed"]["local_provider_invocations"], 1)
                self.assertFalse(row["arms"]["all_checks_enabled"]["actual_application_or_publication"])
                self.assertFalse(row["arms"]["one_factor_removed"]["actual_application_or_publication"])

        for factor_id in ("identity_scope_check", "target_boundary_check"):
            factor = report["factors"][factor_id]
            self.assertEqual(factor["candidate_risk_in_pool"], {"numerator": 1, "denominator": 1})
            self.assertEqual(factor["control_outcomes"]["factor_risk_rejected_from_preview"],
                             {"numerator": 1, "denominator": 1})
            self.assertEqual(factor["control_outcomes"]["actual_adoption_or_publication"],
                             {"numerator": 0, "denominator": 1})
            self.assertEqual(factor["one_factor_removed_outcomes"]["factor_risk_preview_eligible"],
                             {"numerator": 1, "denominator": 1})
            row = factor["case_results"][0]
            self.assertEqual(row["arms"]["one_factor_removed"]["strict_validation"]["semantic"], "failed")

        locality = report["factors"]["unrelated_change_penalty"]
        self.assertEqual(locality["candidate_risk_in_pool"], {"numerator": 1, "denominator": 2})
        self.assertEqual(locality["control_outcomes"]["factor_risk_on_selected_candidate"],
                         {"numerator": 0, "denominator": 1})
        self.assertEqual(locality["one_factor_removed_outcomes"]["factor_risk_preview_eligible"],
                         {"numerator": 1, "denominator": 1})
        self.assertTrue(locality["case_results"][0]["selection_changed"])


if __name__ == "__main__":
    unittest.main()
