import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "pilot_analysis", Path(__file__).resolve().parents[1] / "evaluation" / "analyze_learning_pilot.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PilotAnalysisTests(unittest.TestCase):
    def row(self, number, arm, pre=2, post=7, **extra):
        scored = post is not None
        row = {
            "schema_version": module.OBSERVATION_VERSION,
            "participant_id": f"P-{number:04d}",
            "consented": True,
            "consent_reference": f"consent-{number}",
            "randomized": True,
            "randomization_block": "block-001",
            "arm": arm,
            "form_order": "A_then_B" if number % 2 else "B_then_A",
            "pre_score_points": pre,
            "post_score_points": post,
            "budget_minutes": 50,
            "actual_minutes": 46,
            "completed": True,
            "help_count": 0,
            "system_call_attempts": 1,
            "retry_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "algorithm_elapsed_seconds": 0.01,
            "failure_count": 0,
            "degraded_attempt_count": 0,
            "assessment_version": "python-transfer-rubric-v1.0.0",
            "reviewer_references": [f"rater-1-{number}", f"rater-2-{number}"] if scored else [],
            "independent_scoring": scored,
            "scoring_blinded": scored,
        }
        row.update(extra)
        return row

    def test_no_data_is_explicitly_not_measured_and_has_zero_denominator_status(self):
        result = module.analyze([])
        self.assertEqual("not_measured", result["status"])
        self.assertEqual({"skillsmap": 0, "baseline": 0}, result["randomized_counts"])
        self.assertEqual("not_measured", result["mean_gain_difference"])
        self.assertEqual("not_applicable", result["costs_by_arm"]["skillsmap"]["input_tokens"]["status"])

    def test_one_arm_or_unscored_control_does_not_invent_a_difference(self):
        one_arm = module.analyze([self.row(1, "skillsmap")])
        self.assertEqual("not_measured", one_arm["status"])
        self.assertEqual("not_measured", one_arm["mean_gain_difference"])
        rows = [self.row(2, "skillsmap"), self.row(3, "baseline", post=None)]
        missing = module.analyze(rows)
        self.assertEqual("not_measured", missing["status"])
        self.assertEqual(1, missing["randomized_counts"]["baseline"])
        self.assertEqual(0, missing["scored_counts"]["baseline"])

    def test_scored_two_arm_results_are_descriptive_and_anonymized(self):
        rows = [
            self.row(1, "skillsmap", 2, 8), self.row(2, "skillsmap", 3, 8),
            self.row(3, "baseline", 2, 5), self.row(4, "baseline", 3, 6),
        ]
        result = module.analyze(rows)
        self.assertEqual("descriptive_observed", result["status"])
        self.assertAlmostEqual(5.5 / 12, result["mean_gain"]["skillsmap"])
        self.assertAlmostEqual(3 / 12, result["mean_gain"]["baseline"])
        self.assertAlmostEqual(2.5 / 12, result["mean_gain_difference"])
        self.assertEqual(result, module.analyze(rows))
        self.assertNotIn("P-0001", json.dumps(result))
        self.assertEqual("measured", result["costs_by_arm"]["skillsmap"]["input_tokens"]["status"])

    def test_incomplete_followup_is_retained_and_flagged(self):
        rows = [
            self.row(1, "skillsmap", 2, 7),
            self.row(2, "baseline", 3, 6),
            self.row(3, "baseline", 4, None, completed=False, actual_minutes=20),
        ]
        result = module.analyze(rows)
        self.assertEqual("descriptive_observed_incomplete_followup", result["status"])
        self.assertEqual(2, result["randomized_counts"]["baseline"])
        self.assertEqual(1, result["scored_counts"]["baseline"])

    def test_duplicate_participant_rejected(self):
        with self.assertRaisesRegex(ValueError, "appear once"):
            module.analyze([self.row(1, "skillsmap"), self.row(1, "baseline")])

    def test_contact_identifier_and_unblinded_score_rejected(self):
        row = self.row(1, "skillsmap", participant_id="P-person@example.com")
        with self.assertRaisesRegex(ValueError, "pseudonym"):
            module.analyze([row])
        row = self.row(2, "skillsmap", scoring_blinded=False)
        with self.assertRaisesRegex(ValueError, "blind"):
            module.analyze([row])

    def test_unmeasured_tokens_and_retry_costs_are_not_filled(self):
        rows = [
            self.row(1, "skillsmap", input_tokens="not_measured", output_tokens="not_measured", algorithm_elapsed_seconds="not_measured"),
            self.row(2, "baseline"),
        ]
        result = module.analyze(rows)
        self.assertEqual("not_measured", result["costs_by_arm"]["skillsmap"]["input_tokens"]["status"])
        self.assertEqual("not_measured", result["costs_by_arm"]["skillsmap"]["algorithm_elapsed_seconds"]["value"])

    def test_collection_packet_has_frozen_materials_and_an_empty_template(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manifest = module._write_collection_packet(folder)
            self.assertEqual(module.MATERIAL_VERSION, manifest["material_version"])
            self.assertTrue((folder / "pilot-materials" / "blind-scoring-rubric.md").is_file())
            template = json.loads((folder / "collection-template.json").read_text(encoding="utf-8"))
            self.assertEqual([], template["observations"])
            self.assertIn("not create synthetic participants", template["notice"])
            self.assertEqual("not_measured", module.analyze(template["observations"])["status"])


if __name__ == "__main__":
    unittest.main()
