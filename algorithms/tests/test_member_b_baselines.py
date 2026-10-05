from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "algorithms" / "baselines"))

from planning_relevance_greedy import action_costs, goal_relevance_order  # noqa: E402
from resource_match import rank_resource_matches  # noqa: E402
from wiki_citation_only import compile_cited_proposals  # noqa: E402


class MemberBBaselineTests(unittest.TestCase):
    def test_planning_greedy_uses_only_goal_relevance_over_supplied_pool(self):
        actions = [
            {"action_id": "lower-relevance", "goal_relevance": 0.4, "proxy_score": 0.99, "estimated_minutes": 5},
            {"action_id": "higher-relevance", "goal_relevance": 0.9, "proxy_score": 0.1, "estimated_minutes": 3},
        ]
        self.assertEqual(["higher-relevance", "lower-relevance"], goal_relevance_order(actions))
        self.assertEqual(3, action_costs(actions)["higher-relevance"]["estimated_minutes"])

    def test_resource_baseline_preserves_wrapper_and_uses_explicit_mapping(self):
        resources = [
            {"resource": {"resource_id": "mapped", "title": "Unrelated title", "quality_basis": []}, "match_context": {"node_ids": ["node-css"], "scope_terms": []}},
            {"resource": {"resource_id": "title-only", "title": "CSS", "quality_basis": ["stars 5"]}, "match_context": {"node_ids": [], "scope_terms": []}},
        ]
        result = rank_resource_matches(resources, "node-css", [])
        self.assertEqual(["mapped", "title-only"], [item["resource"]["resource_id"] for item in result])
        self.assertTrue(all(set(item) == {"resource", "ranking"} for item in result))
        self.assertTrue(result[0]["ranking"]["signals"]["explicit_target_node_match"])
        self.assertFalse(result[1]["ranking"]["signals"]["explicit_target_node_match"])

    def test_wiki_citation_baseline_separates_namespaces_and_checks_private_owner(self):
        context = {
            "events": [{"event_id": "evt-a"}],
            "knowledge_sources": [{"source_id": "src-a"}],
            "authorization_context": {"can_write_private_wiki": True, "private_wiki_owner_id": "user-a", "authorized_event_owner_id": "user-a"},
            "candidates": [
                {"candidate_id": "private", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-a", "event_refs": ["evt-a"], "source_refs": []},
                {"candidate_id": "public", "claim_type": "source_fact", "visibility": "domain", "event_refs": [], "source_refs": ["src-a"]},
                {"candidate_id": "leak", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-b", "event_refs": ["evt-a"], "source_refs": []},
            ],
        }
        result = compile_cited_proposals(context)
        self.assertEqual(["private", "public"], [change["item"]["candidate_id"] for change in result["changes"]])
        private, public = [change["item"] for change in result["changes"]]
        self.assertEqual(["evt-a"], private["evidence_refs"]["learning_event_ids"])
        self.assertEqual([], private["evidence_refs"]["knowledge_source_ids"])
        self.assertEqual([], public["evidence_refs"]["learning_event_ids"])
        self.assertEqual(["src-a"], public["evidence_refs"]["knowledge_source_ids"])
        self.assertIn("private_owner_not_authorized", result["rejected"][0]["reason_codes"])

    def test_wiki_citation_conflict_and_correction_rules_are_independent(self):
        context = {
            "events": [{"event_id": "evt-a"}],
            "knowledge_sources": [{"source_id": "src-a"}],
            "existing_wiki": {"items": [{"item_id": "old-x", "fact_key": "fact-x", "claim_text": "old"}]},
            "authorization_context": {"can_write_private_wiki": True, "private_wiki_owner_id": "user-a", "authorized_event_owner_id": "user-a"},
            "candidates": [
                {"candidate_id": "conflict", "claim_type": "source_fact", "visibility": "private", "owner_id": "user-a", "claim_text": "new", "fact_key": "fact-x", "source_refs": ["src-a"]},
                {"candidate_id": "correction", "claim_type": "correction", "visibility": "private", "owner_id": "user-a", "claim_text": "corrected", "fact_key": "fact-y", "correction_of": "old-x", "source_refs": ["src-a"]},
            ],
        }
        base = compile_cited_proposals(context)
        conflict_only = compile_cited_proposals(context, conflict_handling=True)
        correction_only = compile_cited_proposals(context, correction_lineage=True)

        base_items = {item["candidate_id"]: item for item in (change["item"] for change in base["changes"])}
        conflict_items = {item["candidate_id"]: item for item in (change["item"] for change in conflict_only["changes"])}
        correction_items = {item["candidate_id"]: item for item in (change["item"] for change in correction_only["changes"])}
        self.assertEqual("proposed", base_items["conflict"]["status"])
        self.assertEqual("conflict_pending_review", conflict_items["conflict"]["status"])
        self.assertEqual("proposed", correction_items["conflict"]["status"])
        self.assertEqual("proposed", base_items["correction"]["status"])
        self.assertEqual("proposed", conflict_items["correction"]["status"])
        self.assertEqual("proposed_correction", correction_items["correction"]["status"])
        self.assertEqual("old-x", correction_items["correction"]["supersedes_item_id"])

    def test_wiki_citation_validation_can_be_ablated_without_changing_owner_gate(self):
        context = {
            "events": [],
            "knowledge_sources": [],
            "authorization_context": {"can_write_private_wiki": True, "private_wiki_owner_id": "user-a", "authorized_event_owner_id": "user-a"},
            "candidates": [
                {"candidate_id": "bad-ref", "claim_type": "source_fact", "visibility": "private", "owner_id": "user-a", "claim_text": "claim", "source_refs": ["missing-source"]},
                {"candidate_id": "wrong-owner", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-b", "event_refs": ["missing-event"]},
            ],
        }
        strict = compile_cited_proposals(context)
        citation_off = compile_cited_proposals(context, citation_validation=False)
        self.assertIn("missing_or_conflicted_knowledge_source_reference", strict["rejected"][0]["reason_codes"])
        self.assertEqual(["bad-ref"], [change["item"]["candidate_id"] for change in citation_off["changes"]])
        self.assertIn("private_owner_not_authorized", citation_off["rejected"][0]["reason_codes"])


if __name__ == "__main__":
    unittest.main()
