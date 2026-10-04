"""Ensure that real module outputs can feed the next member B module."""

import unittest

from algorithms.evaluation.run_basic_smoke import run_basic_smoke


class BasicAlgorithmFlowTests(unittest.TestCase):
    def test_goal_graph_assessment_memory_route_resources_wiki_and_revision_flow(self):
        result = run_basic_smoke()
        failed = [item["check"] for item in result["checks"] if not item["passed"]]
        self.assertEqual([], failed)
        self.assertEqual("passed", result["status"])
        self.assertFalse(result["persistence_performed"])
        self.assertEqual(0, result["model_or_network_calls"])


if __name__ == "__main__":
    unittest.main()
