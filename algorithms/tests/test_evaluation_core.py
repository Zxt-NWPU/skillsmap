from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms"))

from evaluation.core import classify_fixture_format, citation_metrics, evidence_transfer_metrics, graph_change_metrics, graph_metrics, resource_ranking_metrics, route_metrics, safe_rate, validate_case_fixture, wiki_metrics  # noqa: E402


class EvaluationCoreTests(unittest.TestCase):
    def test_zero_denominator_is_not_applicable(self) -> None:
        self.assertEqual("not_applicable", safe_rate(0, 0)["status"])
        self.assertIsNone(safe_rate(0, 0)["value"])
        self.assertEqual({"value": 0.5, "status": "measured", "numerator": 1, "denominator": 2}, safe_rate(1, 2))

    def test_shared_envelope_member_fixtures_have_mixed_case_types_and_pending_review(self) -> None:
        for path in sorted((REPO / "data" / "fixtures").glob("member-b-*-cases.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            fixture_format = classify_fixture_format(payload)
            if fixture_format == "memory_owner_executable_replay":
                self.assertEqual("member-b-memory-cases.json", path.name)
                self.assertTrue(all(
                    isinstance(case.get("execution", {}).get("authorized_events"), list)
                    and isinstance(case.get("execution", {}).get("current_graph"), dict)
                    and isinstance(case.get("expectations"), dict)
                    for case in payload.get("cases", [])
                ))
                continue
            if fixture_format == "owner_executable_replay":
                self.assertTrue(all(isinstance(case.get("algorithm_input"), dict) and isinstance(case.get("expected"), dict) for case in payload.get("cases", [])))
                continue
            self.assertEqual("descriptive_case_envelope", fixture_format)
            result = validate_case_fixture(payload)
            self.assertTrue(result["valid"], (path.name, result["errors"]))
            self.assertGreaterEqual(result["case_count"], 5)
            self.assertTrue({"normal", "abnormal", "insufficient"}.issubset(result["case_types"]))

    def test_graph_reports_structure_coverage_omissions_and_false_merges(self) -> None:
        graph = {
            "nodes": [{"node_id": "a"}, {"node_id": "b"}],
            "edges": [
                {"edge_id": "e1", "source_id": "a", "target_id": "b", "relation": "prerequisite", "requirement": "required"},
                {"edge_id": "e2", "source_id": "b", "target_id": "a", "relation": "prerequisite", "requirement": "required"},
                {"edge_id": "e3", "source_id": "a", "target_id": "b", "relation": "application", "requirement": "required"},
            ],
        }
        result = graph_metrics(graph, ["b", "missing"], [("c", "b")], [("a", "b")], [("a", "b")])
        self.assertFalse(result["structural_legality"]["value"])
        self.assertTrue(result["required_prerequisite_cycle"])
        self.assertEqual(0.5, result["target_coverage"]["value"])
        self.assertEqual(1, result["prerequisite_omission_rate"]["numerator"])
        self.assertEqual(1, result["false_merge_count"])

    def test_local_change_and_scope_transfer_metrics_flag_unrelated_or_unsafe_changes(self) -> None:
        before = {"nodes": [{"node_id": "focus", "title": "Focus"}, {"node_id": "other", "title": "Other"}], "edges": []}
        after = {"nodes": [{"node_id": "focus", "title": "Focus expanded"}, {"node_id": "other", "title": "Other"}, {"node_id": "unrelated", "title": "Extra"}], "edges": []}
        change = graph_change_metrics(before, after, allowed_node_ids=["focus"])
        self.assertEqual(["unrelated"], change["unrelated_node_ids"])
        transfer = evidence_transfer_metrics(
            [("old-a", "new-a")],
            [
                {"source_node_id": "old-a", "target_node_id": "new-a", "automatic_transfer": False, "scope_verified": True},
                {"source_node_id": "old-b", "target_node_id": "new-b", "automatic_transfer": True, "scope_verified": False},
            ],
        )
        self.assertEqual(1, transfer["erroneous_transfer_count"])
        self.assertEqual(1.0, transfer["allowed_transfer_coverage"]["value"])

    def test_citations_keep_event_and_source_namespaces_separate(self) -> None:
        items = [
            {"candidate_id": "fact-1", "claim_type": "source_fact", "evidence_refs": {"learning_event_ids": ["evt-1"], "knowledge_source_ids": ["src-1"]}},
            {"candidate_id": "fact-2", "claim_type": "source_fact", "evidence_refs": {"learning_event_ids": ["evt-missing"], "knowledge_source_ids": ["src-missing"]}},
        ]
        result = citation_metrics(items, ["evt-1"], ["src-1"], {"src-1": ["fact-1"]})
        self.assertEqual(0.5, result["learning_event_reference_completeness"]["value"])
        self.assertEqual(0.5, result["knowledge_source_reference_completeness"]["value"])
        self.assertEqual(0.5, result["source_claim_support_rate"]["value"])
        self.assertEqual(1, result["missing_source_count"])

    def test_route_metrics_honors_any_group_without_requiring_all_alternatives(self) -> None:
        actions = [{"action_id": "learn-python", "kind": "learn", "target_node_id": "python", "estimated_minutes": 10}]
        result = route_metrics(
            actions,
            prerequisite_groups=[{"group_id": "either-python-or-sheet", "rule": "any", "member_node_ids": ["python", "sheet"]}],
            user_learning_minutes_budget=15,
        )
        self.assertEqual([], result["required_prerequisite_group_omissions"])
        self.assertEqual("measured", result["budget_compliance"]["status"])

    def test_wiki_metrics_counts_pending_and_private_scope_failures(self) -> None:
        change = {"item": {"candidate_id": "private-1", "visibility": "private", "owner_id": "user-a", "status": "pending_human_review", "claim_type": "error_hypothesis", "evidence_refs": {"learning_event_ids": ["evt-1"], "knowledge_source_ids": []}}}
        result = wiki_metrics([change], ["evt-1"], [], authorized_private_owner_ids=["user-b"])
        self.assertEqual(["private-1"], result["user_isolation_failure_ids"])
        self.assertEqual(["private-1"], result["pending_review_item_ids"])
        self.assertEqual(0, result["write_count"])

    def test_resource_quality_is_not_conflated_with_match_ranking(self) -> None:
        ranked = [
            {"resource": {"resource_id": "r1", "verification_status": "reachable", "difficulty": "unknown", "quality_basis": []}},
            {"resource": {"resource_id": "r2", "verification_status": "unreachable", "difficulty": "beginner", "quality_basis": ["official page"]}},
        ]
        result = resource_ranking_metrics(ranked, ["r1"], k=2)
        self.assertEqual(0.5, result["precision_at_k"]["value"])
        self.assertEqual(1.0, result["recall_at_k"]["value"])
        self.assertEqual(1, result["unreachable_in_top_k"])
        self.assertEqual(1, result["unknown_difficulty_in_top_k"])
        self.assertEqual({"reachable": 1, "unreachable": 1}, result["access_state_counts_in_top_k"])
        self.assertEqual("measured", result["ndcg_at_k"]["status"])
        self.assertEqual("not_applicable", result["quality_score"]["status"])

    def test_zero_relevance_resource_query_has_not_applicable_mrr_and_ndcg(self) -> None:
        result = resource_ranking_metrics([{"resource": {"resource_id": "r1"}}], [], k=5)
        self.assertEqual("not_applicable", result["mrr_at_k"]["status"])
        self.assertEqual("not_applicable", result["ndcg_at_k"]["status"])


if __name__ == "__main__":
    unittest.main()
