"""Tests for the local scope-aware learner evidence ledger."""

from __future__ import annotations

from copy import deepcopy
import math
import unittest

from skillsmap_algorithms.learner_modeling.api import build_learner_state
from skillsmap_algorithms.learner_modeling.soft_bkt import load_default_config, update_probability


CUTOFF = "2026-10-04T12:00:00Z"


def scope(capability_id="cap-web", coverage=None, depth="basic"):
    return {
        "capability_id": capability_id,
        "coverage": coverage or ["bind-click-event"],
        "depth": depth,
        "context": "test fixture",
    }


def event(event_id="e1", *, capability_id="cap-web", coverage=None, depth="basic", kind="self_report",
          assessment=None, occurred_at="2026-10-04T09:00:00Z", recorded_at="2026-10-04T10:00:00Z",
          supersedes_event_id=None, node_id="node-button", graph_version=3, note="fixture"):
    return {
        "event_id": event_id,
        "goal_id": "goal-a",
        "node_id": node_id,
        "scope": scope(capability_id, coverage, depth),
        "kind": kind,
        "note": note,
        "occurred_at": occurred_at,
        "recorded_at": recorded_at,
        "supersedes_event_id": supersedes_event_id,
        "assessment": deepcopy(assessment),
        "graph_version": graph_version,
    }


def base_context(events=None, nodes=None, **extra):
    context = {
        "authorized_events": events or [],
        "current_graph": {"version": 1, "nodes": nodes or []},
        "history_cutoff": CUTOFF,
    }
    context.update(extra)
    return context


def target(node_id="target", *, goal_id="goal-a", capability_id="cap-web", coverage=None, depth="basic"):
    return {"node_id": node_id, "goal_id": goal_id, "scope": scope(capability_id, coverage, depth)}


