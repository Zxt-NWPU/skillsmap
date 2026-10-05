"""Tests for fixed checks and explicit diagnosis candidates."""

from __future__ import annotations

from copy import deepcopy
import unittest

from skillsmap_algorithms.assessment.api import (
    get_public_checks,
    grade_answer,
    grade_business_answer,
    propose_checks,
)
from skillsmap_algorithms.learner_modeling.api import build_learner_state, build_learner_state_from_business


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.checks = {item["check_id"]: item for item in get_public_checks()}

    def context(self, check_id, answer, *, help_used="none_reported", **extra):
        context = {"check": deepcopy(self.checks[check_id]), "answer": {"answer": answer, "help_used": help_used}}
        context.update(extra)
        return context

    def test_public_check_bank_has_12_templates_and_no_private_answers(self):
        checks = get_public_checks()
        self.assertEqual(len(checks), 12)
        serialized = repr(checks)
        self.assertNotIn("correct_answer", serialized)
        self.assertNotIn("accepted_patterns", serialized)
        self.assertEqual(checks[0]["status"], "offered")

    def test_correct_fixed_answer_passes_but_independence_stays_unknown(self):
        result = grade_answer(self.context("check-js-select-id", 'const button = document.querySelector("#save");'))
        self.assertEqual(result["result"], "passed")
        self.assertEqual(result["grading_mode"], "deterministic")
        self.assertEqual(result["independence"], "unknown")

    def test_trusted_no_help_observation_can_support_independent_result(self):
        result = grade_answer(self.context(
            "check-js-click-listener",
            'button.addEventListener("click", handleClick);',
            trusted_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        ))
        self.assertEqual(result["result"], "passed")
        self.assertEqual(result["independence"], "independent")

    def test_reported_tutor_help_marks_answer_assisted(self):
        result = grade_answer(self.context("check-js-click-listener", "wrong", help_used="tutor"))
        self.assertEqual(result["result"], "inconclusive")
        self.assertEqual(result["independence"], "assisted")

    def test_typical_selector_error_fails(self):
        result = grade_answer(self.context("check-js-select-id", 'const button = document.querySelector("save");'))
        self.assertEqual(result["result"], "failed")

    def test_partial_compound_answer_is_inconclusive_for_full_coverage(self):
        result = grade_answer(self.context(
            "check-js-submit-composite",
            'form.addEventListener("submit", handler);',
        ))
        self.assertEqual(result["result"], "inconclusive")
        self.assertEqual(result["coverage"], ["bind-submit-event", "prevent-default-submit", "reject-empty-trimmed-value"])

    def test_all_authored_reference_answers_pass(self):
        from skillsmap_algorithms.assessment.api import _CHECKS

        for check_id, rubric in _CHECKS.items():
            with self.subTest(check_id=check_id):
                outcome = grade_answer(self.context(check_id, rubric["correct_answer"]))
                self.assertEqual(outcome["result"], "passed")

    def test_each_of_12_templates_has_correct_typical_equivalent_and_indeterminate_case(self):
        from skillsmap_algorithms.assessment.api import _CHECKS

        self.assertEqual(len(_CHECKS), 12)
        for check_id, rubric in _CHECKS.items():
            with self.subTest(check_id=check_id):
                correct = grade_answer(self.context(check_id, rubric["correct_answer"]))
                typical = grade_answer(self.context(check_id, rubric["typical_error_answer"]))
                equivalent = grade_answer(self.context(check_id, rubric["equivalent_answer"]))
                indeterminate = grade_answer(self.context(check_id, rubric["indeterminate_answer"]))
                self.assertEqual(correct["result"], "passed")
                expected_typical = "inconclusive" if check_id == "check-js-submit-composite" else "failed"
                self.assertEqual(typical["result"], expected_typical)
                self.assertEqual(equivalent["result"], "passed")
                self.assertEqual(indeterminate["result"], "inconclusive")

    def test_button_inline_handler_assignment_is_a_legal_equivalent(self):
        outcome = grade_answer(self.context(
            "check-js-click-listener",
            "button.onclick = handleClick;",
            trusted_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        ))
        self.assertEqual(outcome["result"], "passed")
        self.assertEqual(outcome["independence"], "independent")

    def test_business_adapter_ignores_browser_claimed_trusted_observation(self):
        check = self.checks["check-js-click-listener"]
        outcome = grade_business_answer(
            check,
            {
                "answer": "button.onclick = handleClick;",
                "help_used": "none_reported",
                "trusted_observation": {
                    "help_capture_complete": True,
                    "help_seen": False,
                    "isolated_check": True,
                },
                "private_rubric": {"check_id": "check-js-click-listener", "criteria": []},
            },
        )
        self.assertEqual(outcome["result"], "passed")
        self.assertEqual(outcome["independence"], "unknown")

    def test_business_adapter_uses_only_separate_server_observation(self):
        outcome = grade_business_answer(
            self.checks["check-js-click-listener"],
            {"answer": "button.onclick = handleClick;", "help_used": "none_reported"},
            server_observation={
                "help_capture_complete": True,
                "help_seen": False,
                "isolated_check": True,
                "independence": "independent",  # Not a supported telemetry field.
            },
        )
        self.assertEqual(outcome["independence"], "independent")

    def test_supported_selector_empty_value_and_css_equivalents(self):
        equivalent_answers = {
            "check-js-select-id": "let button = document.getElementById('save')",
            "check-js-select-class": "var card=document.querySelector('.card');",
            "check-js-empty-value": "input.value.trim().length === 0",
            "check-css-flex-display": "DISPLAY: FLEX",
            "check-css-flex-center": "align-items: CENTER; justify-content: center",
            "check-css-grid-columns": "grid-template-columns: repeat(2, 1fr)",
            "check-css-grid-gap": "grid-gap: 12px",
            "check-css-media-query": "@MEDIA (MAX-WIDTH: 600PX) { .layout { GRID-TEMPLATE-COLUMNS: 1FR; } }",
        }
        for check_id, answer in equivalent_answers.items():
            with self.subTest(check_id=check_id, answer=answer):
                self.assertEqual(grade_answer(self.context(check_id, answer))["result"], "passed")

    def test_recognized_typical_errors_fail_instead_of_passing(self):
        known_errors = {
            "check-js-click-listener": "button.onclick = handleClick();",
            "check-js-form-prevent-default": "event.stopPropagation();",
            "check-js-null-guard": "if (input) return;",
            "check-js-empty-value": 'input.value === ""',
            "check-css-flex-display": "display: grid;",
            "check-css-flex-center": "justify-content: center;",
            "check-css-grid-columns": "grid-template-columns: 2fr;",
            "check-css-grid-gap": "padding: 12px;",
            "check-css-media-query": "@media (min-width: 600px) { .layout { grid-template-columns: 1fr; } }",
        }
        for check_id, answer in known_errors.items():
            with self.subTest(check_id=check_id, answer=answer):
                self.assertEqual(grade_answer(self.context(check_id, answer))["result"], "failed")

    def test_css_token_boundaries_cannot_be_joined_into_a_valid_answer(self):
        invalid_answers = {
            "check-css-grid-gap": ["gap: 12 px;", "gap: 12/**/px;", "gap: 1 2px;"],
            "check-css-flex-display": ["display: f lex;", "display: f/**/lex;"],
            "check-css-grid-columns": [
                "grid-template-columns: 1 fr 1 fr;",
                "grid-template-columns: repeat(2, 1 fr);",
                "grid-template-columns: repeat (2, 1fr);",
            ],
            "check-css-media-query": [
                "@media (max-width: 600 px) { .layout { grid-template-columns: 1fr; } }",
                "@ media (max-width: 600px) { .layout { grid-template-columns: 1fr; } }",
                "@media (max-width: 600px) { . layout { grid-template-columns: 1fr; } }",
            ],
        }
        for check_id, answers in invalid_answers.items():
            for answer in answers:
                with self.subTest(check_id=check_id, answer=answer):
                    self.assertNotEqual(grade_answer(self.context(check_id, answer))["result"], "passed")

    def test_valid_css_dimensions_comments_and_functions_still_pass(self):
        answers = {
            "check-css-grid-gap": "gap: /* spacing */ 12PX;",
            "check-css-flex-display": "display: /* layout */ FLEX;",
            "check-css-grid-columns": "grid-template-columns: repeat(2, /* track */ 1fr);",
            "check-css-media-query": "@media(max-width: 600px) { .layout { grid-template-columns: 1fr; } }",
        }
        for check_id, answer in answers.items():
            with self.subTest(check_id=check_id):
                self.assertEqual(grade_answer(self.context(check_id, answer))["result"], "passed")

    def test_invalid_css_cannot_verify_capability_even_with_trusted_observation(self):
        for check_id, answer in (
            ("check-css-grid-gap", "gap: 12 px;"),
            ("check-css-flex-display", "display: f lex;"),
            ("check-css-grid-columns", "grid-template-columns: 1 fr 1 fr;"),
        ):
            with self.subTest(check_id=check_id):
                scope = deepcopy(self.checks[check_id]["scope"])
                outcome = grade_answer(self.context(
                    check_id, answer,
                    trusted_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
                ))
                event = {
                    "event_id": check_id, "goal_id": "goal-web", "node_id": "css-node",
                    "scope": scope, "kind": "assessment", "assessment": outcome,
                    "occurred_at": "2026-10-04T09:00:00Z", "recorded_at": "2026-10-04T10:00:00Z", "graph_version": 1,
                }
                state = build_learner_state({
                    "authorized_events": [event], "trusted_event_ids": [check_id],
                    "current_graph": {"version": 1, "nodes": [{"node_id": "css-node", "goal_id": "goal-web", "scope": scope}]},
                    "history_cutoff": "2026-10-04T12:00:00Z",
                })
                self.assertNotEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")

    def test_comments_strings_and_prose_do_not_count_as_code(self):
        answers = [
            '// button.addEventListener("click", handleClick);',
            'const sample = \'button.addEventListener("click", handleClick);\';',
            "The answer is button.onclick = handleClick;",
        ]
        for answer in answers:
            with self.subTest(answer=answer):
                outcome = grade_answer(self.context(
                    "check-js-click-listener",
                    answer,
                    trusted_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
                ))
                self.assertEqual(outcome["result"], "inconclusive")
                self.assertEqual(outcome["independence"], "independent")

    def test_mixed_correct_fragment_and_extra_code_never_passes(self):
        answers = [
            "button.onclick = handleClick; handleClick();",
            'button.addEventListener("click", handleClick); handleClick();',
            'button.onclick = handleClick();',
        ]
        for answer in answers:
            with self.subTest(answer=answer):
                self.assertNotEqual(grade_answer(self.context("check-js-click-listener", answer))["result"], "passed")

    def test_comments_around_real_code_are_ignored_but_real_code_is_scored(self):
        outcome = grade_answer(self.context(
            "check-js-click-listener",
            '// register the handler\nbutton.onclick = handleClick; /* no execution */',
        ))
        self.assertEqual(outcome["result"], "passed")

    def test_composite_check_does_not_treat_partial_callback_as_full_success(self):
        answer = 'form.addEventListener("submit", (event) => { event.preventDefault(); });'
        outcome = grade_answer(self.context("check-js-submit-composite", answer))
        self.assertEqual(outcome["result"], "inconclusive")

    def test_actual_grading_outcome_is_safe_when_chained_into_memory_ledger(self):
        observation = {"help_capture_complete": True, "help_seen": False, "isolated_check": True}
        node_scope = {"capability_id": "web-js-events", "coverage": ["bind-click-event"], "depth": "basic"}
        node = {"node_id": "button-node", "goal_id": "goal-web", "scope": node_scope}
        expected = {
            "// button.addEventListener(\"click\", handleClick);": "inconclusive",
            'const sample = \'button.addEventListener("click", handleClick);\';': "inconclusive",
            "button.onclick = handleClick();": "failed",
        }
        for index, (answer, expected_result) in enumerate(expected.items(), start=1):
            with self.subTest(answer=answer):
                outcome = grade_answer(self.context("check-js-click-listener", answer, trusted_observation=observation))
                self.assertEqual(outcome["result"], expected_result)
                event = {
                    "event_id": f"graded-case-{index}",
                    "goal_id": "goal-web",
                    "node_id": "button-node",
                    "scope": {**node_scope, "context": "assessment check"},
                    "kind": "assessment",
                    "assessment": outcome,
                    "occurred_at": "2026-10-04T09:00:00Z",
                    "recorded_at": "2026-10-04T10:00:00Z",
                    "graph_version": 1,
                }
                state = build_learner_state({
                    "authorized_events": [event],
                    "current_graph": {"version": 1, "nodes": [node]},
                    "history_cutoff": "2026-10-04T12:00:00Z",
                    "trusted_event_ids": [event["event_id"]],
                })
                self.assertNotEqual(state["event_ledger"][0]["evidence_status"], "verified_independent")
                self.assertNotEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")

    def test_business_adapted_grade_chains_to_ledger_only_with_server_authorization(self):
        public_check = self.checks["check-js-click-listener"]
        scope = deepcopy(public_check["scope"])
        scope["context"] = "assessment check"
        graph = {
            "goal_id": "goal-web",
            "goal_version": 1,
            "graph_version": 3,
            "nodes": [{
                "node_id": "button-node",
                "title": "Bind click handler",
                "description": "Bind an existing function to a click event.",
                "kind": "topic",
                "scope": scope,
                "evidence_refs": [],
            }],
            "edges": [],
            "sources": [],
            "content_status": "mock",
            "warnings": [],
        }
        observation = {"help_capture_complete": True, "help_seen": False, "isolated_check": True}
        for trusted, expected in ((False, "unknown"), (True, "verified_independent")):
            with self.subTest(trusted=trusted):
                outcome = grade_business_answer(
                    public_check,
                    {"answer": "button.onclick = handleClick;", "help_used": "none_reported"},
                    server_observation=observation,
                )
                event = {
                    "event_id": "server-authorized-click-check",
                    "goal_id": "goal-web",
                    "node_id": "button-node",
                    "scope": scope,
                    "kind": "assessment",
                    "note": "fixed check submission",
                    "occurred_at": "2026-10-04T09:00:00Z",
                    "recorded_at": "2026-10-04T10:00:00Z",
                    "supersedes_event_id": None,
                    "assessment": outcome,
                }
                state = build_learner_state_from_business(
                    [event], graph, "2026-10-04T12:00:00Z",
                    server_trusted_event_ids=[event["event_id"]] if trusted else [],
                )
                self.assertEqual(state["current_graph_targets"][0]["evidence_status"], expected)

    def test_business_chain_normal_invalid_and_insufficient_cases(self):
        public_check = self.checks["check-js-click-listener"]
        scope = deepcopy(public_check["scope"])
        graph = {
            "goal_id": "goal-web", "goal_version": 1, "graph_version": 3,
            "nodes": [{"node_id": "button-node", "title": "Click handler", "description": "Bind click.",
                       "kind": "topic", "scope": scope, "evidence_refs": []}],
            "edges": [], "sources": [], "content_status": "mock", "warnings": [],
        }
        trusted_observation = {"help_capture_complete": True, "help_seen": False, "isolated_check": True}
        samples = [
            ("valid", "button.onclick = handleClick;", trusted_observation, ["valid"], "passed", "verified_independent"),
            ("wrong", "button.onclick = handleClick();", trusted_observation, ["wrong"], "failed", "observed_difficulty"),
            ("comment", '// button.addEventListener("click", handleClick);', trusted_observation, ["comment"], "inconclusive", "inconclusive"),
            ("trust-missing", "button.onclick = handleClick;", None, ["trust-missing"], "passed", "assessment_unknown_independence"),
        ]
        for event_id, answer, observation, trusted_ids, expected_result, expected_state in samples:
            with self.subTest(event_id=event_id):
                outcome = grade_business_answer(
                    public_check, {"answer": answer, "help_used": "none_reported"},
                    server_observation=observation,
                )
                event = {
                    "event_id": event_id, "goal_id": "goal-web", "node_id": "button-node", "scope": scope,
                    "kind": "assessment", "note": "fixed-check business-chain regression",
                    "occurred_at": "2026-10-04T09:00:00Z", "recorded_at": "2026-10-04T10:00:00Z",
                    "supersedes_event_id": None, "assessment": outcome,
                }
                state = build_learner_state_from_business(
                    [event], graph, "2026-10-04T12:00:00Z", server_trusted_event_ids=trusted_ids,
                )
                self.assertEqual(outcome["result"], expected_result)
                self.assertEqual(state["current_graph_targets"][0]["evidence_status"], expected_state)

    def test_feedback_is_not_a_future_independent_retest_event(self):
        scope = deepcopy(self.checks["check-js-click-listener"]["scope"])
        graph = {"goal_id": "goal-web", "graph_version": 1, "nodes": [{"node_id": "button-node", "scope": scope}]}
        feedback_shown_at = "2026-10-04T09:05:00Z"  # Process metadata, not a LearnerEvent kind.
        first_outcome = grade_business_answer(
            self.checks["check-js-click-listener"],
            {"answer": "button.onclick = handleClick();", "help_used": "none_reported"},
        )
        later_outcome = grade_business_answer(
            self.checks["check-js-click-listener"],
            {"answer": "button.onclick = handleClick;", "help_used": "none_reported"},
            server_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        )
        events = [
            {
                "event_id": "feedback-practice-1", "goal_id": "goal-web", "node_id": "button-node",
                "scope": scope, "kind": "assessment", "note": "before feedback",
                "occurred_at": "2026-10-04T09:00:00Z", "recorded_at": "2026-10-04T09:00:00Z",
                "supersedes_event_id": None, "assessment": first_outcome,
            },
            {
                "event_id": "new-task-after-feedback", "goal_id": "goal-web", "node_id": "button-node",
                "scope": scope, "kind": "assessment", "note": "new authored family after feedback",
                "occurred_at": "2026-10-04T09:10:00Z", "recorded_at": "2026-10-04T09:10:00Z",
                "supersedes_event_id": None, "assessment": later_outcome,
            },
        ]
        state = build_learner_state_from_business(
            events, graph, "2026-10-04T12:00:00Z",
            server_trusted_event_ids=["new-task-after-feedback"],
        )
        refs = state["current_graph_targets"][0]["event_refs"]
        self.assertLess("2026-10-04T09:00:00Z", feedback_shown_at)
        self.assertLess(feedback_shown_at, "2026-10-04T09:10:00Z")
        self.assertIn("new-task-after-feedback", refs)
        self.assertEqual({event["event_id"] for event in events}, {"feedback-practice-1", "new-task-after-feedback"})
        self.assertNotEqual(first_outcome["result"], "passed")
        by_id = {row["event_id"]: row for row in state["event_ledger"]}
        self.assertNotEqual(by_id["feedback-practice-1"]["evidence_status"], "verified_independent")
        self.assertEqual(by_id["new-task-after-feedback"]["evidence_status"], "verified_independent")
        self.assertEqual(state["current_graph_targets"][0]["evidence_status"], "conflicted")

    def test_legal_equivalent_grade_can_be_verified_only_after_trusted_chaining(self):
        outcome = grade_answer(self.context(
            "check-js-click-listener",
            "button.onclick = handleClick;",
            trusted_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        ))
        event = {
            "event_id": "onclick-valid",
            "goal_id": "goal-web",
            "node_id": "button-node",
            "scope": {"capability_id": "web-js-events", "coverage": outcome["coverage"], "depth": "basic", "context": "assessment"},
            "kind": "assessment",
            "assessment": outcome,
            "occurred_at": "2026-10-04T09:00:00Z",
            "recorded_at": "2026-10-04T10:00:00Z",
            "graph_version": 1,
        }
        state = build_learner_state({
            "authorized_events": [event],
            "current_graph": {"version": 1, "nodes": [{"node_id": "button-node", "goal_id": "goal-web", "scope": event["scope"]}]},
            "history_cutoff": "2026-10-04T12:00:00Z",
            "trusted_event_ids": ["onclick-valid"],
        })
        self.assertEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")

    def test_unknown_template_and_wrong_rubric_versions_are_inconclusive(self):
        unknown = {"check": {"check_id": "not-in-bank", "scope": {"coverage": ["unknown"]}}, "answer": {"answer": "yes", "help_used": "none_reported"}}
        wrong_version = self.context("check-js-select-id", 'const button = document.querySelector("#save");')
        wrong_version["check"]["rubric_version"] = "missing-rubric-v99"
        self.assertEqual(grade_answer(unknown)["result"], "inconclusive")
        result = grade_answer(wrong_version)
        self.assertEqual(result["result"], "inconclusive")
        self.assertEqual(result["rubric_version"], "missing-rubric-v99")

    def test_mutated_check_scope_cannot_expand_scored_coverage(self):
        context = self.context("check-js-select-id", 'const button = document.querySelector("#save");')
        context["check"]["scope"]["coverage"] = ["all-javascript"]
        result = grade_answer(context)
        self.assertEqual(result["result"], "inconclusive")
        self.assertEqual(result["coverage"], ["select-element-by-id"])

    def test_mutated_public_question_or_choices_cannot_keep_a_pass(self):
        for field, value in (("question", "Check everything in JavaScript"), ("choices", ["all skills are verified"])):
            with self.subTest(field=field):
                context = self.context("check-js-select-id", 'const button = document.querySelector("#save");')
                context["check"][field] = value
                self.assertEqual(grade_answer(context)["result"], "inconclusive")

    def test_malformed_private_rubric_cannot_default_to_pass(self):
        context = self.context("check-js-select-id", 'const button = document.querySelector("#save");')
        context["private_rubric"] = {
            "check_id": "check-js-select-id",
            "rubric_version": "selector-v2",
            "criteria": [{"coverage": "select-element-by-id", "accepted_patterns": []}],
        }
        self.assertEqual(grade_answer(context)["result"], "inconclusive")

    def test_same_version_but_changed_private_criteria_cannot_override_template(self):
        context = self.context("check-js-click-listener", "button.onclick = handleClick;")
        context["private_rubric"] = {
            "check_id": "check-js-click-listener",
            "rubric_version": "events-v2",
            "criteria": [{"coverage": "bind-click-event", "grammar": "js_click_binding", "receiver": "other", "handler": "other"}],
        }
        self.assertEqual(grade_answer(context)["result"], "inconclusive")

    def test_mock_check_never_returns_a_real_pass(self):
        context = self.context("check-js-select-id", 'const button = document.querySelector("#save");')
        context["check"]["grading_mode"] = "mock"
        context["trusted_observation"] = {"help_capture_complete": True, "help_seen": False, "isolated_check": True}
        result = grade_answer(context)
        self.assertEqual(result["result"], "inconclusive")
        self.assertEqual(result["grading_mode"], "mock")

    def test_assisted_unknown_independence_and_inconclusive_outcomes_do_not_verify(self):
        scope = deepcopy(self.checks["check-js-click-listener"]["scope"])
        cases = [
            ("assisted", {"result": "passed", "grading_mode": "deterministic", "independence": "assisted"}),
            ("unknown", {"result": "passed", "grading_mode": "deterministic", "independence": "unknown"}),
            ("inconclusive", {"result": "inconclusive", "grading_mode": "deterministic", "independence": "independent"}),
            ("mock", {"result": "inconclusive", "grading_mode": "mock", "independence": "independent"}),
        ]
        for event_id, assessment in cases:
            with self.subTest(event_id=event_id):
                event = {
                    "event_id": event_id, "goal_id": "goal-web", "node_id": "button-node", "scope": scope,
                    "kind": "assessment", "note": "outcome boundary check", "occurred_at": "2026-10-04T09:00:00Z",
                    "recorded_at": "2026-10-04T10:00:00Z", "supersedes_event_id": None,
                    "assessment": {"check_id": "check-js-click-listener", "rubric_version": "events-v2",
                                   "coverage": scope["coverage"], **assessment},
                }
                state = build_learner_state({
                    "authorized_events": [event], "trusted_event_ids": [event_id],
                    "current_graph": {"goal_id": "goal-web", "graph_version": 1,
                                      "nodes": [{"node_id": "button-node", "scope": scope}]},
                    "history_cutoff": "2026-10-04T12:00:00Z",
                })
                self.assertNotEqual(state["current_graph_targets"][0]["evidence_status"], "verified_independent")

    def test_button_failure_preserves_three_possible_causes(self):
        candidates = propose_checks({
            "issue_id": "button-no-response",
            "goal_ids": ["goal-web"],
            "evidence_refs": ["event-failure"],
        })
        self.assertEqual(len(candidates), 3)
        self.assertEqual({item["distinguishes_causes"][0] for item in candidates}, {
            "wrong_element_selector",
            "missing_or_wrong_event_binding",
            "conditional_or_validation_logic_exits_early",
        })
        self.assertTrue(all("expected_burden" in item and "basis" in item and item["related_goal_ids"] == ["goal-web"] for item in candidates))

    def test_candidate_filter_is_explicit_and_unknown_issue_has_no_guesses(self):
        candidates = propose_checks({"issue_id": "button-no-response", "possible_causes": ["missing_or_wrong_event_binding"]})
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["check_id"], "check-js-click-listener")
        self.assertEqual(propose_checks({"issue_id": "unknown-free-text"}), [])

    def test_inputs_are_not_mutated(self):
        context = self.context("check-js-select-id", 'const button = document.querySelector("#save");')
        before = deepcopy(context)
        grade_answer(context)
        self.assertEqual(context, before)
        diagnostic = {"issue_id": "button-no-response", "possible_causes": ["wrong_element_selector"]}
        diagnostic_before = deepcopy(diagnostic)
        propose_checks(diagnostic)
        self.assertEqual(diagnostic, diagnostic_before)


if __name__ == "__main__":
    unittest.main()
