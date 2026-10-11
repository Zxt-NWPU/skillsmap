"""The single WorkBuddy model is not wired as an independent reviewer."""

from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "apps/api/src"), str(ROOT / "algorithms/src"), str(ROOT / "algorithms/tests")]

from skillsmap.core.config import Settings
from skillsmap.integrations.independent_graph_reviewer import (
    IndependentGraphReviewer, IndependentReviewerUnavailable,
)
from skillsmap.services.candidate_reviews import (
    build_independent_review_dependencies, independent_review_configuration, prepare_review,
)


def review_fixture():
    path = ROOT / "algorithms/tests/test_graph_review.py"
    spec = importlib.util.spec_from_file_location("graph_review_fixture_disabled_reviewer", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IndependentReviewerDisabledTests(unittest.TestCase):
    def settings(self, **overrides):
        values = dict(ai_enabled=True, workbuddy_api_key="synthetic-workbuddy", independent_review_enabled=True)
        values.update(overrides)
        return Settings("sqlite://", **values)

    def test_factory_never_constructs_same_model_as_independent_reviewer(self):
        settings = self.settings()
        self.assertEqual(independent_review_configuration(settings), {
            "status": "not_configured", "reason": "independent_reviewer_source_unavailable"})
        self.assertIsNone(build_independent_review_dependencies(settings))

    def test_retired_reviewer_fails_without_transport(self):
        reviewer = IndependentGraphReviewer(object())
        with self.assertRaises(IndependentReviewerUnavailable):
            reviewer.review({"claims": [], "materials": []})

    def test_no_reviewer_leaves_candidate_pending_without_signature(self):
        fixture = review_fixture()
        value = prepare_review(fixture.candidate(), fixture.goal(), None, fixture.MATERIALS,
                               "member_b_live", self._dependencies())
        report = value["report"]
        self.assertEqual(report["status"], "pending")
        self.assertFalse(report.get("integrity", {}).get("signature"))
        self.assertFalse(any(check.get("status") == "passed" for check in report.get("checks", [])))

    def test_workbuddy_source_does_not_change_historical_generation_identity(self):
        fixture = review_fixture()
        identity = {"provider_id": "glm", "model": "glm-4.5-air"}
        value = prepare_review(fixture.candidate(), fixture.goal(), None, fixture.MATERIALS,
                               "historical_import", None, identity)
        self.assertEqual(value["generation_identity"], identity)
        self.assertEqual(value["report"]["status"], "pending")

    @staticmethod
    def _dependencies():
        # The service deliberately ignores local provider configuration; this value
        # exercises that the normal no-reviewer path remains pending.
        return None


if __name__ == "__main__":
    unittest.main()
