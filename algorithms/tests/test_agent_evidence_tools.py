from __future__ import annotations

from copy import deepcopy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from skillsmap_algorithms.agent_orchestration.evidence_tools import (
    METHOD_VERSION,
    _scope_matches,
    propose_evidence_next_step,
    transfer_mapping_binding_fingerprint,
)
from skillsmap_algorithms.assessment.api import get_practice_checks
from skillsmap_algorithms.learner_modeling.transfers import projected_event_id


GOAL_ID = "goal-evidence-demo"
NODE_ID = "node-target"
GOAL_VERSION = 2
GRAPH_VERSION = 3
HISTORY_CUTOFF = "2026-10-11T12:00:00Z"


def template_by_id(check_id="check-math-matrix-shape"):
    return deepcopy(next(item for item in get_practice_checks() if item["check_id"] == check_id))


def context_for(*, scope=None, evidence_status="unknown", event_refs=None, templates=None):
    template = template_by_id()
    node_scope = deepcopy(scope if scope is not None else template["scope"])
    ctx = {
        "goal": {"goal_id": GOAL_ID, "goal_version": GOAL_VERSION, "status": "confirmed"},
        "graph": {
            "goal_id": GOAL_ID,
            "goal_version": GOAL_VERSION,
            "graph_version": GRAPH_VERSION,
            "nodes": [{"node_id": NODE_ID, "scope": deepcopy(node_scope)}],
        },
        "graph_release": {
            "goal_id": GOAL_ID,
            "goal_version": GOAL_VERSION,
            "graph_version": GRAPH_VERSION,
            "release_status": "published",
            "review_status": "passed",
        },
        "target_node_id": NODE_ID,
        "capability_state": {
            "state_version": "evidence-ledger-rules-v1",
            "goal_id": GOAL_ID,
            "goal_version": GOAL_VERSION,
            "graph_version": GRAPH_VERSION,
            "history_cutoff": HISTORY_CUTOFF,
            "current_graph_targets": [{
                "goal_id": GOAL_ID,
                "node_id": NODE_ID,
                "scope": deepcopy(node_scope),
                "capability_id": node_scope["capability_id"],
                "matched_scope": {
                    "capability_id": node_scope["capability_id"],
                    "coverage": deepcopy(node_scope["coverage"]),
                    "depth": node_scope["depth"],
                },
                "evidence_status": evidence_status,
                "event_refs": list(event_refs or []),
                "conflicts": [],
                "coverage_status": "matched" if event_refs else "insufficient_or_unmapped",
            }],
        },
        "formal_checks": [],
        "pending_work": [],
        "execution_conditions": {"can_start_formal_check": True},
    }
    if templates is not None:
        return ctx, templates
    return ctx


def check_record(template, *, status="answered", goal_version=GOAL_VERSION,
                 graph_version=GRAPH_VERSION, node_id=NODE_ID, outcome=None,
                 event_ids=None, scope=None, check_version=1):
    check = deepcopy(template)
    check["status"] = status
    if scope is not None:
        check["scope"] = deepcopy(scope)
    return {
        "check_id": "formal-check-row-1",
        "goal_id": GOAL_ID,
        "node_id": node_id,
        "goal_version": goal_version,
        "graph_version": graph_version,
        "check_version": check_version,
        "check": check,
        "outcome": deepcopy(outcome),
        "event_ids": list(event_ids or []),
    }


def passed_outcome(coverage, *, independence="independent", grading_mode="deterministic"):
    return {
        "check_id": "formal-check-row-1",
        "rubric_version": "evidence-test-v1",
        "result": "passed",
        "grading_mode": grading_mode,
        "independence": independence,
        "coverage": list(coverage),
    }


