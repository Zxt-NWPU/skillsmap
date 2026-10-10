import copy
import io
import json
import time
import unittest

from skillsmap_algorithms.goal_understanding.api import clarify_goal, propose_goal_fields
from skillsmap_algorithms.graph_generation.provider import (
    ModelProviderConfig,
    OpenAICompatibleJSONProvider,
)
from packages.contracts.api.validation import validate


def request(*, draft=None, turns=None, current="", field_state=None, base=1, version=None):
    value = {
        "base_conversation_version": base,
        "draft_spec": copy.deepcopy(draft or {}),
        "turns": copy.deepcopy(turns or []),
        "current_message": current,
        "field_state": copy.deepcopy(field_state or {}),
    }
    if version is not None:
        value["conversation_version"] = version
    return value


def by_path(result):
    payload = result.get("clarification", result)
    return {item["field_path"]: item for item in payload.get("field_proposals", [])}


def clarification(result):
    return result.get("clarification", result)


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


def fake_chat_response(content):
    envelope = {"choices": [{"message": {
        "content": json.dumps(content, ensure_ascii=False),
    }}]}
    return FakeResponse(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))


def fake_chat_text(content):
    envelope = {"choices": [{"message": {"content": content}}]}
    return FakeResponse(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))


class GoalFieldProposalTests(unittest.TestCase):
    def test_multi_turn_partial_goal_returns_grounded_field_proposals(self):
        result = propose_goal_fields(request(
            turns=[{"message": "\u76ee\u6807\uff1a\u5b66\u4e60\u6444\u5f71\u3002\u9886\u57df\uff1a\u6444\u5f71\u3002"}],
            current=(
                "\u7528\u9014\uff1a\u62cd\u6444\u5bb6\u5ead\u7167\u7247\u3002"
                "\u8303\u56f4\uff1a\u66dd\u5149\u3001\u6784\u56fe\u3002\u6df1\u5ea6\uff1aapplication\u3002"
                "\u57fa\u7840\uff1a\u6211\u53ea\u62cd\u8fc7\u624b\u673a\u7167\u7247\u3002"
                "\u65e0\u6392\u9664\u9879\u3002\u9a8c\u6536\u6761\u4ef6\uff1a\u5b8c\u6210\u4e00\u7ec4\u7167\u7247\u3002"
                "\u504f\u597d\uff1a\u914d\u56fe\u793a\u4f8b\u3002"
            ),
            base=4,
            version=4,
        ))
        proposals = by_path(result)
        expected = {
            "spec.title", "spec.domain", "spec.purpose", "spec.current_level",
            "spec.boundary.included_topics", "spec.boundary.excluded_topics",
            "spec.boundary.target_depth", "spec.boundary.notes", "spec.explanation_preference",
        }
        self.assertTrue(expected.issubset(proposals))
        self.assertEqual(proposals["spec.boundary.excluded_topics"]["value"], [])
        self.assertEqual(proposals["spec.boundary.target_depth"]["value"], "application")
        self.assertEqual(result["field_state_updates"]["spec.title"]["status"], "explicit")
        self.assertEqual(result["field_state_updates"]["spec.explanation_preference"]["status"], "explicit")
        self.assertIsNone(clarification(result)["suggested_spec"])
        self.assertFalse(clarification(result)["ready_to_confirm"])
        validate(result, "GoalFieldProposalResult")

    def test_three_turn_goal_keeps_partial_fields_and_uses_later_correction(self):
        result = propose_goal_fields(request(
            turns=[
                {"message": "\u76ee\u6807\uff1a\u5b66\u4e60\u6728\u5de5\u3002\u9886\u57df\uff1a\u6728\u5de5\u5236\u4f5c\u3002"},
                {"message": "\u7528\u9014\uff1a\u81ea\u5df1\u505a\u4e00\u4e2a\u5c0f\u4e66\u67b6\u3002\u8303\u56f4\uff1a\u6d4b\u91cf\u3001\u6728\u6750\u9009\u62e9\u3002\u6df1\u5ea6\uff1a\u57fa\u7840\u3002"},
            ],
            current="\u66f4\u6b63\uff1a\u76ee\u6807\u6539\u6210\u5236\u4f5c\u53ef\u627f\u91cd\u7684\u5c0f\u4e66\u67b6\u3002\u8303\u56f4\u6539\u4e3a\u6d4b\u91cf\u3001\u5207\u5272\u3001\u6253\u78e8\u3002",
            base=3,
        ))
        proposals = by_path(result)
        self.assertEqual(proposals["spec.title"]["value"], "\u5236\u4f5c\u53ef\u627f\u91cd\u7684\u5c0f\u4e66\u67b6")
        self.assertEqual(proposals["spec.domain"]["value"], "\u6728\u5de5\u5236\u4f5c")
        self.assertEqual(proposals["spec.purpose"]["value"], "\u81ea\u5df1\u505a\u4e00\u4e2a\u5c0f\u4e66\u67b6")
        self.assertEqual(proposals["spec.boundary.included_topics"]["value"], ["\u6d4b\u91cf", "\u5207\u5272", "\u6253\u78e8"])
        self.assertEqual(proposals["spec.boundary.target_depth"]["value"], "basic")
        self.assertIsNone(clarification(result)["suggested_spec"])
        self.assertFalse(clarification(result)["ready_to_confirm"])

    def test_scope_clause_with_inline_exclusion_keeps_roles_separate(self):
        result = propose_goal_fields(request(current="\u8303\u56f4\uff1a\u524d\u7aef\u4f46\u4e0d\u5305\u62ec\u533b\u7597\u8bca\u65ad\u3002"))
        proposals = by_path(result)
        self.assertEqual(proposals["spec.boundary.included_topics"]["value"], ["\u524d\u7aef"])
        self.assertEqual(proposals["spec.boundary.excluded_topics"]["value"], ["\u533b\u7597\u8bca\u65ad"])

    def test_later_turn_correction_overrides_older_turn_and_draft(self):
        result = propose_goal_fields(request(
            draft={"title": "\u8001\u6807\u9898"},
            turns=[{"message": "\u76ee\u6807\uff1a\u7f51\u9875\u3002"}],
            current="\u66f4\u6b63\uff1a\u76ee\u6807\u6539\u6210\u62a5\u540d\u8868\u3002",
            base=2,
        ))
        proposal = by_path(result)["spec.title"]
        self.assertEqual(proposal["value"], "\u62a5\u540d\u8868")
        self.assertEqual(proposal["evidence"][0]["turn_index"], 1)

    def test_title_capture_stops_before_clear_and_exclusion_clauses(self):
        result = propose_goal_fields(request(current=(
            "\u66f4\u6b63\uff1a\u76ee\u6807\u6539\u6210\u62a5\u540d\u8868\uff0c"
            "\u6e05\u7a7a\u57fa\u7840\uff0c\u65e0\u6392\u9664\u9879"
        )))
        proposals = by_path(result)
        self.assertEqual(proposals["spec.title"]["value"], "\u62a5\u540d\u8868")
        self.assertEqual(proposals["spec.title"]["evidence"][0]["quote"], "\u76ee\u6807\u6539\u6210\u62a5\u540d\u8868")

    def test_historical_assistant_suggestion_is_not_replayed_as_user_evidence(self):
        result = propose_goal_fields(request(turns=[{
            "message": "\u597d\u7684",
            "clarification": {
                "questions": [],
                "suggested_spec": None,
                "ready_to_confirm": False,
                "warnings": [],
                "field_proposals": [{
                    "field_path": "spec.title",
                    "operation": "set",
                    "status": "suggested",
                    "value": "\u52a9\u624b\u731c\u7684\u6807\u9898",
                    "evidence": [],
                    "base_conversation_version": 1,
                    "method_version": "prior-method",
                }],
            },
        }]))
        self.assertNotIn("spec.title", by_path(result))
        self.assertEqual(result["field_state_updates"]["spec.title"]["status"], "unknown")

    def test_clear_proposal_omits_value_and_persists_tombstone_over_old_history(self):
        cleared = propose_goal_fields(request(
            draft={"current_level": "\u4f1a Python"},
            current="\u6e05\u7a7a\u57fa\u7840\u3002",
        ))
        proposal = by_path(cleared)["spec.current_level"]
        self.assertEqual(proposal["operation"], "clear")
        self.assertNotIn("value", proposal)
        self.assertEqual(cleared["field_state_updates"]["spec.current_level"]["status"], "cleared")
        validate(cleared["clarification"], "Clarification")

        replayed = propose_goal_fields(request(
            draft={"current_level": "\u4f1a Python"},
            turns=[
                {"message": "\u57fa\u7840\uff1a\u4f1a Python\u3002"},
                {"message": "\u6e05\u7a7a\u57fa\u7840\u3002"},
            ],
            field_state={"spec.current_level": {
                "status": "cleared", "cleared_through_turn_index": 1,
            }},
        ))
        self.assertNotIn("spec.current_level", by_path(replayed))

    def test_negated_clear_does_not_clear_existing_field(self):
        for message in (
            "\u4e0d\u8981\u6e05\u7a7a\u57fa\u7840\u3002",
            "\u4e0d\u6e05\u7a7a\u57fa\u7840\u3002",
            "\u6ca1\u6709\u6e05\u7a7a\u57fa\u7840\u3002",
            "\u4e0d\u60f3\u6e05\u7a7a\u57fa\u7840\u3002",
        ):
            with self.subTest(message=message):
                result = propose_goal_fields(request(
                    draft={"current_level": "\u4f1a HTML"},
                    turns=[{"message": "\u57fa\u7840\uff1a\u4f1a HTML\u3002"}],
                    current=message,
                    field_state={"spec.current_level": {
                        "status": "explicit", "source_turn_index": 0,
                    }},
                ))
                self.assertEqual(result["field_state_updates"]["spec.current_level"]["status"], "explicit")
                self.assertNotIn("spec.current_level", by_path(result))

    def test_nested_scope_clear_does_not_clear_the_whole_scope_field(self):
        result = propose_goal_fields(request(
            draft={"boundary": {"included_topics": ["\u524d\u7aef", "\u533b\u7597\u8bca\u65ad"]}},
            turns=[{"message": "\u8303\u56f4\uff1a\u524d\u7aef\u3002"}],
            current="\u6e05\u7a7a\u8303\u56f4\u91cc\u7684\u533b\u7597\u8bca\u65ad\u3002",
            field_state={"spec.boundary.included_topics": {"status": "explicit", "source_turn_index": 0}},
        ))
        self.assertNotEqual(result["field_state_updates"]["spec.boundary.included_topics"]["status"], "cleared")
        self.assertNotIn("spec.boundary.included_topics", by_path(result))

    def test_current_message_can_set_value_after_a_clear_tombstone(self):
        result = propose_goal_fields(request(
            turns=[
                {"message": "\u57fa\u7840\uff1a\u4f1a Python\u3002"},
                {"message": "\u6e05\u7a7a\u57fa\u7840\u3002"},
            ],
            current="\u57fa\u7840\uff1a\u4f1a Java\u3002",
            field_state={"spec.current_level": {
                "status": "cleared", "cleared_through_turn_index": 1,
            }},
        ))
        self.assertEqual(by_path(result)["spec.current_level"]["value"], "\u4f1a Java")

    def test_unmentioned_exclusions_are_not_an_empty_list(self):
        result = propose_goal_fields(request(current="\u76ee\u6807\uff1a\u505a\u7f51\u9875\u3002"))
        self.assertNotIn("spec.boundary.excluded_topics", by_path(result))
        self.assertEqual(result["field_state_updates"]["spec.boundary.excluded_topics"]["status"], "unknown")

    def test_explicit_no_exclusions_is_a_grounded_empty_list(self):
        result = propose_goal_fields(request(current="\u65e0\u6392\u9664\u9879\u3002"))
        proposal = by_path(result)["spec.boundary.excluded_topics"]
        self.assertEqual(proposal["value"], [])
        self.assertEqual(proposal["status"], "explicit")

    def test_negated_exclusion_does_not_claim_empty_or_excluded_scope(self):
        result = propose_goal_fields(request(current="\u4e0d\u6392\u9664\u533b\u7597\u8bca\u65ad\u3002"))
        self.assertNotIn("spec.boundary.excluded_topics", by_path(result))

    def test_array_add_and_remove_are_explicit_operations(self):
        added = propose_goal_fields(request(current="\u65b0\u589e\u533b\u7597\u8bca\u65ad\u5230\u8303\u56f4"))
        add_proposal = by_path(added)["spec.boundary.included_topics"]
        self.assertEqual((add_proposal["operation"], add_proposal["value"]), ("add", ["\u533b\u7597\u8bca\u65ad"]))
        removed = propose_goal_fields(request(current="\u4ece\u8303\u56f4\u4e2d\u79fb\u9664 Python"))
        remove_proposal = by_path(removed)["spec.boundary.included_topics"]
        self.assertEqual((remove_proposal["operation"], remove_proposal["value"]), ("remove", ["Python"]))

    def test_self_report_is_only_draft_text_and_never_a_learning_event(self):
        result = propose_goal_fields(request(current="\u6211\u4f1a Python\u3002"))
        proposal = by_path(result)["spec.current_level"]
        self.assertEqual(proposal["value"], "\u6211\u4f1a Python")
        self.assertEqual(proposal["status"], "explicit")
        self.assertNotIn("events", result)
        self.assertNotIn("mastery", result)
        self.assertNotIn("learner_events", result)

    def test_study_time_and_wish_are_not_conflicting_current_ability(self):
        result = propose_goal_fields(request(current='我会变量和if，每周能学三小时，希望能独立写一个列表整理脚本。'))
        proposal = by_path(result)['spec.current_level']
        self.assertEqual(proposal['status'], 'explicit')
        self.assertEqual(proposal['value'], '我会变量和if')
        for message in ('每周能学三小时', '希望能独立写一个脚本', '如果我会Python就做应用', '朋友说他会Python'):
            self.assertNotIn('spec.current_level', by_path(propose_goal_fields(request(current=message))))

    def test_negative_capability_self_report_remains_unverified_draft_text(self):
        result = propose_goal_fields(request(current="\u6211\u4e0d\u4f1a Python\u3002"))
        proposal = by_path(result)["spec.current_level"]
        self.assertEqual(proposal["value"], "\u6211\u4e0d\u4f1a Python")
        self.assertEqual(proposal["status"], "explicit")
        self.assertNotIn("learner_events", result)

    def test_same_turn_conflict_asks_instead_of_selecting_last_value(self):
        result = propose_goal_fields(request(
            current="\u76ee\u6807\uff1a\u7f51\u9875\u3002\u76ee\u6807\uff1a\u62a5\u540d\u8868\u3002"
        ))
        self.assertNotIn("spec.title", by_path(result))
        self.assertTrue(clarification(result)["questions"])
        self.assertLessEqual(len(clarification(result)["questions"]), 3)
        self.assertEqual(result["field_state_updates"]["spec.title"]["status"], "needs_clarification")

    def test_value_outside_goal_draft_field_limit_is_not_proposed(self):
        result = propose_goal_fields(request(current="\u76ee\u6807\uff1a" + ("A" * 121)))
        self.assertNotIn("spec.title", by_path(result))
        self.assertEqual(result["field_state_updates"]["spec.title"]["status"], "needs_clarification")

    def test_repeated_original_phrase_has_each_exact_evidence_span(self):
        result = propose_goal_fields(request(
            current="\u76ee\u6807\uff1a\u62a5\u540d\u9875\uff0c\u76ee\u6807\uff1a\u62a5\u540d\u9875\u3002"
        ))
        evidence = by_path(result)["spec.title"]["evidence"]
        self.assertEqual(len(evidence), 2)
        text = "\u76ee\u6807\uff1a\u62a5\u540d\u9875\uff0c\u76ee\u6807\uff1a\u62a5\u540d\u9875\u3002"
        for item in evidence:
            self.assertEqual(text[item["start"]:item["end"]], item["quote"])

    def test_chinese_and_emoji_offsets_are_zero_based_code_points(self):
        text = "🙂\u76ee\u6807\uff1a\u62a5\u540d\u9875"
        result = propose_goal_fields(request(current=text))
        evidence = by_path(result)["spec.title"]["evidence"][0]
        self.assertEqual(evidence["offset_unit"], "unicode_code_point")
        self.assertEqual(evidence["start"], 1)
        self.assertEqual(text[evidence["start"]:evidence["end"]], evidence["quote"])

    def test_stale_version_is_rejected_before_proposals_are_created(self):
        with self.assertRaisesRegex(ValueError, "stale base_conversation_version"):
            propose_goal_fields(request(base=2, version=3, current="\u76ee\u6807\uff1a\u7f51\u9875"))

    def test_model_inference_is_suggested_without_user_evidence(self):
        class Provider:
            def propose_fields(self, _request):
                return {"suggestions": {"spec.domain": "\u7f51\u9875\u5e94\u7528"}, "questions": []}

        result = propose_goal_fields(request(), provider=Provider())
        proposal = by_path(result)["spec.domain"]
        self.assertEqual(proposal["status"], "suggested")
        self.assertEqual(proposal["evidence"], [])
        self.assertEqual(proposal["operation"], "set")
        self.assertEqual(result["field_state_updates"]["spec.domain"]["status"], "suggested")

    def test_model_cannot_invent_a_user_experience_statement(self):
        class Provider:
            def propose_fields(self, _request):
                return {"suggestions": {"spec.current_level": "\u4f1a Python"}}

        result = propose_goal_fields(request(), provider=Provider())
        self.assertNotIn("spec.current_level", by_path(result))

    def test_model_suggestion_cannot_replace_an_explicit_field(self):
        class Provider:
            def propose_fields(self, _request):
                return {"suggestions": {
                    "spec.domain": "\u52a9\u624b\u731c\u7684\u9886\u57df",
                    "spec.current_level": "\u4f1a Python",
                }}

        result = propose_goal_fields(request(
            draft={"domain": "\u7528\u6237\u786e\u8ba4\u7684\u9886\u57df"},
            field_state={"spec.domain": {"status": "explicit", "source_turn_index": 0}},
        ), provider=Provider())
        self.assertNotIn("spec.domain", by_path(result))
        self.assertNotIn("spec.current_level", by_path(result))

    def test_unknown_model_field_preserves_rule_proposal(self):
        class Provider:
            def propose_fields(self, _request):
                return {"suggestions": {"spec.domain": "\u7f51\u9875", "spec.unknown": "bad"}}

        result = propose_goal_fields(request(current="\u76ee\u6807\uff1a\u62a5\u540d\u9875"), provider=Provider())
        self.assertEqual(by_path(result)["spec.title"]["value"], "\u62a5\u540d\u9875")
        self.assertNotIn("spec.domain", by_path(result))
        self.assertTrue(any("ValueError" in warning for warning in clarification(result)["warnings"]))

    def test_invalid_model_json_preserves_rule_proposal(self):
        provider = OpenAICompatibleJSONProvider(ModelProviderConfig(
            endpoint="https://model.example/v1/chat/completions",
            model="test-model",
            api_key="test-only-secret",
            timeout_seconds=1,
            max_retries=0,
            call_budget=1,
        ), opener=lambda _request, timeout: fake_chat_text("{invalid"))
        result = propose_goal_fields(request(current="\u76ee\u6807\uff1a\u62a5\u540d\u9875"), provider=provider)
        self.assertEqual(by_path(result)["spec.title"]["value"], "\u62a5\u540d\u9875")
        self.assertEqual(provider.calls_used, 1)
        self.assertTrue(
            any("ModelOutputError" in warning for warning in clarification(result)["warnings"]),
            clarification(result)["warnings"],
        )

    def test_fake_model_transport_is_one_call_and_has_no_search_path(self):
        requests = []
        endpoint = "https://model.example/v1/chat/completions"

        def opener(model_request, timeout):
            requests.append(model_request)
            return fake_chat_response({
                "suggestions": {"spec.domain": "\u6821\u56ed\u793e\u56e2\u7ba1\u7406"},
                "questions": [],
            })

        provider = OpenAICompatibleJSONProvider(ModelProviderConfig(
            endpoint=endpoint,
            model="test-model",
            api_key="test-only-secret",
            timeout_seconds=1,
            max_retries=0,
            call_budget=1,
        ), opener=opener)
        result = propose_goal_fields(request(current="\u76ee\u6807\uff1a\u505a\u793e\u56e2\u62a5\u540d\u9875"), provider=provider)

        self.assertEqual(len(requests), 1, clarification(result)["warnings"])
        self.assertEqual(provider.calls_used, 1)
        self.assertEqual(requests[0].full_url, endpoint)
        self.assertNotIn("search", requests[0].full_url.casefold())
        self.assertEqual(by_path(result)["spec.domain"]["status"], "suggested")
        self.assertEqual(by_path(result)["spec.title"]["status"], "explicit")

    def test_provider_timeout_preserves_rule_proposals_and_draft(self):
        draft = {"title": "\u65e7\u6807\u9898"}

        class SlowProvider:
            def propose_fields(self, _request):
                time.sleep(0.05)
                return {"suggestions": {"spec.domain": "ignored"}}

        result = propose_goal_fields(
            request(draft=draft, current="\u76ee\u6807\u6539\u6210\u62a5\u540d\u8868"),
            provider=SlowProvider(),
            provider_timeout_seconds=0.001,
        )
        self.assertEqual(draft["title"], "\u65e7\u6807\u9898")
        self.assertEqual(by_path(result)["spec.title"]["value"], "\u62a5\u540d\u8868")
        self.assertTrue(any("TimeoutError" in warning for warning in clarification(result)["warnings"]))

    def test_invalid_provider_output_keeps_valid_partial_draft(self):
        draft = {"title": "\u4fdd\u7559\u7684\u8349\u7a3f"}

        class InvalidProvider:
            def propose_fields(self, _request):
                return "not-json"

        result = propose_goal_fields(request(draft=draft), provider=InvalidProvider())
        self.assertEqual(draft, {"title": "\u4fdd\u7559\u7684\u8349\u7a3f"})
        self.assertIsNone(clarification(result)["suggested_spec"])
        self.assertTrue(any("ValueError" in warning for warning in clarification(result)["warnings"]))

    def test_invalid_provider_batch_does_not_partially_apply_suggestions(self):
        class InvalidBatch:
            def propose_fields(self, _request):
                return {"suggestions": {
                    "spec.domain": "\u7f51\u9875\u5e94\u7528",
                    "spec.title": "",
                }}

        result = propose_goal_fields(request(), provider=InvalidBatch())
        proposals = by_path(result)
        self.assertNotIn("spec.domain", proposals)
        self.assertNotIn("spec.title", proposals)
        self.assertTrue(any("ValueError" in warning for warning in clarification(result)["warnings"]))

    def test_explicit_clear_is_not_backfilled_from_older_turn(self):
        result = propose_goal_fields(request(
            turns=[{"message": "\u57fa\u7840\uff1a\u4f1a Python\u3002"}, {"message": "\u6e05\u7a7a\u57fa\u7840\u3002"}],
            field_state={"spec.current_level": {"status": "cleared", "cleared_through_turn_index": 1}},
        ))
        self.assertNotIn("spec.current_level", by_path(result))

    def test_legacy_clarify_goal_keeps_its_exact_shape_and_meaning(self):
        spec = {
            "title": "\u5b66\u4e60\u6444\u5f71",
            "domain": "\u6444\u5f71",
            "purpose": "\u62cd\u6444\u65c5\u884c\u7167\u7247\u3002\u9a8c\u6536\u6761\u4ef6\uff1a\u5b8c\u6210\u4e00\u7ec4\u7167\u7247\u3002",
            "current_level": "\u4f1a\u4f7f\u7528\u57fa\u7840\u76f8\u673a",
            "boundary": {
                "included_topics": ["\u66dd\u5149"],
                "excluded_topics": [],
                "target_depth": "application",
                "notes": "\u65e0\u6392\u9664\u9879",
            },
            "explanation_preference": "\u77ed\u6b65\u9aa4",
        }
        result = clarify_goal({"spec": spec})
        self.assertEqual(set(result), {"questions", "suggested_spec", "ready_to_confirm", "warnings"})
        self.assertEqual(result["suggested_spec"], spec)
        self.assertTrue(result["ready_to_confirm"])


if __name__ == "__main__":
    unittest.main()
