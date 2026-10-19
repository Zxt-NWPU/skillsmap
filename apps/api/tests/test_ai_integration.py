"""Synthetic GLM/Tavily transport and real local HTTP tests; no external calls."""
import base64
import asyncio
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Event
import sqlite3
from datetime import datetime
from urllib.error import HTTPError
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime, GLMGraphProvider, GLM_ENDPOINT, AIRequestCancelled, _safe_url, validate_image
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
from skillsmap.services.ai_service import AIService
from skillsmap.api.application import create_app
from skillsmap.models.entities import Base, Goal, LearnerEvent

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nsynthetic-header").decode()
REQUEST = dict(message="解释矩阵", history=[], images=[], use_search=False,
               search_query=None, explanation_preference="直觉", goal_id=None,
               node_id=None, context=dict(topic="矩阵", description="基础"))
GOOD = dict(nodes=[dict(node_id="goal", title="合成目标", description="合成目标",
                      kind="goal", scope=dict(capability_id=None, coverage=["矩阵"],
                                              depth="basic", context="学习"), evidence_refs=[])],
            edges=[], sources=[], reason="合成候选", warnings=[], claim_checks=[], is_test_fixture=False)


def completion(content, **extra):
    return dict(choices=[dict(message=dict(content=content), finish_reason="stop")],
                usage=dict(prompt_tokens=10, completion_tokens=20), **extra)


class Transport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request.full_url, json.loads(request.data), timeout))
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        response = io.BytesIO(json.dumps(value).encode())
        response.status = 200
        return response


class ProviderTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        legacy=patch('skillsmap.integrations.ai_provider.GLMGraphProvider.incremental_output',False)
        legacy.start();self.addCleanup(legacy.stop)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.settings = Settings("sqlite://", run_worker=False, ai_enabled=True, graph_max_attempts=4, agent_max_rounds=4,
                                 glm_api_key="synthetic-glm", tavily_api_key="synthetic-search",
                                 graph_search_enabled=True,
                                 ai_budget_path=str(Path(self.directory.name) / "budget.sqlite"))

    def runtime(self, transport, settings=None, now=None):
        return AIRuntime(settings or self.settings, opener=transport, now=now)

    def test_text_and_vision_models_cannot_be_overridden(self):
        transport = Transport(completion("文本"), completion("图片"))
        runtime = self.runtime(transport)
        runtime.chat([dict(role="user", content="hello")])
        runtime.chat([dict(role="user", content="hello")], vision=True)
        self.assertEqual([x[1]["model"] for x in transport.requests], ["glm-4.5-air", "glm-4.6v"])
        for _, body, _ in transport.requests:
            self.assertEqual(body["thinking"], {"type": "disabled"})
            self.assertNotIn("tools", body)

    def test_basic_search_filters_sources_and_does_not_verify_them(self):
        record = dict(url="https://example.com/learning", title="课程", content="摘要")
        transport = Transport(dict(results=[record, record, {**record, "url": "javascript:alert(1)"},
                                            {**record, "url": "http://127.0.0.1"}], usage=dict(credits=1)))
        materials, credits = self.runtime(transport).search("学习")
        self.assertEqual(len(materials), 1)
        self.assertEqual(credits, 1)
        self.assertEqual(materials[0]["source_ref"]["verification_status"], "unverified")
        self.assertIsNone(materials[0]["source_ref"]["checked_at"])
        body = transport.requests[0][1]
        self.assertEqual(body["search_depth"], "basic")
        for key in ("auto_parameters", "include_raw_content", "include_images", "include_answer"):
            self.assertIs(body[key], False)
        self.assertEqual(body["max_results"], 5)

    def test_budget_persists_across_runtime_restarts_and_failure(self):
        settings = Settings("sqlite://", ai_enabled=True, tavily_api_key="synthetic-search",
                            search_daily_limit=1, ai_budget_path=self.settings.ai_budget_path)
        transport = Transport(TimeoutError("private upstream"))
        with self.assertRaises(ApiFailure):
            self.runtime(transport, settings).search("test")
        with self.assertRaises(ApiFailure) as caught:
            self.runtime(transport, settings).search("test")
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(len(transport.requests), 1)

    def test_monthly_budget_and_next_month_reset(self):
        settings = Settings("sqlite://", ai_enabled=True, tavily_api_key="synthetic-search",
                            search_monthly_limit=1, ai_budget_path=self.settings.ai_budget_path)
        transport = Transport(dict(results=[]), dict(results=[]))
        self.runtime(transport, settings, lambda: datetime(2026, 10, 5)).search("test")
        with self.assertRaises(ApiFailure):
            self.runtime(transport, settings, lambda: datetime(2026, 10, 6)).search("test")
        self.runtime(transport, settings, lambda: datetime(2026, 11, 1)).search("test")
        self.assertEqual(len(transport.requests), 2)

    def test_missing_configuration_never_calls_network_and_repr_hides_keys(self):
        transport = Transport()
        runtime = self.runtime(transport, Settings("sqlite://"))
        for action in (lambda: runtime.chat([]), lambda: runtime.search("test")):
            with self.assertRaises(ApiFailure) as caught:
                action()
            self.assertEqual(caught.exception.status, 503)
        self.assertEqual(transport.requests, [])
        self.assertNotIn("synthetic-glm", repr(self.settings))
        self.assertNotIn("synthetic-search", json.dumps(self.runtime(transport).status()))

    def test_provider_business_codes_distinguish_busy_quota_and_permission(self):
        for code, status, retryable, expected in (
            ("1305", 429, True, "模型访问量过大"),
            ("1302", 429, True, "请求频率"),
            ("1113", 429, False, "余额或使用额度"),
            ("1308", 429, False, "余额或使用额度"),
            ("1220", 403, False, "无权访问"),
            ("1211", 400, False, "模型名称不可用"),
        ):
            with self.subTest(code=code):
                raw = json.dumps({"error": {"code": code, "message": "private-provider-body synthetic-glm"}}).encode()
                transport = Transport(HTTPError("https://provider.invalid", status, "", {}, io.BytesIO(raw)))
                with self.assertRaises(ApiFailure) as caught:
                    self.runtime(transport).chat([{"role": "user", "content": "synthetic"}])
                error = caught.exception
                self.assertEqual(error.provider_code, code)
                self.assertEqual(error.retryable, retryable)
                self.assertIn(expected, error.message)
                self.assertNotIn("private-provider-body", str(error.body("test")))
                self.assertNotIn("synthetic-glm", str(error.body("test")))
                self.assertNotIn("provider_code", error.body("test"))
                self.assertEqual(len(transport.requests), 1)

    def test_http_errors_are_sanitized_and_never_retried(self):
        for code, status in ((401, 503), (429, 429), (500, 503), (432, 429)):
            with self.subTest(code=code):
                transport = Transport(HTTPError("private-url", code, "synthetic-glm", {}, io.BytesIO(b"secret")))
                with self.assertRaises(ApiFailure) as caught:
                    self.runtime(transport).chat([])
                self.assertEqual(caught.exception.status, status)
                self.assertNotIn("synthetic-glm", caught.exception.message)
                self.assertNotIn("private-url", caught.exception.message)
                self.assertEqual(len(transport.requests), 1)

    def test_invalid_or_truncated_model_responses_fail(self):
        for result in ({}, dict(choices=[]), completion(""), dict(choices=[dict(message=dict(content="partial"), finish_reason="length")])):
            with self.subTest(result=result), self.assertRaises(ApiFailure):
                self.runtime(Transport(result)).chat([])

    def test_images_reject_remote_svg_bad_headers_and_size(self):
        self.assertEqual(validate_image(dict(data_url=PNG)), PNG)
        for value in ("https://example.com/a.png", "data:image/svg+xml;base64,PHN2Zz4=",
                      "data:image/png;base64,invalid!", "data:image/jpeg;base64,aGVsbG8=",
                      "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 2_000_000).decode()):
            with self.subTest(prefix=value[:30]), self.assertRaises(ApiFailure):
                validate_image(dict(data_url=value))

    def test_image_search_text_pipeline_citations_and_usage(self):
        transport = Transport(completion("图片里的矩阵"),
                              dict(results=[dict(url="https://example.com/learn", title="参考", content="摘要")], usage=dict(credits=1)),
                              completion("解释 [S1] [S99] [虚构](https://invented.example/a)"), completion("解释 [S1] [S99] [虚构](https://invented.example/a)"))
        result = AIService(self.runtime(transport)).reply({**REQUEST, "images": [dict(name="image.png", data_url=PNG)], "use_search": True}, REQUEST["context"])
        validate(result, "AIChatResponse")
        self.assertEqual([x[1].get("model", "search") for x in transport.requests], ["glm-4.6v", "search", "glm-4.5-air", "glm-4.5-air"])
        self.assertIn("[S1]", result["answer"])
        self.assertNotIn("[S99]", result["answer"])
        self.assertNotIn("invented.example", result["answer"])
        self.assertEqual(result["usage"], dict(input_tokens=30, output_tokens=60, model_calls=3, search_calls=1, search_credits=1))
        self.assertEqual(result["sources"][0]["citation_id"], "S1")

    def test_text_only_no_search_or_vision_cost(self):
        transport = Transport(completion("你好"), completion("你好"))
        result = AIService(self.runtime(transport)).reply(REQUEST, {})
        self.assertEqual(len(transport.requests), 2)
        self.assertIsNone(result["vision_model"])
        self.assertIsNone(result["search_depth"])
        self.assertEqual(result["usage"]["search_credits"], 0)

    def test_reply_unwraps_both_draft_and_review_without_adopting_inner_sources(self):
        draft=json.dumps({'answer':'先练输入\n\n再练连段'})
        final=json.dumps({'answer':'## 八神\n\n先练输入 [S99]','sources':[{'citation_id':'S99','url':'https://invented.invalid'}]})
        transport=Transport(completion(draft),completion(final))
        response=AIService(self.runtime(transport)).reply({**REQUEST,'message':'我想学习拳皇97八神的高阶操作'}, {'topic':'状态与数据'})
        self.assertEqual(response['answer'],'## 八神\n\n先练输入 [来源未提供]')
        self.assertEqual(response['sources'],[])
        self.assertEqual(len(transport.requests),2)
        self.assertEqual(transport.requests[1][1]['messages'][-2]['content'],'先练输入\n\n再练连段')
        self.assertIn('本轮用户问题',transport.requests[0][1]['messages'][0]['content'])

    def test_incomplete_final_envelope_fails_without_hidden_retry(self):
        transport=Transport(completion('草稿'),completion('{"answer":"未结束'))
        with self.assertRaises(ApiFailure) as caught:AIService(self.runtime(transport)).reply(REQUEST,{})
        self.assertEqual(caught.exception.reason,'invalid_output')
        self.assertNotIn('answer',caught.exception.message)
        self.assertEqual(len(transport.requests),2)

    def test_review_corrects_answer_and_both_calls_use_high_reasoning(self):
        transport = Transport(completion("len([1,2])是3"), completion("len([1,2])是2"))
        settings=replace(self.settings,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True)
        result = AIService(self.runtime(transport,settings)).reply(REQUEST, {})
        self.assertEqual(result['answer'], 'len([1,2])是2')
        self.assertEqual(result['usage']['model_calls'], 2)
        for _, body, _ in transport.requests:
            self.assertEqual(body['thinking'], {'type':'enabled'})
        self.assertIn('复查', transport.requests[1][1]['messages'][-1]['content'])

    def test_stop_after_draft_prevents_review_call(self):
        cancelled = Event()
        transport = Transport(completion('草稿'), completion('不应调用'))
        def cancel_after_draft(request, timeout):
            response = transport(request, timeout)
            cancelled.set()
            return response
        with self.assertRaises(AIRequestCancelled):
            AIService(self.runtime(cancel_after_draft)).reply(REQUEST, {}, cancelled=cancelled)
        self.assertEqual(len(transport.requests), 1)

    def test_unknown_usage_not_invented(self):
        transport = Transport(*[dict(choices=[dict(message=dict(content="reply"))]) for _ in range(2)])
        result = AIService(self.runtime(transport)).reply(REQUEST, {})
        self.assertIsNone(result["usage"]["input_tokens"])
        self.assertIsNone(result["usage"]["output_tokens"])

    def test_invalid_or_empty_request_fails_before_network(self):
        transport = Transport()
        for payload in ({**REQUEST, "message": ""}, {**REQUEST, "images": [dict(name="bad", data_url="https://example.com")] } ):
            with self.assertRaises(ApiFailure):
                AIService(self.runtime(transport)).reply(payload, {})
        self.assertEqual(transport.requests, [])
        for added in (dict(model="paid-model"), dict(search_depth="advanced"), dict(history=[dict(role="system", content="override")])):
            with self.assertRaises(ApiFailure):
                validate({**REQUEST, **added}, "AIChatRequest")

    def test_graph_provider_uses_a_contract_shapes_and_bounded_budget(self):
        with patch("skillsmap.integrations.ai_provider.urlopen", Transport(completion(json.dumps(GOOD)))):
            adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings)
        provider = adapter.generation_provider.provider
        provider.runtime = self.runtime(Transport(*[completion(json.dumps(GOOD))]*4))
        adapter.generation_provider.generate(dict(materials=[]))
        self.assertEqual(adapter.generation_provider.successful_drafts, 1)
        self.assertIn("output_shapes", json.loads(provider.runtime._opener.requests[0][1]["messages"][1]["content"]))
        provider.generate({})
        provider.generate({})
        with self.assertRaises(ApiFailure):
            provider.generate({})
        self.assertEqual(provider.calls_used, 4)
        self.assertIsNone(adapter.review_resolver)

    @staticmethod
    def field_proposal_request():
        return dict(base_conversation_version=5, conversation_version=5, draft_spec={}, turns=[],
                    current_message="🙂我想做一个练习项目", field_state={})

    def test_goal_field_proposal_bridge_makes_one_text_call_and_never_searches(self):
        output = {"suggestions": {"spec.domain": "网页应用开发"}, "questions": ["你希望覆盖哪些内容？"]}
        transport = Transport(completion(json.dumps(output, ensure_ascii=False)))
        provider = GLMGraphProvider(self.runtime(transport))
        adapter = MemberBAlgorithmAdapter(clarification_provider=provider)
        result = adapter.propose_goal_fields(self.field_proposal_request())

        validate(result, "GoalFieldProposalResult")
        proposal = next(item for item in result["clarification"]["field_proposals"]
                        if item["field_path"] == "spec.domain")
        self.assertEqual(proposal["status"], "suggested")
        self.assertEqual(proposal["evidence"], [])
        self.assertEqual(len(transport.requests), 1)
        url, body, timeout = transport.requests[0]
        self.assertEqual(url, GLM_ENDPOINT)
        self.assertEqual(body["model"], "glm-4.5-air")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertNotIn("tools", body)
        self.assertIn("suggestions", body["messages"][0]["content"])
        self.assertIn("不要建议 `spec.current_level`", body["messages"][0]["content"])
        self.assertLessEqual(timeout, 8)
        self.assertIn("🙂我想做一个练习项目", body["messages"][1]["content"])
        self.assertEqual(provider.calls_used, 1)

    def test_field_bridge_rejects_unsafe_suggestions_without_partial_application(self):
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        for output in (
            {"suggestions": {"spec.domain": "网页开发", "spec.current_level": "会Python"}},
            {"suggestions": {"spec.domain": "网页开发", "spec.boundary.excluded_topics": []}},
            {"suggestions": {"spec.domain": "网页开发"}, "approved": True},
        ):
            with self.subTest(output=output):
                transport = Transport(completion(json.dumps(output, ensure_ascii=False)))
                provider = GLMGraphProvider(self.runtime(transport))
                adapter = MemberBAlgorithmAdapter(clarification_provider=provider)
                result = adapter.propose_goal_fields(self.field_proposal_request())
                proposals = result["clarification"].get("field_proposals", [])
                self.assertFalse(any(p["field_path"] == "spec.domain" for p in proposals))
                self.assertTrue(result["clarification"]["warnings"])
                self.assertEqual(len(transport.requests), 1)

    def test_field_bridge_supplies_saved_clear_state_without_restoring_it(self):
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        transport = Transport(completion(json.dumps({"suggestions": {"spec.domain": "网页开发"}})))
        adapter = MemberBAlgorithmAdapter(clarification_provider=GLMGraphProvider(self.runtime(transport)))
        request = self.field_proposal_request()
        request["field_state"] = {"spec.domain": {"status": "cleared", "cleared_through_turn_index": 0}}
        result = adapter.propose_goal_fields(request)
        sent = json.loads(transport.requests[0][1]["messages"][1]["content"])
        self.assertEqual(sent["field_state"], request["field_state"])
        self.assertFalse(any(p["field_path"] == "spec.domain"
                             for p in result["clarification"].get("field_proposals", [])))

    def test_live_adapter_factory_routes_field_proposals_through_its_wrapper(self):
        transport = Transport(completion(json.dumps({"suggestions": {"spec.domain": "网页开发"}})))
        with patch("skillsmap.integrations.ai_provider.urlopen", transport):
            adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings)
            result = adapter.propose_goal_fields(self.field_proposal_request())
        self.assertEqual(len(transport.requests), 1)
        domain = next(p for p in result["clarification"].get("field_proposals", [])
                      if p["field_path"] == "spec.domain")
        self.assertEqual(domain["status"], "suggested")
        self.assertEqual(domain["evidence"], [])

    def test_goal_field_timeout_preserves_rule_output_and_invalid_json_falls_back(self):
        for transport in (Transport(TimeoutError("private upstream")),
                          Transport(completion("not-json"))):
            with self.subTest(transport=transport):
                provider = GLMGraphProvider(self.runtime(transport))
                adapter = MemberBAlgorithmAdapter(clarification_provider=provider)
                request = self.field_proposal_request()
                request["current_message"] = "🙂目标：报名表"
                result = adapter.propose_goal_fields(request)
                validate(result, "GoalFieldProposalResult")
                proposals = result["clarification"].get("field_proposals", [])
                title = next(item for item in proposals if item["field_path"] == "spec.title")
                self.assertEqual((title["status"], title["value"]), ("explicit", "报名表"))
                self.assertEqual(len(transport.requests), 1)
                self.assertTrue(any("provider" in warning for warning in result["clarification"]["warnings"]))

    def test_no_search_for_manual_and_rollback(self):
        provider = GLMGraphProvider(self.runtime(Transport()))
        for kind in ("manual", "rollback"):
            self.assertEqual(provider.materials(dict(kind=kind)), [])

    def test_live_graph_mode_reaches_b_candidate_but_cannot_self_review(self):
        transport = Transport(dict(results=[]), completion(json.dumps(GOOD)),completion(json.dumps(GOOD)))
        adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings)
        adapter.generation_provider.provider.runtime = self.runtime(transport)
        adapter.materials_resolver = adapter.generation_provider.provider.materials
        spec = dict(title="合成目标", domain="数学", purpose="理解矩阵", current_level="入门",
                    explanation_preference="直觉", boundary=dict(included_topics=["矩阵"], excluded_topics=[],
                    target_depth="basic", notes=""))
        value = dict(goal=dict(goal_id="synthetic-goal", goal_version=1, graph_version=0,
                              spec=spec, status="confirmed", confirmed_at="2026-10-05T00:00:00Z"),
                     graph=None, kind="initial", node_id=None, instruction="生成候选")
        original = copy.deepcopy(value)
        candidate = adapter.propose(value)
        validate(candidate, "PatchCandidate")
        self.assertEqual(value, original)
        self.assertEqual(adapter.generation_provider.successful_drafts, 1)
        self.assertEqual(candidate["validation"]["structural"], "passed")
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_provider_failure_is_explicit_and_not_counted_as_a_valid_draft(self):
        transport = Transport(HTTPError("private-url", 429, "synthetic-glm", {}, io.BytesIO()))
        adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings)
        provider = adapter.generation_provider.provider
        provider.runtime = self.runtime(transport)
        with self.assertRaises(ApiFailure):
            adapter.generation_provider.generate(dict(materials=[]))
        self.assertEqual(adapter.generation_provider.successful_drafts, 0)
        self.assertEqual(provider.last_error["status"], 429)
        self.assertNotIn("synthetic-glm", json.dumps(provider.last_error))

    def test_source_url_policy(self):
        self.assertTrue(_safe_url("https://docs.example.com/page"))
        for value in (None, "javascript:alert(1)", "http://localhost/a", "http://10.0.0.1", "https://user:secret@example.com", "https://[::1]"):
            self.assertFalse(_safe_url(value))

    def test_busy_round_does_not_search_or_reserve_credits(self):
        transport = Transport()
        runtime = self.runtime(transport)
        with runtime.operation(), ThreadPoolExecutor(1) as pool:
            future = pool.submit(AIService(runtime).reply, {**REQUEST, "use_search": True}, {})
            with self.assertRaises(ApiFailure) as error:
                future.result(3)
        self.assertEqual(error.exception.status, 429)
        self.assertTrue(error.exception.retryable)
        self.assertEqual(transport.requests, [])
        self.assertFalse(Path(self.settings.ai_budget_path).exists())

    def test_search_holds_round_permit_until_final_text_returns(self):
        started, release = Event(), Event()
        transport = Transport(dict(results=[]), completion("回答"), completion("回答"))
        def blocked(request, timeout):
            if request.full_url.endswith("/search"):
                started.set()
                if not release.wait(3): raise TimeoutError()
            return transport(request, timeout)
        runtime = self.runtime(blocked)
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(AIService(runtime).reply, {**REQUEST, "use_search": True}, {})
            try:
                self.assertTrue(started.wait(3))
                rejected = pool.submit(runtime.chat, [dict(role="user", content="另一个请求")])
                with self.assertRaises(ApiFailure) as error:
                    rejected.result(3)
                self.assertEqual(error.exception.status, 429)
            finally:
                release.set()
            self.assertEqual(first.result(3)["usage"]["model_calls"], 2)
        self.assertEqual(len(transport.requests), 3)

    def test_nested_round_cannot_increase_budget_and_does_not_charge_blocked_search(self):
        transport = Transport(completion("第一次"), completion("新一轮"))
        runtime = self.runtime(transport)
        with runtime.operation(model_calls=1, search_calls=0):
            runtime.chat([])
            with runtime.operation(model_calls=9, search_calls=9):
                for call in (lambda: runtime.chat([]), lambda: runtime.search("资料")):
                    with self.assertRaises(ApiFailure): call()
        self.assertFalse(Path(self.settings.ai_budget_path).exists())
        self.assertEqual(runtime.chat([])[0], "新一轮")
        self.assertEqual(len(transport.requests), 2)

    def test_cancelled_before_round_never_calls_or_charges(self):
        cancelled = Event()
        cancelled.set()
        transport = Transport()
        with self.assertRaises(AIRequestCancelled):
            AIService(self.runtime(transport)).reply({**REQUEST, "use_search": True}, {}, cancelled=cancelled)
        self.assertEqual(transport.requests, [])
        self.assertFalse(Path(self.settings.ai_budget_path).exists())

    def test_exception_releases_permit_and_new_round_has_fresh_budget(self):
        transport = Transport(TimeoutError(), completion("恢复"), completion("恢复"))
        runtime = self.runtime(transport)
        with self.assertRaises(ApiFailure):
            AIService(runtime).reply(REQUEST, {})
        self.assertEqual(AIService(runtime).reply(REQUEST, {})["answer"], "恢复")

    def test_live_graph_busy_before_materials_does_not_charge_search(self):
        adapter = create_adapter("member_b_live", enable_mock=False, settings=self.settings)
        provider = adapter.generation_provider.provider
        transport = Transport()
        provider.runtime = self.runtime(transport)
        with provider.runtime.operation(), ThreadPoolExecutor(1) as pool:
            with self.assertRaises(ApiFailure) as error:
                pool.submit(adapter.propose, dict(kind="initial")).result(3)
        self.assertEqual(error.exception.status, 429)
        self.assertFalse(Path(self.settings.ai_budget_path).exists())
        self.assertEqual(transport.requests, [])

    def test_missing_text_key_fails_before_graph_search(self):
        transport = Transport()
        provider = GLMGraphProvider(self.runtime(transport, replace(self.settings, glm_api_key="")))
        with self.assertRaises(ApiFailure):
            provider.materials(dict(kind="initial"))
        self.assertEqual(transport.requests, [])
        self.assertFalse(Path(self.settings.ai_budget_path).exists())


class AIHTTPTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        legacy=patch('skillsmap.integrations.ai_provider.GLMGraphProvider.incremental_output',False)
        legacy.start();self.addCleanup(legacy.stop)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        settings = Settings("sqlite:///" + (Path(self.directory.name) / "http.sqlite").as_posix(), run_worker=False,
                            ai_enabled=True, glm_api_key="synthetic-glm", tavily_api_key="synthetic-search",
                            ai_budget_path=str(Path(self.directory.name) / "budget.sqlite"))
        self.app = create_app(settings)
        Base.metadata.create_all(self.app.state.db.engine)  # Disposable test database only.
        self.transport = Transport(completion("合成测试回复"), completion("合成测试回复"))
        self.app.state.ai = AIService(AIRuntime(settings, opener=self.transport))
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.csrf = self.client.get("/api/v1/auth/session").json()["csrf_token"]

    def send(self, body=None, headers=None):
        return self.client.post("/api/v1/ai/chat", json=body or REQUEST,
                                headers=headers or {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": self.csrf})

    def login(self):
        response = self.client.post("/api/v1/auth/register", json=dict(username="synthetic_user", password="synthetic-password-2026"),
                                    headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]
        return response.json()["user"]["user_id"]

    def test_stream_negotiation_retains_csrf_and_one_inference_operation(self):
        denied=self.send(headers={'Accept':'text/event-stream','Origin':'http://127.0.0.1:5173'})
        self.assertEqual(denied.status_code,403)
        self.assertEqual(self.transport.requests,[])
        self.transport.responses=[completion(json.dumps({'answer':'草稿\n第二行'})),completion(json.dumps({'answer':'## 完整回答\n\n第一步'}))]
        result=self.send(headers={'Accept':'text/event-stream','Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.csrf})
        self.assertEqual(result.status_code,200)
        self.assertIn('text/event-stream',result.headers['content-type'])
        self.assertEqual(result.headers['x-accel-buffering'],'no')
        final=next(s for s in result.text.split('\n\n') if s.startswith('event: result'))
        value=json.loads(final.split('data: ',1)[1]);validate(value,'AIChatResponse')
        self.assertEqual(value['answer'],'## 完整回答\n\n第一步')
        self.assertEqual(len(self.transport.requests),2)

    def test_stream_errors_do_not_return_a_broken_answer_or_replay(self):
        self.transport.responses=[completion('草稿'),completion('{"answer":"incomplete-private')]
        result=self.send(headers={'Accept':'text/event-stream','Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.csrf})
        self.assertIn('event: error',result.text)
        self.assertNotIn('event: result',result.text)
        self.assertNotIn('incomplete-private',result.text)
        self.assertEqual(len(self.transport.requests),2)

    def test_guest_reply_requires_origin_and_csrf_and_never_writes_mastery(self):
        for headers in ({"Origin": "http://127.0.0.1:5173"}, {"X-CSRF-Token": self.csrf}, {"Origin": "https://other.example", "X-CSRF-Token": self.csrf}):
            self.assertEqual(self.send(headers=headers).status_code, 403)
        self.assertEqual(self.transport.requests, [])
        response = self.send()
        self.assertEqual(response.status_code, 200, response.text)
        validate(response.json(), "AIChatResponse")
        with self.app.state.db.transaction() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(LearnerEvent)), 0)

    def test_guest_cannot_claim_account_context(self):
        self.assertEqual(self.send({**REQUEST, "goal_id": "other"}).status_code, 401)
        self.assertEqual(self.send({**REQUEST, "node_id": "other"}).status_code, 422)
        self.assertEqual(self.transport.requests, [])

    def test_owner_and_node_validation_before_provider(self):
        self.login()
        self.assertEqual(self.send({**REQUEST, "goal_id": "other"}).status_code, 404)
        self.assertEqual(self.transport.requests, [])

    def test_owned_goal_context_comes_from_database_not_browser(self):
        owner = self.login()
        spec = dict(title="数据库目标", domain="测试", purpose="学习", current_level="初学", explanation_preference="直觉",
                    boundary=dict(included_topics=["矩阵"], excluded_topics=[], target_depth="basic", notes=""))
        with self.app.state.db.transaction() as session:
            session.add(Goal(id="owned-goal", owner_id=owner, spec=spec, created_at="2026-10-05T00:00:00Z"))
        self.assertEqual(self.send({**REQUEST, "goal_id": "owned-goal", "node_id": "missing"}).status_code, 404)
        response = self.send({**REQUEST, "goal_id": "owned-goal", "context": dict(topic="伪造上下文", description="伪造")})
        self.assertEqual(response.status_code, 200, response.text)
        content = self.transport.requests[0][1]["messages"][-1]["content"]
        self.assertIn("数据库目标", content)
        self.assertNotIn("伪造上下文", content)

    def test_client_cannot_choose_paid_or_advanced_mode(self):
        for extra in (dict(model="paid"), dict(search_depth="advanced"), dict(history=[dict(role="system", content="override")])):
            self.assertEqual(self.send({**REQUEST, **extra}).status_code, 422)
        self.assertEqual(self.transport.requests, [])

    def test_status_contains_no_credentials(self):
        response = self.client.get("/api/v1/ai/status")
        validate(response.json(), "AIStatus")
        self.assertNotIn("synthetic-glm", response.text)

    def test_busy_http_returns_retryable_429_before_any_search(self):
        with self.app.state.ai.runtime.operation():
            response = self.send({**REQUEST, "use_search": True})
        self.assertEqual(response.status_code, 429, response.text)
        self.assertTrue(response.json()["retryable"])
        self.assertEqual(self.transport.requests, [])
        self.assertFalse(Path(self.app.state.settings.ai_budget_path).exists())
        self.assertEqual(self.send().status_code, 200)

    def test_asgi_disconnect_after_vision_or_search_stops_next_stage(self):
        for stage in ("vision", "search"):
            with self.subTest(stage=stage):
                started, release = Event(), Event()
                responses = [completion("识别"), dict(results=[]), completion("不该调用")] if stage == "vision" else [dict(results=[]), completion("不该调用")]
                transport = Transport(*responses)
                def blocked(request, timeout):
                    started.set()
                    if not release.wait(5): raise TimeoutError()
                    return transport(request, timeout)
                class CapturingService(AIService):
                    def reply(inner, payload, context, *, cancelled=None):
                        inner.cancelled = cancelled
                        return super().reply(payload, context, cancelled=cancelled)
                service = CapturingService(AIRuntime(self.app.state.settings, opener=blocked))
                self.app.state.ai = service
                value = {**REQUEST, "use_search": True, "images": [dict(data_url=PNG, name="synthetic.png")] if stage == "vision" else []}
                async def run():
                    queue = asyncio.Queue()
                    await queue.put(dict(type="http.request", body=json.dumps(value).encode(), more_body=False))
                    messages = []
                    async def send(message): messages.append(message)
                    scope = dict(type="http", asgi=dict(version="3.0"), http_version="1.1", method="POST", scheme="http",
                        path="/api/v1/ai/chat", raw_path=b"/api/v1/ai/chat", query_string=b"", root_path="",
                        server=("127.0.0.1",8000),client=("synthetic",50000),
                        headers=[(b"content-type",b"application/json"),(b"origin",b"http://127.0.0.1:5173"),
                            (b"x-csrf-token",self.csrf.encode()),(b"cookie","; ".join(f"{k}={v}" for k,v in self.client.cookies.items()).encode())])
                    task = asyncio.create_task(self.app(scope, queue.get, send))
                    try:
                        self.assertTrue(await asyncio.to_thread(started.wait, 3))
                        await queue.put(dict(type="http.disconnect"))
                        self.assertTrue(await asyncio.to_thread(service.cancelled.wait, 3), "Backend must consume disconnect while call is in flight")
                    finally:
                        release.set()
                        await asyncio.wait_for(task, 5)
                asyncio.run(run())
                self.assertEqual(len(transport.requests), 1, transport.requests)
                sent = transport.requests[0][1]
                if stage == "vision":
                    self.assertEqual(sent["model"], "glm-4.6v")
                    self.assertFalse(Path(self.app.state.settings.ai_budget_path).exists())
                else:
                    self.assertEqual(sent["search_depth"], "basic")
                    with closing(sqlite3.connect(self.app.state.settings.ai_budget_path)) as db:
                        self.assertEqual(db.execute("SELECT SUM(attempts) FROM search_usage").fetchone()[0], 1)
        # Cancellation must not poison the global permit, later requests, or learning data.
        self.app.state.ai = AIService(AIRuntime(self.app.state.settings, opener=Transport(completion("恢复"), completion("恢复"))))
        self.assertEqual(self.send().status_code, 200)
        with self.app.state.db.transaction() as s:
            self.assertEqual(s.scalar(select(func.count()).select_from(LearnerEvent)), 0)


if __name__ == "__main__":
    unittest.main()
