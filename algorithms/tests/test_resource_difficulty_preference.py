from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.resource_ranking.difficulty_preference import (  # noqa: E402
    METHOD_VERSION,
    adjust_difficulty_score,
)


class ResourceDifficultyPreferenceTests(unittest.TestCase):
    def test_beginner_preference_favors_beginner_for_equal_match(self):
        beginner = adjust_difficulty_score(0.70, "beginner", "beginner")
        advanced = adjust_difficulty_score(0.70, "advanced", "beginner")

        self.assertAlmostEqual(0.74, beginner["match_score"])
        self.assertAlmostEqual(0.70, advanced["match_score"])
        self.assertGreater(beginner["match_score"], advanced["match_score"])
        self.assertEqual(1.0, beginner["difficulty_fit"])
        self.assertEqual(0.5, advanced["difficulty_fit"])
        self.assertEqual("matched", beginner["difficulty_status"])
        self.assertEqual("mismatched", advanced["difficulty_status"])

    def test_switching_preference_reverses_equal_match_tendency(self):
        resources = ("beginner", "advanced")
        for preference, expected_first in (("beginner", "beginner"), ("advanced", "advanced")):
            with self.subTest(preference=preference):
                adjusted = {
                    difficulty: adjust_difficulty_score(0.80, difficulty, preference)["match_score"]
                    for difficulty in resources
                }
                self.assertEqual(expected_first, max(adjusted, key=adjusted.get))

    def test_no_preference_preserves_the_exact_base_score(self):
        base = 0.123456789
        for preference in (None, "", "   ", "unknown"):
            with self.subTest(preference=preference):
                result = adjust_difficulty_score(base, "advanced", preference)
                self.assertEqual(base, result["match_score"])
                self.assertEqual(0.0, result["difficulty_adjustment"])
                self.assertIsNone(result["difficulty_fit"])
                self.assertEqual("no_preference", result["difficulty_status"])

    def test_unknown_resource_difficulty_is_neutral_and_never_a_full_match(self):
        result = adjust_difficulty_score(0.7, "unknown", "beginner")

        self.assertEqual(0.7, result["match_score"])
        self.assertEqual(0.0, result["difficulty_adjustment"])
        self.assertIsNone(result["difficulty_fit"])
        self.assertEqual("resource_difficulty_unknown", result["difficulty_status"])
        self.assertIn("不推断", result["reason"])

    def test_adjustment_is_clamped_at_score_boundaries(self):
        matched_at_ceiling = adjust_difficulty_score(1.0, "beginner", "beginner")
        mismatch_at_floor = adjust_difficulty_score(0.0, "advanced", "beginner")

        self.assertEqual(1.0, matched_at_ceiling["match_score"])
        self.assertEqual(0.0, matched_at_ceiling["difficulty_adjustment"])
        self.assertEqual(0.0, mismatch_at_floor["match_score"])
        self.assertEqual(0.0, mismatch_at_floor["difficulty_adjustment"])
        for result in (matched_at_ceiling, mismatch_at_floor):
            self.assertTrue(math.isfinite(result["match_score"]))
            self.assertGreaterEqual(result["match_score"], 0.0)
            self.assertLessEqual(result["match_score"], 1.0)

    def test_invalid_scores_and_difficulty_values_are_rejected(self):
        for score in (-0.01, 1.01, float("nan"), float("inf"), -float("inf"), 10**1000, True, "0.5"):
            with self.subTest(score=score), self.assertRaises(ValueError):
                adjust_difficulty_score(score, "beginner", "beginner")

        for resource_difficulty, preference in (
            ("expert", "beginner"),
            (None, "beginner"),
            ("beginner", "expert"),
            ("beginner", 1),
        ):
            with self.subTest(resource_difficulty=resource_difficulty, preference=preference), self.assertRaises(ValueError):
                adjust_difficulty_score(0.5, resource_difficulty, preference)

    def test_inputs_and_prior_results_are_not_mutated_and_calls_are_stable(self):
        base, difficulty, preference = 0.6, "intermediate", "beginner"
        original = (base, difficulty, preference)
        first = adjust_difficulty_score(base, difficulty, preference)
        expected = dict(first)
        first["match_score"] = 1.0  # each invocation returns a fresh result object
        second = adjust_difficulty_score(base, difficulty, preference)

        self.assertEqual(original, (base, difficulty, preference))
        self.assertEqual(expected, second)
        self.assertEqual(METHOD_VERSION, second["method_version"])


if __name__ == "__main__":
    unittest.main()