def trusted_transfer_proof(ctx, *, changes=None):
    target_scope = deepcopy(ctx["graph"]["nodes"][0]["scope"])
    source_scope = {**deepcopy(target_scope), "capability_id": "source-" + target_scope["capability_id"]}
    transfer_id = "transfer-server-verified"
    source_goal, source_node, source_event = "goal-source", "node-source", "source-independent-event"
    projected = projected_event_id(transfer_id, source_event)
    check = check_record(template_by_id(), goal_version=1, graph_version=2, node_id=source_node,
                         outcome=passed_outcome(source_scope["coverage"]), event_ids=[source_event], scope=source_scope)
    check["goal_id"] = source_goal
    check["check"]["check_id"] = check["check_id"]
    cutoff = ctx["capability_state"]["history_cutoff"]
    proof = {
        "protocol_version": "trusted-capability-transfer-proof-v1",
        "owner_id": "owner-1",
        "history_cutoff": cutoff,
        "mapping": {
            "transfer_id": transfer_id, "status": "active", "direction": "source_to_target",
            "source_goal_id": source_goal, "source_node_id": source_node,
            "source_goal_version": 1, "source_graph_version": 2,
            "target_goal_id": GOAL_ID, "target_node_id": NODE_ID,
            "target_goal_version": GOAL_VERSION, "target_graph_version": GRAPH_VERSION,
            "source_scope": source_scope, "target_scope": target_scope,
            "review": {"verified_by": "capability_transfers.reviewed", "status": "valid",
                       "reviewer_id": "reviewer-1", "binding_fingerprint": ""},
        },
        "source": {
            "owner_id": "owner-1", "goal_id": source_goal, "node_id": source_node,
            "goal_version": 1, "graph_version": 2, "scope": source_scope,
            "evidence_status": "verified_independent", "coverage_status": "matched",
            "event_refs": [source_event], "conflicts": [], "trusted_event_ids": [source_event],
            "formal_checks": [check],
            "events": [{"event_id": source_event, "node_id": source_node, "scope": source_scope,
                        "recorded_at": "2026-10-11T11:00:00Z", "occurred_at": "2026-10-11T10:59:00Z",
                        "supersedes_event_id": None, "status": "current"}],
            "history_cutoff": cutoff,
        },
        "target": {
            "owner_id": "owner-1", "goal_id": GOAL_ID, "node_id": NODE_ID,
            "goal_version": GOAL_VERSION, "graph_version": GRAPH_VERSION, "scope": target_scope,
            "event_refs": [projected],
            "event_origins": [{"projected_event_id": projected, "source_event_id": source_event}],
            "history_cutoff": cutoff,
        },
    }
    proof["mapping"]["review"]["binding_fingerprint"] = transfer_mapping_binding_fingerprint(proof["mapping"])
    for path, value in (changes or {}).items():
        current = proof
        parts = path.split(".")
        for part in parts[:-1]:
            current = current[part]
        current[parts[-1]] = value
    ctx["capability_state"]["current_graph_targets"][0]["event_refs"] = [projected]
    ctx["capability_state"]["current_graph_targets"][0]["coverage_status"] = "matched"
    return proof


