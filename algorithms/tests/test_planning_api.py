from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.assessment.api import propose_checks  # noqa: E402


def node(node_id: str, title: str, coverage: str, kind: str = "topic") -> dict:
    return {
        "node_id": node_id,
        "title": title,
        "description": title,
        "kind": kind,
        "scope": {"capability_id": node_id, "coverage": [coverage], "depth": "basic", "context": "synthetic"},
        "evidence_refs": [],
    }


def goal(goal_id: str = "goal-1") -> dict:
    return {
        "goal_id": goal_id,
        "goal_version": 1,
        "spec": {
            "title": "Accessible page",
            "domain": "web-development",
            "purpose": "Build an accessible page",
            "current_level": "unknown",
            "boundary": {"included_topics": ["HTML", "CSS"], "excluded_topics": [], "target_depth": "basic", "notes": ""},
            "explanation_preference": "examples",
        },
        "status": "confirmed",
        "confirmed_at": None,
        "graph_version": 1,
    }


def all_context() -> dict:
    html = node("html", "HTML structure", "HTML structure", "foundation")
    css = node("css", "CSS layout", "CSS layout", "foundation")
    target = node("page", "Accessible page", "accessible page", "goal")
    app = node("portfolio", "Portfolio application", "portfolio application", "application")
    return {
        "goal": goal(),
        "target_node_ids": ["page"],
        "graph": {
            "goal_id": "goal-1", "goal_version": 1, "graph_version": 1,
            "nodes": [html, css, target, app], "sources": [], "content_status": "mock", "warnings": [],
            "edges": [
                {"edge_id": "e-html", "source_id": "html", "target_id": "page", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "page-basics", "rule": "all"}, "evidence_refs": []},
                {"edge_id": "e-css", "source_id": "css", "target_id": "page", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "page-basics", "rule": "all"}, "evidence_refs": []},
                {"edge_id": "e-app", "source_id": "page", "target_id": "portfolio", "relation": "application", "requirement": "optional", "prerequisite_group": None, "evidence_refs": []},
            ],
        },
        "capability_state": {"current_graph_targets": [{"node_id": "html", "evidence_status": "verified_independent"}, {"node_id": "css", "evidence_status": "unknown"}]},
        "diagnostic_candidates": [],
        "user_preferences": {},
        "history_cursor": "cursor-10",
        "budgets": {"learning_minutes_remaining": 45, "system_call_budget_remaining": 2, "generated_node_budget_remaining": 3},
        "action_catalog": {"css": {"estimated_minutes": 20, "resource_ids": ["mdn-css"]}},
    }


