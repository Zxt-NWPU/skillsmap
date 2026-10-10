"""Offline guards for the user's one-off timed smoke test, no config loading."""
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import Request

spec = importlib.util.spec_from_file_location(
    "deepseek_window", Path(__file__).resolve().parents[3] / "scripts/dev/check_deepseek_window.py"
)
window = importlib.util.module_from_spec(spec)
spec.loader.exec_module(window)
from skillsmap.integrations.ai_provider import DEEPSEEK_ENDPOINT, TAVILY_ENDPOINT


class DeepSeekWindowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = patch.object(window, "OUT", Path(self.temp.name))
        self.output.start()
        self.report = {"model_calls_attempted": 0, "search_calls_attempted": 0}
        self.sent = []
        self.audit = window.AuditTransport(
            self.report, opener=self.transport,
            now=lambda: datetime(2026, 10, 9, 4, 0, tzinfo=timezone.utc),
        )

    def tearDown(self):
        self.output.stop()
        self.temp.cleanup()

    def transport(self, request, timeout):
        self.sent.append(request.full_url)
        return "synthetic-response"

    def request(self, endpoint, **payload):
        return Request(endpoint, data=json.dumps(payload).encode(), method="POST")

    def test_shanghai_window_boundaries_and_date(self):
        for day, hour, minute, expected in [(9, 3, 59, False), (9, 4, 0, True),
                (9, 5, 59, True), (9, 6, 0, False), (10, 4, 0, False)]:
            with self.subTest(day=day, hour=hour, minute=minute):
                self.assertEqual(window.in_window(datetime(2026, 10, day, hour, minute,
                    tzinfo=timezone.utc)), expected)

    def test_model_ceiling_persisted_before_network(self):
        request = self.request(DEEPSEEK_ENDPOINT, model="deepseek-flash")
        for _ in range(3):
            self.audit(request, timeout=1)
        with self.assertRaises(RuntimeError):
            self.audit(request, timeout=1)
        self.assertEqual(len(self.sent), 3)
        self.assertEqual(json.loads((window.OUT / "results.json").read_text())["model_calls_attempted"], 3)

    def test_search_ceiling_and_unexpected_endpoint_blocked(self):
        request = self.request(TAVILY_ENDPOINT, search_depth="basic")
        self.audit(request, timeout=1)
        for bad in [request, self.request("https://example.com/"),
                self.request(DEEPSEEK_ENDPOINT, model="deepseek-v4-pro")]:
            with self.assertRaises(RuntimeError):
                self.audit(bad, timeout=1)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.report, {"model_calls_attempted": 0, "search_calls_attempted": 1})

    def test_window_end_and_failed_request_do_not_get_retried(self):
        request = self.request(DEEPSEEK_ENDPOINT, model="deepseek-flash")
        self.audit.now = lambda: datetime(2026, 10, 9, 6, 0, tzinfo=timezone.utc)
        with self.assertRaises(RuntimeError):
            self.audit(request, timeout=1)
        self.assertEqual(self.sent, [])
        self.audit.now = lambda: datetime(2026, 10, 9, 4, 0, tzinfo=timezone.utc)
        self.audit.opener = lambda request, timeout: (_ for _ in ()).throw(TimeoutError())
        with self.assertRaises(TimeoutError):
            self.audit(request, timeout=1)
        self.assertEqual(self.report["model_calls_attempted"], 1)


if __name__ == "__main__":
    unittest.main()
