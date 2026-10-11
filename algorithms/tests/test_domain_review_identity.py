import sys
import unittest
from pathlib import Path


EVALUATION = Path(__file__).resolve().parents[1] / "evaluation"
sys.path.insert(0, str(EVALUATION))

from prepare_domain_review import resolve_generation_identity


class DomainReviewIdentityTests(unittest.TestCase):
    def test_candidate_identity_is_carried_into_review_package(self):
        identity = {"provider_id": "workbuddy", "model": "deepseek-v4.1-flash"}
        self.assertEqual(
            resolve_generation_identity(
                {"generation_identity": identity},
                {"provider": "workbuddy", "model": "deepseek-v4.1-flash"},
            ),
            identity,
        )

    def test_explicit_historical_identity_is_preserved(self):
        self.assertEqual(
            resolve_generation_identity(
                {}, {"provider": "glm", "model": "glm-4.5-air"}
            ),
            {"provider_id": "glm", "model": "glm-4.5-air"},
        )

    def test_missing_identity_is_not_filled_with_a_legacy_default(self):
        with self.assertRaisesRegex(ValueError, "no recorded generation provider"):
            resolve_generation_identity({}, {"model": "deepseek-v4.1-flash"})


if __name__ == "__main__":
    unittest.main()
