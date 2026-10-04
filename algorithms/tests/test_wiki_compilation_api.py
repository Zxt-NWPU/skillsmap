from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.wiki_compilation.api import compile_wiki  # noqa: E402


def event(event_id: str = "evt-1") -> dict:
    return {
        "event_id": event_id,
        "goal_id": "goal-1",
        "node_id": "dom-query",
        "scope": {"capability_id": "dom-query", "coverage": ["DOM query selection"], "depth": "basic", "context": "browser"},
        "kind": "assessment",
        "note": "PRIVATE RAW NOTE MUST NOT BE COPIED",
        "occurred_at": "2026-10-01T10:00:00Z",
        "recorded_at": "2026-10-01T10:01:00Z",
        "supersedes_event_id": None,
        "assessment": {"check_id": "check-1", "rubric_version": "r1", "result": "passed", "grading_mode": "deterministic", "independence": "independent", "coverage": ["DOM query selection"]},
    }


def authorization(**overrides) -> dict:
    result = {"can_write_private_wiki": True, "private_wiki_owner_id": "user-a", "authorized_event_owner_id": "user-a", "can_publish_domain_wiki": False, "consent_allows_publication": False, "deidentification_reviewed": False}
    result.update(overrides)
    return result


class WikiCompilationApiTests(unittest.TestCase):
    def test_private_event_summary_deduplicates_and_does_not_copy_raw_note(self) -> None:
        candidate = {"candidate_id": "summary-1", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-a", "event_refs": ["evt-1"], "source_refs": []}
        result = compile_wiki({"authorization_context": authorization(), "events": [event(), event()], "knowledge_sources": [], "candidates": [candidate]})
        item = result["changes"][0]["item"]
        self.assertIn("result=passed", item["claim_text"])
        self.assertNotIn("PRIVATE RAW NOTE", item["claim_text"])
        self.assertEqual(["evt-1"], item["evidence_refs"]["learning_event_ids"])
        self.assertEqual([], item["evidence_refs"]["knowledge_source_ids"])
        self.assertEqual(1, result["deduplication"]["duplicate_event_count"])
        self.assertEqual("proposed", item["status"])
        self.assertFalse(result["write_performed"])

    def test_same_event_id_with_different_payload_is_rejected(self) -> None:
        changed = event()
        changed["note"] = "different payload"
        candidate = {"candidate_id": "summary-1", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-a", "event_refs": ["evt-1"]}
        result = compile_wiki({"authorization_context": authorization(), "events": [event(), changed], "knowledge_sources": [], "candidates": [candidate]})
        self.assertEqual([], result["changes"])
        self.assertIn("missing_or_conflicted_learning_event_reference", result["rejected"][0]["reason_codes"])

    def test_reviewed_source_fact_has_separate_knowledge_source_reference(self) -> None:
        source = {"source_id": "src-mdn", "review_status": "human_reviewed", "reviewed_claim_ids": ["claim-1"], "is_current": True, "verification_status": "reachable", "reviewed_scope": "event listener syntax"}
        candidate = {"candidate_id": "claim-1", "claim_type": "source_fact", "visibility": "domain", "claim_text": "The reviewed page covers event listeners.", "fact_key": "mdn-event-listeners-v1", "source_refs": ["src-mdn"], "event_refs": []}
        context = {"authorization_context": authorization(can_publish_domain_wiki=True), "events": [], "knowledge_sources": [source], "candidates": [candidate]}
        result = compile_wiki(context)
        item = result["changes"][0]["item"]
        self.assertEqual([], item["evidence_refs"]["learning_event_ids"])
        self.assertEqual(["src-mdn"], item["evidence_refs"]["knowledge_source_ids"])
        self.assertEqual("reviewed_source_support_recorded", item["evidence_status"])

    def test_source_fact_without_reviewed_current_support_is_rejected(self) -> None:
        source = {"source_id": "src", "review_status": "human_reviewed", "reviewed_claim_ids": ["another"], "verification_status": "reachable"}
        candidate = {"candidate_id": "claim-1", "claim_type": "source_fact", "visibility": "domain", "claim_text": "A claim", "source_refs": ["src"]}
        result = compile_wiki({"authorization_context": authorization(can_publish_domain_wiki=True), "knowledge_sources": [source], "events": [], "candidates": [candidate]})
        self.assertEqual([], result["changes"])
        self.assertIn("knowledge_source_not_reviewed_for_claim_or_not_current", result["rejected"][0]["reason_codes"])

    def test_conflicting_claims_in_the_same_batch_are_both_marked_pending(self) -> None:
        source = {"source_id": "src", "review_status": "human_reviewed", "reviewed_claim_ids": ["claim-a", "claim-b"], "is_current": True}
        candidates = [
            {"candidate_id": "claim-a", "claim_type": "source_fact", "visibility": "domain", "claim_text": "Option X exists.", "fact_key": "option-x", "source_refs": ["src"]},
            {"candidate_id": "claim-b", "claim_type": "source_fact", "visibility": "domain", "claim_text": "Option X was removed.", "fact_key": "option-x", "source_refs": ["src"]},
        ]
        result = compile_wiki({"authorization_context": authorization(can_publish_domain_wiki=True), "knowledge_sources": [source], "events": [], "candidates": candidates})
        self.assertEqual(2, len(result["changes"]))
        self.assertTrue(all(change["item"]["status"] == "conflict_pending_review" for change in result["changes"]))
        self.assertIn("claim-b", result["changes"][0]["item"]["conflicts_with_item_ids"])

    def test_model_error_reason_stays_hypothesis_and_pending(self) -> None:
        candidate = {"candidate_id": "cause-1", "claim_type": "error_hypothesis", "visibility": "private", "owner_id": "user-a", "claim_text": "Maybe event propagation was misunderstood.", "event_refs": ["evt-1"], "origin": "model_generated"}
        result = compile_wiki({"authorization_context": authorization(), "events": [event()], "knowledge_sources": [], "candidates": [candidate]})
        item = result["changes"][0]["item"]
        self.assertEqual("pending_human_review", item["status"])
        self.assertEqual("hypothesis_not_causal_evidence", item["evidence_status"])
        self.assertNotIn("confirmed", item["status"])

    def test_conflict_and_correction_are_appended_not_overwritten(self) -> None:
        existing = {"version": 4, "items": [{"item_id": "fact-old", "fact_key": "api-option", "claim_text": "Option X is accepted.", "version": 1}]}
        source = {"source_id": "src-new", "review_status": "human_reviewed", "reviewed_claim_ids": ["claim-new", "correction-1"], "is_current": True}
        new_fact = {"candidate_id": "claim-new", "claim_type": "source_fact", "visibility": "domain", "claim_text": "Option X was removed.", "fact_key": "api-option", "source_refs": ["src-new"]}
        correction = {"candidate_id": "correction-1", "claim_type": "correction", "visibility": "domain", "claim_text": "Option X was removed.", "source_refs": ["src-new"], "correction_of": "fact-old"}
        result = compile_wiki({"authorization_context": authorization(can_publish_domain_wiki=True), "existing_wiki": existing, "knowledge_sources": [source], "events": [], "candidates": [new_fact, correction]})
        conflict = next(item["item"] for item in result["changes"] if item["item"]["candidate_id"] == "claim-new")
        fixed = next(item["item"] for item in result["changes"] if item["item"]["candidate_id"] == "correction-1")
        self.assertEqual("conflict_pending_review", conflict["status"])
        self.assertEqual(["fact-old"], conflict["conflicts_with_item_ids"])
        self.assertEqual("fact-old", fixed["supersedes_item_id"])
        self.assertEqual(4, fixed["base_wiki_version"])

    def test_private_owner_mismatch_and_unresolved_reference_are_rejected(self) -> None:
        candidate = {"candidate_id": "summary", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-b", "event_refs": ["missing"]}
        result = compile_wiki({"authorization_context": authorization(), "events": [event()], "candidates": [candidate]})
        reasons = set(result["rejected"][0]["reason_codes"])
        self.assertIn("private_wiki_owner_mismatch", reasons)
        self.assertIn("missing_or_conflicted_learning_event_reference", reasons)

    def test_public_event_requires_consent_and_deidentification(self) -> None:
        candidate = {"candidate_id": "public-summary", "claim_type": "event_summary", "visibility": "domain", "event_refs": ["evt-1"]}
        rejected = compile_wiki({"authorization_context": authorization(can_publish_domain_wiki=True), "events": [event()], "candidates": [candidate]})
        self.assertEqual([], rejected["changes"])
        accepted_for_review = compile_wiki({"authorization_context": authorization(can_publish_domain_wiki=True, consent_allows_publication=True, deidentification_reviewed=True), "events": [event()], "candidates": [candidate]})
        item = accepted_for_review["changes"][0]["item"]
        self.assertEqual([], item["evidence_refs"]["learning_event_ids"])
        self.assertEqual(["evt-1"], item["restricted_audit_event_refs"])
        self.assertEqual("pending_human_review", item["status"])


if __name__ == "__main__":
    unittest.main()
