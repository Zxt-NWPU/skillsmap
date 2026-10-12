from __future__ import annotations

from copy import deepcopy
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from skillsmap_algorithms.learner_modeling.api import build_learner_state, build_learner_state_from_business  # noqa: E402
from skillsmap_algorithms.learner_modeling.personalization import build_personalization_state  # noqa: E402
from skillsmap_algorithms.learner_modeling.transfers import is_projected_event_id, project_events  # noqa: E402
from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402


GOAL = "goal-current"
CUTOFF = "2026-10-12T10:00:00Z"
GRAPH_VERSION = 7


def scope(capability_id: str, coverage: list[str], context: str = "synthetic") -> dict:
    return {"capability_id": capability_id, "coverage": list(coverage), "depth": "basic", "context": context}


def graph(*, partial: bool = False) -> dict:
    if partial:
        prerequisites = [
            {"node_id": "foundation-a", "title": "Foundation A", "kind": "foundation", "scope": scope("cap-foundations", ["a"]), "evidence_refs": []},
            {"node_id": "foundation-b", "title": "Foundation B", "kind": "foundation", "scope": scope("cap-foundations", ["b"]), "evidence_refs": []},
        ]
    else:
        prerequisites = [
            {"node_id": "foundation", "title": "Syntax", "kind": "foundation", "scope": scope("cap-foundation", ["syntax"]), "evidence_refs": []},
        ]
    target = {"node_id": "target", "title": "Build a page", "kind": "goal", "scope": scope("cap-target", ["page"]), "evidence_refs": []}
    edges = [
        {"edge_id": f"edge-{item['node_id']}", "source_id": item["node_id"], "target_id": "target",
         "relation": "prerequisite", "requirement": "required",
         "prerequisite_group": {"group_id": "foundations", "rule": "all"}, "evidence_refs": []}
        for item in prerequisites
    ]
    return {
        "goal_id": GOAL, "goal_version": 3, "graph_version": GRAPH_VERSION,
        "nodes": [*prerequisites, target], "edges": edges,
        "sources": [], "content_status": "fixture", "warnings": [],
    }


def learner_event(
    event_id: str,
    *,
    event_goal: str = GOAL,
    node_id: str = "foundation",
    event_scope: dict | None = None,
    kind: str = "assessment",
    result: str = "passed",
    independence: str = "independent",
    coverage: list[str] | None = None,
    supersedes: str | None = None,
) -> dict:
    assessment = None
    if kind == "assessment":
        assessment = {
            "check_id": f"check-{event_id}", "rubric_version": "rubric-v1",
            "result": result, "grading_mode": "deterministic",
            "independence": independence, "coverage": list(coverage or ["syntax"]),
        }
    return {
        "event_id": event_id, "goal_id": event_goal, "node_id": node_id,
        "scope": deepcopy(event_scope or scope("cap-foundation", ["syntax"])),
        "kind": kind, "note": "synthetic test input only",
        "occurred_at": "2026-10-12T09:00:00Z", "recorded_at": "2026-10-12T09:01:00Z",
        "supersedes_event_id": supersedes, "assessment": assessment,
    }


def build_state(events: list[dict], *, trusted_ids: list[str] | None = None, current_graph: dict | None = None) -> dict:
    return build_learner_state_from_business(
        events, current_graph or graph(), CUTOFF,
        server_trusted_event_ids=trusted_ids or [],
    )


def planner_context(state: dict, *, graph_input: dict | None = None, budgets: dict | None = None, candidates: list[dict] | None = None) -> dict:
    return {
        "goal": {"goal_id": GOAL, "goal_version": 3, "target_node_ids": ["target"]},
        "target_node_ids": ["target"],
        "graph": graph_input or graph(),
        "capability_state": state,
        "history_cursor": CUTOFF,
        "diagnostic_candidates": candidates if candidates is not None else [
            {"candidate_id": "check-foundation", "node_id": "foundation", "coverage": ["syntax"], "estimated_minutes": 2},
        ],
        "action_catalog": {"foundation": {"estimated_minutes": 20}, "foundation-a": {"estimated_minutes": 20},
                           "foundation-b": {"estimated_minutes": 20}, "target": {"estimated_minutes": 10}},
        "budgets": budgets or {},
        "user_preferences": {},
    }


