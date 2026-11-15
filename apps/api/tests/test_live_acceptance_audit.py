"""Offline validation of concurrent costs, profile resume and response redaction."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from urllib.request import Request

spec = importlib.util.spec_from_file_location("live_acceptance", Path(__file__).resolve().parents[3] / "scripts/dev/serve_live_acceptance.py")
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)
from skillsmap.integrations.ai_provider import DEEPSEEK_ENDPOINT, TAVILY_ENDPOINT, DEEPSEEK_SEARCH_ENDPOINT


class LiveAcceptanceAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.sent = []
        self.now = 0
        self.audit = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, clock=lambda: self.now)

    def tearDown(self):
        self.temp.cleanup()

    def open(self, request, timeout):
        self.sent.append(request.full_url)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "synthetic-private-answer"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "secret": "never-store"}}).encode())

    def request(self, endpoint=DEEPSEEK_ENDPOINT, **changes):
        return Request(endpoint, data=json.dumps({"model": "deepseek-flash", **changes}).encode(),
            headers={"Authorization": "Bearer synthetic-private-key"}, method="POST")

    def test_concurrent_requests_cannot_exceed_twelve(self):
        def call(_):
            try:
                with self.audit(self.request(), timeout=1) as response:
                    response.read()
                return True
            except RuntimeError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(call, range(24))), 12)
        self.assertEqual(self.audit.report["model_calls"], 12)
        self.assertEqual(len(self.sent), 12)

    def test_only_safe_usage_is_saved_and_resume_preserves_cost(self):
        with self.audit(self.request(), timeout=1) as response:
            response.read()
        saved = Path(self.temp.name, "network-audit.json").read_text()
        for secret in ("synthetic-private-key", "synthetic-private-answer", "never-store"):
            self.assertNotIn(secret, saved)
        restored = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, resume=True)
        self.assertEqual(restored.report["model_calls"], 1)
        self.assertEqual(restored.report["requests"][0]["usage"], {"prompt_tokens": 10, "completion_tokens": 20})

    def test_search_unknown_endpoint_and_expired_session(self):
        request = self.request(TAVILY_ENDPOINT, search_depth="basic")
        for _ in range(2):
            with self.audit(request, timeout=1) as response:
                response.read()
        with self.assertRaises(RuntimeError): self.audit(request, timeout=1)
        with self.assertRaises(RuntimeError): self.audit(self.request("https://example.com"), timeout=1)
        self.now = 1201
        with self.assertRaises(RuntimeError): self.audit(self.request(), timeout=1)
        self.assertEqual(len(self.sent), 2)

    def test_failed_transport_is_counted_without_retry(self):
        def fail(request, timeout): raise TimeoutError()
        self.audit.opener = fail
        with self.assertRaises(TimeoutError): self.audit(self.request(), timeout=1)
        self.assertEqual(self.audit.report["model_calls"], 1)
        self.assertEqual(self.audit.report["requests"][0]["error_type"], "TimeoutError")

    def test_stream_response_preserves_headers_lines_and_safe_usage(self):
        response = io.BytesIO(b'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":3},"private":"hidden"}\n\ndata: {"delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":4}}\n\ndata: [DONE]\n\n')
        response.headers = {"Content-Type": "text/event-stream"}
        self.audit.opener = lambda request, timeout: response
        with self.audit(self.request(), timeout=1) as wrapped:
            self.assertEqual(wrapped.headers["Content-Type"], "text/event-stream")
            self.assertIn(b'private', wrapped.readline())
            self.assertEqual(wrapped.readline(), b'\n')
            self.assertIn(b'end_turn', wrapped.readline())
            self.assertEqual(wrapped.readline(), b'\n')
            self.assertEqual(wrapped.readline(), b'data: [DONE]\n')
        self.assertEqual(self.audit.report["requests"][0]["usage"], {"prompt_tokens": 10, "completion_tokens": 3, "output_tokens": 4})
        self.assertEqual(self.audit.report["requests"][0]["stop_reason"], "end_turn")
        self.assertNotIn("hidden", Path(self.temp.name, "network-audit.json").read_text())

    def test_lower_ceiling_and_zero_search_are_hard_limits(self):
        bounded = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=8, search_limit=0)
        for _ in range(8):
            with bounded(self.request(), timeout=1) as response: response.read()
        with self.assertRaises(RuntimeError): bounded(self.request(), timeout=1)
        with self.assertRaises(RuntimeError): bounded(self.request(TAVILY_ENDPOINT, search_depth="basic"), timeout=1)
        self.assertEqual(len(self.sent), 8)
        restored = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=8, search_limit=0, resume=True)
        self.assertEqual(restored.report["model_calls"], 8)
        with self.assertRaises(ValueError): acceptance.AcceptanceAudit(self.temp.name, model_limit=0, search_limit=0, resume=True)

    def test_explicit_uncapped_models_remain_counted_and_search_blocked(self):
        audit = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=0, search_limit=0)
        for _ in range(13):
            with audit(self.request(), timeout=1) as response: response.read()
        self.assertEqual(audit.report["model_calls"], 13)
        with self.assertRaises(RuntimeError): audit(self.request(TAVILY_ENDPOINT, search_depth="basic"), timeout=1)
        restored = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=0, search_limit=0, resume=True)
        self.assertEqual(restored.report["model_calls"], 13)

    def test_native_search_reserves_both_ceilings_once_and_resumes(self):
        audit = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=1, search_limit=1)
        request = self.request(DEEPSEEK_SEARCH_ENDPOINT, tools=[dict(type="web_search_20250305", name="web_search", max_uses=1)])
        with audit(request, timeout=1) as response: response.read()
        self.assertEqual((audit.report["model_calls"], audit.report["search_calls"]), (1, 1))
        self.assertEqual(len(audit.report["requests"]), 1)
        with self.assertRaises(RuntimeError): audit(request, timeout=1)
        restored = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=1, search_limit=1, resume=True)
        self.assertEqual(restored.report["search_calls"], 1)
        self.assertEqual(len(self.sent), 1)

    def test_zero_search_rejects_native_before_any_model_reservation(self):
        audit = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=3, search_limit=0)
        request = self.request(DEEPSEEK_SEARCH_ENDPOINT, tools=[dict(type="web_search_20250305", name="web_search", max_uses=1)])
        with self.assertRaises(RuntimeError): audit(request, timeout=1)
        self.assertEqual((audit.report["model_calls"], audit.report["search_calls"]), (0, 0))
        self.assertEqual(self.sent, [])

    def test_resume_search_ceiling_increase_keeps_and_records_counts(self):
        audit = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=3, search_limit=1)
        with audit(self.request(TAVILY_ENDPOINT, search_depth="basic"), timeout=1) as response:
            response.read()
        resumed = acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=3, search_limit=2, resume=True)
        self.assertEqual(resumed.report["search_calls"], 1)
        self.assertEqual(resumed.report["ceiling_changes"], [{"search_from": 1, "search_to": 2}])
        with self.assertRaises(ValueError):
            acceptance.AcceptanceAudit(self.temp.name, opener=self.open, model_limit=3, search_limit=0, resume=True)


if __name__ == "__main__": unittest.main()
