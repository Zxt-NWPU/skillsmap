import unittest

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


class GoalUnderstandingTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
