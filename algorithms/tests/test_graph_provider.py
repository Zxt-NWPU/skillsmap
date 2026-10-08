import io
import json
import unittest
from urllib.error import HTTPError

from skillsmap_algorithms.graph_generation.provider import (
    ModelCallBudgetExceeded,
    ModelOutputError,
    ModelProviderConfig,
    ModelProviderError,
    ModelTransportError,
    OpenAICompatibleJSONProvider,
    provider_environment_status,
    provider_from_environment,
)


class FakeResponse(io.BytesIO):
    def __init__(self, payload, status=200):
        super().__init__(payload)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


def chat_response(content, status=200):
    body = json.dumps({
        "choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]
    }).encode("utf-8")
    return FakeResponse(body, status=status)


def config(**overrides):
    values = {
        "endpoint": "https://model.example/v1/chat/completions",
        "model": "test-model",
        "api_key": "test-secret-key",
        "timeout_seconds": 3,
        "max_retries": 0,
        "call_budget": 2,
    }
    values.update(overrides)
    return ModelProviderConfig(**values)


class GraphProviderProtocolTests(unittest.TestCase):
    def test_field_timeout_and_throttling_do_not_inherit_graph_retries(self):
        for failure in (TimeoutError("private endpoint"), HTTPError("private-url", 429, "busy", {}, io.BytesIO(b"private"))):
            seen = []
            def opener(request, timeout):
                seen.append(timeout)
                raise failure
            provider = OpenAICompatibleJSONProvider(
                config(timeout_seconds=30, max_retries=2, call_budget=3), opener=opener
            )
            with self.subTest(failure=type(failure).__name__), self.assertRaises(ModelProviderError):
                provider.propose_fields({"current_message": "学习摄影"})
            self.assertEqual(seen, [8.0])
            self.assertEqual(provider.calls_used, 1)

    def test_optional_task_schema_preserves_json_mode_for_other_tasks(self):
        bodies = []
        schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}
        def opener(request, timeout):
            bodies.append(json.loads(request.data.decode("utf-8")))
            return chat_response({"ok": True})
        provider = OpenAICompatibleJSONProvider(config(), opener=opener, response_schemas={"generate": schema})
        schema["required"].clear()
        provider.generate({"goal": {"spec": {"title": "Synthetic"}}})
        provider.clarify({"message": "Synthetic"})
        self.assertEqual(bodies[0]["response_format"]["type"], "json_schema")
        self.assertEqual(bodies[0]["response_format"]["json_schema"]["schema"]["required"], ["ok"])
        self.assertTrue(bodies[0]["response_format"]["json_schema"]["strict"])
        self.assertEqual(bodies[1]["response_format"], {"type": "json_object"})
        self.assertIn("schema-v1", provider.method_version)

    def test_provider_environment_is_opt_in_and_reports_names_only(self):
        status = provider_environment_status({})
        self.assertFalse(status["enabled"])
        self.assertEqual(status["live_call_status"], "not_run")
        self.assertEqual(
            set(status["missing_environment_variables"]),
            {
                "SKILLSMAP_MODEL_ENABLED", "SKILLSMAP_MODEL_ENDPOINT",
                "SKILLSMAP_MODEL_NAME", "SKILLSMAP_MODEL_API_KEY",
            },
        )
        self.assertIsNone(provider_from_environment({}))

        with self.assertRaises(ModelProviderError) as raised:
            provider_from_environment({"SKILLSMAP_MODEL_ENABLED": "1"})
        self.assertIn("SKILLSMAP_MODEL_ENDPOINT", str(raised.exception))
        self.assertNotIn("test-secret-key", str(raised.exception))

    def test_configured_environment_requires_explicit_enable_and_bounded_settings(self):
        env = {
            "SKILLSMAP_MODEL_ENABLED": "true",
            "SKILLSMAP_MODEL_ENDPOINT": "https://model.example/v1/chat/completions",
            "SKILLSMAP_MODEL_NAME": "model-x",
            "SKILLSMAP_MODEL_API_KEY": "never-log-this",
            "SKILLSMAP_MODEL_MAX_RETRIES": "2",
            "SKILLSMAP_MODEL_CALL_BUDGET": "4",
        }
        provider = provider_from_environment(env, opener=lambda *_args, **_kwargs: chat_response({"ok": True}))
        self.assertIsInstance(provider, OpenAICompatibleJSONProvider)
        self.assertEqual(provider.config.max_retries, 2)
        self.assertEqual(provider.config.call_budget, 4)
        self.assertNotIn("never-log-this", provider.method_version)
        self.assertNotIn("never-log-this", repr(provider.config))
        self.assertNotIn("model.example", repr(provider.config))

        with self.assertRaises(ModelProviderError):
            provider_from_environment({**env, "SKILLSMAP_MODEL_TIMEOUT_SECONDS": "999"})

    def test_json_mode_protocol_uses_endpoint_model_and_secret_header_only(self):
        seen = {}

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["headers"] = dict(request.header_items())
            seen["body"] = json.loads(request.data.decode("utf-8"))
            seen["timeout"] = timeout
            return chat_response({"nodes": [], "edges": [], "sources": []})

        provider = OpenAICompatibleJSONProvider(config(), opener=opener)
        output = provider.generate({
            "goal": {"spec": {"title": "Build a report", "api_key": "drop-this"}},
            "message": "token=inline-secret sk-abcdefghijklmnopqrstuvwxyz",
        })
        self.assertEqual(output["nodes"], [])
        self.assertEqual(seen["body"]["model"], "test-model")
        self.assertEqual(seen["body"]["response_format"], {"type": "json_object"})
        self.assertEqual(seen["timeout"], 3)
        self.assertEqual(seen["headers"]["Authorization"], "Bearer test-secret-key")
        encoded = json.dumps(seen["body"])
        self.assertNotIn("drop-this", encoded)
        self.assertNotIn("inline-secret", encoded)
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", encoded)
        self.assertIn("[REDACTED]", encoded)
        self.assertEqual(provider.calls_used, 1)

    def test_goal_generation_and_revision_use_versioned_prompts(self):
        tasks = []

        def opener(request, timeout):
            body = json.loads(request.data.decode("utf-8"))
            tasks.append((body["messages"][0]["content"], body["messages"][1]["content"]))
            return chat_response({"questions": [], "draft_spec": None, "field_evidence": {}, "warnings": []})

        provider = OpenAICompatibleJSONProvider(config(call_budget=3), opener=opener)
        provider.clarify({"message": "learn data analysis"})
        provider.generate({"goal": {}})
        provider.propose({"goal": {}, "current_graph": None})
        self.assertEqual(len(tasks), 3)
        self.assertEqual(set(provider.prompt_versions), {"clarify", "fields", "generate", "propose"})
        self.assertTrue(all(len(version) == 16 for version in provider.prompt_versions.values()))
        self.assertEqual(provider.calls_used, 3)
        with self.assertRaises(ModelCallBudgetExceeded):
            provider.clarify({"message": "one more call"})

    def test_goal_field_proposals_use_dedicated_prompt_and_one_transport_call(self):
        bodies = []

        def opener(request, timeout):
            bodies.append(json.loads(request.data.decode("utf-8")))
            return chat_response({
                "suggestions": {"spec.domain": "校园社团管理"},
                "questions": ["这个目标希望覆盖哪些社团活动？"],
            })

        provider = OpenAICompatibleJSONProvider(config(), opener=opener)
        result = provider.propose_fields({
            "base_conversation_version": 2,
            "draft_spec": {"title": "活动报名"},
            "turns": [{"message": "我想做社团活动报名"}],
            "current_message": "要让成员提交信息",
            "field_state": {"spec.title": {"status": "explicit"}},
        })

        self.assertEqual(result, {
            "suggestions": {"spec.domain": "校园社团管理"},
            "questions": ["这个目标希望覆盖哪些社团活动？"],
        })
        self.assertEqual(len(bodies), 1)
        self.assertEqual(provider.calls_used, 1)
        self.assertEqual(bodies[0]["model"], "test-model")
        self.assertIn("多轮目标字段提案", bodies[0]["messages"][0]["content"])
        self.assertNotIn("search", bodies[0]["messages"][0]["content"].casefold())
        self.assertNotIn("search", bodies[0]["messages"][1]["content"].casefold())

    def test_goal_field_provider_rejects_unknown_fields_and_user_ability_claims(self):
        cases = (
            {"suggestions": {"spec.unknown": "unexpected"}},
            {"suggestions": {"spec.current_level": "会 Python"}},
            {"suggestions": {"spec.boundary.excluded_topics": []}},
        )
        for output in cases:
            with self.subTest(output=output):
                provider = OpenAICompatibleJSONProvider(
                    config(), opener=lambda _request, timeout, value=output: chat_response(value)
                )
                with self.assertRaises(ModelOutputError):
                    provider.propose_fields({"current_message": "我在补充目标"})

    def test_invalid_json_is_rejected_without_retry(self):
        response = FakeResponse(json.dumps({
            "choices": [{"message": {"content": "{not json"}}]
        }).encode("utf-8"))
        provider = OpenAICompatibleJSONProvider(config(), opener=lambda *_a, **_k: response)
        with self.assertRaises(ModelOutputError):
            provider.generate({"goal": {}})
        self.assertEqual(provider.calls_used, 1)

    def test_timeout_uses_only_configured_retry_budget_and_hides_url_or_key(self):
        attempts = []

        def opener(_request, timeout):
            attempts.append(timeout)
            raise TimeoutError("https://private-token-url?key=test-secret-key")

        provider = OpenAICompatibleJSONProvider(
            config(max_retries=2, call_budget=2), opener=opener
        )
        with self.assertRaises(ModelCallBudgetExceeded) as raised:
            provider.propose({"instruction": "local change"})
        self.assertEqual(attempts, [3, 3])
        self.assertEqual(provider.calls_used, 2)
        self.assertNotIn("test-secret-key", str(raised.exception))
        self.assertNotIn("private-token-url", str(raised.exception))

    def test_transport_failure_retries_only_within_retry_limit(self):
        attempts = []

        def opener(_request, timeout):
            attempts.append(1)
            raise TimeoutError()

        provider = OpenAICompatibleJSONProvider(
            config(max_retries=1, call_budget=3), opener=opener
        )
        with self.assertRaises(ModelTransportError):
            provider.generate({"goal": {}})
        self.assertEqual(len(attempts), 2)
        self.assertEqual(provider.calls_used, 2)

    def test_content_must_be_a_json_object(self):
        response = FakeResponse(json.dumps({
            "choices": [{"message": {"content": "[]"}}]
        }).encode("utf-8"))
        provider = OpenAICompatibleJSONProvider(config(), opener=lambda *_a, **_k: response)
        with self.assertRaises(ModelOutputError):
            provider.propose({})


if __name__ == "__main__":
    unittest.main()
