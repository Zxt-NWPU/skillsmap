from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402


class ResourceRankingApiTests(unittest.TestCase):
    def setUp(self) -> None:
        source = json.loads((REPO / "content" / "sources" / "member-b-resource-seed.json").read_text(encoding="utf-8"))
        self.candidates = source["resources"]

    def test_real_seed_resources_rank_by_scope_and_keep_formal_object_unchanged(self) -> None:
        resources_before = json.dumps(self.candidates, sort_keys=True)
        result = rank_resources({
            "target_node_id": "web-css",
            "target_node": {"node_id": "web-css", "title": "CSS layout", "description": "CSS for page layout", "scope": {"coverage": ["CSS"], "depth": "basic", "context": "web styling"}},
            "available_resources": self.candidates,
            "capability_state": {"verified_node_ids": ["web-html"]},
        })
        self.assertEqual("ok", result["status"])
        self.assertGreaterEqual(len(result["items"]), 5)
        css = next(item for item in result["items"] if item["resource"]["resource_id"] == "mdn-what-is-css")
        self.assertTrue(css["ranking"]["signals"]["explicit_node_match"])
        self.assertEqual("basis_recorded_not_quality_score", css["ranking"]["quality_observation"])
        self.assertNotIn("quality_score", css["ranking"])
        self.assertEqual(resources_before, json.dumps(self.candidates, sort_keys=True))
        self.assertEqual({"resource_id", "url", "type", "platform", "title", "difficulty", "quality_basis", "verification_status", "checked_at"}, set(css["resource"]))

    def test_unknown_difficulty_stays_unknown(self) -> None:
        result = rank_resources({"target_node_id": "web-js", "target_node": {"node_id": "web-js", "title": "JavaScript", "scope": {"coverage": ["JavaScript"]}}, "available_resources": self.candidates, "user_preferences": {"preferred_difficulty": "beginner"}})
        js = next(item for item in result["items"] if item["resource"]["resource_id"] == "mdn-javascript-guide")
        self.assertEqual("unknown", js["resource"]["difficulty"])
        self.assertIsNone(js["ranking"]["signals"]["difficulty_fit"])

    def test_unreachable_resource_is_deprioritized_and_extra_formal_fields_rejected(self) -> None:
        unreachable = {
            "resource": {"resource_id": "bad", "url": "https://example.org", "type": "article", "platform": "Example", "title": "Bad", "difficulty": "unknown", "quality_basis": [], "verification_status": "unreachable", "checked_at": "2026-10-04T00:00:00Z"},
            "match_context": {"node_ids": ["web-css"]},
        }
        with_extra = {"resource": {**self.candidates[0]["resource"], "stars": 100000}, "match_context": {"node_ids": ["web-css"]}}
        result = rank_resources({"target_node_id": "web-css", "target_node": {"node_id": "web-css", "title": "CSS", "scope": {"coverage": ["CSS"]}}, "available_resources": [unreachable, with_extra]})
        self.assertEqual(["bad"], [item["resource"]["resource_id"] for item in result["items"]])
        self.assertIn("access_unreachable", result["items"][0]["ranking"]["reasons"])
        self.assertIn("unexpected_formal_fields:stars", result["rejected"][0]["issues"])

    def test_invalid_url_and_duplicate_ids_are_rejected(self) -> None:
        invalid = {"resource": {**self.candidates[0]["resource"], "url": "javascript:alert(1)"}}
        result = rank_resources({"available_resources": [invalid, self.candidates[0], self.candidates[0]]})
        self.assertEqual("invalid_http_url", result["rejected"][0]["issues"][0])
        self.assertIn("duplicate_resource_id", result["rejected"][1]["issues"])


if __name__ == "__main__":
    unittest.main()
