import unittest
from skillsmap_algorithms.assessment import get_practice_checks, get_public_checks, grade_business_answer


class ObjectivePracticeTests(unittest.TestCase):
    def grade(self, template, answer):
        return grade_business_answer(get_public_checks(template)[0], {"answer": answer, "help_used": "none_reported"})

    def test_private_keys_are_not_published_and_legacy_bank_stays_compatible(self):
        self.assertEqual(len(get_public_checks()), 12)
        self.assertEqual(len(get_practice_checks()), 16)
        for check in get_practice_checks():
            self.assertNotIn("criteria", check)
            self.assertNotIn("accepted_answers", check)

    def test_numeric_equivalence_and_wrong_answer_are_scoped(self):
        for answer in ("11", "11.0", "1.1e1", "１１"):
            self.assertEqual(self.grade("check-math-vector-dot", answer)["result"], "passed")
        result = self.grade("check-math-vector-dot", "12")
        self.assertEqual(result["result"], "failed")
        self.assertEqual(result["coverage"], ["two-dimensional-dot-product"])
        self.assertEqual(result["independence"], "unknown")

    def test_unparseable_or_executable_text_is_inconclusive(self):
        for answer in ("答案是 11", "NaN", "Infinity", "11; print('hello')", "__import__('os')", "1e99999"):
            self.assertEqual(self.grade("check-math-vector-dot", answer)["result"], "inconclusive")

    def test_choices_use_exact_authored_options(self):
        self.assertEqual(self.grade("check-math-matrix-shape", "2 行 3 列")["result"], "passed")
        self.assertEqual(self.grade("check-math-matrix-shape", "3 行 2 列")["result"], "failed")
        self.assertEqual(self.grade("check-math-matrix-shape", "我猜是两行")["result"], "inconclusive")


if __name__ == "__main__":
    unittest.main()