class OnlinePersonalizationTests(unittest.TestCase):
    def test_bound_practice_feedback_changes_advice_without_certifying_prerequisites(self):
        state=build_state([]);context=planner_context(state)
        feedback=dict(record_id='practice-one',goal_id=GOAL,node_id='foundation',
            goal_version=3,graph_version=GRAPH_VERSION,scope=scope('cap-foundation',['syntax']),
            updated_at='2026-10-12T09:30:00Z',basis='ai_feedback',outcome='looks_correct')
        original=deepcopy(context)
        before=plan_next_actions(context)
        after=plan_next_actions({**context,'practice_feedback':[feedback]})
        action=next(item for item in after['actions'] if item.get('target_node_id')=='foundation')
        self.assertIn('practice-one',action['feedback_refs'])
        self.assertIn('practice_feedback_not_assessment',action['personalization_reason_codes'])
        self.assertEqual(action['evidence_refs'],[])
        self.assertNotEqual(before,after)
        self.assertFalse(any(item.get('target_node_id')=='target' and item['kind']=='practice'
                             for item in after['actions']))
        self.assertEqual(context,original)
        for invalid in ({**feedback,'goal_id':'other'}, {**feedback,'graph_version':1},
                        {**feedback,'scope':scope('cap-foundation',['unrelated'])},
                        {**feedback,'updated_at':'2026-10-13T00:00:00Z'}):
            invalid_plan=plan_next_actions({**context,'practice_feedback':[invalid]})
            self.assertFalse(any(item.get('feedback_refs') for item in invalid_plan['actions']))

    def test_latest_independent_result_changes_plan_and_suppresses_duplicate_check(self):
        current_graph = graph()
        no_evidence = build_state([], current_graph=current_graph)
        passed_event = learner_event("evt-pass")
        after_pass = build_state([passed_event], trusted_ids=["evt-pass"], current_graph=current_graph)
        before_context = planner_context(no_evidence, graph_input=current_graph)
        after_context = planner_context(after_pass, graph_input=current_graph)
        before_copy, after_copy = deepcopy(before_context), deepcopy(after_context)

        before = plan_next_actions(before_context)
        after = plan_next_actions(after_context)
        self.assertEqual(before, plan_next_actions(deepcopy(before_context)))
        self.assertEqual(after, plan_next_actions(deepcopy(after_context)))

        self.assertTrue(any(item.get("target_node_id") == "foundation" and item["kind"] == "learn" for item in before["actions"]))
        self.assertFalse(any(item.get("target_node_id") == "foundation" for item in after["actions"]))
        self.assertTrue(any(item.get("target_node_id") == "target" and item["kind"] == "practice" for item in after["actions"]))
        practice = next(item for item in after["actions"] if item.get("target_node_id") == "target" and item["kind"] == "practice")
        self.assertEqual({"foundation": ["evt-pass"]}, practice["prerequisite_evidence_refs"])
        rejected = next(item for item in after["blocked_candidates"] if item.get("candidate_id") == "check-foundation")
        self.assertEqual("diagnostic_already_supported_by_current_independent_evidence", rejected["reason_code"])
        self.assertEqual(["evt-pass"], rejected["evidence_refs"])
        self.assertEqual(before_copy, before_context)
        self.assertEqual(after_copy, after_context)

    def test_self_report_changes_followup_but_does_not_satisfy_prerequisite(self):
        current_graph = graph()
        self_report = learner_event("evt-self", kind="self_report", event_scope=scope("cap-foundation", ["syntax"]))
        state = build_state([self_report], current_graph=current_graph)
        result = plan_next_actions(planner_context(state, graph_input=current_graph))

        foundation = next(item for item in result["actions"] if item.get("target_node_id") == "foundation" and item["kind"] == "learn")
        check = next(item for item in result["actions"] if item.get("action_id") == "check:check-foundation")
        self.assertEqual("self_reported", foundation["evidence_status"])
        self.assertIn("self_report_not_verified", foundation["reason_codes"])
        self.assertEqual(["evt-self"], foundation["evidence_refs"])
        self.assertIn("self_report_followup_check", check["reason_codes"])
        self.assertGreater(check["proxy_components"]["personalization_adjustment"], 0)
        self.assertFalse(any(item.get("target_node_id") == "target" and item["kind"] == "practice" for item in result["actions"]))

    def test_independent_failure_and_assisted_success_remain_distinct(self):
        current_graph = graph()
        failed = learner_event("evt-failed", result="failed")
        failed_state = build_state([failed], trusted_ids=["evt-failed"], current_graph=current_graph)
        failed_plan = plan_next_actions(planner_context(failed_state, graph_input=current_graph))
        remediation = next(item for item in failed_plan["actions"] if item.get("target_node_id") == "foundation" and item["kind"] == "learn")
        self.assertEqual("observed_difficulty", remediation["evidence_status"])
        self.assertEqual("Review Syntax", remediation["title"])
        self.assertIn("independent_check_found_difficulty", remediation["reason_codes"])
        self.assertEqual(["evt-failed"], remediation["evidence_refs"])

        assisted = learner_event("evt-assisted", independence="assisted")
        assisted_state = build_state([assisted], current_graph=current_graph)
        assisted_plan = plan_next_actions(planner_context(assisted_state, graph_input=current_graph))
        assisted_check = next(item for item in assisted_plan["actions"] if item.get("action_id") == "check:check-foundation")
        self.assertEqual("assisted_performance", assisted_check["evidence_status"])
        self.assertIn("assisted_not_independent", assisted_check["reason_codes"])
        self.assertTrue(any(item.get("target_node_id") == "foundation" and item["kind"] == "learn" for item in assisted_plan["actions"]))

    def test_feedback_and_learning_activity_are_not_collapsed_into_assessment(self):
        current_graph = graph()
        direct_graph = {**current_graph, "version": GRAPH_VERSION}
        direct_graph["nodes"] = [{**node, "goal_id": GOAL} for node in current_graph["nodes"]]
        feedback = learner_event("evt-feedback", kind="feedback")
        activity = learner_event("evt-activity", kind="learning_activity")
        feedback_context = {"authorized_events": [feedback], "current_graph": direct_graph, "history_cutoff": CUTOFF}
        activity_context = {"authorized_events": [activity], "current_graph": direct_graph, "history_cutoff": CUTOFF}
        feedback_state = build_learner_state(feedback_context)
        activity_state = build_learner_state(activity_context)
        feedback_personal = build_personalization_state(feedback_state, current_graph, goal_id=GOAL, history_cursor=CUTOFF)
        activity_personal = build_personalization_state(activity_state, current_graph, goal_id=GOAL, history_cursor=CUTOFF)

        self.assertEqual("feedback_only", feedback_personal["by_node"]["foundation"]["evidence_status"])
        self.assertEqual("learning_activity_only", activity_personal["by_node"]["foundation"]["evidence_status"])
        self.assertNotEqual(feedback_personal["by_node"]["foundation"]["decision_hint"], activity_personal["by_node"]["foundation"]["decision_hint"])

    def test_partial_assessment_coverage_only_changes_the_matching_node(self):
        current_graph = graph(partial=True)
        partial = learner_event(
            "evt-partial", node_id="foundation-a", event_scope=scope("cap-foundations", ["a", "b"]),
            coverage=["a"],
        )
        state = build_state([partial], trusted_ids=["evt-partial"], current_graph=current_graph)
        targets = {item["node_id"]: item for item in state["current_graph_targets"]}
        self.assertEqual("verified_independent", targets["foundation-a"]["evidence_status"])
        self.assertEqual("unknown", targets["foundation-b"]["evidence_status"])
        context = planner_context(state, graph_input=current_graph, candidates=[
            {"candidate_id": "check-a", "node_id": "foundation-a", "coverage": ["a"], "estimated_minutes": 2},
            {"candidate_id": "check-b", "node_id": "foundation-b", "coverage": ["b"], "estimated_minutes": 2},
        ])
        result = plan_next_actions(context)
        self.assertFalse(any(item.get("target_node_id") == "foundation-a" for item in result["actions"]))
        self.assertTrue(any(item.get("target_node_id") == "foundation-b" and item["kind"] == "learn" for item in result["actions"]))
        rejected = next(item for item in result["blocked_candidates"] if item.get("candidate_id") == "check-a")
        self.assertEqual(["evt-partial"], rejected["evidence_refs"])

    def test_same_name_different_capability_and_cross_goal_without_projection_stay_unknown(self):
        current_graph = graph()
        different_capability = learner_event("evt-other-cap", event_scope=scope("cap-different", ["syntax"]))
        different_state = build_state([different_capability], trusted_ids=["evt-other-cap"], current_graph=current_graph)
        self.assertEqual("unknown", next(item for item in different_state["current_graph_targets"] if item["node_id"] == "foundation")["evidence_status"])

        cross_goal = learner_event("evt-other-goal", event_goal="goal-other", node_id="foundation")
        cross_state = build_state([cross_goal], trusted_ids=["evt-other-goal"], current_graph=current_graph)
        target = next(item for item in cross_state["current_graph_targets"] if item["node_id"] == "foundation")
        self.assertEqual("unknown", target["evidence_status"])
        self.assertEqual([], target["event_refs"])
        self.assertIn("cross_goal_event_without_explicit_projection:evt-other-goal", cross_state["warnings"])

        cross_goal_unmapped = learner_event(
            "evt-other-goal-unmapped", event_goal="goal-other", node_id="same-title-source",
            event_scope=scope("different-capability", ["syntax"]),
        )
        unmapped_state = build_state([cross_goal_unmapped], trusted_ids=["evt-other-goal-unmapped"], current_graph=current_graph)
        unmapped_target = next(item for item in unmapped_state["current_graph_targets"] if item["node_id"] == "foundation")
        self.assertEqual("unknown", unmapped_target["evidence_status"])
        self.assertEqual([], unmapped_target["event_refs"])

    def test_explicit_projected_event_is_still_consumed_and_requires_trusted_check(self):
        current_graph = graph()
        source = learner_event("evt-source", event_goal="goal-source", node_id="source-foundation",
                               event_scope=scope("cap-source", ["syntax"]))
        projected, trusted, origins = project_events(
            [source], transfer_id="transfer-1", source_node_id="source-foundation",
            source_scope=scope("cap-source", ["syntax"]), target_node_id="foundation",
            target_scope=scope("cap-foundation", ["syntax"]), target_identity="cap-foundation",
            reviewed=True, trusted_event_ids=["evt-source"], history_cutoff=CUTOFF,
        )
        self.assertEqual(["evt-source"], list(origins.values()))
        self.assertTrue(is_projected_event_id(projected[0]["event_id"]))
        state = build_state(projected, trusted_ids=trusted, current_graph=current_graph)
        target = next(item for item in state["current_graph_targets"] if item["node_id"] == "foundation")
        self.assertEqual("verified_independent", target["evidence_status"])

        untrusted_state = build_state(projected, trusted_ids=[], current_graph=current_graph)
        untrusted_target = next(item for item in untrusted_state["current_graph_targets"] if item["node_id"] == "foundation")
        self.assertNotEqual("verified_independent", untrusted_target["evidence_status"])

    def test_projected_event_id_shape_is_strict_and_not_an_identity_claim(self):
        self.assertTrue(is_projected_event_id("projection-" + "a" * 32))
        self.assertFalse(is_projected_event_id("projection-" + "A" * 32))
        self.assertFalse(is_projected_event_id("projection-" + "a" * 31))
        self.assertFalse(is_projected_event_id("projection-" + "g" * 32))
        self.assertFalse(is_projected_event_id(None))

    def test_correction_and_trust_removal_replay_current_decisions_without_erasing_history(self):
        current_graph = graph()
        passed = learner_event("evt-pass")
        correction = learner_event("evt-correction", kind="self_report", supersedes="evt-pass")
        corrected = build_state([passed, correction], trusted_ids=["evt-pass"], current_graph=current_graph)
        target = next(item for item in corrected["current_graph_targets"] if item["node_id"] == "foundation")
        history = {item["event_id"]: item for item in corrected["event_ledger"]}
        self.assertEqual("self_reported", target["evidence_status"])
        self.assertEqual(["evt-correction"], target["event_refs"])
        self.assertFalse(history["evt-pass"]["effective"])
        corrected_plan = plan_next_actions(planner_context(corrected, graph_input=current_graph))
        learning = next(item for item in corrected_plan["actions"] if item.get("target_node_id") == "foundation" and item["kind"] == "learn")
        self.assertEqual(["evt-correction"], learning["evidence_refs"])
        self.assertNotIn("evt-pass", learning["evidence_refs"])

        trust_removed = build_state([passed], trusted_ids=[], current_graph=current_graph)
        self.assertNotEqual("verified_independent", next(item for item in trust_removed["current_graph_targets"] if item["node_id"] == "foundation")["evidence_status"])
        fallback = plan_next_actions(planner_context(trust_removed, graph_input=current_graph))
        self.assertTrue(any(item.get("target_node_id") == "foundation" and item["kind"] == "learn" for item in fallback["actions"]))

    def test_revoked_or_unmapped_event_disappears_from_current_decision_after_replay(self):
        current_graph = graph()
        passed = learner_event("evt-revoked")
        prior_snapshot = build_state([passed], trusted_ids=["evt-revoked"], current_graph=current_graph)
        prior_plan = plan_next_actions(planner_context(prior_snapshot, graph_input=current_graph))
        self.assertTrue(any(item.get("target_node_id") == "target" and item["kind"] == "practice" for item in prior_plan["actions"]))

        # The server's next authorized snapshot excludes the revoked event.
        # Replaying from that snapshot must not carry forward prior mastery.
        revoked_snapshot = build_state([], current_graph=current_graph)
        revoked_plan = plan_next_actions(planner_context(revoked_snapshot, graph_input=current_graph))
        self.assertEqual(["evt-revoked"], next(row for row in prior_snapshot["current_graph_targets"] if row["node_id"] == "foundation")["event_refs"])
        self.assertEqual([], next(row for row in revoked_snapshot["current_graph_targets"] if row["node_id"] == "foundation")["event_refs"])
        self.assertTrue(any(item.get("target_node_id") == "foundation" and item["kind"] == "learn" for item in revoked_plan["actions"]))
        self.assertFalse(any(item.get("target_node_id") == "target" and item["kind"] == "practice" for item in revoked_plan["actions"]))

        unmapped = learner_event("evt-unmapped", event_scope=scope("unmapped-capability", ["unmapped-topic"]))
        unmapped_snapshot = build_state([unmapped], trusted_ids=["evt-unmapped"], current_graph=current_graph)
        foundation = next(row for row in unmapped_snapshot["current_graph_targets"] if row["node_id"] == "foundation")
        self.assertEqual("unknown", foundation["evidence_status"])
        self.assertEqual([], foundation["event_refs"])

    def test_stale_scope_goal_version_or_cutoff_cannot_reuse_verified_state(self):
        current_graph = graph()
        passed = learner_event("evt-pass")
        ledger = build_state([passed], trusted_ids=["evt-pass"], current_graph=current_graph)
        before = deepcopy(ledger)
        mismatched_scope = deepcopy(ledger)
        next(item for item in mismatched_scope["current_graph_targets"] if item["node_id"] == "foundation")["scope"] = scope("different-cap", ["syntax"])
        scope_state = build_personalization_state(mismatched_scope, current_graph, goal_id=GOAL, history_cursor=CUTOFF)
        self.assertEqual("unknown", scope_state["by_node"]["foundation"]["evidence_status"])
        self.assertIn("ledger_target_scope_mismatch:foundation", scope_state["warnings"])

        wrong_goal = deepcopy(ledger)
        next(item for item in wrong_goal["current_graph_targets"] if item["node_id"] == "foundation")["goal_id"] = "goal-other"
        goal_state = build_personalization_state(wrong_goal, current_graph, goal_id=GOAL, history_cursor=CUTOFF)
        self.assertEqual("unknown", goal_state["by_node"]["foundation"]["evidence_status"])

        wrong_version = build_personalization_state(ledger, {**current_graph, "graph_version": GRAPH_VERSION + 1}, goal_id=GOAL, history_cursor=CUTOFF)
        self.assertEqual("needs_review", wrong_version["status"])
        wrong_cutoff = build_personalization_state(ledger, current_graph, goal_id=GOAL, history_cursor="2026-10-12T10:01:00Z")
        self.assertEqual("needs_review", wrong_cutoff["status"])
        opaque_cursor = build_personalization_state(ledger, current_graph, goal_id=GOAL, history_cursor="synthetic-history-12")
        self.assertEqual("ok", opaque_cursor["status"])
        self.assertEqual("verified_independent", opaque_cursor["by_node"]["foundation"]["evidence_status"])
        self.assertIn("planner_history_cursor_opaque_not_compared", opaque_cursor["warnings"])
        self.assertEqual(before, ledger)

    def test_preferences_only_rank_admitted_resources_and_planner_keeps_budgets(self):
        def candidate(resource_id: str, resource_type: str, access: str = "reachable") -> dict:
            return {
                "resource": {
                    "resource_id": resource_id, "url": f"https://example.org/{resource_id}",
                    "type": resource_type, "platform": "Example", "title": "Syntax guide",
                    "difficulty": "unknown", "quality_basis": [], "verification_status": access,
                    "checked_at": "2026-10-12T00:00:00Z" if access != "unverified" else None,
                },
                "match_context": {"node_ids": ["foundation"], "scope_terms": ["syntax"]},
            }
        rank_context = {
            "target_node_id": "foundation", "target_node": {"node_id": "foundation", "title": "Syntax", "scope": scope("cap-foundation", ["syntax"])},
            "available_resources": [candidate("article", "article"), candidate("course", "course"), candidate("unreachable-course", "course", "unreachable")],
            "user_preferences": {"preferred_types": ["course"]},
        }
        ranked = rank_resources(rank_context)
        self.assertEqual(["course", "article"], [row["resource"]["resource_id"] for row in ranked["items"]])
        self.assertEqual("unreachable-course", ranked["rejected"][0]["resource_id"])
        unknown_preferences = rank_resources({**rank_context, "user_preferences": {}})
        self.assertEqual("article", unknown_preferences["items"][0]["resource"]["resource_id"])
        self.assertEqual("unreachable-course", unknown_preferences["rejected"][0]["resource_id"])

        empty = build_state([], current_graph=graph())
        context = planner_context(empty, budgets={"learning_minutes_remaining": 5})
        context["action_catalog"]["foundation"]["estimated_minutes"] = 20
        context["user_preferences"] = {"preferred_action_kinds": ["practice"]}
        result = plan_next_actions(context)
        self.assertFalse(any(item.get("target_node_id") == "target" and item["kind"] == "practice" for item in result["actions"]))
        self.assertTrue(any(item.get("target_node_id") == "foundation" and item["reason_code"] == "exceeds_user_learning_budget" for item in result["blocked_candidates"]))


if __name__ == "__main__":
    unittest.main()
