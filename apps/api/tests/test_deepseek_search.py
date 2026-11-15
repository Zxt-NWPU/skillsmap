"""Native search wire, costs, cancellation and sources; synthetic transport only."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from urllib.error import HTTPError

from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime, AIRequestCancelled, DEEPSEEK_SEARCH_ENDPOINT, NoSearchRedirect
from skillsmap.integrations.deepseek_search import parse_response
from skillsmap.services.ai_service import AIService
from test_ai_integration import Transport, completion, REQUEST, PNG


def search_response(items=None, **changes):
    url = "https://example.com/python"
    return {"content": [
        {"type": "server_tool_use", "name": "web_search", "id": "search-1", "input": {"query": "Python"}},
        {"type": "web_search_tool_result", "tool_use_id": "search-1", "content": items if items is not None else [
            {"type": "web_search_result", "url": url, "title": "Python教程", "encrypted_content": "must-not-forward"}]},
        {"type": "text", "text": "Untrusted prose https://invented.example", "citations": [
            {"type": "web_search_result_location", "url": url, "cited_text": "列表用于保存多个元素"}]},
    ], "stop_reason": "end_turn", "usage": {"input_tokens": 30, "output_tokens": 40, "cache_read_input_tokens": 5}, **changes}


class NativeSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings("sqlite://", ai_enabled=True, ai_provider="deepseek",
            deepseek_api_key="synthetic-native", deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name) / "budget.sqlite"))

    def runtime(self, transport, **changes):
        return AIRuntime(replace(self.settings, **changes), opener=transport)

    def test_default_native_without_tavily_key_and_explicit_selection(self):
        native = self.runtime(Transport()).status()
        validate(native, "AIStatus")
        self.assertTrue(native["search_ready"])
        self.assertEqual(native["search_depth"], "native")
        self.assertEqual(native["search_provider"], "deepseek")
        self.assertFalse(self.runtime(Transport(), deepseek_allow_calls=False).status()["search_ready"])
        self.assertFalse(self.runtime(Transport(), search_provider="tavily").status()["search_ready"])
        with self.assertRaises(ValueError): replace(self.settings, search_provider="unknown")

    def test_wire_headers_one_use_and_only_structured_sources(self):
        captured = []
        transport = Transport(search_response())
        def opener(request, timeout):
            captured.append(request)
            return transport(request, timeout)
        records, credits, usage = self.runtime(opener).search_with_usage("Python学习")
        request = captured[0]
        self.assertEqual(request.full_url, DEEPSEEK_SEARCH_ENDPOINT)
        self.assertEqual(request.get_header("X-api-key"), "synthetic-native")
        self.assertEqual(request.get_header("Anthropic-version"), "2023-06-01")
        body = transport.requests[0][1]
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["tools"], [dict(type="web_search_20250305", name="web_search", max_uses=1)])
        self.assertNotIn("response_format", body)
        self.assertEqual(usage, dict(input_tokens=35, output_tokens=40, model_calls=1, native_search_uses=1))
        self.assertIsNone(credits)
        self.assertEqual(records[0]["text"], "列表用于保存多个元素")
        self.assertEqual(records[0]["source_ref"]["verification_status"], "unverified")
        self.assertNotIn("must-not-forward", str(records))
        self.assertNotIn("invented.example", str(records))

    def test_duplicate_private_urls_filtered_and_uncited_links_preserved(self):
        items = [dict(type="web_search_result", url="https://example.com/only-link", title="仅链接")]
        items += items + [dict(type="web_search_result", url="http://127.0.0.1", title="private")]
        records, _ = self.runtime(Transport(search_response(items))).search("Python")
        self.assertEqual(len(records), 1)
        self.assertIn("未提供网页正文", records[0]["text"])

    def test_native_runtime_streams_thinking_and_preserves_real_tool_accounting(self):
        from test_messages_stream import Response,events
        captured=[];thoughts=[]
        def opener(request,timeout):
            captured.append(json.loads(request.data));return Response(events())
        records,_,usage=self.runtime(opener).search_with_usage('合成具体章节',reasoning_observer=thoughts.append)
        self.assertTrue(captured[0]['stream']);self.assertIn('先找官方章节',thoughts)
        self.assertEqual(records[0]['text'],'实际摘录');self.assertEqual(usage['native_search_uses'],1)

    def test_international_source_and_encoded_citation_match_shared_contract(self):
        raw = "HTTPS://Example.com/列表 教程?q=中文"
        encoded = "https://example.com/%E5%88%97%E8%A1%A8%20%E6%95%99%E7%A8%8B?q=%E4%B8%AD%E6%96%87"
        response = search_response([dict(type="web_search_result", url=raw, title="列表教程"),
                                    dict(type="web_search_result", url=encoded, title="重复")])
        response['content'][2]['citations'][0].update(url=encoded, cited_text="同一来源的摘录")
        records, _ = self.runtime(Transport(response)).search("列表")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['source_ref']['url'], encoded)
        self.assertEqual(records[0]['text'], "同一来源的摘录")
        validate(records[0]['source_ref'], 'SourceRef')

    def test_all_unsafe_native_sources_fail_at_search_without_answer_call(self):
        transport = Transport(search_response([dict(type="web_search_result", url="https://example.com/a\nb")]),
                              completion("must not issue"))
        with self.assertRaises(ApiFailure) as caught:
            AIService(self.runtime(transport)).reply({**REQUEST, "use_search": True}, {})
        self.assertEqual(caught.exception.stage, "search")
        self.assertEqual(caught.exception.reason, "invalid_output")
        self.assertEqual(len(transport.requests), 1)

    def test_tavily_sources_use_same_uri_normalization_and_deduplication(self):
        raw = "https://example.com/中文"
        encoded = "https://example.com/%E4%B8%AD%E6%96%87"
        transport = Transport(dict(results=[dict(url=raw, title="来源", content="摘录"),
                                            dict(url=encoded, title="重复", content="重复")]))
        records, _ = self.runtime(transport, search_provider="tavily", tavily_api_key="synthetic").search("x")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['source_ref']['url'], encoded)
        validate(records[0]['source_ref'], 'SourceRef')

    def test_all_unsafe_tavily_sources_report_search_failure(self):
        transport = Transport(dict(results=[dict(url='https://example.com/a\nb', title='来源', content='摘录')]))
        with self.assertRaises(ApiFailure) as caught:
            self.runtime(transport, search_provider='tavily', tavily_api_key='synthetic').search('x')
        self.assertEqual(caught.exception.code, 'JOB_FAILED')
        self.assertEqual(caught.exception.stage, 'search')
        self.assertEqual(caught.exception.reason, 'invalid_output')
        self.assertEqual(len(transport.requests), 1)

    def test_cap_unknown_usage_and_empty_search(self):
        items = [dict(type="web_search_result", url=f"https://example.com/{i}") for i in range(8)]
        records, _, usage = self.runtime(Transport(search_response(items, usage={}))).search_with_usage("x")
        self.assertEqual(len(records), 5)
        self.assertIsNone(usage["input_tokens"])
        self.assertIsNone(usage["output_tokens"])
        records, _ = self.runtime(Transport(search_response([]))).search("x")
        self.assertEqual(records, [])

    def test_missing_blocks_errors_and_incomplete_search_never_fall_back(self):
        responses = [completion("I searched https://invented.example"), search_response(stop_reason="max_tokens"),
            search_response(content=[dict(type="web_search_tool_result", content=dict(type="web_search_tool_result_error", error_code="unavailable", detail="synthetic-secret"))]),
            search_response(content=[dict(type="web_search_tool_result", content=[]) for _ in range(2)])]
        for value in responses:
            transport = Transport(value)
            with self.subTest(value=value), self.assertRaises(ApiFailure) as caught:
                self.runtime(transport).search("x")
            self.assertEqual(caught.exception.stage, "search")
            self.assertNotIn("synthetic-secret", caught.exception.message)
            self.assertEqual(len(transport.requests), 1)

    def test_paid_permission_and_cancellation_skip_network(self):
        transport = Transport()
        runtime = self.runtime(transport, deepseek_allow_calls=False)
        with self.assertRaises(ApiFailure): runtime.search("x")
        cancelled = Event(); cancelled.set()
        with self.assertRaises(AIRequestCancelled):
            with self.runtime(transport).operation(cancelled=cancelled): pass
        self.assertEqual(transport.requests, [])

    def test_multiple_bound_batches_merge_deduplicate_and_count_actual_uses(self):
        import sqlite3
        response = search_response()
        response['content'] += [
            dict(type='server_tool_use', name='web_search', id='search-2'),
            dict(type='web_search_tool_result', tool_use_id='search-2', content=[
                dict(type='web_search_result',url='https://example.com/python',title='重复'),
                dict(type='web_search_result',url='https://docs.python.org/3/tutorial/datastructures.html',title='官方章节')])]
        records, _, usage = self.runtime(Transport(response)).search_with_usage('Python列表')
        self.assertEqual(len(records), 2)
        self.assertEqual(usage['model_calls'], 1)
        self.assertEqual(usage['native_search_uses'], 2)
        from contextlib import closing
        with closing(sqlite3.connect(self.settings.ai_budget_path)) as db:
            self.assertEqual(db.execute('SELECT SUM(tool_uses) FROM native_search_usage').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT SUM(attempts) FROM search_usage').fetchone()[0], 1)
        response['content'][-1]['tool_use_id'] = 'unrelated'
        with self.assertRaises(ApiFailure): self.runtime(Transport(response)).search('Python列表')
        response = search_response()
        response['content'][1]['tool_use_id'] = 'unrelated'
        with self.assertRaises(ApiFailure): self.runtime(Transport(response)).search('Python列表')

    def test_partial_tool_error_keeps_valid_sources_without_secret_details(self):
        response = search_response()
        response['content'] += [dict(type='server_tool_use',name='web_search',id='search-2'),
            dict(type='web_search_tool_result',tool_use_id='search-2',content=dict(
                type='web_search_tool_result_error',error_code='max_uses_exceeded',detail='synthetic-secret'))]
        records, _, usage = self.runtime(Transport(response)).search_with_usage('x')
        self.assertEqual(len(records), 1)
        self.assertEqual(usage['native_search_uses'], 2)
        self.assertNotIn('synthetic-secret', str(records))

    def test_cancelled_native_response_blocks_answer_call(self):
        cancelled = Event()
        transport = Transport(search_response())
        def opener(request, timeout):
            cancelled.set()
            return transport(request, timeout)
        with self.assertRaises(AIRequestCancelled):
            AIService(self.runtime(opener)).reply({**REQUEST, "use_search": True}, {}, cancelled=cancelled)
        self.assertEqual(len(transport.requests), 1)

    def test_daily_budget_failure_reserves_one_slot_without_retry(self):
        transport = Transport(TimeoutError("private-error"))
        runtime = self.runtime(transport, search_daily_limit=1)
        with self.assertRaises(ApiFailure): runtime.search("x")
        with self.assertRaises(ApiFailure) as caught:
            self.runtime(transport, search_daily_limit=1).search("x")
        self.assertEqual(caught.exception.reason, "budget")
        self.assertEqual(len(transport.requests), 1)

    def test_native_reply_counts_search_model_and_tokens_in_total(self):
        transport = Transport(search_response(), completion("讲解草稿 [S1]"), completion("列表讲解 [S1]"))
        response = AIService(self.runtime(transport)).reply({**REQUEST, "use_search": True}, {})
        validate(response, "AIChatResponse")
        self.assertEqual(response["search_provider"], "deepseek")
        self.assertEqual(response["search_depth"], "native")
        self.assertEqual(response["usage"], dict(input_tokens=55, output_tokens=80, model_calls=3, search_calls=1, search_credits=None))

    def test_image_native_search_answer_and_review_use_four_model_turns(self):
        transport = Transport(completion("图片观察"), search_response(), completion("草稿 [S1]"), completion("解释 [S1]"))
        reply = AIService(self.runtime(transport)).reply({**REQUEST, "use_search": True, "images": [dict(name="test.png", data_url=PNG)]}, {})
        validate(reply, "AIChatResponse")
        self.assertEqual(reply["usage"]["model_calls"], 4)
        self.assertEqual(reply["usage"]["input_tokens"], 65)

    def test_no_search_keeps_two_reviewed_calls_without_native_tools(self):
        transport = Transport(completion("草稿"), completion("你好"))
        response = AIService(self.runtime(transport)).reply(REQUEST, {})
        self.assertEqual(response["usage"]["model_calls"], 2)
        self.assertIsNone(response["search_provider"])
        self.assertNotIn("tools", transport.requests[0][1])

    def test_graph_guard_reserves_search_without_consuming_repair_rounds(self):
        from skillsmap.integrations.algorithm_adapter import create_adapter
        from test_ai_integration import GOOD
        settings = replace(self.settings, graph_search_enabled=True,graph_max_attempts=4)
        transport = Transport(search_response(), *[completion(json.dumps(GOOD)) for _ in range(4)])
        adapter = create_adapter('member_b_live', enable_mock=False, settings=settings)
        provider = adapter.generation_provider.provider
        provider.runtime = AIRuntime(settings, opener=transport)
        with adapter.execution_guard():
            records = adapter.materials_resolver(dict(kind='initial',goal=dict(spec=dict(title='Python'))))
            self.assertEqual(len(records), 1)
            for _ in range(4):provider.generate({})
        self.assertEqual(len(transport.requests), 5)
        # One additional slot is reserved solely for review if the first valid
        # incremental draft arrives on the last generation attempt.
        self.assertEqual(adapter.generation_provider.trace.limit, 6)

    def test_auth_quota_and_redirect_errors_are_safe_single_attempts(self):
        for status in (401, 402, 429, 302):
            transport = Transport(HTTPError(DEEPSEEK_SEARCH_ENDPOINT, status, "synthetic-private", {}, None))
            with self.subTest(status=status), self.assertRaises(ApiFailure) as caught:
                self.runtime(transport).search("x")
            self.assertNotIn("synthetic-private", caught.exception.message)
            self.assertEqual(len(transport.requests), 1)
            if status == 402:self.assertFalse(caught.exception.retryable)
        self.assertIsNone(NoSearchRedirect().redirect_request(None, None, 302, "", {}, "https://other.example"))
