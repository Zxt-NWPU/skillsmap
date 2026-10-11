from __future__ import annotations

import unittest

from skillsmap_algorithms.learner_modeling.api import build_learner_state
from skillsmap_algorithms.planning.api import plan_next_actions


def _graph(version: int, coverage: str) -> dict:
    return {
        "version": version,
        "goal_id": "goal-a",
        "nodes": [{
            "node_id": "skill-a",
            "title": "Skill A",
            "kind": "goal",
            "scope": {
                "capability_id": "capability-a",
                "coverage": [coverage],
                "depth": "basic",
                "context": "same task context",
            },
        }],
        "edges": [],
    }


def _verified_ledger(graph: dict) -> dict:
    scope = graph["nodes"][0]["scope"]
    event = {
        "event_id": "event-a",
        "goal_id": "goal-a",
        "node_id": "skill-a",
        "scope": scope,
        "kind": "assessment",
        "note": "independent pass",
        "occurred_at": "2026-10-09T09:00:00Z",
        "recorded_at": "2026-10-09T10:00:00Z",
        "supersedes_event_id": None,
        "assessment": {
            "check_id": "check-a",
            "rubric_version": "rubric-v1",
            "result": "passed",
            "grading_mode": "deterministic",
            "independence": "independent",
            "coverage": list(scope["coverage"]),
        },
    }
    return build_learner_state({
        "authorized_events": [event],
        "current_graph": graph,
        "history_cutoff": "2026-10-09T12:00:00Z",
        "trusted_event_ids": ["event-a"],
    })


def _plan(graph: dict, ledger: dict) -> dict:
    return plan_next_actions({
        "goal": {"goal_id": "goal-a"},
        "target_node_ids": ["skill-a"],
        "graph": graph,
        "capability_state": ledger,
        "budgets": {"learning_minutes_remaining": 20},
        "practice_actions": [{"action_id": "practice-skill-a", "node_id": "skill-a", "estimated_minutes": 5}],
    })


class PlanningScopeVersionTests(unittest.TestCase):
    def test_same_version_ledger_can_satisfy_current_target(self):
        graph = _graph(4, "write-filter")
        ledger = _verified_ledger(graph)

        plan = _plan(graph, ledger)

        self.assertEqual(4, ledger["graph_version"])
        self.assertNotIn("learner_state_graph_version_mismatch", plan["warnings"])
        self.assertFalse(any(action.get("target_node_id") == "skill-a" for action in plan["actions"]))

    def test_stale_version_does_not_verify_same_id_with_changed_scope(self):
        old_graph = _graph(4, "write-filter")
        ledger = _verified_ledger(old_graph)
        current_graph = _graph(5, "write-transaction")

        plan = _plan(current_graph, ledger)

        self.assertIn("learner_state_graph_version_mismatch", plan["warnings"])
        self.assertTrue(any(action.get("target_node_id") == "skill-a" for action in plan["actions"]))

    def test_unversioned_legacy_state_remains_compatible(self):
        graph = _graph(5, "write-transaction")
        legacy = {"verified_node_ids": ["skill-a"]}

        plan = _plan(graph, legacy)

        self.assertNotIn("learner_state_graph_version_mismatch", plan["warnings"])
        self.assertFalse(any(action.get("target_node_id") == "skill-a" for action in plan["actions"]))


if __name__ == "__main__":
    unittest.main()