class PlanningApiTests(unittest.TestCase):
    def test_three_level_prerequisite_chain_offers_only_actionable_frontier(self) -> None:
        html = node("html", "HTML basics", "HTML structure", "foundation")
        javascript = node("javascript", "JavaScript", "JavaScript", "foundation")
        app = node("web-app", "Web application", "web application", "goal")
        context = {
            "goal": goal(),
            "target_node_ids": ["web-app"],
            "graph": {"nodes": [html, javascript, app], "edges": [
                {"source_id": "html", "target_id": "javascript", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
                {"source_id": "javascript", "target_id": "web-app", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
            ]},
            "capability_state": {"verified_node_ids": []},
            "budgets": {},
            "action_catalog": {"html": {"estimated_minutes": 20}, "javascript": {"estimated_minutes": 30}},
        }

        result = plan_next_actions(context)

        learns = [item["target_node_id"] for item in result["actions"] if item["kind"] == "learn"]
        self.assertEqual(["html"], learns)
        self.assertFalse(any(item.get("target_node_id") == "javascript" for item in result["actions"]))

    def test_any_prerequisite_group_selects_one_route_and_optional_is_not_required(self) -> None:
        root_a = node("root-a", "Route A foundation", "route-a", "foundation")
        route_a = node("route-a", "Route A", "route-a", "foundation")
        route_b = node("route-b", "Route B", "route-b", "foundation")
        optional = node("optional", "Optional topic", "optional", "foundation")
        target = node("target", "Target", "target", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["target"],
            "graph": {"nodes": [root_a, route_a, route_b, optional, target], "edges": [
                {"source_id": "route-a", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "route-choice", "rule": "any"}},
                {"source_id": "route-b", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "route-choice", "rule": "any"}},
                {"source_id": "root-a", "target_id": "route-a", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
                {"source_id": "optional", "target_id": "target", "relation": "prerequisite", "requirement": "optional", "prerequisite_group": None},
            ]},
            "capability_state": {"verified_node_ids": []}, "budgets": {},
        }

        result = plan_next_actions(context)

        learn_targets = {item["target_node_id"] for item in result["actions"] if item["kind"] == "learn"}
        self.assertIn(learn_targets, ({"root-a"}, {"route-b"}))
        self.assertNotIn("optional", learn_targets)
        self.assertNotIn("route-a", learn_targets)

    def test_any_route_selection_accounts_for_cumulative_call_and_node_budgets(self) -> None:
        root_a = node("root-a", "Short but multi-call route root A", "root-a", "foundation")
        root_b = node("root-b", "Short but multi-call route root B", "root-b", "foundation")
        route_a = node("route-a", "Route A", "route-a", "foundation")
        route_b = node("route-b", "Route B", "route-b", "foundation")
        target = node("target", "Target", "target", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["target"],
            "graph": {"nodes": [root_a, root_b, route_a, route_b, target], "edges": [
                {"source_id": "route-a", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "route-choice", "rule": "any"}},
                {"source_id": "route-b", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "route-choice", "rule": "any"}},
                {"source_id": "root-a", "target_id": "route-a", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
                {"source_id": "root-b", "target_id": "route-a", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
            ]},
            "capability_state": {"verified_node_ids": []},
            "budgets": {"learning_minutes_remaining": 4, "system_call_budget_remaining": 1, "generated_node_budget_remaining": 1},
            "action_catalog": {
                "root-a": {"estimated_minutes": 1, "system_calls": 1, "estimated_new_nodes": 1},
                "root-b": {"estimated_minutes": 1, "system_calls": 1, "estimated_new_nodes": 1},
                "route-b": {"estimated_minutes": 3, "system_calls": 1, "estimated_new_nodes": 1},
            },
        }

        result = plan_next_actions(context)

        learns = [item["target_node_id"] for item in result["actions"] if item["kind"] == "learn"]
        self.assertEqual(["route-b"], learns)
        self.assertFalse(any("exceeds_system_call_budget" in item.get("reason_codes", []) for item in result["blocked_candidates"]))

    def test_any_route_that_only_fits_per_node_is_blocked_when_aggregate_budget_is_exceeded(self) -> None:
        roots = [node(f"root-{letter}", f"Root {letter}", f"root-{letter}", "foundation") for letter in "ab"]
        route_a = node("route-a", "Route A", "route-a", "foundation")
        route_b = node("route-b", "Route B", "route-b", "foundation")
        target = node("target", "Target", "target", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["target"],
            "graph": {"nodes": [*roots, route_a, route_b, target], "edges": [
                {"source_id": route_id, "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "route-choice", "rule": "any"}}
                for route_id in ("route-a", "route-b")
            ] + [
                {"source_id": f"root-{letter}", "target_id": "route-a", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None}
                for letter in "ab"
            ]},
            "capability_state": {"verified_node_ids": []},
            "budgets": {"learning_minutes_remaining": 4, "system_call_budget_remaining": 1, "generated_node_budget_remaining": 1},
            "action_catalog": {
                "root-a": {"estimated_minutes": 1, "system_calls": 1, "estimated_new_nodes": 1},
                "root-b": {"estimated_minutes": 1, "system_calls": 1, "estimated_new_nodes": 1},
                "route-b": {"estimated_minutes": 5, "system_calls": 2, "estimated_new_nodes": 2},
            },
        }

        result = plan_next_actions(context)

        self.assertFalse(any(item["kind"] == "learn" for item in result["actions"]))
        target_block = next(item for item in result["blocked_candidates"] if item.get("target_node_id") == "target")
        self.assertIn("exceeds_system_call_budget", target_block["reason_codes"])

    def test_non_finite_prerequisite_cost_is_not_treated_as_a_free_route(self) -> None:
        foundation = node("foundation", "Foundation", "foundation", "foundation")
        alternative = node("alternative", "Feasible alternative", "alternative", "foundation")
        target = node("target", "Target", "target", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["target"],
            "graph": {"nodes": [foundation, alternative, target], "edges": [
                {"source_id": "foundation", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "finite-cost-choice", "rule": "any"}},
                {"source_id": "alternative", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "finite-cost-choice", "rule": "any"}},
            ]},
            "capability_state": {"verified_node_ids": []},
            "budgets": {"learning_minutes_remaining": 30},
            "action_catalog": {
                "foundation": {"estimated_minutes": float("inf")},
                "alternative": {"estimated_minutes": 10},
            },
        }

        result = plan_next_actions(context)

        self.assertEqual(["alternative"], [item["target_node_id"] for item in result["actions"] if item["kind"] == "learn"])

    def test_recursive_prerequisite_cycle_blocks_instead_of_skipping(self) -> None:
        html = node("html", "HTML", "HTML", "foundation")
        javascript = node("javascript", "JavaScript", "JavaScript", "foundation")
        app = node("app", "Web application", "application", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["app"],
            "graph": {"nodes": [html, javascript, app], "edges": [
                {"source_id": "javascript", "target_id": "app", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
                {"source_id": "html", "target_id": "javascript", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
                {"source_id": "javascript", "target_id": "html", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
            ]},
            "capability_state": {"verified_node_ids": []}, "budgets": {},
        }

        result = plan_next_actions(context)

        self.assertFalse(any(item["kind"] == "learn" for item in result["actions"]))
        self.assertTrue(any("prerequisite_cycle" in item.get("reason_codes", []) for item in result["blocked_candidates"]))

    def test_recursive_frontier_respects_excluded_scope_missing_nodes_and_budget(self) -> None:
        html = node("html", "HTML foundation", "HTML", "foundation")
        javascript = node("javascript", "JavaScript", "JavaScript", "foundation")
        app = node("app", "Web app", "app", "goal")
        graph = {"nodes": [html, javascript, app], "edges": [
            {"source_id": "javascript", "target_id": "app", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
            {"source_id": "html", "target_id": "javascript", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None},
        ]}
        base = {"goal": goal(), "target_node_ids": ["app"], "graph": graph,
                "capability_state": {"verified_node_ids": []}, "budgets": {},
                "action_catalog": {"html": {"estimated_minutes": 25}}}

        excluded = copy.deepcopy(base)
        excluded["goal"]["spec"]["boundary"]["excluded_topics"] = ["HTML foundation"]
        excluded["diagnostic_candidates"] = [{"candidate_id": "check-html", "node_id": "html", "coverage": ["HTML"], "expected_burden": {"minutes": 2}}]
        excluded_result = plan_next_actions(excluded)
        self.assertFalse(any(item["kind"] == "learn" for item in excluded_result["actions"]))
        self.assertTrue(any("goal_boundary_conflict" in item.get("reason_codes", []) for item in excluded_result["blocked_candidates"]))
        self.assertTrue(any(item.get("reason_code") == "goal_boundary_conflict" and item.get("candidate_id") == "check-html" for item in excluded_result["blocked_candidates"]))
        target_block = next(item for item in excluded_result["blocked_candidates"] if item.get("target_node_id") == "app")
        self.assertIn("html", {item["node_id"] for item in target_block["missing_prerequisites"]})

        missing = copy.deepcopy(base)
        missing["graph"]["edges"][1]["source_id"] = "missing-node"
        missing_result = plan_next_actions(missing)
        self.assertFalse(any(item["kind"] == "learn" for item in missing_result["actions"]))
        self.assertTrue(any("prerequisite_source_missing" in item.get("reason_codes", []) for item in missing_result["blocked_candidates"]))

        over_budget = copy.deepcopy(base)
        over_budget["budgets"] = {"learning_minutes_remaining": 10}
        budget_result = plan_next_actions(over_budget)
        self.assertFalse(any(item.get("target_node_id") in {"html", "javascript"} for item in budget_result["actions"]))
        self.assertTrue(any(item.get("target_node_id") == "html" and item.get("reason_code") == "exceeds_user_learning_budget" for item in budget_result["blocked_candidates"]))

    def test_all_group_blocks_advance_and_consumes_assessment_diagnostic(self) -> None:
        context = all_context()
        candidate = {
            "candidate_id": "diagnosis:form:check-css",
            "check_id": "check-css",
            "coverage": ["CSS layout"],
            "distinguishes_causes": ["layout issue"],
            "related_goal_ids": ["goal-1"],
            "expected_burden": {"level": "low", "minutes": 5},
            "basis": {"issue_id": "form", "evidence_refs": ["evidence-1"], "rule_version": "v1"},
            "candidate_version": "v1",
        }
        context["diagnostic_candidates"] = [candidate]
        result = plan_next_actions(context)
        self.assertEqual("ok", result["status"])
        self.assertIn("css", [item["node_id"] for block in result["blocked_candidates"] if "missing_prerequisites" in block for item in block["missing_prerequisites"]])
        checks = [item for item in result["actions"] if item["kind"] == "check"]
        self.assertEqual(1, len(checks))
        self.assertEqual(candidate, checks[0]["candidate_ref"])
        self.assertEqual(5, checks[0]["estimated_minutes"])
        self.assertIn("mdn-css", next(item for item in result["actions"] if item["kind"] == "learn")["resource_ids"])
        self.assertEqual("cursor-10", result["history_cursor"])
        self.assertTrue(any(item.get("target_node_id") == "page" for item in result["blocked_candidates"]))

    def test_current_assessment_diagnostics_bind_by_exact_coverage(self) -> None:
        candidates = propose_checks({"issue_id": "button-no-response", "goal_ids": ["goal-1"], "evidence_refs": ["evt-1"]})
        selection = node("select", "Select DOM element", "select-element-by-id", "foundation")
        binding = node("binding", "Bind click listener", "bind-click-event", "foundation")
        condition = node("condition", "Check empty value", "detect-empty-input", "foundation")
        target = node("page", "Accessible page", "accessible page", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["page"],
            "graph": {"nodes": [selection, binding, condition, target], "edges": [
                {"source_id": source, "target_id": "page", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "all", "rule": "all"}}
                for source in ("select", "binding", "condition")
            ]},
            "capability_state": {"verified_node_ids": []},
            "diagnostic_candidates": candidates,
            "budgets": {},
        }
        result = plan_next_actions(context)
        checks = [item for item in result["actions"] if item["kind"] == "check"]
        self.assertEqual(3, len(checks))
        self.assertEqual({"diagnosis:button-no-response:check-js-select-id", "diagnosis:button-no-response:check-js-click-listener", "diagnosis:button-no-response:check-js-empty-value"}, {item["candidate_ref"]["candidate_id"] for item in checks})
        self.assertTrue(all(item["estimated_minutes"] == 1 for item in checks))

    def test_any_group_accepts_one_verified_alternative(self) -> None:
        a, b, target = node("route-a", "Route A", "A", "foundation"), node("route-b", "Route B", "B", "foundation"), node("target", "Target", "target", "goal")
        context = {
            "goal": goal(), "target_node_ids": ["target"], "graph": {"nodes": [a, b, target], "edges": [
                {"source_id": "route-a", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "alternatives", "rule": "any"}},
                {"source_id": "route-b", "target_id": "target", "relation": "prerequisite", "requirement": "required", "prerequisite_group": {"group_id": "alternatives", "rule": "any"}},
            ]}, "capability_state": {"verified_node_ids": ["route-a"]}, "budgets": {},
        }
        result = plan_next_actions(context)
        self.assertFalse(any(item["kind"] == "learn" for item in result["actions"]))
        self.assertTrue(any(item["kind"] == "practice" and item["target_node_id"] == "target" for item in result["actions"]))

    def test_declined_check_leaves_learning_route(self) -> None:
        context = all_context()
        context["diagnostic_candidates"] = [{"candidate_id": "check-css", "node_id": "css", "estimated_minutes": 3}]
        context["user_preferences"] = {"declined_candidate_ids": ["check-css"]}
        result = plan_next_actions(context)
        self.assertFalse(any(item["kind"] == "check" for item in result["actions"]))
        self.assertTrue(any(item["kind"] == "learn" and item["target_node_id"] == "css" for item in result["actions"]))
        self.assertTrue(any(item.get("reason_code") == "user_declined_diagnostic" and item.get("candidate_id") == "check-css" for item in result["blocked_candidates"]))

    def test_explicit_diagnostic_node_mapping_keeps_candidate_identity_and_coverage(self) -> None:
        context = all_context()
        candidate = {"candidate_id": "assessment:css-v2", "coverage": ["different exact coverage"], "expected_burden": {"minutes": 3}, "candidate_version": "v2"}
        context["diagnostic_candidates"] = [candidate]
        context["diagnostic_node_mapping"] = {"assessment:css-v2": "css"}
        result = plan_next_actions(context)
        check = next(item for item in result["actions"] if item["kind"] == "check")
        self.assertEqual("css", check["target_node_id"])
        self.assertEqual(candidate, check["candidate_ref"])

    def test_assessment_candidate_with_ambiguous_coverage_becomes_clarification(self) -> None:
        context = all_context()
        duplicate = node("css-alt", "CSS layout variant", "CSS layout", "foundation")
        context["graph"]["nodes"].append(duplicate)
        context["diagnostic_candidates"] = [{"candidate_id": "check-css", "coverage": ["CSS layout"], "expected_burden": {"minutes": 2}}]
        result = plan_next_actions(context)
        self.assertTrue(any(item["kind"] == "clarify" and item.get("candidate_ref", {}).get("candidate_id") == "check-css" for item in result["actions"]))

    def test_excluded_scope_is_hard_filtered(self) -> None:
        context = all_context()
        server = node("server", "Server deployment", "server deployment", "foundation")
        context["graph"]["nodes"].append(server)
        context["graph"]["edges"] = [{"edge_id": "e-server", "source_id": "server", "target_id": "page", "relation": "prerequisite", "requirement": "required", "prerequisite_group": None, "evidence_refs": []}]
        context["goal"]["spec"]["boundary"]["excluded_topics"] = ["server deployment"]
        result = plan_next_actions(context)
        self.assertFalse(any(item.get("target_node_id") == "server" for item in result["actions"]))
        self.assertTrue(any("goal_boundary_conflict" in item.get("reason_codes", []) for item in result["blocked_candidates"]))

    def test_expansion_is_ranked_proposal_and_separate_system_budget(self) -> None:
        context = all_context()
        before = copy.deepcopy(context["graph"])
        context["budgets"]["generated_node_budget_remaining"] = 2
        context["expansion_candidates"] = [
            {"candidate_id": "expand-page", "parent_node_id": "page", "estimated_new_nodes": 1, "estimated_minutes": 10, "system_calls": 1, "goal_relevance": 0.9, "evidence_gap": 0.8, "checkability": 0.6, "reason": "A bounded local expansion."},
            {"candidate_id": "expand-too-many", "parent_node_id": "page", "estimated_new_nodes": 3, "estimated_minutes": 10, "system_calls": 1},
        ]
        result = plan_next_actions(context)
        self.assertEqual(["expand-page"], [item["action_id"] for item in result["expansion_suggestions"]])
        self.assertIn("proxy_components", result["expansion_suggestions"][0])
        self.assertEqual(before, context["graph"])
        self.assertTrue(any(item.get("action_id") == "expand-too-many" for item in result["blocked_candidates"]))

    def test_high_risk_action_needs_explicit_verified_foundation_evidence(self) -> None:
        context = all_context()
        context["graph"]["edges"] = []
        context["practice_actions"] = [{
            "action_id": "advanced-page-release",
            "node_id": "page",
            "risk_level": "high",
            "required_evidence_node_ids": ["css"],
            "estimated_minutes": 20,
        }]
        result = plan_next_actions(context)
        self.assertFalse(any(item["kind"] == "practice" and item["action_id"] == "advanced-page-release" for item in result["actions"]))
        self.assertTrue(any(item.get("action_id") == "advanced-page-release" and "insufficient_evidence_for_high_risk_action" in item.get("reason_codes", []) for item in result["blocked_candidates"]))
        self.assertTrue(any(item["kind"] == "learn" and item["target_node_id"] == "css" for item in result["actions"]))

    def test_missing_target_returns_clarification_not_invented_route(self) -> None:
        result = plan_next_actions({"goal": goal(), "graph": {"nodes": []}, "clarification_candidates": [{"question_id": "clarify-target", "question": "Which target?"}]})
        self.assertEqual("needs_input", result["status"])
        self.assertEqual("clarify", result["selected_action"]["kind"])
        self.assertEqual([], result["expansion_suggestions"])


if __name__ == "__main__":
    unittest.main()
