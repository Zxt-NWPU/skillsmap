"""Simple ranking baseline over planner-projected, hard-constraint-feasible actions.

This method deliberately does not implement graph, prerequisite, boundary, decline, or
individual-cost rules. The production planner projects that common feasible pool once;
this comparator changes only ranking and uses the shared cumulative-budget selector.
"""

from __future__ import annotations

from typing import Any, Mapping


METHOD_VERSION = "planning-hard-filtered-goal-relevance-greedy-0.1.0"


def goal_relevance_order(actions: list[Mapping[str, Any]]) -> list[str]:
    def relevance(action: Mapping[str, Any]) -> float:
        value = action.get("goal_relevance")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return max(0.0, min(1.0, float(value)))
        components = action.get("proxy_components")
        if isinstance(components, Mapping):
            value = components.get("goal_relevance")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return max(0.0, min(1.0, float(value)))
        return 1.0 if action.get("required_for_target") is True else 0.5

    ordered = sorted(
        (action for action in actions if isinstance(action, Mapping)),
        key=lambda action: (
            -relevance(action),
            str(action.get("action_id", "")),
        ),
    )
    return [str(action["action_id"]) for action in ordered if action.get("action_id")]


def action_costs(actions: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    costs: dict[str, dict[str, Any]] = {}
    for action in actions:
        if not isinstance(action, Mapping) or not action.get("action_id"):
            continue
        costs[str(action["action_id"])] = {
            "estimated_minutes": action.get("estimated_minutes"),
            "system_calls": action.get("system_calls", 0),
            "estimated_new_nodes": action.get("estimated_new_nodes", 0),
        }
    return costs
