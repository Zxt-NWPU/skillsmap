"""Synthetic ordinary-search wire tests: no network or desktop credentials."""
import http.client
import io
import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from skillsmap.core.config import Settings
from skillsmap.integrations import workbuddy_proxy as proxy


class WorkBuddySearchProxyTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings("sqlite://", workbuddy_api_key="synthetic-local-key")
        self.login = {"auth": {"accessToken": "SYNTHETIC_PRIVATE_TOKEN"}, "account": {"uid": "synthetic-user"}}

    def response(self, value):
        wire = json.dumps(value).encode() if not isinstance(value, bytes) else value
        response = io.BytesIO(wire)
        response.status = 200
        return response

    def run_upstream(self, *, response=None, status=200, error=None, body=None):
        recorded = []
        result_response = response or self.response({"provider": "synthetic", "results": []})
        result_response.status = status

        class Connection:
            def __init__(instance, *args, **kwargs):
                recorded.append({"host": args[0], "timeout": kwargs["timeout"], "closed": False})

            def request(instance, method, path, *, body, headers):
                recorded[-1].update(method=method, path=path, body=json.loads(body), headers=headers)

            def getresponse(instance):
                if error:
                    raise error
                return result_response

            def close(instance):
                recorded[-1]["closed"] = True

        with patch.object(proxy, "load_login", return_value=self.login), patch.object(proxy.time, "sleep"):
            try:
                result = proxy.upstream_search(body or {"query": "Python official documentation", "max_results": 5}, self.settings, connection_factory=Connection)
                return result, recorded
            except HTTPException as failure:
                failure.recorded = recorded
                raise

    def test_search_authentication_precedes_login_and_network(self):
        with TestClient(proxy.create_proxy(self.settings)) as client, patch.object(proxy, "load_login", side_effect=AssertionError("must not read login")), patch.object(proxy, "upstream_search", side_effect=AssertionError("must not call upstream")):
            for headers in ({}, {"Authorization": "Bearer incorrect"}):
                self.assertEqual(client.post("/v1/search", json={"query": "test"}, headers=headers).status_code, 401)

    def test_authorized_endpoint_runs_search_and_keeps_results_shape(self):
        expected = {"provider": "synthetic", "results": [{"title": "Python", "url": "https://docs.python.org/3/", "snippet": "Official docs"}], "total_results": 1, "response_time_ms": 10}
        with TestClient(proxy.create_proxy(self.settings)) as client, patch.object(proxy, "upstream_search", return_value=expected) as upstream:
            response = client.post("/v1/search", json={"query": "Python", "max_results": 5}, headers={"Authorization": "Bearer synthetic-local-key"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)
        self.assertEqual(upstream.call_count, 1)

    def test_endpoint_rejects_invalid_type_json_and_oversized_input_before_upstream(self):
        headers = {"Authorization": "Bearer synthetic-local-key", "Content-Type": "application/json"}
        with TestClient(proxy.create_proxy(self.settings)) as client, patch.object(proxy, "upstream_search", side_effect=AssertionError("no upstream")):
            for wire, status in ((b"invalid", 422), (b"[]", 422), (b" " * 16385, 413)):
                self.assertEqual(client.post("/v1/search", content=wire, headers=headers).status_code, status)
            headers["Content-Type"] = "text/plain"
            self.assertEqual(client.post("/v1/search", content="test", headers=headers).status_code, 415)

    def test_fixed_ordinary_endpoint_desktop_identity_single_request_and_whitelist(self):
        body = {"query": " Python docs ", "max_results": 5, "allowed_domains": ["docs.python.org"], "freshness": "m2", "type": "agentic", "model": "other", "authorization": "untrusted", "conversationId": "untrusted"}
        result, recorded = self.run_upstream(body=body)
        self.assertEqual(result["results"], [])
        self.assertEqual(len(recorded), 1)
        request = recorded[0]
        self.assertEqual((request["host"], request["path"], request["method"], request["timeout"]), ("copilot.tencent.com", "/agenttool/v1/search", "POST", 20))
        self.assertEqual(request["body"], {"query": "Python docs", "type": "text2text", "max_results": 5, "allowed_domains": ["docs.python.org"], "freshness": "m2"})
        self.assertEqual(request["headers"]["Authorization"], "Bearer SYNTHETIC_PRIVATE_TOKEN")
        self.assertEqual(request["headers"]["X-IDE-Type"], "WorkBuddy")
        self.assertEqual(request["headers"]["X-Agent-Intent"], "craft")
        self.assertNotIn("X-Model-ID", request["headers"])
        self.assertTrue(request["closed"])
        self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", json.dumps(result))

    def test_search_has_no_persistent_conversation_identifier(self):
        first = proxy.search_headers(self.login)
        second = proxy.search_headers(self.login)
        for field in ("X-Conversation-ID", "X-Conversation-Request-ID", "X-Conversation-Message-ID", "X-Request-ID"):
            self.assertNotEqual(first[field], second[field])

    def test_invalid_search_parameters_do_not_read_login(self):
        inputs = [{"query": q} for q in (None, [], "a", "  ", "a" * 2001, "line\nbreak", "text\x00")]
        inputs += [{"query": "valid", "max_results": value} for value in (True, 0, 6, "5")]
        inputs += [{"query": "valid", "allowed_domains": ["https://example.com"]}, {"query": "valid", "freshness": "m13"}]
        with patch.object(proxy, "load_login", side_effect=AssertionError("no login")):
            for body in inputs:
                with self.subTest(body=body), self.assertRaises(HTTPException) as caught:
                    proxy.upstream_search(body, self.settings)
                self.assertEqual(caught.exception.status_code, 422)

    def test_http_authorization_quota_and_rate_errors_survive_without_body_or_retry(self):
        for status, reason in ((401, "auth"), (403, "model_permission"), (402, "quota"), (429, "busy"), (500, "network"), (302, "network")):
            with self.subTest(status=status), self.assertRaises(HTTPException) as caught:
                self.run_upstream(status=status, response=self.response({"msg": "SYNTHETIC_PRIVATE_TOKEN"}))
            self.assertEqual(caught.exception.status_code, status if status in (401, 403, 402, 429) else 502)
            self.assertEqual(caught.exception.detail["reason"], reason)
            self.assertEqual(len(caught.exception.recorded), 1)
            self.assertTrue(caught.exception.recorded[0]["closed"])
            self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", str(caught.exception.detail))

    def test_business_error_is_not_successful_empty_results_and_prose_is_not_exposed(self):
        for code, msg, status, reason in ((15001, "unrecognized provider wording", 402, "quota"), (10001, "quota exhausted: SYNTHETIC_PRIVATE_TOKEN", 402, "quota"), (429, "rate limit", 429, "busy"), (403, "forbidden", 403, "model_permission"), (1234, "SYNTHETIC_PRIVATE_TOKEN", 502, "invalid_output")):
            with self.subTest(code=code), self.assertRaises(HTTPException) as caught:
                self.run_upstream(response=self.response({"code": code, "msg": msg, "results": []}))
            self.assertEqual(caught.exception.status_code, status)
            self.assertEqual(caught.exception.detail["reason"], reason)
            if 1000 <= code <= 999999:
                self.assertEqual(caught.exception.detail["provider_code"], str(code))
            else:
                self.assertNotIn("provider_code", caught.exception.detail)
            self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", str(caught.exception.detail))

    def test_valid_results_expose_only_bounded_fields(self):
        value = {"code": 0, "provider": "synthetic", "results": [{"title": "Official", "url": "https://example.org", "snippet": "Source", "site": "example", "favicon": "https://example.org/favicon.ico", "secret": "SYNTHETIC_PRIVATE_TOKEN"}], "total_results": 1, "response_time_ms": 8, "secret": "SYNTHETIC_PRIVATE_TOKEN"}
        result, _ = self.run_upstream(response=self.response(value))
        self.assertEqual(result["results"][0]["url"], "https://example.org")
        self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", json.dumps(result))

    def test_malformed_truncated_oversized_or_wrong_shape_responses_fail(self):
        values = [b"not json", b'{"results":', b" " * (proxy.SEARCH_RESPONSE_LIMIT + 1), [], {}, {"results": "invalid"}, {"results": [None]}, {"results": [{"title": []}]}, {"results": [{"snippet": "s" * 12001}]}, {"results": [], "provider": {}}, {"results": [], "response_time_ms": float("nan")}, {"results": [], "code": True}]
        for value in values:
            with self.subTest(value_type=type(value).__name__), self.assertRaises(HTTPException) as caught:
                self.run_upstream(response=self.response(value))
            self.assertEqual(caught.exception.status_code, 502)
            self.assertEqual(len(caught.exception.recorded), 1)
            self.assertTrue(caught.exception.recorded[0]["closed"])

    def test_timeouts_and_incomplete_transport_never_expose_exception_or_retry(self):
        for error, status, reason in ((TimeoutError("SYNTHETIC_PRIVATE_TOKEN"), 504, "timeout"), (http.client.IncompleteRead(b"secret partial response"), 502, "network"), (OSError("SYNTHETIC_PRIVATE_TOKEN"), 502, "network")):
            with self.subTest(error_type=type(error).__name__), self.assertRaises(HTTPException) as caught:
                self.run_upstream(error=error)
            self.assertEqual(caught.exception.status_code, status)
            self.assertEqual(caught.exception.detail["reason"], reason)
            self.assertEqual(len(caught.exception.recorded), 1)
            self.assertTrue(caught.exception.recorded[0]["closed"])
            self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", str(caught.exception.detail))

    def test_search_uses_shared_model_concurrency_slot(self):
        proxy._slot.acquire()
        try:
            with patch.object(proxy, "load_login", return_value=self.login), patch.object(proxy.http.client, "HTTPSConnection", side_effect=AssertionError("no upstream")), self.assertRaises(HTTPException) as caught:
                proxy.upstream_search({"query": "Python"}, self.settings)
            self.assertEqual(caught.exception.status_code, 429)
            self.assertEqual(caught.exception.detail["reason"], "busy")
        finally:
            proxy._slot.release()

    def test_missing_desktop_login_has_sanitized_configuration_reason(self):
        with patch.object(proxy, "load_login", side_effect=HTTPException(503, "SYNTHETIC_PRIVATE_TOKEN")), patch.object(proxy.http.client, "HTTPSConnection", side_effect=AssertionError("no upstream")), self.assertRaises(HTTPException) as caught:
            proxy.upstream_search({"query": "Python"}, self.settings)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(caught.exception.detail["reason"], "not_configured")
        self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", str(caught.exception.detail))

    def test_unknown_arbitrary_error_code_cannot_leak_secret(self):
        with self.assertRaises(HTTPException) as caught:
            self.run_upstream(response=self.response({"code": "SYNTHETIC_PRIVATE_TOKEN", "msg": "SYNTHETIC_PRIVATE_TOKEN"}))
        self.assertEqual(caught.exception.detail["reason"], "invalid_output")
        self.assertNotIn("provider_code", caught.exception.detail)
        self.assertNotIn("SYNTHETIC_PRIVATE_TOKEN", str(caught.exception.detail))


if __name__ == "__main__":
    unittest.main()
