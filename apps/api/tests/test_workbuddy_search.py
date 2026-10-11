"""WorkBuddy search routing, real source binding and failure bounds; offline only."""
from dataclasses import replace
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event
import unittest
from urllib.error import HTTPError

from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime, AIRequestCancelled
from skillsmap.services.ai_service import AIService
from test_ai_integration import Transport, completion, REQUEST


RESULT = {"provider": "synthetic", "results": [
    {"title": "Python列表官方教程", "url": "https://docs.python.org/3/tutorial/datastructures.html", "snippet": "append添加一项，extend添加可迭代对象的所有项。"}
]}


def search_response(items=None, **_changes):
    """Build WorkBuddy proxy search results for service-level synthetic tests."""
    if items is None:
        return RESULT
    converted = []
    for item in items:
        if not isinstance(item, dict):
            continue
        converted.append({
            "title": item.get("title") or "合成教程",
            "url": item.get("url"),
            "snippet": item.get("snippet") or "合成搜索摘要正文",
        })
    return {"provider": "synthetic", "results": converted}


class WorkBuddySearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings("sqlite://", run_worker=False, ai_enabled=True,
            ai_provider="workbuddy", workbuddy_api_key="synthetic-local-key",
            ai_budget_path=str(Path(self.temp.name) / "budget.sqlite"),
            ai_lock_path=str(Path(self.temp.name) / "lock"))

    def test_default_routes_search_to_proxy_without_tavily_or_official_key(self):
        transport = Transport(RESULT)
        runtime = AIRuntime(self.settings, opener=transport)
        validate(runtime.status(), "AIStatus")
        self.assertEqual(runtime.status()["search_provider"], "workbuddy")
        self.assertTrue(runtime.status()["search_ready"])
        self.assertEqual(runtime.search_model_calls, 0)
        records, credits, usage = runtime.search_with_usage("Python append extend")
        self.assertEqual(len(transport.requests), 1)
        endpoint, body, _ = transport.requests[0]
        self.assertEqual(endpoint, "http://127.0.0.1:8787/v1/search")
        self.assertEqual(body, {"query": "Python append extend", "max_results": 5})
        self.assertIsNone(credits)
        self.assertEqual(usage, {"input_tokens": 0, "output_tokens": 0, "model_calls": 0})
        self.assertEqual(records[0]["text"], RESULT["results"][0]["snippet"])
        source = records[0]["source_ref"]
        self.assertTrue(source["source_id"].startswith("workbuddy-"))
        self.assertEqual(source["verification_status"], "unverified")
        self.assertIsNone(source["checked_at"])

    def test_legacy_search_provider_is_rejected_before_any_transport(self):
        for provider in ("tavily", "deepseek", "auto"):
            with self.subTest(provider=provider), self.assertRaisesRegex(ValueError, "Only SKILLSMAP"):
                Settings("sqlite://", search_provider=provider)

    def test_sources_are_normalized_deduplicated_and_cannot_be_private(self):
        raw = "https://example.com/列表 教程?q=中文"
        encoded = "https://example.com/%E5%88%97%E8%A1%A8%20%E6%95%99%E7%A8%8B?q=%E4%B8%AD%E6%96%87"
        items = [dict(title="教程", url=url, snippet="摘要") for url in
            (raw, encoded, "http://127.0.0.1/private", "https://user:secret@example.com/a", "javascript:alert(1)")]
        records, _ = AIRuntime(self.settings, opener=Transport({"results": items})).search("列表")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source_ref"]["url"], encoded)
        validate(records[0]["source_ref"], "SourceRef")

    def test_explicit_site_filter_is_forwarded_and_unrelated_hosts_are_excluded(self):
        results = [*RESULT["results"], {"title": "翻译代理", "url": "https://docs-python-org.translate.goog/a", "snippet": "摘要"}]
        transport = Transport({"results": results})
        records, _ = AIRuntime(self.settings, opener=transport).search("list append site:docs.python.org/3/tutorial")
        self.assertEqual(transport.requests[0][1]["allowed_domains"], ["docs.python.org"])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["source_ref"]["url"], RESULT["results"][0]["url"])

    def test_real_search_sources_reach_answer_and_review_with_honest_usage(self):
        transport = Transport(RESULT, completion("append添加一项 [S1] [S99]"),
            completion("append添加一项；extend添加多项 [S1] [S99] [虚构](https://fake.example/a)"))
        result = AIService(AIRuntime(self.settings, opener=transport)).reply(
            {**REQUEST, "message": "解释append和extend", "use_search": True}, {})
        validate(result, "AIChatResponse")
        self.assertEqual(result["search_provider"], "workbuddy")
        self.assertEqual(result["search_depth"], "basic")
        self.assertEqual(result["usage"], dict(input_tokens=20, output_tokens=40,
            model_calls=2, search_calls=1, search_credits=None))
        self.assertEqual(result["sources"][0]["url"], RESULT["results"][0]["url"])
        self.assertIn("[S1]", result["answer"])
        self.assertNotIn("[S99]", result["answer"])
        self.assertNotIn("fake.example", result["answer"])
        self.assertIn(RESULT["results"][0]["snippet"], transport.requests[1][1]["messages"][-1]["content"])

    def test_failed_search_stops_answer_has_no_fallback_and_reserves_attempt(self):
        error = HTTPError("http://127.0.0.1:8787/v1/search", 429, "private token", {},
            io.BytesIO(json.dumps({"detail": {"reason": "quota", "provider_code": "15001", "message": "PRIVATE_TOKEN"}}).encode()))
        transport = Transport(error, completion("must not call"))
        with self.assertRaises(ApiFailure) as caught:
            AIService(AIRuntime(self.settings, opener=transport)).reply({**REQUEST, "use_search": True}, {})
        failure = caught.exception
        self.assertEqual(failure.reason, "quota")
        self.assertEqual(failure.stage, "search")
        self.assertFalse(failure.retryable)
        self.assertNotIn("PRIVATE_TOKEN", json.dumps(failure.body("test")))
        self.assertEqual(len(transport.requests), 1)
        with closing(sqlite3.connect(self.settings.ai_budget_path)) as db:
            self.assertEqual(db.execute("SELECT SUM(attempts) FROM search_usage").fetchone()[0], 1)

    def test_login_failure_or_unsafe_output_cannot_claim_search_success(self):
        for result in (HTTPError("private", 403, "", {}, io.BytesIO(b'{"detail":{"reason":"auth"}}')),
            {"results": [{"title": "bad", "url": "http://localhost/a", "snippet": "private"}]}):
            transport = Transport(result)
            with self.subTest(result=type(result).__name__), self.assertRaises(ApiFailure) as caught:
                AIRuntime(self.settings, opener=transport).search("synthetic")
            self.assertEqual(caught.exception.stage, "search")
            self.assertEqual(len(transport.requests), 1)

    def test_cancelled_search_cannot_continue_to_answer(self):
        stop = Event()
        class CancelTransport(Transport):
            def __call__(self, request, timeout):
                response = super().__call__(request, timeout)
                stop.set()
                return response
        transport = CancelTransport(RESULT, completion("must not call"))
        with self.assertRaises(AIRequestCancelled):
            AIService(AIRuntime(self.settings, opener=transport)).reply({**REQUEST, "use_search": True}, {}, cancelled=stop)
        self.assertEqual(len(transport.requests), 1)

    def test_invalid_query_or_missing_proxy_key_never_issues_search(self):
        for settings, query in ((self.settings, "x"), (replace(self.settings, workbuddy_api_key=""), "Python")):
            transport = Transport()
            with self.subTest(query=query), self.assertRaises(ApiFailure):
                AIRuntime(settings, opener=transport).search(query)
            self.assertEqual(transport.requests, [])
