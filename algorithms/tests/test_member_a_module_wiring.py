"""Exercise the B-owned module chain with schema-shaped internal inputs.

This is a simulated local compatibility check. It does not call an account or
storage service and does not claim that those services are integrated.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
ALGORITHM_SOURCE = str(ROOT / "algorithms" / "src")
if ALGORITHM_SOURCE not in sys.path:
    sys.path.insert(0, ALGORITHM_SOURCE)

from skillsmap_algorithms.assessment.api import get_public_checks, grade_business_answer, propose_checks  # noqa: E402
from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business  # noqa: E402
from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402
from skillsmap_algorithms.wiki_compilation.api import compile_wiki  # noqa: E402


SCHEMA = json.loads((ROOT / "packages/contracts/schemas/skillsmap.schema.json").read_text(encoding="utf-8"))
GOAL_ID = "goal-button-wiring"
CUTOFF = "2026-10-05T12:00:00Z"


def validate_contract(value, definition: str) -> None:
    Draft202012Validator(
        {"$ref": f"#/$defs/{definition}", "$defs": SCHEMA["$defs"]},
        format_checker=FormatChecker(),
    ).validate(value)


def node(node_id: str, title: str, scope: dict, kind: str = "foundation") -> dict:
    return {
        "node_id": node_id,
        "title": title,
        "description": f"Internal compatibility fixture for {title}.",
        "kind": kind,
        "scope": deepcopy(scope),
        "evidence_refs": [],
    }


def edge(edge_id: str, source: str, target: str, *, group: dict | None = None,
         relation: str = "prerequisite", requirement: str = "required") -> dict:
    return {
        "edge_id": edge_id,
        "source_id": source,
        "target_id": target,
        "relation": relation,
        "requirement": requirement,
        "prerequisite_group": deepcopy(group),
        "evidence_refs": [],
    }


def event(event_id: str, node_id: str, scope: dict, *, kind: str, note: str,
          assessment: dict | None = None) -> dict:
    return {
        "event_id": event_id,
        "goal_id": GOAL_ID,
        "node_id": node_id,
        "scope": deepcopy(scope),
        "kind": kind,
        "note": note,
        "occurred_at": "2026-10-05T09:00:00Z",
        "recorded_at": "2026-10-05T10:00:00Z",
        "supersedes_event_id": None,
        "assessment": deepcopy(assessment),
    }


class MemberBInternalModuleWiringTests(unittest.TestCase):
    def test_business_shaped_ledger_diagnostics_planning_resources_and_private_wiki(self):
        spec = {
            "goal_id": GOAL_ID,
            "goal_version": 2,
            "spec": {
                "title": "让网页按钮正常响应点击",
                "domain": "web-development",
                "purpose": "将按钮点击事件连接到处理函数。",
                "current_level": "会基础 HTML",
                "boundary": {
                    "included_topics": ["DOM 元素选择", "点击事件绑定"],
                    "excluded_topics": ["server deployment"],
                    "target_depth": "application",
                    "notes": "只覆盖浏览器端按钮行为。",
                },
                "explanation_preference": "steps_and_examples",
            },
            "status": "confirmed",
            "confirmed_at": "2026-10-05T08:00:00Z",
            "graph_version": 4,
        }
        validate_contract(spec, "GoalSpec")

        select_check = get_public_checks("check-js-select-id")[0]
        binding_check = get_public_checks("check-js-click-listener")[0]
        for check in (select_check, binding_check):
            validate_contract(check, "Check")
        select_scope = deepcopy(select_check["scope"])
        binding_scope = deepcopy(binding_check["scope"])
        condition_scope = {
            "capability_id": "form-empty-condition",
            "coverage": ["detect-empty-input"],
            "depth": "basic",
            "context": "browser form submit handler",
        }
        target_scope = {
            "capability_id": "button-click-result",
            "coverage": ["button-no-response"],
            "depth": "application",
            "context": "browser button interaction",
        }
        application_scope = {
            "capability_id": "button-web-application",
            "coverage": ["button application"],
            "depth": "application",
            "context": "browser application",
        }
        out_of_scope = {
            "capability_id": "server-deployment",
            "coverage": ["server deployment"],
            "depth": "application",
            "context": "backend infrastructure",
        }
        graph = {
            "goal_id": GOAL_ID,
            "goal_version": spec["goal_version"],
            "graph_version": spec["graph_version"],
            "nodes": [
                node("goal-button", "按钮点击结果", target_scope, "goal"),
                node("n-select", "按 id 选择 DOM 元素", select_scope),
                node("n-bind", "绑定 click 处理函数", binding_scope),
                node("n-condition", "检查空表单输入", condition_scope),
                node("n-application", "完成浏览器端按钮应用", application_scope, "application"),
                node("n-server", "部署 server deployment", out_of_scope),
            ],
            "edges": [
                edge("e-select-all", "n-select", "goal-button", group={"group_id": "button-required", "rule": "all"}),
                edge("e-bind-any", "n-bind", "goal-button", group={"group_id": "button-alternative", "rule": "any"}),
                edge("e-condition-any", "n-condition", "goal-button", group={"group_id": "button-alternative", "rule": "any"}),
                edge("e-excluded-required", "n-server", "goal-button"),
                edge("e-optional-application", "goal-button", "n-application", relation="application", requirement="optional"),
            ],
            "sources": [],
            "content_status": "mock",
            "warnings": ["hand_written_simulated_internal_wiring_case"],
        }
        validate_contract(graph, "SkillGraph")

        answer = {"answer": 'button.addEventListener("click", handleClick);', "help_used": "none_reported"}
        validate_contract(answer, "AnswerRequest")
        outcome = grade_business_answer(
            binding_check,
            answer,
            # Synthetic server-side observation is kept separate from AnswerRequest.
            server_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        )
        validate_contract(outcome, "AssessmentOutcome")
        self.assertEqual(outcome["independence"], "independent")

        self_report = event(
            "evt-self-select", "n-select", select_scope, kind="self_report",
            note="RAW_PRIVATE_NOTE_SENTINEL: learner says they recognize querySelector.",
        )
        assessed = event(
            "evt-assess-binding", "n-bind", binding_scope, kind="assessment",
            note="Authorized assessment outcome saved by the server.", assessment=outcome,
        )
        for learner_event in (self_report, assessed):
            validate_contract(learner_event, "LearnerEvent")
            self.assertNotIn("graph_version", learner_event)
        unauthorized_private_event = event(
            "evt-private-user-b", "n-select", select_scope, kind="self_report",
            note="UNAUTHORIZED_USER_B_PRIVATE_MARKER",
        )
        validate_contract(unauthorized_private_event, "LearnerEvent")

        state = build_learner_state_from_business(
            [self_report, assessed],
            graph,
            CUTOFF,
            server_trusted_event_ids=["evt-assess-binding"],
        )
        target_states = {row["node_id"]: row for row in state["current_graph_targets"]}
        self.assertEqual(target_states["n-select"]["evidence_status"], "self_reported")
        self.assertEqual(target_states["n-bind"]["evidence_status"], "verified_independent")
        self.assertEqual(target_states["n-select"]["event_refs"], ["evt-self-select"])

        candidates = propose_checks({
            "issue_id": "button-no-response",
            "goal_ids": [GOAL_ID],
            "evidence_refs": ["evt-self-select"],
        })
        self.assertTrue(candidates)
        diagnostics_by_check = {item["check_id"]: item for item in candidates}
        diagnostic_mapping = {
            item["candidate_id"]: {
                "check-js-select-id": "n-select",
                "check-js-click-listener": "n-bind",
                "check-js-empty-value": "n-condition",
            }[item["check_id"]]
            for item in candidates
        }

        resource = {
            "resource_id": "resource-dom-select-simulated",
            "url": "https://example.invalid/dom-query-selector",
            "type": "article",
            "platform": "example.invalid",
            "title": "DOM selection by id",
            "difficulty": "unknown",
            "quality_basis": [],
            "verification_status": "unverified",
            "checked_at": None,
        }
        validate_contract(resource, "ResourceCandidate")
        match_context = {"node_ids": ["n-select"], "scope_terms": ["select-element-by-id"]}
        ranked = rank_resources({
            "target_node_id": "n-select",
            "target_node": graph["nodes"][1],
            "available_resources": [{"resource": resource, "match_context": match_context}],
        })
        self.assertEqual(ranked["target_node_id"], "n-select")
        self.assertEqual(set(ranked["items"][0]), {"resource", "ranking"})
        self.assertEqual(ranked["items"][0]["resource"], resource)
        self.assertEqual(ranked["items"][0]["ranking"]["access_state"], "unverified")
        self.assertEqual(ranked["items"][0]["ranking"]["quality_observation"], "unknown")
        self.assertIn("difficulty_unknown", ranked["items"][0]["ranking"]["reasons"])

        # The target-node mapping is adapter metadata, so carry it beside the
        # schema resource/ranking wrapper when a planner consumes ranked items.
        planner_resources = [
            {**deepcopy(item), "match_context": deepcopy(match_context)}
            for item in ranked["items"]
        ]
        planning_context = {
            "goal": spec,
            "graph": graph,
            "target_node_ids": ["goal-button"],
            "capability_state": state,
            "diagnostic_candidates": candidates,
            "diagnostic_node_mapping": diagnostic_mapping,
            "resource_rank_target_node_id": ranked["target_node_id"],
            "resource_candidates": planner_resources,
            "budgets": {
                "learning_minutes_remaining": 35,
                "system_call_budget_remaining": 2,
                "generated_node_budget_remaining": 1,
            },
            "action_catalog": {"n-select": {"estimated_minutes": 15, "system_calls": 0, "estimated_new_nodes": 0}},
            "history_cursor": "internal-wiring-cutoff-1",
        }
        before_planning = deepcopy(planning_context)
        plan = plan_next_actions(planning_context)
        self.assertEqual(planning_context, before_planning)
        self.assertEqual(plan["status"], "ok")
        actions = plan["actions"]
        target_block = next(item for item in plan["blocked_candidates"] if item.get("target_node_id") == "goal-button")
        missing_prerequisites = {item["node_id"] for item in target_block["missing_prerequisites"]}
        self.assertEqual(missing_prerequisites, {"n-select", "n-server"})
        self.assertTrue(any("required_prerequisite_conflicts_with_excluded_scope:n-server" in warning for warning in plan["warnings"]))
        learn_action = next(item for item in actions if item["kind"] == "learn" and item["target_node_id"] == "n-select")
        self.assertEqual(learn_action["resource_ids"], [resource["resource_id"]])
        self.assertFalse(any(item.get("target_node_id") in {"n-bind", "n-application", "n-server"} for item in actions))
        check_action = next(item for item in actions if item["kind"] == "check")
        self.assertEqual(check_action["candidate_ref"], diagnostics_by_check["check-js-select-id"])
        self.assertEqual(check_action["candidate_ref"]["candidate_id"], diagnostics_by_check["check-js-select-id"]["candidate_id"])
        self.assertEqual(check_action["candidate_ref"]["coverage"], diagnostics_by_check["check-js-select-id"]["coverage"])
        self.assertEqual(check_action["target_node_id"], "n-select")

        declined_context = deepcopy(planning_context)
        declined_context["user_preferences"] = {
            "declined_candidate_ids": [diagnostics_by_check["check-js-select-id"]["candidate_id"]],
        }
        declined_plan = plan_next_actions(declined_context)
        self.assertFalse(any(item["kind"] == "check" for item in declined_plan["actions"]))
        self.assertTrue(any(item["kind"] == "learn" and item["target_node_id"] == "n-select" for item in declined_plan["actions"]))
        self.assertEqual(target_states["n-select"]["event_refs"], ["evt-self-select"])

        source = {
            "source_id": "src-reviewed-dom-doc",
            "review_status": "human_reviewed",
            "reviewed_claim_ids": ["wiki-source", "wiki-correction"],
            "is_current": True,
            "verification_status": "reachable",
            "reviewed_scope": "DOM selection by id",
        }
        conflict_source_a = {"source_id": "src-conflict", "review_status": "human_reviewed", "reviewed_claim_ids": ["wiki-conflict"], "is_current": True}
        conflict_source_b = {**conflict_source_a, "reviewed_scope": "different source body"}
        existing_wiki = {
            "version": 3,
            "items": [{"item_id": "wiki-old", "fact_key": "dom-select", "claim_text": "Old DOM guidance."}],
        }
        wiki_candidates = [
            {"candidate_id": "wiki-event", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-a", "event_refs": ["evt-self-select"]},
            {"candidate_id": "wiki-source", "claim_type": "source_fact", "visibility": "private", "owner_id": "user-a", "claim_text": "The reviewed document covers DOM selection by id.", "fact_key": "dom-select", "source_refs": ["src-reviewed-dom-doc"]},
            {"candidate_id": "wiki-correction", "claim_type": "correction", "visibility": "private", "owner_id": "user-a", "claim_text": "Corrected DOM guidance.", "correction_of": "wiki-old", "event_refs": ["evt-assess-binding"], "source_refs": ["src-reviewed-dom-doc"]},
            {"candidate_id": "wiki-missing-event", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-a", "event_refs": ["evt-private-user-b"]},
            {"candidate_id": "wiki-missing-source", "claim_type": "source_fact", "visibility": "private", "owner_id": "user-a", "claim_text": "Unsupported source claim.", "source_refs": ["src-missing"]},
            {"candidate_id": "wiki-conflict", "claim_type": "source_fact", "visibility": "private", "owner_id": "user-a", "claim_text": "Conflicted source claim.", "source_refs": ["src-conflict"]},
            {"candidate_id": "wiki-wrong-owner", "claim_type": "event_summary", "visibility": "private", "owner_id": "user-b", "event_refs": ["evt-self-select"]},
            {"candidate_id": "wiki-private-to-domain", "claim_type": "event_summary", "visibility": "domain", "event_refs": ["evt-self-select"]},
        ]
        wiki = compile_wiki({
            "authorization_context": {
                "can_write_private_wiki": True,
                "private_wiki_owner_id": "user-a",
                "authorized_event_owner_id": "user-a",
                "can_publish_domain_wiki": False,
                "consent_allows_publication": False,
                "deidentification_reviewed": False,
            },
            # Only A-authorized events enter this candidate/reference index.
            "events": [self_report, assessed],
            "knowledge_sources": [source, conflict_source_a, conflict_source_b],
            "existing_wiki": existing_wiki,
            "candidates": wiki_candidates,
        })
        changes = {row["item"]["candidate_id"]: row["item"] for row in wiki["changes"]}
        self.assertEqual(changes["wiki-event"]["evidence_refs"]["learning_event_ids"], ["evt-self-select"])
        self.assertEqual(changes["wiki-event"]["evidence_refs"]["knowledge_source_ids"], [])
        self.assertEqual(changes["wiki-source"]["evidence_refs"]["learning_event_ids"], [])
        self.assertEqual(changes["wiki-source"]["evidence_refs"]["knowledge_source_ids"], ["src-reviewed-dom-doc"])
        self.assertEqual(changes["wiki-source"]["status"], "conflict_pending_review")
        self.assertEqual(changes["wiki-correction"]["supersedes_item_id"], "wiki-old")
        self.assertEqual(changes["wiki-correction"]["status"], "proposed_correction")
        self.assertEqual(changes["wiki-correction"]["evidence_refs"]["learning_event_ids"], ["evt-assess-binding"])
        self.assertEqual(changes["wiki-correction"]["evidence_refs"]["knowledge_source_ids"], ["src-reviewed-dom-doc"])
        rejected = {item["candidate_id"]: item["reason_codes"] for item in wiki["rejected"]}
        self.assertIn("missing_or_conflicted_learning_event_reference", rejected["wiki-missing-event"])
        self.assertIn("missing_or_conflicted_knowledge_source_reference", rejected["wiki-missing-source"])
        self.assertIn("missing_or_conflicted_knowledge_source_reference", rejected["wiki-conflict"])
        self.assertIn("private_wiki_owner_mismatch", rejected["wiki-wrong-owner"])
        self.assertIn("private_event_cannot_enter_domain_wiki_without_consent_and_deidentification_review", rejected["wiki-private-to-domain"])
        self.assertEqual(wiki["deduplication"]["conflicted_source_ids"], ["src-conflict"])
        # The ledger is an auditable local record and intentionally retains
        # authorized raw events; the privacy guarantee checked here is that
        # the Wiki proposal does not copy the note or accept an unauthorized ref.
        serialized_outputs = json.dumps({"plan": plan, "declined_plan": declined_plan, "wiki": wiki}, ensure_ascii=False)
        self.assertNotIn("RAW_PRIVATE_NOTE_SENTINEL", serialized_outputs)
        self.assertNotIn("UNAUTHORIZED_USER_B_PRIVATE_MARKER", serialized_outputs)
        self.assertFalse(wiki["write_performed"])


if __name__ == "__main__":
    unittest.main()
