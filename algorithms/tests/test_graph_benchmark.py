import json
import unittest

from packages.contracts.api.validation import validate
from skillsmap_algorithms.graph_evolution.api import propose_revision, validate_revision
from algorithms.evaluation.run_graph_benchmark import DEFAULT_FIXTURE, run_benchmark


class GraphBenchmarkFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = json.loads(DEFAULT_FIXTURE.read_text(encoding="utf-8"))

    def test_cases_are_contract_shaped_and_callable(self):
        self.assertGreaterEqual(len(self.dataset["cases"]), 10)
        for case in self.dataset["cases"]:
            with self.subTest(case_id=case["case_id"]):
                validate(case["candidate"], "PatchCandidate")
                context = {**case["algorithm_input"], "proposal": case["candidate"]}
                candidate = propose_revision(context)
                report = validate_revision(context["graph"], candidate, context["goal"])
                self.assertEqual(report["structural"] == "passed", case["expected"]["structural_legal"])
                if case["expected"].get("semantic"):
                    self.assertEqual(report["semantic"], case["expected"]["semantic"])

    def test_provider_replay_uses_mock_marker_and_does_not_trust_model_claim(self):
        report = run_benchmark()
        replay = report["generation_replay"]
        self.assertEqual(len(replay), 1)
        self.assertTrue(replay[0]["expectations_met"])
        self.assertEqual(replay[0]["provider_kind"], "mock_replay")
        self.assertFalse(replay[0]["provider_claim_is_trusted"])
        self.assertEqual(replay[0]["semantic"], "pending")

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
            self.assertEqual(value["expectation_failures"], [])
        constrained = methods["constrained_revision"]
        self.assertEqual(methods["ordinary_local_modification"]["pending_review_quantity"]["unresolved_claims"], 13)
        self.assertEqual(methods["schema_only"]["pending_review_quantity"]["unresolved_claims"], 13)
        self.assertEqual(constrained["pending_review_quantity"]["denominator_changed_claims"], 14)
        self.assertEqual(constrained["pending_review_quantity"]["unresolved_claims"], 14)
        self.assertEqual(methods["ordinary_local_modification"]["erroneous_merge_accepted_rate"]["rate"], 1)
        self.assertEqual(methods["schema_only"]["goal_boundary_violation_rate"]["unsafe_acceptance_rate"], 1)
        self.assertEqual(constrained["erroneous_merge_accepted_rate"]["rate"], 0)
        self.assertEqual(constrained["goal_boundary_violation_rate"]["unsafe_acceptance_rate"], 0)
        self.assertEqual(constrained["irrelevant_change_rate"]["rate"], 0)
        local_case = next(row for row in constrained["per_case"] if row["case_id"] == "graph-irrelevant-local-edit")
        self.assertEqual(local_case["chosen_candidate_index"], 1)
        self.assertEqual(local_case["irrelevant_touched_nodes"], [])
        self.assertEqual(report["whole_graph_regeneration"]["status"], "not_run")


if __name__ == "__main__":
    unittest.main()