class EvidenceNextStepTests(unittest.TestCase):
    def test_formal_graph_and_first_matching_template_return_request_compatible_proposal(self):
        ctx = context_for()
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "proposal_ready")
        self.assertEqual(result["proposal_type"], "formal_check")
        self.assertEqual(result["selection"]["template_id"], "check-math-matrix-shape")
        self.assertEqual(result["scope"], ctx["graph"]["nodes"][0]["scope"])
        self.assertEqual(set(result["execution_params"]), {"goal_id", "node_id", "scope"})
        self.assertEqual(result["execution_params"]["scope"], ctx["graph"]["nodes"][0]["scope"])
        self.assertTrue(result["proposal_only"])
        self.assertFalse(result["executed"])

    def test_same_capability_but_different_context_is_not_a_formal_match(self):
        target = template_by_id()["scope"]
        target["context"] = "a different learning situation"
        ctx = context_for(scope=target)
        with patch("skillsmap_algorithms.agent_orchestration.evidence_tools.get_practice_checks",
                   return_value=[template_by_id()]):
            result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "unsupported")
        self.assertIn("matching_authored_check_template", result["missing_conditions"])

    def test_template_coverage_larger_than_node_coverage_is_rejected(self):
        offered = template_by_id()
        offered["scope"]["coverage"] = [*offered["scope"]["coverage"], "other-content"]
        ctx = context_for()
        with patch("skillsmap_algorithms.agent_orchestration.evidence_tools.get_practice_checks",
                   return_value=[offered]):
            result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "unsupported")

    def test_template_deeper_than_target_is_rejected(self):
        offered = template_by_id()
        offered["scope"]["depth"] = "deep"
        target = deepcopy(offered["scope"])
        target["depth"] = "basic"
        ctx = context_for(scope=target)
        with patch("skillsmap_algorithms.agent_orchestration.evidence_tools.get_practice_checks",
                   return_value=[offered]):
            result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "unsupported")

    def test_partial_subscope_check_is_proposed_without_claiming_full_node_mastery(self):
        offered = template_by_id()
        offered["scope"]["coverage"] = ["matrix-dimensions"]
        target = deepcopy(offered["scope"])
        target["coverage"].append("matrix-shape-inference")
        ctx = context_for(scope=target)
        with patch("skillsmap_algorithms.agent_orchestration.evidence_tools.get_practice_checks",
                   return_value=[offered]):
            result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "proposal_ready")
        self.assertTrue(result["selection"]["scope_coverage_is_partial"])
        self.assertTrue(any("part of the node scope" in warning for warning in result["warnings"]))

    def test_version_zero_and_missing_published_review_block_formal_check(self):
        ctx = context_for()
        ctx["graph"]["graph_version"] = 0
        ctx["graph"]["working_patch_id"] = "working-patch-1"
        ctx["graph_release"]["graph_version"] = 0
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("formally_released_graph", result["missing_conditions"])

        ctx = context_for()
        ctx["graph_release"]["review_status"] = "pending"
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

    def test_goal_id_goal_version_and_graph_version_mismatches_fail_closed(self):
        cases = []
        ctx = context_for()
        ctx["graph"]["goal_id"] = "another-goal"
        cases.append(ctx)
        ctx = context_for()
        ctx["graph"]["goal_version"] = GOAL_VERSION - 1
        cases.append(ctx)
        ctx = context_for()
        ctx["graph_release"]["graph_version"] = GRAPH_VERSION - 1
        cases.append(ctx)
        ctx = context_for()
        ctx["capability_state"]["graph_version"] = GRAPH_VERSION - 1
        cases.append(ctx)
        for sample in cases:
            with self.subTest(sample=sample):
                self.assertIn(propose_evidence_next_step(sample)["status"], {"needs_review", "needs_input"})

    def test_missing_duplicate_or_invalid_target_node_is_not_guessed(self):
        ctx = context_for()
        ctx["target_node_id"] = "not-present"
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

        ctx = context_for()
        ctx["graph"]["nodes"].append(deepcopy(ctx["graph"]["nodes"][0]))
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

        ctx = context_for()
        ctx["graph"]["nodes"][0]["scope"]["coverage"] = []
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

    def test_unconfirmed_goal_and_unmatched_scope_snapshot_require_review(self):
        ctx = context_for()
        ctx["goal"]["status"] = "draft"
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

        ctx = context_for()
        ctx["capability_state"]["current_graph_targets"][0]["scope"]["context"] = "stale context"
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

    def test_missing_templates_return_unsupported_and_no_generated_question(self):
        ctx = context_for()
        with patch("skillsmap_algorithms.agent_orchestration.evidence_tools.get_practice_checks", return_value=[]):
            result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "unsupported")
        self.assertIsNone(result["execution_params"])
        self.assertTrue(any("human-authored custom-check" in item for item in result["warnings"]))

    def test_self_report_assisted_unknown_and_feedback_do_not_become_independent(self):
        for status in ("self_reported", "assisted_performance", "unknown", "feedback_only", "mock_only"):
            with self.subTest(evidence_status=status):
                ctx = context_for(evidence_status=status, event_refs=[f"{status}-event"])
                result = propose_evidence_next_step(ctx)
                self.assertEqual(result["status"], "proposal_ready")
                self.assertEqual(result["evidence_status"], status)
                self.assertFalse(result["executed"])

    def test_stale_or_unbound_formal_evidence_does_not_satisfy_current_node(self):
        ctx = context_for(evidence_status="unknown")
        template = template_by_id()
        ctx["formal_checks"] = [check_record(
            template,
            goal_version=GOAL_VERSION - 1,
            graph_version=GRAPH_VERSION - 1,
            outcome=passed_outcome(template["scope"]["coverage"]),
            event_ids=["old-reviewed-event"],
        )]
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "proposal_ready")
        self.assertEqual(result["graph_version"], GRAPH_VERSION)

        ctx = context_for(evidence_status="verified_independent", event_refs=["old-reviewed-event"])
        ctx["formal_checks"] = [check_record(
            template,
            graph_version=GRAPH_VERSION - 1,
            outcome=passed_outcome(template["scope"]["coverage"]),
            event_ids=["old-reviewed-event"],
        )]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

    def test_conflicting_evidence_is_not_cleared_by_a_new_proposal(self):
        ctx = context_for(evidence_status="conflicted", event_refs=["positive", "negative"])
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "needs_review")
        self.assertIsNone(result["execution_params"])

    def test_current_pending_check_or_job_prevents_duplicate_proposal(self):
        ctx = context_for()
        ctx["formal_checks"] = [check_record(template_by_id(), status="offered")]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "waiting")

        ctx = context_for()
        ctx["pending_work"] = [{
            "goal_id": GOAL_ID, "node_id": NODE_ID,
            "goal_version": GOAL_VERSION, "graph_version": GRAPH_VERSION,
            "kind": "formal_check", "status": "offered",
        }]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "waiting")

    def test_stale_pending_work_requires_review_instead_of_reuse(self):
        ctx = context_for()
        ctx["pending_work"] = [{
            "goal_id": GOAL_ID, "node_id": NODE_ID,
            "goal_version": GOAL_VERSION - 1, "graph_version": GRAPH_VERSION - 1,
            "kind": "formal_check", "status": "running",
        }]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

    def test_current_full_independent_formal_evidence_avoids_duplicate(self):
        template = template_by_id()
        event_id = "event-current-independent"
        ctx = context_for(evidence_status="verified_independent", event_refs=[event_id])
        ctx["capability_state"]["current_graph_targets"][0]["coverage_status"] = "matched"
        ctx["formal_checks"] = [check_record(
            template,
            outcome=passed_outcome(ctx["graph"]["nodes"][0]["scope"]["coverage"]),
            event_ids=[event_id],
        )]
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "already_supported")
        self.assertIsNone(result["execution_params"])
        self.assertFalse(result["executed"])

    def test_server_verified_full_scope_transfer_avoids_duplicate_without_fabricating_local_check(self):
        ctx = context_for(evidence_status="verified_independent", event_refs=["placeholder"])
        proof = trusted_transfer_proof(ctx)
        before = deepcopy(ctx)
        result = propose_evidence_next_step(ctx, server_transfer_proofs=[proof])
        self.assertEqual(result["status"], "already_supported")
        self.assertIsNone(result["execution_params"])
        self.assertEqual([], ctx["formal_checks"])
        self.assertEqual(ctx, before)
        self.assertTrue(any("separately reviewed source goal" in text for text in result["warnings"]))
        self.assertEqual("transfer-server-verified", result["transfer_sources"][0]["transfer_id"])

    def test_versioned_transfer_protocol_fixture_is_consumable(self):
        fixture_path = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "member-b-trusted-transfer-proof-v1.json"
        proof = json.loads(fixture_path.read_text(encoding="utf-8"))
        target = proof["target"]
        ctx = context_for(scope=target["scope"], evidence_status="verified_independent", event_refs=target["event_refs"])
        ctx["goal"].update(goal_id=target["goal_id"], goal_version=target["goal_version"])
        ctx["graph"].update(goal_id=target["goal_id"], goal_version=target["goal_version"], graph_version=target["graph_version"])
        ctx["graph_release"].update(goal_id=target["goal_id"], goal_version=target["goal_version"], graph_version=target["graph_version"])
        ctx["target_node_id"] = target["node_id"]
        ctx["graph"]["nodes"][0]["node_id"] = target["node_id"]
        ctx["capability_state"].update(goal_id=target["goal_id"], goal_version=target["goal_version"], graph_version=target["graph_version"])
        ctx["capability_state"]["current_graph_targets"][0].update(goal_id=target["goal_id"], node_id=target["node_id"])
        self.assertEqual(propose_evidence_next_step(ctx, server_transfer_proofs=[proof])["status"], "already_supported")

    def test_cross_goal_verified_label_without_transfer_sidecar_remains_conservative(self):
        ctx = context_for(evidence_status="verified_independent", event_refs=["projected-event"])
        ctx["capability_state"]["current_graph_targets"][0]["coverage_status"] = "matched"
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("corroborating_current_formal_check_record", result["missing_conditions"])

    def test_transfer_proof_inside_public_context_is_not_accepted(self):
        ctx = context_for(evidence_status="verified_independent", event_refs=["projected-event"])
        proof = trusted_transfer_proof(ctx)
        ctx["server_transfer_proofs"] = [proof]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

    def test_unreviewed_assisted_failed_revoked_or_stale_transfer_never_satisfies(self):
        source_scope = {**template_by_id()["scope"],
                        "capability_id": "source-" + template_by_id()["scope"]["capability_id"]}
        failed_check = check_record(template_by_id(), goal_version=1, graph_version=2, node_id="node-source",
            scope=source_scope,
            outcome={"result": "failed", "independence": "independent", "grading_mode": "deterministic",
                     "coverage": source_scope["coverage"]},
            event_ids=["source-independent-event"])
        failed_check["goal_id"] = "goal-source"
        failed_check["check"]["check_id"] = failed_check["check_id"]
        cases = [
            {"mapping.review.status": "pending"},
            {"mapping.status": "revoked"},
            {"source.evidence_status": "self_reported"},
            {"source.evidence_status": "assisted_performance"},
            {"source.evidence_status": "assessment_unknown_independence"},
            {"source.conflicts": ["positive-negative-conflict"]},
            {"source.formal_checks": [failed_check]},
            {"source.formal_checks": []},
            {"source.formal_checks": [check_record(template_by_id(), goal_version=0,
                outcome=passed_outcome(template_by_id()["scope"]["coverage"]), event_ids=["source-independent-event"])]},
            {"mapping.target_graph_version": GRAPH_VERSION - 1},
            {"mapping.direction": "target_to_source"},
            {"target.owner_id": "different-owner"},
            {"source.history_cutoff": "2026-10-10T12:00:00Z"},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                ctx = context_for(evidence_status="verified_independent", event_refs=["placeholder"])
                proof = trusted_transfer_proof(ctx, changes=changes)
                result = propose_evidence_next_step(ctx, server_transfer_proofs=[proof])
                self.assertEqual(result["status"], "needs_review")
                self.assertIn("valid_server_verified_transfer_proof", result["missing_conditions"])

    def test_wrong_scope_insufficient_coverage_and_corrected_source_event_block_transfer(self):
        cases = [
            {"mapping.target_scope": {"capability_id": "other", "coverage": ["subset"], "depth": "basic", "context": "other"}},
            {"source.formal_checks": [check_record(template_by_id(), goal_version=1, graph_version=2,
                node_id="node-source", scope={**template_by_id()["scope"], "coverage": ["partial"]},
                outcome=passed_outcome(["partial"]), event_ids=["source-independent-event"])]},
            {"source.events": [{"event_id": "source-independent-event", "node_id": "node-source",
                "scope": {**template_by_id()["scope"], "capability_id": "source-" + template_by_id()["scope"]["capability_id"]},
                "recorded_at": "2026-10-11T11:00:00Z", "occurred_at": "2026-10-11T10:59:00Z",
                "supersedes_event_id": None, "status": "current"},
                {"event_id": "event-correction", "node_id": "node-source",
                 "scope": {**template_by_id()["scope"], "capability_id": "source-" + template_by_id()["scope"]["capability_id"]},
                 "recorded_at": "2026-10-11T11:30:00Z", "occurred_at": "2026-10-11T11:29:00Z",
                 "supersedes_event_id": "source-independent-event", "status": "current"}]},
            {"source.events": [{"event_id": "source-independent-event", "node_id": "node-source",
                "scope": {**template_by_id()["scope"], "capability_id": "source-" + template_by_id()["scope"]["capability_id"]},
                "recorded_at": "2026-10-11T12:01:00Z", "occurred_at": "2026-10-11T10:59:00Z",
                "supersedes_event_id": None, "status": "current"}]},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                ctx = context_for(evidence_status="verified_independent", event_refs=["placeholder"])
                proof = trusted_transfer_proof(ctx, changes=changes)
                self.assertEqual(propose_evidence_next_step(ctx, server_transfer_proofs=[proof])["status"], "needs_review")

    def test_missing_or_wrong_projection_origin_and_orphan_source_event_block(self):
        for changes in (
            {"target.event_origins": []},
            {"target.event_origins": [{"projected_event_id": "forged", "source_event_id": "source-independent-event"}]},
            {"source.event_refs": ["source-independent-event", "orphan"]},
        ):
            with self.subTest(changes=changes):
                ctx = context_for(evidence_status="verified_independent", event_refs=["placeholder"])
                proof = trusted_transfer_proof(ctx, changes=changes)
                self.assertEqual(propose_evidence_next_step(ctx, server_transfer_proofs=[proof])["status"], "needs_review")

    def test_model_reviewed_result_alone_does_not_count_as_independent_observation(self):
        template = template_by_id()
        event_id = "model-review-event"
        ctx = context_for(evidence_status="verified_independent", event_refs=[event_id])
        ctx["capability_state"]["current_graph_targets"][0]["coverage_status"] = "matched"
        ctx["formal_checks"] = [check_record(
            template,
            outcome=passed_outcome(template["scope"]["coverage"], grading_mode="model_reviewed"),
            event_ids=[event_id],
        )]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

    def test_partial_success_or_assisted_result_never_counts_as_full_independent_support(self):
        template = template_by_id()
        broad_scope = deepcopy(template["scope"])
        broad_scope["coverage"].append("matrix-shape-inference")
        ctx = context_for(scope=broad_scope, evidence_status="unknown", event_refs=["partial-event"])
        ctx["formal_checks"] = [check_record(
            template,
            outcome=passed_outcome(template["scope"]["coverage"], independence="assisted"),
            event_ids=["partial-event"],
        )]
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "needs_review")
        self.assertNotEqual(result["status"], "already_supported")

    def test_answered_first_template_is_not_recommended_again_or_silently_replaced(self):
        ctx = context_for()
        template = template_by_id()
        outcome = {"result": "failed", "independence": "unknown", "grading_mode": "deterministic", "coverage": template["scope"]["coverage"]}
        ctx["formal_checks"] = [check_record(template, outcome=outcome, event_ids=["failed-event"])]
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "needs_review")
        self.assertIn("resolve_existing_answer_or_explicit_template_selection", result["missing_conditions"])

        ctx = context_for()
        ctx["formal_checks"] = [check_record(template, status="declined")]
        result = propose_evidence_next_step(ctx)
        self.assertEqual(result["status"], "needs_input")
        self.assertIn("user_choice_after_declined_check", result["missing_conditions"])

    def test_no_server_execution_permission_or_missing_permission_is_not_executable(self):
        ctx = context_for()
        ctx["execution_conditions"]["can_start_formal_check"] = False
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "blocked")

        ctx = context_for()
        ctx["execution_conditions"] = {}
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

    def test_input_is_not_mutated_output_is_stable_and_json_serializable(self):
        ctx = context_for()
        before = deepcopy(ctx)
        first = propose_evidence_next_step(ctx)
        second = propose_evidence_next_step(ctx)
        self.assertEqual(ctx, before)
        self.assertEqual(first, second)
        self.assertEqual(first["method_version"], METHOD_VERSION)
        json.dumps(first, ensure_ascii=False)

    def test_checkrequest_parameters_contain_no_template_version_or_observer_claim(self):
        result = propose_evidence_next_step(context_for())
        params = result["execution_params"]
        self.assertEqual(set(params), {"goal_id", "node_id", "scope"})
        serialized = json.dumps(result, ensure_ascii=False).lower()
        for forbidden in ("reference_answer", "private_rubric", "accepted_answers", "reviewer_id", "observer_username"):
            self.assertNotIn(forbidden, serialized)
        self.assertNotIn("goal_version", params)
        self.assertNotIn("graph_version", params)
        self.assertNotIn("template_id", params)

    def test_unnecessary_full_event_ledger_and_unminimized_check_answers_are_rejected(self):
        ctx = context_for()
        ctx["capability_state"]["event_ledger"] = [{"note": "must not be forwarded"}]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

        ctx = context_for()
        record = check_record(template_by_id(), status="offered")
        record["answer"] = {"answer": "private learner text", "help_used": "none_reported"}
        ctx["formal_checks"] = [record]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_review")

    def test_caller_scope_or_cross_goal_transfer_cannot_replace_current_node_scope(self):
        ctx = context_for()
        ctx["scope"] = {"capability_id": "same-title-different-capability", "coverage": ["all"],
                         "depth": "deep", "context": "different"}
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

        ctx = context_for()
        ctx["transfers"] = [{"source_goal_id": "another-goal", "reviewed_equivalence": True}]
        self.assertEqual(propose_evidence_next_step(ctx)["status"], "needs_input")

    def test_a_scope_match_and_first_template_order_are_identical(self):
        from skillsmap.services.rule_practice import matched_scope as a_matched_scope

        bank = get_practice_checks()
        samples = []
        exact = template_by_id()["scope"]
        samples.append((exact, exact))
        broader = deepcopy(exact)
        broader["coverage"] = [*broader["coverage"], "extra-covered-skill"]
        samples.append((broader, exact))
        deeper = deepcopy(exact)
        deeper["depth"] = "deep"
        samples.append((exact, deeper))
        wrong_identity = deepcopy(exact)
        wrong_identity["capability_id"] = "different-capability"
        samples.append((exact, wrong_identity))
        wrong_context = deepcopy(exact)
        wrong_context["context"] = "different situation"
        samples.append((exact, wrong_context))
        for target, offered in samples:
            with self.subTest(target=target, offered=offered):
                expected = a_matched_scope(target, offered) and target["context"] == offered["context"]
                self.assertEqual(_scope_matches(target, offered), expected)

        for item in bank:
            target = deepcopy(item["scope"])
            ctx = context_for(scope=target)
            matches = [candidate for candidate in bank
                       if a_matched_scope(target, candidate["scope"])
                       and target["context"] == candidate["scope"]["context"]]
            result = propose_evidence_next_step(ctx)
            if matches:
                self.assertEqual(result["selection"]["template_id"], matches[0]["check_id"])


if __name__ == "__main__":
    unittest.main()
