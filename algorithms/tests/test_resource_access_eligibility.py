from __future__ import annotations

from copy import deepcopy
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.resource_ranking.eligibility import (  # noqa: E402
    ACCESS_UNREACHABLE,
    resource_access_rejection,
)


class ResourceAccessEligibilityTests(unittest.TestCase):
    @staticmethod
    def resource(status: str, *, checked_at="2026-10-10T00:00:00Z"):
        return {
            "resource_id": "python-csv-course",
            "url": "https://example.invalid/python-csv",
            "type": "course",
            "platform": "Example Academy",
            "title": "Python CSV parsing course",
            "difficulty": "beginner",
            "quality_basis": ["course syllabus supplied"],
            "verification_status": status,
            "checked_at": checked_at,
        }

    def test_explicit_unreachable_is_rejected_even_for_highly_relevant_resource(self):
        resource = self.resource("unreachable")
        target = "Python CSV parsing"
        self.assertIn(target.casefold(), resource["title"].casefold())

        self.assertEqual(resource_access_rejection(resource), ACCESS_UNREACHABLE)

    def test_reachable_and_unverified_remain_eligible_under_access_rule(self):
        reachable = self.resource("reachable")
        unverified = self.resource("unverified", checked_at=None)

        self.assertIsNone(resource_access_rejection(reachable))
        self.assertIsNone(resource_access_rejection(unverified))
        self.assertEqual(reachable["verification_status"], "reachable")
        self.assertEqual(unverified["verification_status"], "unverified")
        self.assertIsNone(unverified["checked_at"])

    def test_rejection_reason_is_stable_and_input_is_not_modified(self):
        resource = self.resource("unreachable")
        original = deepcopy(resource)

        reasons = [resource_access_rejection(resource) for _ in range(3)]

        self.assertEqual(reasons, ["access_unreachable"] * 3)
        self.assertEqual(resource, original)

    def test_missing_or_invalid_states_make_no_access_claim(self):
        cases = [
            None,
            [],
            "unreachable",
            {},
            {"verification_status": None},
            {"verification_status": ""},
            {"verification_status": "unknown"},
            {"verification_status": "UNREACHABLE"},
            {"verification_status": "timeout"},
            {"verification_status": "unchecked"},
        ]
        for value in cases:
            with self.subTest(value=value):
                self.assertIsNone(resource_access_rejection(value))


if __name__ == "__main__":
    unittest.main()
