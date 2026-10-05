"""Exercise B adapters with A's schema-shaped business objects."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker

from skillsmap_algorithms.assessment.api import get_public_checks, grade_business_answer
from skillsmap_algorithms.learner_modeling.api import build_learner_state, build_learner_state_from_business


CUTOFF = "2026-10-05T12:00:00Z"
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "packages/contracts/schemas/skillsmap.schema.json").read_text(encoding="utf-8"))


def validate_contract(value, definition):
    Draft202012Validator(
        {"$ref": f"#/$defs/{definition}", "$defs": SCHEMA["$defs"]},
        format_checker=FormatChecker(),
    ).validate(value)


def graph_for_scope(scope, *, graph_version=4, node_id="button-node"):
    return {
        "goal_id": "goal-web",
        "goal_version": 2,
        "graph_version": graph_version,
        "nodes": [{
            "node_id": node_id,
            "title": "Button click handler",
            "description": "Connect a click event to its handler.",
            "kind": "topic",
            "scope": deepcopy(scope),
            "evidence_refs": [],
        }],
        "edges": [],
        "sources": [],
        "content_status": "mock",
        "warnings": [],
    }


def learner_event(event_id, scope, *, kind="self_report", note="A-authorized event",
                  occurred_at="2026-10-05T09:00:00Z", recorded_at="2026-10-05T10:00:00Z",
                  supersedes_event_id=None, assessment=None, node_id="button-node"):
    # This is the formal LearnerEvent shape. In particular, graph_version is
    # deliberately absent; it belongs to SkillGraph, not LearnerEvent.
    return {
        "event_id": event_id,
        "goal_id": "goal-web",
        "node_id": node_id,
        "scope": deepcopy(scope),
        "kind": kind,
        "note": note,
        "occurred_at": occurred_at,
        "recorded_at": recorded_at,
        "supersedes_event_id": supersedes_event_id,
        "assessment": deepcopy(assessment),
    }


class MemberALearnerCompatibilityTests(unittest.TestCase):
    def test_formal_check_answer_and_outcome_chain_into_current_target(self):
        check = get_public_checks("check-js-click-listener")[0]
        answer_request = {"answer": "button.onclick = handleClick;", "help_used": "none_reported"}
        outcome = grade_business_answer(
            check,
            answer_request,
            server_observation={
                "help_capture_complete": True,
                "help_seen": False,
                "isolated_check": True,
            },
        )

        self.assertEqual(set(outcome), {
            "check_id", "rubric_version", "result", "grading_mode", "independence", "coverage",
        })
        self.assertEqual(outcome["result"], "passed")
        self.assertEqual(outcome["independence"], "independent")
        validate_contract(check, "Check")
        validate_contract(answer_request, "AnswerRequest")
        validate_contract(outcome, "AssessmentOutcome")
        event = learner_event(
            "evt-click-pass", check["scope"], kind="assessment", assessment=outcome,
            note="server-authorized saved assessment outcome",
        )
        graph = graph_for_scope(check["scope"])
        validate_contract(event, "LearnerEvent")
        validate_contract(graph, "SkillGraph")
        result = build_learner_state_from_business(
            [event], graph, CUTOFF, server_trusted_event_ids=[event["event_id"]],
        )

        self.assertEqual(result["graph_version"], graph["graph_version"])
        self.assertEqual(result["current_graph_targets"][0]["node_id"], "button-node")
        self.assertEqual(result["current_graph_targets"][0]["evidence_status"], "verified_independent")
        self.assertEqual(result["current_graph_targets"][0]["event_refs"], ["evt-click-pass"])
        self.assertNotIn("graph_version", result["event_ledger"][0]["raw_event"])
        self.assertIsNone(result["event_ledger"][0]["graph_version"])

    def test_failed_inconclusive_or_helped_outcomes_never_become_verified(self):
        public_check = get_public_checks("check-js-click-listener")[0]
        graph = graph_for_scope(public_check["scope"])
        cases = [
            ("failed", "button.onclick = handleClick();", "none_reported", True, "observed_difficulty"),
            ("uncertain", "I would probably wire the click handler here.", "unknown", False, "inconclusive"),
            ("assisted", "button.onclick = handleClick;", "tutor", True, "assisted_performance"),
        ]
        for event_id, answer, help_used, provide_clean_observation, expected_state in cases:
            with self.subTest(event_id=event_id):
                options = {}
                if provide_clean_observation:
                    options["server_observation"] = {
                        "help_capture_complete": True,
                        "help_seen": False,
                        "isolated_check": True,
                    }
                outcome = grade_business_answer(
                    public_check,
                    {"answer": answer, "help_used": help_used},
                    **options,
                )
                item = learner_event(event_id, public_check["scope"], kind="assessment", assessment=outcome)
                state = build_learner_state_from_business(
                    [item], graph, CUTOFF, server_trusted_event_ids=[event_id],
                )
                self.assertNotEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")
                self.assertEqual(state["current_graph_targets"][0]["evidence_status"], expected_state)

    def test_real_grade_cannot_affect_unassessed_scope_in_business_or_internal_entry(self):
        check = get_public_checks("check-js-click-listener")[0]
        checked_scope = deepcopy(check["scope"])
        widened_scope = {**checked_scope, "coverage": [*checked_scope["coverage"], "unassessed-extra-skill"]}
        graph = graph_for_scope(widened_scope, node_id="broad-node")
        for node_id, node_scope in (
            ("checked-node", checked_scope),
            ("unassessed-node", {**checked_scope, "coverage": ["unassessed-extra-skill"]}),
            ("deeper-node", {**checked_scope, "depth": "deep"}),
        ):
            graph["nodes"].append({**deepcopy(graph["nodes"][0]), "node_id": node_id, "scope": node_scope})
        validate_contract(graph, "SkillGraph")
        cases = [
            ("passed", "button.onclick = handleClick;", "none_reported", "verified_independent"),
            ("failed", "button.onclick = handleClick();", "none_reported", "observed_difficulty"),
            ("assisted", "button.onclick = handleClick;", "tutor", "assisted_performance"),
            ("uncertain", "I would probably wire the handler here.", "unknown", "inconclusive"),
        ]
        for event_id, answer, help_used, expected in cases:
            with self.subTest(case=event_id):
                outcome = grade_business_answer(
                    check, {"answer": answer, "help_used": help_used},
                    server_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
                )
                item = learner_event(event_id, widened_scope, kind="assessment", assessment=outcome)
                validate_contract(item, "LearnerEvent")
                original = deepcopy(item)
                business = build_learner_state_from_business(
                    [item], graph, CUTOFF, server_trusted_event_ids=[event_id],
                )
                internal = build_learner_state({
                    "authorized_events": [item], "current_graph": graph, "history_cutoff": CUTOFF,
                    "trusted_event_ids": [event_id],
                })
                for state in (business, internal):
                    targets = {row["node_id"]: row for row in state["current_graph_targets"]}
                    self.assertEqual(targets["checked-node"]["evidence_status"], expected)
                    for node_id in ("broad-node", "unassessed-node", "deeper-node"):
                        self.assertEqual(targets[node_id]["evidence_status"], "unknown")
                        self.assertEqual(targets[node_id]["event_refs"], [])
                    self.assertEqual(state["capabilities"][0]["scope"]["coverage"], checked_scope["coverage"])
                    self.assertEqual(state["event_ledger"][0]["scope"]["coverage"], checked_scope["coverage"])
                    self.assertEqual(state["event_ledger"][0]["raw_event"], original)
                    self.assertEqual(state["event_ledger"][0]["assessment"], outcome)
                    self.assertIn(f"assessment_scope_limited_to_checked_coverage:{event_id}", state["warnings"])
                self.assertEqual(item, original)

    def test_business_assessment_declared_subset_remains_usable_without_expanding_to_extra_outcome_tokens(self):
        check = get_public_checks("check-js-click-listener")[0]
        outcome = grade_business_answer(
            check, {"answer": "button.onclick = handleClick;", "help_used": "none_reported"},
            server_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        )
        outcome["coverage"].append("other-checked-component")
        item = learner_event("subset", check["scope"], kind="assessment", assessment=outcome)
        validate_contract(item, "LearnerEvent")
        graph = graph_for_scope(check["scope"])
        graph["nodes"].append({
            **deepcopy(graph["nodes"][0]), "node_id": "outside-declared-scope",
            "scope": {**deepcopy(check["scope"]), "coverage": ["other-checked-component"]},
        })
        state = build_learner_state_from_business([item], graph, CUTOFF, server_trusted_event_ids=["subset"])
        self.assertEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")
        self.assertEqual(state["current_graph_targets"][1]["event_refs"], [])
        self.assertIn("assessment_coverage_outside_declared_scope:subset", state["warnings"])

    def test_business_adapter_rejects_missing_or_malformed_checked_coverage(self):
        check = get_public_checks("check-js-click-listener")[0]
        outcome = grade_business_answer(check, {"answer": "button.onclick = handleClick;", "help_used": "none_reported"})
        for value in (None, [], "bind-click-event", ["bind-click-event", 7], [" "]):
            with self.subTest(value=value):
                invalid = {**deepcopy(outcome), "coverage": value}
                item = learner_event("malformed", check["scope"], kind="assessment", assessment=invalid)
                with self.assertRaisesRegex(ValueError, "not contract-shaped"):
                    build_learner_state_from_business([item], graph_for_scope(check["scope"]), CUTOFF)
        missing = deepcopy(outcome)
        missing.pop("coverage")
        item = learner_event("missing", check["scope"], kind="assessment", assessment=missing)
        with self.assertRaisesRegex(ValueError, "missing fields"):
            build_learner_state_from_business([item], graph_for_scope(check["scope"]), CUTOFF)
        for depth in (None, "arbitrary", [], {}, 7):
            with self.subTest(depth=depth):
                item = learner_event("bad-depth", {**deepcopy(check["scope"]), "depth": depth}, kind="assessment", assessment=outcome)
                with self.assertRaisesRegex(ValueError, "scope is not contract-shaped"):
                    build_learner_state_from_business([item], graph_for_scope(check["scope"]), CUTOFF)

    def test_scope_shrink_fixture_contains_schema_valid_events_and_graph(self):
        fixture = json.loads((ROOT / "data/fixtures/member-b-memory-cases.json").read_text(encoding="utf-8"))
        case = next(item for item in fixture["cases"] if item["case_id"] == "memory-self-report-scope-shrink-correction")
        execution = case["execution"]
        for event in execution["authorized_events"]:
            validate_contract(event, "LearnerEvent")
            self.assertNotIn("graph_version", event)
        validate_contract(execution["current_graph"], "SkillGraph")
        replayed = build_learner_state_from_business(
            execution["authorized_events"],
            execution["current_graph"],
            execution["history_cutoff"],
            server_trusted_event_ids=execution["trusted_event_ids"],
            server_trusted_event_order=execution["trusted_event_order"],
            server_scope_map=execution["scope_map"],
        )
        targets = {item["node_id"]: item for item in replayed["current_graph_targets"]}
        self.assertEqual(targets["form-labels-full"]["evidence_status"], "unknown")
        self.assertEqual(targets["form-label-tags-only"]["event_refs"], ["evt-labels-narrow-correction"])

    def test_browser_claimed_trust_does_not_verify_without_server_evidence(self):
        check = get_public_checks("check-js-click-listener")[0]
        outcome = grade_business_answer(check, {
            "answer": "button.onclick = handleClick;",
            "help_used": "none_reported",
            "trusted_observation": {
                "help_capture_complete": True,
                "help_seen": False,
                "isolated_check": True,
            },
            "independence": "independent",
            "private_rubric": {"criteria": []},
        })
        self.assertEqual(outcome["result"], "passed")
        self.assertEqual(outcome["independence"], "unknown")
        event = learner_event("evt-client-claim", check["scope"], kind="assessment", assessment=outcome)
        state = build_learner_state_from_business([event], graph_for_scope(check["scope"]), CUTOFF)
        self.assertNotEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")

    def test_narrow_self_report_correction_replays_and_replaces_current_scope_only(self):
        broad = {
            "capability_id": "html-form-labels",
            "coverage": ["tags", "forms"],
            "depth": "basic",
            "context": "HTML form labels",
        }
        narrow = {**deepcopy(broad), "coverage": ["tags"]}
        old = learner_event(
            "evt-old-wide", broad, note="I know both tags and forms.",
            node_id="form-labels-full",
        )
        correction = learner_event(
            "evt-new-tags-only", narrow, note="Correction: only label tags, not forms generally.",
            occurred_at="2026-10-05T10:30:00Z", recorded_at="2026-10-05T11:00:00Z",
            supersedes_event_id="evt-old-wide", node_id="form-label-tags",
        )
        graph = {
            "goal_id": "goal-web", "goal_version": 2, "graph_version": 4,
            "nodes": [
                {"node_id": "form-labels-full", "title": "Forms and labels", "description": "", "kind": "topic", "scope": broad, "evidence_refs": []},
                {"node_id": "form-label-tags", "title": "Label tags", "description": "", "kind": "topic", "scope": narrow, "evidence_refs": []},
            ],
            "edges": [], "sources": [], "content_status": "mock", "warnings": [],
        }

        before_correction = build_learner_state_from_business([old], graph, CUTOFF)
        self.assertEqual(before_correction["current_graph_targets"][0]["evidence_status"], "self_reported")
        replayed = build_learner_state_from_business(
            [correction], graph, CUTOFF, existing_state=before_correction,
        )

        by_id = {row["event_id"]: row for row in replayed["event_ledger"]}
        self.assertEqual(set(by_id), {"evt-old-wide", "evt-new-tags-only"})
        self.assertFalse(by_id["evt-old-wide"]["effective"])
        self.assertTrue(by_id["evt-new-tags-only"]["effective"])
        targets = {row["node_id"]: row for row in replayed["current_graph_targets"]}
        self.assertEqual(targets["form-labels-full"]["evidence_status"], "unknown")
        self.assertEqual(targets["form-labels-full"]["event_refs"], [])
        self.assertEqual(targets["form-label-tags"]["evidence_status"], "self_reported")
        self.assertEqual(targets["form-label-tags"]["event_refs"], ["evt-new-tags-only"])
        self.assertEqual(replayed["event_ledger"][0]["raw_event"], old)
        self.assertNotIn("graph_version", replayed["event_ledger"][0]["raw_event"])

    def test_graph_rollback_keeps_authorized_history_and_cutoff_replays_prior_scope(self):
        scope = {
            "capability_id": "web-click-handler", "coverage": ["click"],
            "depth": "basic", "context": "browser button event",
        }
        event = learner_event("evt-before-rollback", scope)
        current = graph_for_scope(scope, graph_version=4)
        state_v4 = build_learner_state_from_business([event], current, CUTOFF)
        rollback_graph = graph_for_scope(scope, graph_version=1)
        rolled_back = build_learner_state_from_business(
            [], rollback_graph, CUTOFF, existing_state=state_v4,
        )
        self.assertEqual(rolled_back["graph_version"], 1)
        self.assertEqual(rolled_back["event_ledger"][0]["event_id"], "evt-before-rollback")
        self.assertEqual(rolled_back["current_graph_targets"][0]["event_refs"], ["evt-before-rollback"])

        before_event_time = build_learner_state_from_business(
            [event], current, "2026-10-05T09:30:00Z",
        )
        self.assertEqual(before_event_time["event_ledger"], [])
        self.assertEqual(before_event_time["current_graph_targets"][0]["evidence_status"], "unknown")

    def test_empty_identity_and_mismatched_capability_do_not_reuse_by_title(self):
        target_scope = {
            "capability_id": "web-dom-select", "coverage": ["element-id"],
            "depth": "basic", "context": "browser DOM",
        }
        graph = graph_for_scope(target_scope)
        unaligned_scope = {**deepcopy(target_scope), "capability_id": None}
        unaligned = learner_event("evt-unaligned", unaligned_scope, node_id=None)
        unaligned_state = build_learner_state_from_business([unaligned], graph, CUTOFF)
        self.assertEqual(unaligned_state["current_graph_targets"][0]["evidence_status"], "unknown")
        self.assertEqual(unaligned_state["current_graph_targets"][0]["event_refs"], [])
        self.assertIn("evt-unaligned", unaligned_state["unmapped_event_refs"])

        other_domain = {**deepcopy(target_scope), "capability_id": "music-select", "context": "music app"}
        mismatch = learner_event("evt-other-domain", other_domain)
        mismatch_state = build_learner_state_from_business([mismatch], graph, CUTOFF)
        self.assertEqual(mismatch_state["current_graph_targets"][0]["evidence_status"], "unknown")
        self.assertEqual(mismatch_state["current_graph_targets"][0]["event_refs"], [])


if __name__ == "__main__":
    unittest.main()
