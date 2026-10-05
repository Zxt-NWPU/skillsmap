import json
import unittest

from packages.contracts.api.validation import validate
from skillsmap_algorithms.graph_evolution.api import propose_revision, validate_revision
from algorithms.evaluation.run_graph_benchmark import (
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


if __name__ == "__main__":
    unittest.main()
