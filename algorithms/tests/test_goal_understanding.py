import unittest
import copy

from skillsmap_algorithms.goal_understanding.api import clarify_goal
from packages.contracts.api.validation import validate


def complete_spec():
    return {
        "title": "做一个社团报名网页",
        "domain": "网页应用",
        "purpose": "供社团成员提交报名信息；验收条件是能完成测试报名并看到确认页。",
        "current_level": "会使用基础 HTML，尚未做过表单。",
        "boundary": {
            "included_topics": ["报名信息录入", "提交确认"],
            "excluded_topics": [],
            "target_depth": "application",
            "notes": "无排除项；验收条件：一次测试报名可以成功提交。",
        },
        "explanation_preference": "短步骤并配例子",
    }


def clarify_draft(spec, message, draft, evidence):
    class DraftProvider:
        def clarify(self, _request):
            return {
                "questions": [],
                "draft_spec": copy.deepcopy(draft),
                "field_evidence": copy.deepcopy(evidence),
                "warnings": [],
            }

    result = clarify_goal({"spec": spec, "message": message}, provider=DraftProvider())
    validate(result, "Clarification")
    return result


class GoalUnderstandingTests(unittest.TestCase):
    def test_plain_result_statement_needs_no_acceptance_magic_word(self):
        spec = complete_spec()
        spec["purpose"] = "整理CSV文件"
        spec["boundary"]["excluded_topics"] = ["训练模型"]
        for statement in ("完成一个CSV整理脚本", "能够独立解释一个案例"):
            with self.subTest(statement=statement):
                spec["boundary"]["notes"] = statement
                result = clarify_goal({"spec": spec})
                self.assertTrue(result["ready_to_confirm"])
                self.assertEqual(result["suggested_spec"]["boundary"]["notes"], statement)
        for statement in ("希望早日完成学习", "努力学好", ""):
            with self.subTest(statement=statement):
                spec["boundary"]["notes"] = statement
                self.assertFalse(clarify_goal({"spec": spec})["ready_to_confirm"])
    def test_complete_spec_is_echoed_and_contract_valid(self):
        spec = complete_spec()
        result = clarify_goal({"goal": {"spec": spec}, "message": "无排除项"})
        validate(result, "Clarification")
        self.assertEqual(result["suggested_spec"], spec)
        self.assertTrue(result["ready_to_confirm"])
        self.assertEqual(result["questions"], [])

    def test_free_text_gets_at_most_three_structural_questions_without_invention(self):
        result = clarify_goal({"base_goal_version": 1, "message": "做一个社团报名网页"})
        validate(result, "Clarification")
        self.assertLessEqual(len(result["questions"]), 3)
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(any("验收条件" in warning for warning in result["warnings"]))

    def test_complete_structured_spec_does_not_need_repeated_no_exclusions_message(self):
        result = clarify_goal({"goal": {"spec": complete_spec()}})
        self.assertTrue(result["ready_to_confirm"])
        self.assertEqual([], result["questions"])

    def test_empty_exclusions_without_explicit_statement_still_need_clarification(self):
        spec = complete_spec()
        spec["boundary"]["notes"] = "验收条件：测试报名可以成功提交。"
        result = clarify_goal({"goal": {"spec": spec}})
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(any("不需要" in question for question in result["questions"]))

    def test_partial_spec_does_not_fill_missing_fields(self):
        result = clarify_goal({
            "spec": {"title": "做一个社团报名网页", "domain": "网页应用"},
            "message": "我还没想好深度和基础",
        })
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(result["questions"])

    def test_invalid_request_type_is_rejected(self):
        with self.assertRaises(TypeError):
            clarify_goal(None)

    def test_schema_invalid_structured_spec_is_not_echoed_as_ready(self):
        spec = complete_spec()
        spec["uncontracted_field"] = "must not pass additionalProperties:false"
        result = clarify_goal({"spec": spec, "message": "请检查目标"})
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(any("schema" in warning for warning in result["warnings"]))

    def test_model_draft_uses_exact_quotes_and_keeps_web_goal_unconfirmed(self):
        message = (
            "目标：做社团报名网页。领域：网页应用。用途：收集社员报名信息，"
            "验收条件为测试报名成功后显示确认页。基础：会 HTML。范围：报名表单。"
            "深度：application。排除：无排除项。偏好：分步示例。"
        )
        draft = {
            "title": "做社团报名网页",
            "domain": "网页应用",
            "purpose": "收集社员报名信息，验收条件为测试报名成功后显示确认页",
            "current_level": "会 HTML",
            "boundary": {
                "included_topics": ["报名表单"],
                "excluded_topics": [],
                "target_depth": "application",
                "notes": "收集社员报名信息，验收条件为测试报名成功后显示确认页",
            },
            "explanation_preference": "分步示例",
        }
        evidence = {
            "title": "做社团报名网页",
            "domain": "网页应用",
            "purpose": "收集社员报名信息，验收条件为测试报名成功后显示确认页",
            "current_level": "会 HTML",
            "boundary.included_topics": "范围：报名表单",
            "boundary.excluded_topics": "无排除项",
            "boundary.target_depth": "application",
            "boundary.notes": "收集社员报名信息，验收条件为测试报名成功后显示确认页",
            "explanation_preference": "分步示例",
        }

        class DraftProvider:
            def clarify(self, request):
                self.request = request
                return {
                    "questions": [],
                    "draft_spec": copy.deepcopy(draft),
                    "field_evidence": copy.deepcopy(evidence),
                    "warnings": [],
                }

        provider = DraftProvider()
        result = clarify_goal({"message": message, "learner_events": [{"note": "private"}]}, provider=provider)
        validate(result, "Clarification")
        self.assertTrue(result["ready_to_confirm"])
        self.assertEqual(result["suggested_spec"], draft)
        self.assertNotIn("confirmed", result)
        self.assertNotIn("learner_events", provider.request)

    def test_model_cannot_expand_a_short_skill_quote_into_fabricated_foundations(self):
        spec = complete_spec()
        spec["current_level"] = "unknown"

        class DraftProvider:
            def clarify(self, _request):
                return {
                    "questions": [],
                    "draft_spec": {
                        "current_level": "熟练掌握 HTML、CSS、JavaScript 和深度学习基础"
                    },
                    "field_evidence": {"current_level": "HTML"},
                    "warnings": [],
                }

        message = "我只会 HTML，不会 JavaScript。"
        result = clarify_goal({"spec": spec, "message": message}, provider=DraftProvider())
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(any("已经学过或能独立完成" in question for question in result["questions"]))

    def test_model_cannot_reverse_negation_in_current_level(self):
        spec = complete_spec()
        spec["current_level"] = "unknown"

        class DraftProvider:
            def clarify(self, _request):
                return {
                    "questions": [],
                    "draft_spec": {"current_level": "会 JavaScript"},
                    "field_evidence": {"current_level": "我不会 JavaScript。"},
                    "warnings": [],
                }

        result = clarify_goal(
            {"spec": spec, "message": "我不会 JavaScript。"}, provider=DraftProvider()
        )
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(any("已经学过或能独立完成" in question for question in result["questions"]))

    def test_clipped_current_level_quote_is_checked_in_original_negative_clause(self):
        cases = (
            ("我不会 JavaScript。", "会 JavaScript"),
            ("我并不是会 JavaScript。", "会 JavaScript"),
            ("我并不十分熟悉 JavaScript。", "熟悉 JavaScript"),
            ("I do not know JavaScript.", "know JavaScript"),
            ("I don't know JavaScript.", "know JavaScript"),
            ("I haven't used JavaScript.", "used JavaScript"),
            ("I wasn't familiar with JavaScript.", "familiar with JavaScript"),
            ("I am not particularly familiar with JavaScript.", "familiar with JavaScript"),
        )
        for message, clipped in cases:
            with self.subTest(message=message):
                spec = complete_spec()
                spec["current_level"] = "unknown"
                result = clarify_draft(
                    spec, message, {"current_level": clipped}, {"current_level": clipped}
                )
                self.assertIsNone(result["suggested_spec"])
                self.assertFalse(result["ready_to_confirm"])
                self.assertTrue(result["questions"])

    def test_repeated_current_level_quote_cannot_select_only_a_positive_occurrence(self):
        for message in (
            "我会 JavaScript。我不会 JavaScript。",
            "我不会 JavaScript。我会 JavaScript。",
            "I know JavaScript. I do not know JavaScript.",
        ):
            with self.subTest(message=message):
                value = "know JavaScript" if message.startswith("I") else "会 JavaScript"
                spec = complete_spec()
                spec["current_level"] = "unknown"
                result = clarify_draft(
                    spec, message, {"current_level": value}, {"current_level": value}
                )
                self.assertIsNone(result["suggested_spec"])
                self.assertFalse(result["ready_to_confirm"])

    def test_longer_unique_quote_cannot_hide_a_conflicting_current_level_statement(self):
        for value, quote in (
            ("会 JavaScript", "我会 JavaScript"),
            ("不会 JavaScript", "我不会 JavaScript"),
            ("我会 JavaScript", "我会 JavaScript"),
        ):
            with self.subTest(value=value, quote=quote):
                spec = complete_spec()
                spec["current_level"] = "unknown"
                result = clarify_draft(
                    spec, "我会 JavaScript。我不会 JavaScript。",
                    {"current_level": value}, {"current_level": quote},
                )
                self.assertIsNone(result["suggested_spec"])
                self.assertFalse(result["ready_to_confirm"])

    def test_current_level_preserves_correct_positive_and_negative_clauses(self):
        cases = (
            ("我不会 JavaScript。", "不会 JavaScript"),
            ("我会 JavaScript。", "会 JavaScript"),
            ("我不会 HTML，但会 JavaScript。", "会 JavaScript"),
            ("我会 HTML，不会 JavaScript。", "会 HTML，不会 JavaScript"),
            ("I do not know JavaScript.", "do not know JavaScript"),
            ("I haven't used JavaScript.", "haven't used JavaScript"),
            ("I wasn't familiar with JavaScript.", "wasn't familiar with JavaScript"),
            ("I do not know HTML, but know JavaScript.", "know JavaScript"),
        )
        for message, value in cases:
            with self.subTest(message=message):
                spec = complete_spec()
                spec["current_level"] = "unknown"
                result = clarify_draft(
                    spec, message, {"current_level": value}, {"current_level": value}
                )
                self.assertTrue(result["ready_to_confirm"])
                self.assertEqual(result["suggested_spec"]["current_level"], value)

    def test_complete_structured_current_level_keeps_priority_over_model_draft(self):
        spec = complete_spec()
        result = clarify_draft(
            spec, "我会 JavaScript。", {"current_level": "会 JavaScript"},
            {"current_level": "会 JavaScript"},
        )
        self.assertTrue(result["ready_to_confirm"])
        self.assertEqual(result["suggested_spec"], spec)

    def test_model_cannot_swap_included_and_excluded_scope_roles(self):
        message = "不需要医疗诊断。"

        class IncludedProvider:
            def clarify(self, _request):
                return {
                    "questions": [],
                    "draft_spec": {"boundary": {"included_topics": ["医疗诊断"]}},
                    "field_evidence": {"boundary.included_topics": message},
                    "warnings": [],
                }

        included_spec = complete_spec()
        included_spec["boundary"]["included_topics"] = []
        result = clarify_goal(
            {"spec": included_spec, "message": message}, provider=IncludedProvider()
        )
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])

    def test_clipped_scope_quote_cannot_remove_an_original_exclusion(self):
        cases = (
            ("不包括医疗诊断。", "包括医疗诊断", "医疗诊断"),
            ("范围：不包括医疗诊断。", "医疗诊断", "医疗诊断"),
            ("Do not include medical diagnosis.", "include medical diagnosis", "medical diagnosis"),
            ("Scope: don't include medical diagnosis.", "medical diagnosis", "medical diagnosis"),
        )
        for message, quote, topic in cases:
            with self.subTest(message=message):
                spec = complete_spec()
                spec["boundary"]["included_topics"] = []
                result = clarify_draft(
                    spec, message, {"boundary": {"included_topics": [topic]}},
                    {"boundary.included_topics": quote},
                )
                self.assertIsNone(result["suggested_spec"])
                self.assertFalse(result["ready_to_confirm"])

    def test_negated_exclusion_does_not_establish_an_excluded_topic(self):
        cases = (
            ("不排除医疗诊断。", "排除医疗诊断", "医疗诊断"),
            ("不要排除医疗诊断。", "排除医疗诊断", "医疗诊断"),
            ("Do not exclude medical diagnosis.", "exclude medical diagnosis", "medical diagnosis"),
        )
        for message, quote, topic in cases:
            with self.subTest(message=message):
                spec = complete_spec()
                spec["boundary"]["notes"] = "验收条件：一次测试报名可以成功提交。"
                result = clarify_draft(
                    spec, message, {"boundary": {"excluded_topics": [topic]}},
                    {"boundary.excluded_topics": quote},
                )
                self.assertIsNone(result["suggested_spec"])
                self.assertFalse(result["ready_to_confirm"])

    def test_repeated_or_explicitly_conflicting_scope_mentions_need_clarification(self):
        for quote in ("医疗诊断", "包括医疗诊断"):
            for message in (
                "包括医疗诊断。不包括医疗诊断。",
                "不包括医疗诊断。包括医疗诊断。",
            ):
                with self.subTest(message=message, quote=quote):
                    spec = complete_spec()
                    spec["boundary"]["included_topics"] = []
                    result = clarify_draft(
                        spec, message, {"boundary": {"included_topics": ["医疗诊断"]}},
                        {"boundary.included_topics": quote},
                    )
                    self.assertIsNone(result["suggested_spec"])
                    self.assertFalse(result["ready_to_confirm"])

    def test_short_scope_quote_uses_original_role_and_preserves_topic_lists(self):
        spec = complete_spec()
        spec["boundary"]["included_topics"] = []
        spec["boundary"]["notes"] = "验收条件：一次测试报名可以成功提交。"
        result = clarify_draft(
            spec, "范围：配速、心率。不包括医疗诊断。",
            {"boundary": {"included_topics": ["配速", "心率"], "excluded_topics": ["医疗诊断"]}},
            {"boundary.included_topics": "配速、心率", "boundary.excluded_topics": "医疗诊断"},
        )
        self.assertTrue(result["ready_to_confirm"])
        self.assertEqual(result["suggested_spec"]["boundary"]["included_topics"], ["配速", "心率"])
        self.assertEqual(result["suggested_spec"]["boundary"]["excluded_topics"], ["医疗诊断"])

        excluded_message = "范围：医疗诊断。"

        class ExcludedProvider:
            def clarify(self, _request):
                return {
                    "questions": [],
                    "draft_spec": {"boundary": {"excluded_topics": ["医疗诊断"]}},
                    "field_evidence": {"boundary.excluded_topics": excluded_message},
                    "warnings": [],
                }

        excluded_spec = complete_spec()
        excluded_spec["boundary"]["excluded_topics"] = []
        excluded_spec["boundary"]["notes"] = "验收条件：一次测试报名可以成功提交。"
        result = clarify_goal(
            {"spec": excluded_spec, "message": excluded_message}, provider=ExcludedProvider()
        )
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])

    def test_not_excluding_a_topic_does_not_mean_there_are_no_exclusions(self):
        spec = complete_spec()
        spec["boundary"]["excluded_topics"] = []
        spec["boundary"]["notes"] = "不排除在线支付。"
        result = clarify_goal({"spec": spec})
        self.assertFalse(result["ready_to_confirm"])
        self.assertTrue(any("明确不需要纳入" in question for question in result["questions"]))

    def test_negated_no_exclusions_in_message_or_notes_need_clarification(self):
        declarations = (
            "不是无排除项，需要排除医疗诊断。",
            "并非无排除项。",
            "无排除项是不正确的。",
            "There are not no exclusions.",
            "No exclusions is not true.",
        )
        for declaration in declarations:
            for source in ("message", "notes"):
                with self.subTest(declaration=declaration, source=source):
                    spec = complete_spec()
                    spec["boundary"]["notes"] = "验收条件：一次测试报名可以成功提交。"
                    message = declaration if source == "message" else ""
                    if source == "notes":
                        spec["boundary"]["notes"] += declaration
                    result = clarify_goal({"spec": spec, "message": message})
                    self.assertFalse(result["ready_to_confirm"])
                    self.assertTrue(any("明确不需要纳入" in question for question in result["questions"]))

    def test_clipped_no_exclusions_evidence_cannot_turn_a_denial_into_empty_scope(self):
        from skillsmap_algorithms.goal_understanding.api import _evidence_supports

        for message, quote in (
            ("不是无排除项，需要排除医疗诊断。", "无排除项"),
            ("There are not no exclusions.", "no exclusions"),
            ("无排除项。不是无排除项。", "无排除项"),
        ):
            with self.subTest(message=message):
                self.assertFalse(_evidence_supports(
                    quote, [], message, field_path="boundary.excluded_topics"
                ))
                spec = complete_spec()
                spec["boundary"]["notes"] = "验收条件：一次测试报名可以成功提交。"
                result = clarify_draft(
                    spec, message, {"boundary": {"excluded_topics": []}},
                    {"boundary.excluded_topics": quote},
                )
                self.assertFalse(result["ready_to_confirm"])
                self.assertIsNone(result["suggested_spec"])

    def test_explicit_no_exclusions_with_field_labels_remains_supported(self):
        for message in ("无排除项。", "排除：无排除项。", "Exclusions: no exclusions."):
            with self.subTest(message=message):
                spec = complete_spec()
                spec["boundary"]["notes"] = "验收条件：一次测试报名可以成功提交。"
                result = clarify_draft(
                    spec, message, {"boundary": {"excluded_topics": []}},
                    {"boundary.excluded_topics": message},
                )
                self.assertTrue(result["ready_to_confirm"])
                self.assertEqual(result["suggested_spec"]["boundary"]["excluded_topics"], [])

    def test_model_draft_supports_non_web_goal_without_fixed_frontend_assumption(self):
        message = (
            "目标：分析一场 5 公里跑步训练数据。领域：运动科学。用途：比较配速和心率并提出训练调整，"
            "验收条件为能解释两次训练的差异。基础：会使用表格公式。范围：配速、心率。"
            "深度：application。排除：不需要医疗诊断。偏好：图表示例。"
        )
        draft = {
            "title": "分析一场 5 公里跑步训练数据",
            "domain": "运动科学",
            "purpose": "比较配速和心率并提出训练调整，验收条件为能解释两次训练的差异",
            "current_level": "会使用表格公式",
            "boundary": {
                "included_topics": ["配速", "心率"],
                "excluded_topics": ["医疗诊断"],
                "target_depth": "application",
                "notes": "验收条件为能解释两次训练的差异",
            },
            "explanation_preference": "图表示例",
        }
        evidence = {
            "title": "分析一场 5 公里跑步训练数据",
            "domain": "运动科学",
            "purpose": "比较配速和心率并提出训练调整，验收条件为能解释两次训练的差异",
            "current_level": "会使用表格公式",
            "boundary.included_topics": "范围：配速、心率",
            "boundary.excluded_topics": "不需要医疗诊断",
            "boundary.target_depth": "application",
            "boundary.notes": "验收条件为能解释两次训练的差异",
            "explanation_preference": "图表示例",
        }

        class DraftProvider:
            def clarify(self, _request):
                return {"questions": [], "draft_spec": draft, "field_evidence": evidence, "warnings": []}

        result = clarify_goal({"message": message}, provider=DraftProvider())
        validate(result, "Clarification")
        self.assertTrue(result["ready_to_confirm"])
        self.assertEqual(result["suggested_spec"]["domain"], "运动科学")
        self.assertEqual(result["suggested_spec"]["boundary"]["included_topics"], ["配速", "心率"])

    def test_model_cannot_fill_fields_without_exact_evidence_or_replace_explicit_values(self):
        class InventingProvider:
            def clarify(self, _request):
                return {
                    "questions": [],
                    "draft_spec": complete_spec(),
                    "field_evidence": {},
                    "warnings": [],
                }

        result = clarify_goal({"message": "做一个数据网页"}, provider=InventingProvider())
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])

        class ReplacingProvider:
            def clarify(self, _request):
                return {
                    "questions": ["这个领域是什么？"],
                    "draft_spec": {"title": "改写用户目标"},
                    "field_evidence": {"title": "请做一个目标"},
                    "warnings": [],
                }

        partial = {"title": "用户已经给出的标题", "current_level": "会 Python"}
        result = clarify_goal(
            {"spec": partial, "message": "请做一个目标并扩展"}, provider=ReplacingProvider()
        )
        self.assertIsNone(result["suggested_spec"])
        self.assertIn("用户已经给出的标题", str(partial))

    def test_model_clarification_rejects_unknown_fields_and_redacts_secrets(self):
        class MaliciousProvider:
            def clarify(self, request):
                self.request = request
                return {"suggested_spec": complete_spec(), "confirmed": True}

        provider = MaliciousProvider()
        result = clarify_goal(
            {"message": "做一个报名页 token=very-secret-value sk-abcdefghijklmnopqrstuvwxyz"},
            provider=provider,
        )
        self.assertIsNone(result["suggested_spec"])
        self.assertFalse(result["ready_to_confirm"])
        self.assertNotIn("very-secret-value", provider.request["message"])
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", provider.request["message"])
        self.assertTrue(any("输出无效" in warning for warning in result["warnings"]))

    def test_model_input_is_limited_to_goal_fields_and_drops_private_metadata(self):
        class CapturingProvider:
            def clarify(self, request):
                self.request = request
                return {
                    "questions": [], "draft_spec": None,
                    "field_evidence": {}, "warnings": [],
                }

        provider = CapturingProvider()
        clarify_goal({
            "spec": {
                "title": "Analyze an open goal",
                "boundary": {"notes": "explicit", "private_wiki": "do not send"},
                "private_wiki": {"secret": "do not send"},
            },
            "message": "Clarify this goal",
        }, provider=provider)
        self.assertNotIn("private_wiki", provider.request["spec"])
        self.assertNotIn("private_wiki", provider.request["spec"]["boundary"])


if __name__ == "__main__":
    unittest.main()