class MemoryLedgerTests(unittest.TestCase):
    def test_duplicate_events_are_counted_once(self):
        item = event()
        result = build_learner_state(base_context([item, deepcopy(item)]))
        self.assertEqual(len(result["event_ledger"]), 1)
        self.assertEqual(result["capabilities"][0]["event_refs"], ["e1"])

    def test_same_id_with_different_body_is_preserved_as_conflict(self):
        first = event(note="first body")
        second = event(note="different body")
        result = build_learner_state(base_context([first, second]))
        self.assertEqual(len(result["event_id_conflicts"]), 1)
        self.assertEqual(result["event_id_conflicts"][0]["event_id"], "e1")
        self.assertEqual(result["event_ledger"], [])
        self.assertTrue(any("event_id_conflict:e1" in item for item in result["warnings"]))

    def test_conflicting_positive_and_negative_evidence_is_not_collapsed(self):
        report = event("report")
        check = event("check", kind="assessment", assessment={
            "result": "failed", "grading_mode": "deterministic", "independence": "independent",
        })
        result = build_learner_state(base_context([report, check], trusted_event_ids=["check"]))
        self.assertEqual(result["capabilities"][0]["evidence_status"], "conflicted")
        self.assertIn("positive_and_negative_evidence_in_same_scope", result["capabilities"][0]["conflicts"])

    def test_correction_chain_keeps_old_event_but_uses_latest(self):
        original = event("old", note="I know this")
        correction = event("new", supersedes_event_id="old", note="Correction: I only read about this")
        result = build_learner_state(base_context([original, correction]))
        by_id = {item["event_id"]: item for item in result["event_ledger"]}
        self.assertFalse(by_id["old"]["effective"])
        self.assertTrue(by_id["new"]["effective"])
        self.assertEqual(result["capabilities"][0]["event_refs"], ["new"])

    def test_parent_self_report_does_not_spread_without_scope_map(self):
        parent = event(coverage=["all Python"], note="I know Python")
        children = [
            target("loop-child", coverage=["loops"]),
            target("function-child", coverage=["functions"]),
        ]
        result = build_learner_state(base_context([parent], children))
        self.assertEqual([node["event_refs"] for node in result["current_graph_targets"]], [[], []])

    def test_narrow_basic_check_does_not_cover_deep_scope(self):
        item = event(kind="assessment", coverage=["bind-click-event"], depth="basic", assessment={
            "result": "passed", "grading_mode": "deterministic", "independence": "independent",
        })
        node = target(coverage=["bind-click-event"], depth="deep")
        result = build_learner_state(base_context([item], [node], trusted_event_ids=["e1"]))
        self.assertEqual(result["current_graph_targets"][0]["event_refs"], [])

    def test_same_coverage_name_in_different_domain_does_not_reuse(self):
        item = event(capability_id="web-form", coverage=["submit"])
        node = target(capability_id="music-form", coverage=["submit"])
        result = build_learner_state(base_context([item], [node]))
        self.assertEqual(result["current_graph_targets"][0]["event_refs"], [])

    def test_matched_evidence_is_reused_across_goals_without_duplication(self):
        item = event(coverage=["bind-click-event"])
        nodes = [
            target("goal-a-node", goal_id="goal-a"),
            target("goal-b-node", goal_id="goal-b"),
        ]
        result = build_learner_state(base_context([item, deepcopy(item)], nodes))
        self.assertEqual(len(result["event_ledger"]), 1)
        self.assertEqual([node["event_refs"] for node in result["current_graph_targets"]], [["e1"], ["e1"]])

    def test_graph_rollback_does_not_drop_older_learning_event(self):
        item = event(graph_version=3, coverage=["bind-click-event"])
        result = build_learner_state({
            "authorized_events": [item],
            "current_graph": {"version": 1, "nodes": [target()]},
            "history_cutoff": CUTOFF,
        })
        self.assertEqual(result["event_ledger"][0]["graph_version"], 3)
        self.assertEqual(result["current_graph_targets"][0]["event_refs"], ["e1"])

    def test_assisted_unknown_independence_and_mock_are_distinct(self):
        events = [
            event("assisted", kind="assessment", assessment={"result": "passed", "grading_mode": "deterministic", "independence": "assisted"}),
            event("unknown", kind="assessment", assessment={"result": "passed", "grading_mode": "deterministic", "independence": "unknown"}, coverage=["unknown-test"]),
            event("mock", kind="assessment", assessment={"result": "passed", "grading_mode": "mock", "independence": "independent"}, coverage=["mock-test"]),
        ]
        result = build_learner_state(base_context(events, trusted_event_ids=["assisted", "unknown", "mock"]))
        statuses = {item["event_id"]: item["evidence_status"] for item in result["event_ledger"]}
        self.assertEqual(statuses["assisted"], "assisted_success")
        self.assertEqual(statuses["unknown"], "passed_independence_unknown")
        self.assertEqual(statuses["mock"], "mock_only")

    def test_feedback_is_a_learning_event_not_a_check_result(self):
        feedback = event("feedback", kind="feedback_shown", coverage=["bind-click-event"])
        independent = event("later-check", kind="assessment", coverage=["bind-click-event"], assessment={
            "result": "passed", "grading_mode": "deterministic", "independence": "independent",
        }, recorded_at="2026-10-04T11:00:00Z")
        result = build_learner_state(base_context([feedback, independent], trusted_event_ids=["later-check"]))
        statuses = {item["event_id"]: item["evidence_status"] for item in result["event_ledger"]}
        self.assertEqual(statuses["feedback"], "feedback_not_assessment")
        self.assertEqual(statuses["later-check"], "verified_independent")
        self.assertEqual(result["capabilities"][0]["evidence_status"], "verified_independent")

    def test_future_and_late_recorded_events_are_outside_cutoff(self):
        events = [
            event("future", occurred_at="2026-10-04T13:00:00Z"),
            event("late", occurred_at="2026-10-04T09:00:00Z", recorded_at="2026-10-04T13:00:00Z"),
            event("known-before-cutoff"),
        ]
        result = build_learner_state(base_context(events))
        self.assertEqual([item["event_id"] for item in result["event_ledger"]], ["known-before-cutoff"])

    def test_server_sequence_cutoff_requires_trusted_order(self):
        events = [event("at-or-before"), event("unknown-order")]
        result = build_learner_state(base_context(
            events,
            history_cutoff={"recorded_at": CUTOFF, "server_sequence": 20},
            trusted_event_order={"at-or-before": 20},
        ))
        self.assertEqual([item["event_id"] for item in result["event_ledger"]], ["at-or-before"])
        self.assertTrue(any("ignored_event_without_trusted_server_sequence:unknown-order" in item for item in result["warnings"]))

    def test_same_timestamp_events_follow_server_sequence(self):
        events = [event("later"), event("earlier")]
        result = build_learner_state(base_context(events, trusted_event_order={"later": 12, "earlier": 11}))
        self.assertEqual([item["event_id"] for item in result["event_ledger"]], ["earlier", "later"])

    def test_soft_bkt_is_off_by_default_and_ignores_self_report(self):
        item = event()
        disabled = build_learner_state(base_context([item]))
        self.assertEqual(disabled["soft_bkt"], {"enabled": False})
        enabled = build_learner_state(base_context([item], soft_bkt={"enabled": True}))
        self.assertTrue(math.isclose(enabled["capabilities"][0]["soft_bkt"]["probability"], 0.2))

    def test_zero_reliability_is_noninformative(self):
        config = load_default_config()
        unchanged = update_probability(0.4, correct=True, reliability=0.0, config=config)
        expected_after_transition = 0.4 + (1.0 - 0.4) * config["transition"]
        self.assertTrue(math.isclose(unchanged, expected_after_transition))

    def test_scope_containment_works_only_when_explicitly_mapped(self):
        item = event(kind="assessment", coverage=["form-family"], assessment={
            "result": "passed", "grading_mode": "deterministic", "independence": "unknown",
        })
        node = target(coverage=["required-field"])
        no_mapping = build_learner_state(base_context([item], [node]))
        self.assertEqual(no_mapping["current_graph_targets"][0]["event_refs"], [])
        mapped = build_learner_state(base_context([item], [node], scope_map={
            "coverage_contains": {"form-family": ["required-field"]},
        }))
        self.assertEqual(mapped["current_graph_targets"][0]["event_refs"], ["e1"])

    def test_parent_self_report_never_expands_even_with_containment_mapping(self):
        item = event(coverage=["javascript-parent"], note="I know JavaScript")
        child = target(coverage=["dom-selection"])
        result = build_learner_state(base_context([item], [child], scope_map={
            "coverage_contains": {"javascript-parent": ["dom-selection", "event-binding"]},
        }))
        self.assertEqual(result["current_graph_targets"][0]["event_refs"], [])

    def test_context_is_not_mutated(self):
        context = base_context([event()], [target()])
        before = deepcopy(context)
        build_learner_state(context)
        self.assertEqual(context, before)

    def test_existing_ledger_replays_original_event_and_deduplicates(self):
        original = event()
        first = build_learner_state(base_context([original]))
        second = build_learner_state(base_context([original], existing_state=first))
        self.assertEqual(len(second["event_ledger"]), 1)
        self.assertEqual(second["event_ledger"][0]["event_id"], "e1")
        self.assertEqual(second["capabilities"][0]["event_refs"], ["e1"])

    def test_missing_required_input_is_reported(self):
        with self.assertRaisesRegex(ValueError, "history_cutoff"):
            build_learner_state({"authorized_events": [], "current_graph": {"nodes": []}})


if __name__ == "__main__":
    unittest.main()
