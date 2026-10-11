from __future__ import annotations

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.wiki_compilation.api import compile_wiki  # noqa: E402
from skillsmap_algorithms.wiki_compilation.lifecycle import (  # noqa: E402
    METHOD_VERSION,
    propose_wiki_invalidation_updates,
    propose_wiki_restore,
    validate_wiki_proposal_binding,
    validate_wiki_snapshot,
)


CUTOFF = "2026-10-11T12:00:00Z"


def wiki_snapshot(*, items=None, version=4, visibility="private", applied=None):
    return {
        "wiki_id": "wiki-user-a" if visibility == "private" else "wiki-domain-web",
        "owner_id": "user-a" if visibility == "private" else "domain-web",
        "visibility": visibility,
        "version": version,
        "history_cutoff": CUTOFF,
        "items": deepcopy(items or []),
        **({"applied_proposal_ids": list(applied)} if applied is not None else {}),
    }


def event(event_id="evt-1", **changes):
    result = {
        "event_id": event_id,
        "event_version": "event-v1",
        "recorded_at": "2026-10-11T10:00:00Z",
        "occurred_at": "2026-10-11T09:00:00Z",
        "supersedes_event_id": None,
        "status": "current",
        "is_current": True,
    }
    result.update(changes)
    return result


def source(source_id="src-1", **changes):
    result = {
        "source_id": source_id,
        "source_version": "source-v1",
        "status": "active",
        "is_current": True,
        "verification_status": "reachable",
        "review_status": "human_reviewed",
        "reviewed_claim_ids": ["claim-1"],
    }
    result.update(changes)
    return result


def wiki_item(*, item_id="item-1", version=1, status="paused", source_refs=None,
              event_refs=None, claim_type="source_fact", evidence_bindings=None,
              fact_key="fact-1", claim_text="Stable claim", visibility="private",
              restricted=None, **extra):
    item = {
        "item_id": item_id,
        "version": version,
        "status": status,
        "candidate_id": "claim-1",
        "claim_type": claim_type,
        "visibility": visibility,
        "owner_id": "user-a" if visibility == "private" else None,
        "fact_key": fact_key,
        "claim_text": claim_text,
        "evidence_refs": {
            "learning_event_ids": list(event_refs or []),
            "knowledge_source_ids": list(source_refs or []),
        },
        "evidence_bindings": deepcopy(evidence_bindings or {
            "learning_events": [{"event_id": ref, "version": "event-v1"} for ref in (event_refs or [])],
            "knowledge_sources": [{"source_id": ref, "version": "source-v1"} for ref in (source_refs or [])],
        }),
        "restricted_audit_event_refs": list(restricted or []),
    }
    item.update(extra)
    return item


def private_auth(**overrides):
    result = {
        "can_write_private_wiki": True,
        "private_wiki_owner_id": "user-a",
        "authorized_event_owner_id": "user-a",
        "can_publish_domain_wiki": False,
        "consent_allows_publication": False,
        "deidentification_reviewed": False,
    }
    result.update(overrides)
    return result


