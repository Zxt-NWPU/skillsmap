"""Synthetic proxy/routing tests. Never use a real desktop account or network."""
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.testclient import TestClient

from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime, WORKBUDDY_MODEL

# Importing the ASGI entrypoint creates its default app. Pin the import-time
# Settings source so this offline test never reads deploy/local/.env.
with patch("skillsmap.core.config.local_environment", return_value={"SKILLSMAP_ENABLE_MOCK": "true"}):
    from skillsmap.integrations.workbuddy_proxy import collect_sse, create_proxy, upstream_chat


class WorkBuddyIntegrationTests(unittest.TestCase):
    def settings(self, directory):
        return Settings("sqlite://", ai_enabled=True, ai_provider="workbuddy", workbuddy_api_key="synthetic-local-key",
                        ai_lock_path=str(Path(directory) / "lock"))

    def test_runtime_routes_text_vision_and_json_to_loopback_only(self):
        with tempfile.TemporaryDirectory() as folder:
            requests = []
            def transport(request, timeout):
                requests.append((request.full_url, json.loads(request.data), request.headers.get("Authorization")))
                response = io.BytesIO(json.dumps({"choices":[{"message":{"content":"synthetic"},"finish_reason":"stop"}],"usage":{}}).encode())
                response.status = 200
                return response
            runtime = AIRuntime(self.settings(folder), opener=transport)
            validate(runtime.status(), "AIStatus")
            for vision in (False, True):
                _, usage = runtime.chat([{"role":"user","content":"synthetic"}], vision=vision, json_mode=True)
                self.assertIsNone(usage["input_tokens"])
            self.assertEqual(len(requests), 2)
            for endpoint, body, authorization in requests:
                self.assertEqual(endpoint, "http://127.0.0.1:8787/v1/chat/completions")
                self.assertEqual(body["model"], WORKBUDDY_MODEL)
                self.assertEqual(body["response_format"], {"type":"json_object"})
                self.assertEqual(body["reasoning_effort"], "none")
                self.assertNotIn("thinking", body)
                self.assertEqual(authorization, "Bearer synthetic-local-key")

    def test_proxy_rejects_missing_local_key_before_upstream_or_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            app = create_proxy(self.settings(folder))
            with TestClient(app) as client, patch("skillsmap.integrations.workbuddy_proxy.upstream_chat", side_effect=AssertionError("no upstream")):
                self.assertEqual(client.post("/v1/chat/completions", json={}).status_code, 401)

    def test_unexecuted_tool_request_cannot_be_presented_as_a_final_answer(self):
        with tempfile.TemporaryDirectory() as folder:
            def transport(request, timeout):
                value = {"choices":[{"message":{"content":"I will search", "tool_calls":[{"id":"t1"}]}, "finish_reason":"tool_calls"}]}
                response = io.BytesIO(json.dumps(value).encode())
                response.status = 200
                return response
            runtime = AIRuntime(self.settings(folder), opener=transport)
            with self.assertRaises(ApiFailure) as caught:
                runtime.chat([{"role":"user","content":"synthetic"}])
            self.assertEqual(caught.exception.reason, "invalid_output")

    def test_sse_keeps_reasoning_separate_and_preserves_actual_tool_calls(self):
        chunks = [
            {"choices":[{"delta":{"reasoning_content":"private provider reasoning"}}]},
            {"choices":[{"delta":{"content":"actual answer"}}]},
            {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"t1","type":"function","function":{"name":"web_search","arguments":"{\"query\":"}}]}}]},
            {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\"synthetic\"}"}}]},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":5,"completion_tokens":7}},
        ]
        wire = "\n".join("data: " + json.dumps(x) for x in chunks) + "\ndata: [DONE]\n"
        result = collect_sse(io.BytesIO(wire.encode()))
        message = result["choices"][0]["message"]
        self.assertEqual(message["content"], "actual answer")
        self.assertEqual(message["reasoning_content"], "private provider reasoning")
        self.assertEqual(json.loads(message["tool_calls"][0]["function"]["arguments"]), {"query":"synthetic"})
        self.assertEqual(result["usage"], {"prompt_tokens":5,"completion_tokens":7})

    def test_reasoning_only_or_truncated_stream_is_not_an_answer(self):
        for wire in ['data: {"choices":[{"delta":{"reasoning_content":"thinking"}}]}\ndata: [DONE]\n',
                     'data: {"choices":[{"delta":{"content":"unfinished"}}]}\n']:
            with self.assertRaises(HTTPException):
                collect_sse(io.BytesIO(wire.encode()))

    def test_proxy_does_not_retry_or_copy_desktop_token_to_response(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = self.settings(folder)
            login = {"auth":{"accessToken":"SYNTHETIC_PRIVATE_TOKEN"},"account":{"uid":"synthetic"}}
            connections = []
            class Connection:
                def __init__(self, *args, **kwargs):
                    connections.append(self)
                def request(self, *args, **kwargs): pass
                def getresponse(self):
                    return type("Response", (), {"status":429})()
                def close(self): pass
            with patch("skillsmap.integrations.workbuddy_proxy.load_login", return_value=login), patch("skillsmap.integrations.workbuddy_proxy.time.sleep"):
                with self.assertRaises(HTTPException) as caught:
                    upstream_chat({"model":WORKBUDDY_MODEL,"messages":[{"role":"user","content":"test"}]},settings,connection_factory=Connection)
            self.assertEqual(len(connections),1)
            self.assertEqual(caught.exception.status_code,429)
            self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", str(caught.exception.detail))

    def test_configuration_rejects_external_proxy_and_credentials_in_url(self):
        for url in ["https://external.example/v1", "http://127.0.0.1@external.example/v1", "http://user:secret@127.0.0.1/v1"]:
            with self.assertRaises(ValueError):
                Settings("sqlite://", workbuddy_base_url=url)
