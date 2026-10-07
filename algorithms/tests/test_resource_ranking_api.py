from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from copy import deepcopy

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402
from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business  # noqa: E402


class ResourceRankingApiTests(unittest.TestCase):
    def setUp(self) -> None:
        source = json.loads((REPO / "content" / "sources" / "member-b-resource-seed.json").read_text(encoding="utf-8"))
        self.candidates = source["resources"]

    @staticmethod
    def _business_graph():
        html_scope = {"capability_id": "web-html", "coverage": ["HTML structure"], "depth": "basic", "context": "web foundation"}
        css_scope = {"capability_id": "web-css", "coverage": ["CSS layout"], "depth": "basic", "context": "web styling"}
        return {
            "goal_id": "goal-web", "goal_version": 1, "graph_version": 3,
            "nodes": [
                {"node_id": "web-html", "title": "HTML", "description": "HTML structure", "kind": "foundation", "scope": html_scope, "evidence_refs": []},
                {"node_id": "web-css", "title": "CSS", "description": "CSS layout", "kind": "goal", "scope": css_scope, "evidence_refs": []},
            ],
            "edges": [], "sources": [], "content_status": "mock", "warnings": [],
        }

    def _rank_css_with_ledger(self, capability_state, graph=None):
        resource = deepcopy(self.candidates[0]["resource"])
        return rank_resources({
            "target_node_id": "web-css",
            "target_node": {"node_id": "web-css", "title": "CSS", "description": "CSS layout", "scope": self._business_graph()["nodes"][1]["scope"]},
            "graph": graph or self._business_graph(),
            "available_resources": [{
                "resource": resource,
                "match_context": {"node_ids": ["web-css"], "scope_terms": ["CSS layout"], "required_foundation_node_ids": ["web-html"]},
            }],
            "capability_state": capability_state,
        })

    def test_business_ledger_result_satisfies_matching_foundation_without_projection(self):
        graph = self._business_graph()
        html_scope = graph["nodes"][0]["scope"]
        event = {
            "event_id": "evt-html-independent", "goal_id": "goal-web", "node_id": "web-html",
            "scope": html_scope, "kind": "assessment", "note": "authorized independent HTML check",
            "occurred_at": "2026-10-07T01:00:00Z", "recorded_at": "2026-10-07T01:05:00Z",
            "supersedes_event_id": None,
            "assessment": {
                "check_id": "check-html-structure", "rubric_version": "html-v1", "result": "passed",
                "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML structure"],
            },
        }
        ledger = build_learner_state_from_business(
            [event], graph, "2026-10-07T02:00:00Z", server_trusted_event_ids=[event["event_id"]],
        )
        self.assertEqual(ledger["current_graph_targets"][0]["evidence_status"], "verified_independent")

        ranked = self._rank_css_with_ledger(ledger, graph)

        signals = ranked["items"][0]["ranking"]["signals"]
        self.assertEqual(signals["foundation_fit"], 1.0)
        self.assertEqual(signals["unverified_foundations"], [])

    def test_legacy_verified_id_cannot_override_unverified_new_ledger_target(self):
        graph = self._business_graph()
        event = {
            "event_id": "evt-html-report", "goal_id": "goal-web", "node_id": "web-html",
            "scope": graph["nodes"][0]["scope"], "kind": "self_report", "note": "I know HTML",
            "occurred_at": "2026-10-07T01:00:00Z", "recorded_at": "2026-10-07T01:05:00Z",
            "supersedes_event_id": None, "assessment": None,
        }
        ledger = build_learner_state_from_business([event], graph, "2026-10-07T02:00:00Z")
        ledger["verified_node_ids"] = ["web-html"]  # legacy cache conflicts with the authoritative ledger row

        ranked = self._rank_css_with_ledger(ledger, graph)

        signals = ranked["items"][0]["ranking"]["signals"]
        self.assertEqual(ledger["current_graph_targets"][0]["evidence_status"], "self_reported")
        self.assertEqual(signals["foundation_fit"], 0.0)
        self.assertEqual(signals["unverified_foundations"], ["web-html"])

    def test_ledger_identity_must_match_target_scope_before_reuse(self):
        graph = self._business_graph()
        event = {
            "event_id": "evt-html-independent", "goal_id": "goal-web", "node_id": "web-html",
            "scope": graph["nodes"][0]["scope"], "kind": "assessment", "note": "authorized check",
            "occurred_at": "2026-10-07T01:00:00Z", "recorded_at": "2026-10-07T01:05:00Z",
            "supersedes_event_id": None,
            "assessment": {
                "check_id": "html-check", "rubric_version": "html-v1", "result": "passed",
                "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML structure"],
            },
        }
        ledger = build_learner_state_from_business(
            [event], graph, "2026-10-07T02:00:00Z", server_trusted_event_ids=[event["event_id"]],
        )
        ledger["verified_node_ids"] = ["web-html"]
        ledger["current_graph_targets"][0]["capability_id"] = "different-capability"

        ranked = self._rank_css_with_ledger(ledger, graph)

        self.assertEqual(ranked["items"][0]["ranking"]["signals"]["foundation_fit"], 0.0)

    def test_assisted_failed_untrusted_conflicted_or_narrow_evidence_is_not_a_foundation(self):
        graph = self._business_graph()
        foundation_scope = graph["nodes"][0]["scope"]
        cases = [
            ("self-report", "self_report", None, False, ["HTML structure"]),
            ("assisted", "assessment", {"result": "passed", "grading_mode": "deterministic", "independence": "assisted", "coverage": ["HTML structure"]}, True, ["HTML structure"]),
            ("failed", "assessment", {"result": "failed", "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML structure"]}, True, ["HTML structure"]),
            ("untrusted", "assessment", {"result": "passed", "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML structure"]}, False, ["HTML structure"]),
            ("narrow", "assessment", {"result": "passed", "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML tag"]}, True, ["HTML structure"]),
        ]
        for name, kind, assessment, is_trusted, graph_coverage in cases:
            with self.subTest(name=name):
                event = {
                    "event_id": f"evt-{name}", "goal_id": "goal-web", "node_id": "web-html",
                    "scope": {**foundation_scope, "coverage": graph_coverage}, "kind": kind,
                    "note": name, "occurred_at": "2026-10-07T01:00:00Z", "recorded_at": "2026-10-07T01:05:00Z",
                    "supersedes_event_id": None,
                    "assessment": ({**assessment, "check_id": "html-check", "rubric_version": "html-v1"} if assessment is not None else None),
                }
                trusted = [event["event_id"]] if is_trusted else []
                scope_map = {"coverage_contains": {"HTML structure": ["HTML tag"]}} if name == "narrow" else None
                ledger = build_learner_state_from_business(
                    [event], graph, "2026-10-07T02:00:00Z",
                    server_trusted_event_ids=trusted, server_scope_map=scope_map,
                )
                # A stale compatibility projection must never promote a node
                # represented by an unverified or negative ledger row.
                ledger["verified_node_ids"] = ["web-html"]
                ranked = self._rank_css_with_ledger(ledger, graph)
                signals = ranked["items"][0]["ranking"]["signals"]
                self.assertEqual(signals["foundation_fit"], 0.0)
                self.assertEqual(signals["unverified_foundations"], ["web-html"])

    def test_conflicting_pass_and_failure_do_not_count_as_foundation(self):
        graph = self._business_graph()
        events = []
        for event_id, outcome in (("evt-pass", "passed"), ("evt-fail", "failed")):
            events.append({
                "event_id": event_id, "goal_id": "goal-web", "node_id": "web-html",
                "scope": graph["nodes"][0]["scope"], "kind": "assessment", "note": outcome,
                "occurred_at": "2026-10-07T01:00:00Z", "recorded_at": "2026-10-07T01:05:00Z",
                "supersedes_event_id": None,
                "assessment": {
                    "check_id": "html-check", "rubric_version": "html-v1", "result": outcome,
                    "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML structure"],
                },
            })
        ledger = build_learner_state_from_business(
            events, graph, "2026-10-07T02:00:00Z", server_trusted_event_ids=["evt-pass", "evt-fail"],
        )
        ledger["verified_node_ids"] = ["web-html"]

        ranked = self._rank_css_with_ledger(ledger, graph)

        self.assertEqual(ledger["current_graph_targets"][0]["evidence_status"], "conflicted")
        self.assertEqual(ranked["items"][0]["ranking"]["signals"]["foundation_fit"], 0.0)

    def test_ledger_scope_from_an_old_graph_version_is_not_reused(self):
        graph = self._business_graph()
        event = {
            "event_id": "evt-html-old-map", "goal_id": "goal-web", "node_id": "web-html",
            "scope": graph["nodes"][0]["scope"], "kind": "assessment", "note": "old graph check",
            "occurred_at": "2026-10-07T01:00:00Z", "recorded_at": "2026-10-07T01:05:00Z",
            "supersedes_event_id": None,
            "assessment": {"check_id": "html-v1", "rubric_version": "1", "result": "passed", "grading_mode": "deterministic", "independence": "independent", "coverage": ["HTML structure"]},
        }
        ledger = build_learner_state_from_business([event], graph, "2026-10-07T02:00:00Z", server_trusted_event_ids=[event["event_id"]])
        revised = deepcopy(graph)
        revised["graph_version"] = 4
        revised["nodes"][0]["scope"]["coverage"] = ["Different HTML scope"]

        ranked = self._rank_css_with_ledger(ledger, revised)

        self.assertEqual(ranked["items"][0]["ranking"]["signals"]["foundation_fit"], 0.0)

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