class WikiLifecycleTests(unittest.TestCase):
    def test_snapshot_requires_identity_owner_versions_cutoff_and_unique_items(self):
        valid = wiki_snapshot(items=[wiki_item()])
        self.assertEqual(validate_wiki_snapshot(valid)["status"], "ok")
        missing = deepcopy(valid)
        missing.pop("history_cutoff")
        self.assertEqual(validate_wiki_snapshot(missing)["status"], "needs_input")
        invalid = deepcopy(valid)
        invalid["version"] = True
        self.assertIn("wiki_version_invalid", validate_wiki_snapshot(invalid)["reason_codes"])
        duplicated = wiki_snapshot(items=[wiki_item(), wiki_item()])
        self.assertIn("duplicate_wiki_item_identity:item-1", validate_wiki_snapshot(duplicated)["reason_codes"])
        conflicted = wiki_snapshot(items=[wiki_item(), wiki_item(claim_text="other")])
        self.assertIn("conflicting_wiki_item_identity:item-1", validate_wiki_snapshot(conflicted)["reason_codes"])

    def test_compile_binds_proposal_and_rejects_stale_or_future_base_versions(self):
        snapshot = wiki_snapshot(version=5)
        candidate = {"candidate_id": "claim-1", "claim_type": "source_fact", "visibility": "private",
                     "owner_id": "user-a", "claim_text": "Stable claim", "fact_key": "fact-1", "source_refs": ["src-1"]}
        sources = [source()]
        stale = compile_wiki({"wiki_snapshot": snapshot, "base_wiki_version": 4, "events": [],
                              "knowledge_sources": sources, "candidates": [candidate],
                              "authorization_context": private_auth()})
        self.assertEqual(stale["status"], "needs_review")
        self.assertEqual(stale["version_state"], "stale")
        ahead = compile_wiki({"wiki_snapshot": snapshot, "base_wiki_version": 6, "events": [],
                              "knowledge_sources": sources, "candidates": [candidate],
                              "authorization_context": private_auth()})
        self.assertEqual(ahead["version_state"], "conflict")
        compiled = compile_wiki({"wiki_snapshot": snapshot, "events": [], "knowledge_sources": sources,
                                 "candidates": [candidate], "authorization_context": private_auth()})
        proposal = compiled["changes"][0]["item"]
        self.assertEqual(proposal["base_wiki_version"], 5)
        self.assertEqual(proposal["wiki_id"], snapshot["wiki_id"])
        self.assertEqual(proposal["wiki_owner_id"], snapshot["owner_id"])
        self.assertTrue(proposal["proposal_id"].startswith("wiki-proposal-"))
        self.assertEqual(proposal["evidence_bindings"]["knowledge_sources"], [{"source_id": "src-1", "version": "source-v1"}])

    def test_explicit_base_version_without_authorized_snapshot_needs_input(self):
        result = compile_wiki({"base_wiki_version": 4, "events": [], "knowledge_sources": [], "candidates": []})
        self.assertEqual(result["status"], "needs_input")
        self.assertIn("base_wiki_version_requires_authorized_wiki_snapshot", result["warnings"])

    def test_history_cutoff_excludes_later_events_and_missing_timestamps(self):
        snapshot = wiki_snapshot()
        later = event("evt-late", recorded_at="2026-10-11T12:01:00Z")
        missing = {"event_id": "evt-no-time"}
        candidate = {"candidate_id": "summary-1", "claim_type": "event_summary", "visibility": "private",
                     "owner_id": "user-a", "event_refs": ["evt-late"], "source_refs": []}
        result = compile_wiki({"wiki_snapshot": snapshot, "events": [later, missing], "knowledge_sources": [],
                               "candidates": [candidate], "authorization_context": private_auth()})
        self.assertEqual([], result["changes"])
        self.assertIn("event_after_history_cutoff_excluded:evt-late", result["warnings"])
        self.assertIn("event_timestamp_missing_or_invalid_excluded:evt-no-time", result["warnings"])
        self.assertIn("missing_or_conflicted_learning_event_reference", result["rejected"][0]["reason_codes"])

    def test_compile_does_not_resolve_duplicate_existing_item_identity_by_overwrite(self):
        snapshot = wiki_snapshot(items=[wiki_item(status="active"), wiki_item(claim_text="other")])
        result = compile_wiki({"wiki_snapshot": snapshot, "events": [], "knowledge_sources": [], "candidates": []})
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual([], result["changes"])

    def test_proposal_binding_accepts_only_exact_current_version_and_is_idempotent(self):
        snapshot = wiki_snapshot()
        candidate = {"candidate_id": "claim-1", "claim_type": "source_fact", "visibility": "private",
                     "owner_id": "user-a", "claim_text": "Stable claim", "fact_key": "fact-1", "source_refs": ["src-1"]}
        compiled = compile_wiki({"wiki_snapshot": snapshot, "events": [], "knowledge_sources": [source()],
                                 "candidates": [candidate], "authorization_context": private_auth()})
        item = compiled["changes"][0]["item"]
        accepted = validate_wiki_proposal_binding(item, snapshot)
        self.assertEqual(accepted["status"], "accepted")
        self.assertFalse(accepted["write_performed"])
        applied = wiki_snapshot(applied=[item["proposal_id"]])
        self.assertEqual(validate_wiki_proposal_binding(item, applied)["status"], "duplicate")
        expired = wiki_snapshot(version=5)
        self.assertEqual(validate_wiki_proposal_binding(item, expired)["status"], "expired")
        wrong_owner = deepcopy(item)
        wrong_owner["wiki_owner_id"] = "user-b"
        self.assertEqual(validate_wiki_proposal_binding(wrong_owner, snapshot)["status"], "conflict")

    def test_correction_proposal_binds_target_item_version(self):
        prior = wiki_item(item_id="item-old", version=2, status="active", claim_text="Old claim")
        snapshot = wiki_snapshot(items=[prior])
        correction = {"candidate_id": "correction-1", "claim_type": "correction", "visibility": "private",
                      "owner_id": "user-a", "claim_text": "Corrected claim", "fact_key": "fact-1",
                      "source_refs": ["src-1"], "event_refs": [], "correction_of": "item-old"}
        compiled = compile_wiki({"wiki_snapshot": snapshot, "events": [],
            "knowledge_sources": [source(reviewed_claim_ids=["correction-1"])], "candidates": [correction],
            "authorization_context": private_auth()})
        proposal = compiled["changes"][0]["item"]
        self.assertEqual(proposal["supersedes_item_version"], 2)
        self.assertEqual(validate_wiki_proposal_binding(proposal, snapshot)["status"], "accepted")
        changed = wiki_snapshot(items=[{**prior, "version": 3}])
        self.assertEqual(validate_wiki_proposal_binding(proposal, changed)["status"], "expired")

    def test_same_version_fact_conflict_and_concurrent_correction_are_not_overwritten(self):
        snapshot = wiki_snapshot(items=[wiki_item(status="active", claim_text="Old claim")])
        proposal = {"proposal_id": "proposal-new", "candidate_id": "candidate-new", "wiki_id": snapshot["wiki_id"],
                    "wiki_owner_id": snapshot["owner_id"], "visibility": "private", "base_wiki_version": 4,
                    "history_cutoff": CUTOFF, "claim_text": "Different claim", "fact_key": "fact-1",
                    "supersedes_item_id": None, "supersedes_item_version": None}
        result = validate_wiki_proposal_binding(proposal, snapshot)
        self.assertEqual(result["status"], "conflict")
        changed = wiki_snapshot(version=5, items=[wiki_item(version=2, status="active", claim_text="Corrected")])
        self.assertEqual(validate_wiki_proposal_binding(proposal, changed)["status"], "expired")

    def test_missing_reference_is_unknown_but_explicit_revocation_proposes_withdrawal(self):
        item = wiki_item(source_refs=["src-gone"])
        snapshot = wiki_snapshot(items=[item])
        missing = propose_wiki_invalidation_updates(snapshot, events=[], knowledge_sources=[])
        self.assertEqual(missing["actions"][0]["operation"], "pause_for_review")
        self.assertIn("reference_absent_from_current_snapshot_unknown", missing["actions"][0]["reason_codes"])
        self.assertEqual(["source:src-gone"], missing["actions"][0]["unknown_refs"])
        revoked = propose_wiki_invalidation_updates(snapshot, events=[], knowledge_sources=[source("src-gone", status="revoked", is_current=False)])
        self.assertEqual(revoked["actions"][0]["operation"], "propose_withdrawal")
        self.assertTrue(revoked["actions"][0]["history_preserved"])

    def test_source_content_change_and_event_correction_propose_pause_and_recompile(self):
        source_item = wiki_item(source_refs=["src-1"])
        source_updates = propose_wiki_invalidation_updates(wiki_snapshot(items=[source_item]), events=[],
                                                           knowledge_sources=[source(source_version="source-v2")])
        self.assertEqual(source_updates["actions"][0]["operation"], "pause_and_recompile")
        self.assertIn("evidence_content_version_changed", source_updates["actions"][0]["reason_codes"])

        event_item = wiki_item(claim_type="event_summary", source_refs=[], event_refs=["evt-old"], fact_key=None)
        correction = event("evt-new", supersedes_event_id="evt-old", event_version="event-v2")
        event_updates = propose_wiki_invalidation_updates(wiki_snapshot(items=[event_item]),
            events=[event("evt-old"), correction], knowledge_sources=[])
        self.assertEqual(event_updates["actions"][0]["operation"], "pause_and_recompile")
        self.assertEqual(event_updates["actions"][0]["corrected_event_links"], [{"old_event_id": "evt-old", "replacement_event_id": "evt-new"}])

    def test_unreachable_access_is_not_misreported_as_bad_content_or_revocation(self):
        item = wiki_item(source_refs=["src-1"])
        result = propose_wiki_invalidation_updates(wiki_snapshot(items=[item]), events=[],
            knowledge_sources=[source(verification_status="unreachable")])
        self.assertEqual(result["actions"][0]["operation"], "pause_and_recompile")
        self.assertIn("source_access_unavailable_content_not_determined", result["actions"][0]["reason_codes"])
        self.assertEqual([], result["actions"][0]["invalid_refs"])
        restore_item = wiki_item(item_id="restore-unreachable", status="paused", source_refs=["src-1"])
        restore = propose_wiki_restore(wiki_snapshot(items=[restore_item]), item_id="restore-unreachable",
            base_wiki_version=4, events=[], knowledge_sources=[source(verification_status="unreachable")],
            authorization_context=private_auth())
        self.assertEqual(restore["status"], "needs_review")

    def test_duplicate_source_conflict_pauses_and_late_correction_is_not_claimed_current(self):
        item = wiki_item(source_refs=["src-1"])
        conflicting = source("src-1", source_version="v2")
        conflicted = propose_wiki_invalidation_updates(wiki_snapshot(items=[item]), events=[],
            knowledge_sources=[source(), conflicting])
        self.assertEqual(conflicted["actions"][0]["operation"], "pause_for_review")
        self.assertIn("evidence_identity_conflict", conflicted["actions"][0]["reason_codes"])
        old = wiki_item(claim_type="event_summary", source_refs=[], event_refs=["evt-old"], fact_key=None)
        late_correction = event("evt-new", supersedes_event_id="evt-old", recorded_at="2026-10-11T12:01:00Z")
        after_cutoff = propose_wiki_invalidation_updates(wiki_snapshot(items=[old]),
            events=[event("evt-old"), late_correction], knowledge_sources=[])
        self.assertEqual([], after_cutoff["actions"])
        newer_snapshot = wiki_snapshot(items=[old])
        newer_snapshot["history_cutoff"] = "2026-10-11T12:02:00Z"
        after_cutoff = propose_wiki_invalidation_updates(newer_snapshot,
            events=[event("evt-old"), late_correction], knowledge_sources=[])
        self.assertEqual("evt-new", after_cutoff["actions"][0]["corrected_event_links"][0]["replacement_event_id"])

    def test_restore_requires_current_authorization_and_preserves_review_gate(self):
        item = wiki_item(item_id="item-restore", source_refs=["src-1"], status="withdrawn")
        snapshot = wiki_snapshot(items=[item])
        ready = propose_wiki_restore(snapshot, item_id="item-restore", base_wiki_version=4, events=[],
            knowledge_sources=[source()], authorization_context=private_auth())
        self.assertEqual(ready["status"], "proposal_ready")
        self.assertEqual(ready["status_after_proposal"], "pending_human_review")
        self.assertFalse(ready["write_performed"])
        denied = propose_wiki_restore(snapshot, item_id="item-restore", base_wiki_version=4, events=[],
            knowledge_sources=[source()], authorization_context=private_auth(private_wiki_owner_id="user-b"))
        self.assertEqual(denied["status"], "blocked")
        stale = propose_wiki_restore(snapshot, item_id="item-restore", base_wiki_version=3, events=[],
            knowledge_sources=[source()], authorization_context=private_auth())
        self.assertEqual(stale["status"], "expired")

    def test_restore_blocks_revoked_or_changed_evidence_and_current_conflict(self):
        item = wiki_item(item_id="item-restore", source_refs=["src-1"], status="paused")
        snapshot = wiki_snapshot(items=[item])
        revoked = propose_wiki_restore(snapshot, item_id="item-restore", base_wiki_version=4, events=[],
            knowledge_sources=[source("src-1", status="revoked", is_current=False)], authorization_context=private_auth())
        self.assertEqual(revoked["status"], "blocked")
        changed = propose_wiki_restore(snapshot, item_id="item-restore", base_wiki_version=4, events=[],
            knowledge_sources=[source("src-1", source_version="source-v2")], authorization_context=private_auth())
        self.assertEqual(changed["status"], "needs_review")
        conflict_snapshot = wiki_snapshot(items=[item, wiki_item(item_id="current-fix", version=2, status="active", claim_text="Corrected claim")])
        conflict = propose_wiki_restore(conflict_snapshot, item_id="item-restore", base_wiki_version=4, events=[],
            knowledge_sources=[source()], authorization_context=private_auth())
        self.assertEqual(conflict["status"], "conflict")

    def test_restore_cannot_revive_revoked_domain_consent_or_missing_sources(self):
        domain_item = wiki_item(item_id="domain-old", status="withdrawn", visibility="domain", source_refs=["src-1"],
                                restricted=["private-event"], owner_id=None)
        snapshot = wiki_snapshot(items=[domain_item], visibility="domain")
        revoked = propose_wiki_restore(snapshot, item_id="domain-old", base_wiki_version=4, events=[],
            knowledge_sources=[source()], authorization_context={"can_publish_domain_wiki": True, "consent_revoked": True})
        self.assertEqual(revoked["status"], "blocked")
        consent_denied = propose_wiki_restore(snapshot, item_id="domain-old", base_wiki_version=4, events=[],
            knowledge_sources=[source()], authorization_context={"can_publish_domain_wiki": True, "consent_allows_publication": False})
        self.assertEqual(consent_denied["status"], "blocked")
        invalidation = propose_wiki_invalidation_updates(snapshot, events=[], knowledge_sources=[source()],
            authorization_context={"consent_allows_publication": False})
        self.assertEqual(invalidation["actions"][0]["operation"], "propose_withdrawal")
        self.assertIn("domain_publication_consent_not_currently_authorized", invalidation["actions"][0]["reason_codes"])
        missing = propose_wiki_restore(wiki_snapshot(items=[wiki_item(item_id="x", status="paused", source_refs=["missing"])]),
            item_id="x", base_wiki_version=4, events=[], knowledge_sources=[], authorization_context=private_auth())
        self.assertEqual(missing["status"], "needs_input")

    def test_restore_uses_the_snapshot_history_cutoff_for_event_corrections(self):
        item = wiki_item(item_id="event-restore", status="paused", claim_type="event_summary",
                         event_refs=["evt-old"], source_refs=[], fact_key=None)
        snapshot = wiki_snapshot(items=[item])
        old = event("evt-old")
        later = event("evt-new", event_version="event-v2", supersedes_event_id="evt-old",
                      recorded_at="2026-10-11T12:01:00Z", occurred_at="2026-10-11T12:00:30Z")
        at_old_cutoff = propose_wiki_restore(snapshot, item_id="event-restore", base_wiki_version=4,
            events=[old, later], knowledge_sources=[], authorization_context=private_auth())
        self.assertEqual(at_old_cutoff["status"], "proposal_ready")
        newer = wiki_snapshot(items=[item])
        newer["history_cutoff"] = "2026-10-11T12:02:00Z"
        after_correction = propose_wiki_restore(newer, item_id="event-restore", base_wiki_version=4,
            events=[old, later], knowledge_sources=[], authorization_context=private_auth())
        self.assertEqual(after_correction["status"], "blocked")
        self.assertIn("restore_event_reference_has_been_corrected", after_correction["reason_codes"])

    def test_restore_source_fact_requires_a_knowledge_source(self):
        item = wiki_item(item_id="source-fact-without-source", status="paused",
                         claim_type="source_fact", event_refs=["evt-1"], source_refs=[])
        result = propose_wiki_restore(wiki_snapshot(items=[item]), item_id=item["item_id"],
            base_wiki_version=4, events=[event("evt-1")], knowledge_sources=[],
            authorization_context=private_auth())
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("source_fact_restore_has_no_knowledge_source", result["reason_codes"])

    def test_domain_restore_rechecks_restricted_audit_events_in_current_snapshot(self):
        item = wiki_item(item_id="domain-event-backed", status="withdrawn", visibility="domain",
                         owner_id=None, claim_type="source_fact", source_refs=["src-1"],
                         restricted=["private-event"], evidence_bindings={
                             "learning_events": [{"event_id": "private-event", "version": "event-v1"}],
                             "knowledge_sources": [{"source_id": "src-1", "version": "source-v1"}],
                         })
        snapshot = wiki_snapshot(items=[item], visibility="domain")
        auth = {"can_publish_domain_wiki": True, "consent_allows_publication": True,
                "deidentification_reviewed": True}
        missing = propose_wiki_restore(snapshot, item_id=item["item_id"], base_wiki_version=4,
            events=[], knowledge_sources=[source()], authorization_context=auth)
        self.assertEqual(missing["status"], "needs_input")
        self.assertIn("restore_event_reference_missing_from_snapshot", missing["reason_codes"])
        current = propose_wiki_restore(snapshot, item_id=item["item_id"], base_wiki_version=4,
            events=[event("private-event")], knowledge_sources=[source()], authorization_context=auth)
        self.assertEqual(current["status"], "proposal_ready")

    def test_unknown_event_state_blocks_restore_and_pauses_existing_item(self):
        unknown = event(status=None, is_current=None)
        item = wiki_item(claim_type="event_summary", event_refs=["evt-1"])
        snapshot = wiki_snapshot(items=[item])
        restored = propose_wiki_restore(snapshot, item_id=item["item_id"], base_wiki_version=4,
            events=[unknown], knowledge_sources=[], authorization_context=private_auth())
        self.assertEqual(restored["status"], "needs_input")
        self.assertIn("restore_event_current_state_unknown", restored["reason_codes"])
        item["status"] = "published"
        updates = propose_wiki_invalidation_updates(wiki_snapshot(items=[item]),
            events=[unknown], knowledge_sources=[], authorization_context=private_auth())
        self.assertEqual(updates["actions"][0]["operation"], "pause_for_review")
        self.assertIn("event_current_state_unknown", updates["actions"][0]["reason_codes"])

    def test_domain_direct_private_event_refs_are_not_a_valid_public_snapshot(self):
        item = wiki_item(claim_type="event_summary", event_refs=["evt-1"], visibility="domain")
        snapshot = wiki_snapshot(items=[item], visibility="domain")
        self.assertEqual(validate_wiki_snapshot(snapshot)["status"], "needs_review")
        result = propose_wiki_restore(snapshot, item_id=item["item_id"], base_wiki_version=4,
            events=[event()], knowledge_sources=[], authorization_context={"can_publish_domain_wiki": True})
        self.assertNotEqual(result["status"], "proposal_ready")

    def test_missing_domain_consent_pauses_without_claiming_revocation(self):
        item = wiki_item(claim_type="event_summary", restricted=["evt-1"], visibility="domain",
            status="published", evidence_bindings={"learning_events": [{"event_id": "evt-1", "version": "event-v1"}], "knowledge_sources": []})
        updates = propose_wiki_invalidation_updates(wiki_snapshot(items=[item], visibility="domain"),
            events=[event()], knowledge_sources=[], authorization_context={"can_publish_domain_wiki": True})
        self.assertEqual(updates["actions"][0]["operation"], "pause_for_review")
        self.assertIn("current_event_consent_and_deidentification_required", updates["actions"][0]["reason_codes"])

    def test_fixture_is_versioned_and_never_asserts_human_review(self):
        fixture_path = REPO / "data" / "fixtures" / "member-b-wiki-lifecycle-v2.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        self.assertEqual(fixture["dataset_id"], "member-b-wiki-lifecycle-v2")
        self.assertTrue(fixture["cases"])
        self.assertTrue(all(case["review_status"] == "pending_expert_review" for case in fixture["cases"]))
        self.assertEqual(METHOD_VERSION, "wiki-lifecycle-proposals-v1.0.0")


if __name__ == "__main__":
    unittest.main()
