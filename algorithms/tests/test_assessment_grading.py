"""Tests for fixed checks and explicit diagnosis candidates."""

from __future__ import annotations

from copy import deepcopy
import unittest

from skillsmap_algorithms.assessment.api import get_public_checks, grade_answer, propose_checks
from skillsmap_algorithms.learner_modeling.api import build_learner_state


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

    def test_button_inline_handler_assignment_is_a_legal_equivalent(self):
        outcome = grade_answer(self.context(
            "check-js-click-listener",
            "button.onclick = handleClick;",
            trusted_observation={"help_capture_complete": True, "help_seen": False, "isolated_check": True},
        ))
        self.assertEqual(outcome["result"], "passed")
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
