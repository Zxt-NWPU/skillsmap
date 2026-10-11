from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest

from algorithms.evaluation.run_b_closure_acceptance import load_initial_cases, source_opener


class ClosureAcceptancePreflightTests(unittest.TestCase):
    def test_source_proxy_cannot_send_materials_through_remote_or_authenticated_proxy(self):
        for value in ("http://example.com:7890", "http://user:password@127.0.0.1:7890", "https://127.0.0.1:7890", "http://127.0.0.1:7890/other"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                source_opener(value)
        self.assertIsNotNone(source_opener("http://127.0.0.1:7890"))

    def test_failed_or_old_provider_candidates_cannot_seed_live_closure(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.json"
            path.write_text(json.dumps({"provider": "glm", "model": "old", "domain_cases": []}), encoding="utf-8")
            with self.assertRaises(ValueError): load_initial_cases([path])
            path.write_text(json.dumps({"provider": "workbuddy", "model": "deepseek-v4.1-flash", "domain_cases": []}), encoding="utf-8")
            with self.assertRaises(ValueError): load_initial_cases([path])


if __name__ == "__main__":
    unittest.main()
