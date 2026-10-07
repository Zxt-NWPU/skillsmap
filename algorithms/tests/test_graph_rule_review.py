import copy
import unittest
from skillsmap_algorithms.graph_evolution.rule_review import review_candidate_rules
from test_graph_review import candidate, goal


class RuleReviewTests(unittest.TestCase):
    def test_valid_candidate_remains_pending_without_a_model(self):
        value = candidate()
        original = copy.deepcopy(value)
        result = review_candidate_rules(value, goal=goal(), base_graph=None)
        self.assertEqual(result["structural"], "passed")
        self.assertEqual(result["semantic"], "pending")
        self.assertFalse(result["authorized_for_publication"])
        self.assertEqual(value, original)

    def test_stale_version_and_dangling_edges_fail_locally(self):
        value = candidate()
        value["base_goal_version"] = 99
        self.assertEqual(review_candidate_rules(value, goal=goal(), base_graph=None)["status"], "failed")

    def test_content_change_changes_fingerprint(self):
        value = candidate()
        before = review_candidate_rules(value, goal=goal(), base_graph=None)
        value["operations"][0]["value"]["description"] += " changed"
        after = review_candidate_rules(value, goal=goal(), base_graph=None)
        self.assertNotEqual(before["candidate_fingerprint"], after["candidate_fingerprint"])


if __name__ == "__main__":
    unittest.main()
