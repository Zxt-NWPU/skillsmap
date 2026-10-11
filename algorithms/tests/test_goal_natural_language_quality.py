"""Regression tests for pre-registered goal quality cases.

Live-only fixture cases are validated as runner inputs here; these tests do not
pretend that a fake provider demonstrates language-model understanding.
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from skillsmap_algorithms.goal_understanding.api import propose_goal_fields


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "data" / "fixtures" / "member-b-goal-quality-cases-v1.json"


def _fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _request(messages, *, draft=None, field_state=None):
    return {
        "base_conversation_version": max(0, len(messages) - 1),
        "draft_spec": deepcopy(draft or {}),
        "turns": [{"message": message} for message in messages[:-1]],
        "current_message": messages[-1],
        "field_state": deepcopy(field_state or {}),
    }


def _by_path(result):
    return {item["field_path"]: item for item in result["clarification"].get("field_proposals", [])}


def _adopt_explicit_proposals(result):
    """Create a test draft representing explicit items accepted by a user."""
    draft = {"boundary": {}}
    for item in result["clarification"].get("field_proposals", []):
        if item["status"] != "explicit" or item["operation"] == "clear":
            continue
        path = item["field_path"].removeprefix("spec.")
        value = deepcopy(item.get("value"))
        if path.startswith("boundary."):
            draft["boundary"][path.removeprefix("boundary.")] = value
        else:
            draft[path] = value
    return draft


class GoalNaturalLanguageQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = _fixture()
        cls.development = {case["case_id"]: case for case in cls.cases["development_cases"]}
        cls.live = cls.cases["frozen_model_cases"]

    def test_live_cases_are_frozen_before_replay_and_match_existing_service_inputs(self):
        self.assertEqual(self.cases["status"], "expectations_frozen_before_local_replay")
        required = {
            "live-goal-paraphrase-same-intent",
            "live-cross-turn-deixis-unambiguous",
            "live-cross-turn-deixis-ambiguous",
            "live-correction-negation-and-clear",
            "live-mixed-time-basis-depth-boundary",
            "live-ambiguous-scope-asks-before-expansion",
            "live-domain-change-no-stale-scope",
            "live-chinese-emoji-and-repeated-quote",
        }
        self.assertEqual({case["case_id"] for case in self.live}, required)
        for case in self.live:
            with self.subTest(case=case["case_id"]):
                self.assertGreaterEqual(len(case["messages"]), 1)
                self.assertTrue(case["expected_assertions"])
                self.assertTrue(case["reason"])

    def test_live_deixis_case_reaches_provider_as_unmodified_user_turns(self):
        case = next(item for item in self.live if item["case_id"] == "live-cross-turn-deixis-unambiguous")

        class CapturingProvider:
            received = None

            def propose_fields(self, request):
                self.received = deepcopy(request)
                return {"suggestions": {}, "questions": []}

        provider = CapturingProvider()
        result = propose_goal_fields({
            "base_conversation_version": 1,
            "draft_spec": {},
            "turns": [{"message": message} for message in case["messages"][:-1]],
            "current_message": case["messages"][-1],
            "field_state": {},
        }, provider=provider)
        self.assertEqual(provider.received["turns"], [{"message": case["messages"][0]}])
        self.assertEqual(provider.received["current_message"], case["messages"][1])
        self.assertNotIn("spec.current_level", _by_path(result))
        self.assertNotIn("learner_events", result)
        self.assertFalse(result["clarification"]["ready_to_confirm"])

    def test_multiple_different_skill_self_reports_are_one_grounded_basis_span(self):
        case = self.development["goal-self-reports-multiple-skills"]
        result = propose_goal_fields(_request(case["messages"]))
        proposals = _by_path(result)
        basis = proposals["spec.current_level"]
        expected = case["expected"]["spec.current_level"]
        self.assertEqual(basis["status"], expected["status"])
        self.assertEqual(basis["value"], expected["value"])
        self.assertEqual(len(basis["evidence"]), 1)
        evidence = basis["evidence"][0]
        self.assertEqual(evidence["quote"], expected["evidence_quote"])
        self.assertEqual(case["messages"][0][evidence["start"]:evidence["end"]], evidence["quote"])
        self.assertEqual(proposals["spec.boundary.target_depth"]["value"], "application")
        self.assertEqual(proposals["spec.boundary.included_topics"]["value"], ["带条件查询"])
        self.assertNotIn("time_budget", proposals)
        self.assertNotIn("learner_events", result)

    def test_development_variant_scope_correction_is_not_absorbed_by_title(self):
        """Regression: conversational scope and later negation stay separate fields."""
        first_message = "目标：社团报名页，范围包含邮件通知和导出名单。"
        first = propose_goal_fields(_request([first_message]))
        first_fields = _by_path(first)
        self.assertEqual(first_fields["spec.title"]["value"], "社团报名页")
        self.assertEqual(first_fields["spec.boundary.included_topics"]["value"], ["邮件通知", "导出名单"])

        draft = _adopt_explicit_proposals(first)
        correction = "更正，不做邮件通知；导出也先不纳入。"
        second = propose_goal_fields({
            "base_conversation_version": 1,
            "conversation_version": 1,
            "draft_spec": draft,
            "turns": [{"message": first_message}],
            "current_message": correction,
            "field_state": deepcopy(first["field_state_updates"]),
        })
        second_fields = _by_path(second)
        self.assertEqual(second_fields["spec.boundary.excluded_topics"]["operation"], "set")
        self.assertEqual(second_fields["spec.boundary.excluded_topics"]["value"], ["邮件通知", "导出"])
        self.assertEqual(second_fields["spec.boundary.included_topics"]["operation"], "remove")
        self.assertEqual(second_fields["spec.boundary.included_topics"]["value"], ["邮件通知", "导出名单"])

    def test_frozen_negation_and_clear_remain_separate_scope_operations(self):
        case = next(item for item in self.live if item["case_id"] == "live-correction-negation-and-clear")
        draft = {}
        state = {}
        history = []
        results = []
        for index, message in enumerate(case["messages"]):
            result = propose_goal_fields({
                "base_conversation_version": index,
                "conversation_version": index,
                "draft_spec": deepcopy(draft),
                "turns": [{"message": item} for item in history],
                "current_message": message,
                "field_state": deepcopy(state),
            })
            results.append(result)
            if index == 0:
                for item in result["clarification"].get("field_proposals", []):
                    if item["status"] != "explicit":
                        continue
                    path = item["field_path"].removeprefix("spec.")
                    if path.startswith("boundary."):
                        draft.setdefault("boundary", {})[path.removeprefix("boundary.")] = deepcopy(item["value"])
                    else:
                        draft[path] = deepcopy(item["value"])
            state.update(result["field_state_updates"])
            history.append(message)
        fields = _by_path(results[-1])
        self.assertEqual(fields["spec.current_level"]["operation"], "clear")
        self.assertEqual(fields["spec.boundary.excluded_topics"]["value"], ["邮件通知", "导出"])
        self.assertEqual(fields["spec.boundary.included_topics"]["operation"], "remove")
        self.assertEqual(fields["spec.boundary.included_topics"]["value"], ["邮件通知", "导出名单"])

    def test_scope_prefix_matching_needs_clarification_when_two_items_match(self):
        first_message = "范围包含导出名单和导出报表。"
        first = propose_goal_fields(_request([first_message]))
        draft = _adopt_explicit_proposals(first)
        second = propose_goal_fields({
            "base_conversation_version": 1,
            "conversation_version": 1,
            "draft_spec": draft,
            "turns": [{"message": first_message}],
            "current_message": "更正，导出先不纳入。",
            "field_state": deepcopy(first["field_state_updates"]),
        })
        self.assertEqual(second["field_state_updates"]["spec.boundary.included_topics"]["status"], "needs_clarification")
        self.assertEqual(second["field_state_updates"]["spec.boundary.excluded_topics"]["status"], "needs_clarification")
        self.assertNotIn("spec.boundary.included_topics", _by_path(second))
        self.assertNotIn("spec.boundary.excluded_topics", _by_path(second))

    def test_same_skill_positive_and_negative_self_reports_require_clarification(self):
        result = propose_goal_fields(_request(["我会 SQL，但我不会 SQL。"]))
        self.assertNotIn("spec.current_level", _by_path(result))
        self.assertEqual(result["field_state_updates"]["spec.current_level"]["status"], "needs_clarification")
        self.assertFalse(result["clarification"]["ready_to_confirm"])

    def test_domain_switch_marks_old_domain_dependent_values_stale(self):
        case = self.development["goal-explicit-domain-switch-invalidates-dependent-fields"]
        first_message, second_message = case["messages"]
        first = propose_goal_fields(_request([first_message]))
        draft = _adopt_explicit_proposals(first)
        second = propose_goal_fields({
            "base_conversation_version": 1,
            "draft_spec": draft,
            "turns": [{"message": first_message}],
            "current_message": second_message,
            "field_state": first["field_state_updates"],
        })
        proposals = _by_path(second)
        self.assertEqual(proposals["spec.domain"]["value"], "园艺")
        self.assertEqual(proposals["spec.title"]["value"], "阳台香草种植")
        for path in case["expected"]["stale_fields"]:
            with self.subTest(path=path):
                self.assertEqual(second["field_state_updates"][path]["status"], "needs_clarification")
                self.assertNotIn(path, proposals)
        for path in case["expected"]["still_unknown"]:
            with self.subTest(path=path):
                self.assertEqual(second["field_state_updates"][path]["status"], "unknown")
        self.assertFalse(second["clarification"]["ready_to_confirm"])

    def test_new_domain_information_can_revalidate_stale_fields_without_replaying_old_values(self):
        case = self.development["goal-explicit-domain-switch-invalidates-dependent-fields"]
        first_message, second_message = case["messages"]
        first = propose_goal_fields(_request([first_message]))
        draft = _adopt_explicit_proposals(first)
        second = propose_goal_fields({
            "base_conversation_version": 1,
            "draft_spec": draft,
            "turns": [{"message": first_message}],
            "current_message": second_message,
            "field_state": first["field_state_updates"],
        })
        third_message = "用途：种植阳台香草。基础：没种过。范围：播种、浇水。深度：基础。"
        third = propose_goal_fields({
            "base_conversation_version": 2,
            "draft_spec": draft,
            "turns": [{"message": first_message}, {"message": second_message}],
            "current_message": third_message,
            "field_state": second["field_state_updates"],
        })
        proposals = _by_path(third)
        self.assertEqual(proposals["spec.purpose"]["value"], "种植阳台香草")
        self.assertEqual(proposals["spec.current_level"]["value"], "没种过")
        self.assertEqual(proposals["spec.boundary.included_topics"]["value"], ["播种", "浇水"])
        self.assertEqual(proposals["spec.boundary.target_depth"]["value"], "basic")

    def test_unaccepted_field_change_cannot_leave_old_complete_draft_ready(self):
        case = self.development["goal-stale-complete-draft-after-unaccepted-correction"]
        result = propose_goal_fields({
            "base_conversation_version": 0,
            "draft_spec": deepcopy(case["draft_spec"]),
            "turns": [],
            "current_message": case["current_message"],
            "field_state": deepcopy(case["field_state"]),
        })
        self.assertEqual(_by_path(result)["spec.title"]["value"], "清理库存数据")
        self.assertFalse(result["clarification"]["ready_to_confirm"])
        self.assertIsNone(result["clarification"]["suggested_spec"])

    def test_domain_dependent_invalidation_does_not_mutate_user_draft(self):
        case = self.development["goal-explicit-domain-switch-invalidates-dependent-fields"]
        first_message, second_message = case["messages"]
        first = propose_goal_fields(_request([first_message]))
        draft = _adopt_explicit_proposals(first)
        before = deepcopy(draft)
        propose_goal_fields({
            "base_conversation_version": 1,
            "draft_spec": draft,
            "turns": [{"message": first_message}],
            "current_message": second_message,
            "field_state": first["field_state_updates"],
        })
        self.assertEqual(draft, before)


if __name__ == "__main__":
    unittest.main()
