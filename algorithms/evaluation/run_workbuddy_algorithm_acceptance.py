"""One bounded WorkBuddy run for goal turns, graph generation and revisions.

Default mode is an offline budget preview. ``--live`` is explicit and keeps a
single process-wide gate around every SkillsMap-to-proxy request and every
proxy-to-WorkBuddy HTTPS request. It does not run the API worker, search, or
publish candidates.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import http.client
import importlib
import json
from pathlib import Path
import sys
from threading import Thread
from time import perf_counter, sleep
from typing import Any, Mapping
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener, urlopen
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "data/fixtures/member-b-goal-quality-cases-v1.json"
MODEL_CAP = 60
SOURCE_CAP = 4
WORKBUDDY_MODEL = "deepseek-v4.1-flash"
CHAT_SUFFIX = "/chat/completions"
UPSTREAM_HOST = "copilot.tencent.com"
UPSTREAM_CHAT_PATH = "/v2/chat/completions"
REVISION_ATTEMPTS = 4


class BudgetGateError(RuntimeError):
    """The global acceptance guard blocked a request before transport."""


def terminal_workbuddy_failure_reason(error: Any) -> str | None:
    """Return failures that must stop every later live phase in this run."""
    reason = getattr(error, "reason", None)
    if reason in {"auth", "quota", "busy", "model_permission", "not_configured", "cancelled"}:
        return reason
    status = getattr(error, "status", None)
    if status is None:
        status = getattr(error, "status_code", None)
    if status in (401, 403):
        return "auth_or_permission"
    if status == 402:
        return "quota"
    if status == 429:
        return "busy_or_quota"
    if getattr(error, "code", None) == "RATE_LIMITED":
        return "busy_or_quota"
    return None


class LiveBudget:
    """Shared sequential model/source ledger with a hard cross-phase ceiling."""

    def __init__(self, *, report_path: Path, model_cap: int, source_cap: int,
                 phase_caps: Mapping[str, int], prior_model_attempts: int = 0,
                 prior_source_attempts: int = 0, prior_source_ids: set[str] | None = None,
                 prior_report_paths: list[str] | None = None):
        if not 1 <= model_cap <= MODEL_CAP or not 0 <= source_cap <= SOURCE_CAP:
            raise ValueError("acceptance budget exceeds the task-wide ceiling")
        if any(type(value) is not int or value < 0 for value in phase_caps.values()):
            raise ValueError("invalid phase budget")
        if sum(phase_caps.values()) > model_cap:
            raise ValueError("phase allocations exceed the global model budget")
        self.report_path = report_path
        self.model_cap = model_cap
        self.source_cap = source_cap
        self.phase_caps = dict(phase_caps)
        self.prior_model_attempts = prior_model_attempts
        self.prior_source_attempts = prior_source_attempts
        self.prior_source_ids = set(prior_source_ids or ())
        self.prior_report_paths = list(prior_report_paths or ())
        self.phase = "preflight"
        self.case_id: str | None = None
        self.turn_index: int | None = None
        self.model_requests: list[dict[str, Any]] = []
        self.source_requests: list[dict[str, Any]] = []
        self.blocked_actions: list[dict[str, Any]] = []
        self.upstream_requests: list[dict[str, Any]] = []
        self.active_model_request_id: str | None = None
        self.active_source_request_id: str | None = None
        self.stop_reason: str | None = None
        self.proxy_dispatch_count = 0
        self.consecutive_provider_network_failures = 0
        self.data = {
            "status": "budget_prepared", "maximum_model_request_attempts": model_cap,
            "maximum_source_download_attempts": source_cap,
            "model_requests": self.model_requests, "upstream_requests": self.upstream_requests,
            "source_requests": self.source_requests, "blocked_actions": self.blocked_actions,
            "phase_caps": self.phase_caps, "search_requests": 0,
            "automatic_transport_retries": 0, "maximum_concurrency": 1,
            "prior_model_request_attempts": self.prior_model_attempts,
            "prior_source_download_attempts": self.prior_source_attempts,
            "prior_source_ids_not_to_retry": sorted(self.prior_source_ids),
            "prior_budget_reports": self.prior_report_paths,
            "consecutive_provider_network_failures": 0,
            "stop_reason": None,
        }
        self.persist()

    def persist(self):
        self.data["stop_reason"] = self.stop_reason
        self.data["actual_model_request_attempts"] = len(self.model_requests)
        self.data["actual_upstream_request_attempts"] = sum(row.get("transport_started") is True
                                                             for row in self.upstream_requests)
        self.data["actual_source_download_attempts"] = len(self.source_requests)
        self.data["cumulative_task_model_request_attempts"] = self.prior_model_attempts + len(self.model_requests)
        self.data["cumulative_task_source_download_attempts"] = self.prior_source_attempts + len(self.source_requests)
        self.data["consecutive_provider_network_failures"] = self.consecutive_provider_network_failures
        temporary = self.report_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.report_path)

    def set_phase(self, phase: str, case_id: str | None = None):
        if phase not in self.phase_caps and phase not in {"source_downloads", "readiness"}:
            raise ValueError("unallocated live phase")
        self.phase, self.case_id = phase, case_id
        self.data["active_phase"] = phase
        self.persist()

    def set_case(self, case_id: str | None, turn_index: int | None = None):
        if turn_index is not None and (type(turn_index) is not int or turn_index < 0):
            raise ValueError("turn index must be a nonnegative integer")
        self.case_id, self.turn_index = case_id, turn_index

    def begin_model_request(self, *, provider: str, model: str, endpoint: str, base_url: str,
                            payload: Any, label: str | None = None) -> str:
        if self.active_model_request_id is not None:
            self.blocked_actions.append({"phase": self.phase, "reason": "concurrency_violation"})
            self.stop_reason = "concurrency_violation"
            self.persist()
            raise BudgetGateError("concurrent model requests are forbidden")
        if self.stop_reason:
            self.blocked_actions.append({"phase": self.phase, "reason": self.stop_reason})
            self.persist()
            raise BudgetGateError("live requests stopped after " + self.stop_reason)
        phase_used = sum(row.get("phase") == self.phase for row in self.model_requests)
        if len(self.model_requests) >= self.model_cap:
            return self._block_model("global_model_budget_exhausted")
        if phase_used >= self.phase_caps.get(self.phase, 0):
            return self._block_model("phase_model_budget_exhausted")

        request_id = f"model-{len(self.model_requests) + 1:03d}"
        parsed = urlsplit(endpoint)
        expected_endpoint = base_url.rstrip("/") + CHAT_SUFFIX
        payload_model = payload.get("model") if isinstance(payload, Mapping) else None
        identity_matches = (
            provider == "workbuddy" and model == WORKBUDDY_MODEL and payload_model == WORKBUDDY_MODEL
            and endpoint == expected_endpoint and parsed.scheme == "http"
            and parsed.hostname == "127.0.0.1" and parsed.username is None and parsed.password is None
        )
        row = {
            "global_request_id": request_id, "phase": self.phase,
            "phase_attempt": phase_used + 1, "case_id": self.case_id,
            "turn_index": self.turn_index,
            "label": label, "provider": provider, "model": model, "payload_model": payload_model,
            "endpoint": endpoint, "expected_local_endpoint": expected_endpoint,
            "identity_matches_proxy_policy": identity_matches,
            "request_started": False, "transport_started": False,
            "local_proxy": {"status": "not_started", "elapsed_seconds": None, "http_status": None},
            "upstream": {"status": "not_observed", "transport_started": False,
                         "host": UPSTREAM_HOST, "path": UPSTREAM_CHAT_PATH,
                         "elapsed_seconds": None, "http_status": None},
        }
        self.model_requests.append(row)
        self.active_model_request_id = request_id
        self.data["status"] = "running"
        if not identity_matches:
            row["local_proxy"]["status"] = "blocked_identity"
            row["failure_reason"] = "unexpected_model_identity_or_non_loopback_endpoint"
            self.stop_reason = "unexpected_model_identity"
            self.persist()
            self.active_model_request_id = None
            raise BudgetGateError("unexpected WorkBuddy identity or non-loopback endpoint")
        row["request_started"] = True
        self.persist()
        return request_id

    def _block_model(self, reason: str):
        self.blocked_actions.append({"phase": self.phase, "case_id": self.case_id, "reason": reason})
        self.stop_reason = reason
        self.data["status"] = "budget_blocked"
        self.persist()
        raise BudgetGateError(reason)

    def mark_local_started(self, request_id: str):
        row = self._model_row(request_id)
        row["transport_started"] = True
        row["local_proxy"]["status"] = "request_sent_to_loopback_proxy"
        self.persist()

    def mark_local_response(self, request_id: str, http_status: int | None):
        row = self._model_row(request_id)
        row["local_proxy"]["http_status"] = http_status
        row["local_proxy"]["response_headers_received"] = True
        self.persist()

    def finish_model_request(self, request_id: str, *, status: str, elapsed_seconds: float,
                             http_status: int | None = None, error: Any = None, usage: Any = None):
        row = self._model_row(request_id)
        observed_local_status = row["local_proxy"].get("http_status")
        row["local_proxy"].update(status=status, elapsed_seconds=round(elapsed_seconds, 3))
        if status == "response_received":
            row["local_proxy"]["http_status"] = observed_local_status or http_status or 200
        elif http_status is not None:
            row["local_proxy"]["api_failure_status"] = http_status
        usage = usage if isinstance(usage, Mapping) else {}
        row["input_tokens"] = _usage_token(usage, "input_tokens", "prompt_tokens")
        row["output_tokens"] = _usage_token(usage, "output_tokens", "completion_tokens")
        if error is not None:
            row["failure_type"] = type(error).__name__
            row["failure_code"] = getattr(error, "code", None)
            row["failure_reason"] = getattr(error, "reason", None)
            reason = getattr(error, "reason", None)
            if http_status in (401, 403):
                self.stop_reason = "authentication_or_permission_failure"
            elif http_status == 402 or reason == "quota":
                self.stop_reason = "quota_failure"
            elif http_status == 429 or reason in {"busy", "budget"}:
                self.stop_reason = "busy_or_rate_limited"
            elif reason in {"cancelled", "not_configured"}:
                self.stop_reason = reason
            elif reason in {"network", "timeout"} or (http_status is not None and http_status >= 500):
                self.consecutive_provider_network_failures += 1
                if self.consecutive_provider_network_failures >= 2:
                    self.stop_reason = "persistent_provider_transport_failure"
            else:
                # A single malformed/model-output failure is recorded but does
                # not suppress unrelated frozen cases. Same-case retries are
                # still controlled by the algorithm's explicit attempt cap.
                self.consecutive_provider_network_failures = 0
        elif status == "response_received":
            row["local_proxy"]["http_status"] = http_status or 200
            self.consecutive_provider_network_failures = 0
        if self.active_model_request_id == request_id:
            self.active_model_request_id = None
        self.persist()

    def begin_source_request(self, source_id: str, url: str) -> str:
        if source_id in self.prior_source_ids:
            self.blocked_actions.append({"phase": "source_downloads", "source_id": source_id,
                                         "reason": "source_already_attempted_in_prior_run"})
            self.persist()
            raise BudgetGateError("source download would repeat a task-wide attempted URL")
        if self.stop_reason:
            self.blocked_actions.append({"phase": "source_downloads", "reason": self.stop_reason})
            self.persist()
            raise BudgetGateError("live requests stopped after " + self.stop_reason)
        if len(self.source_requests) >= self.source_cap:
            self.blocked_actions.append({"phase": "source_downloads", "source_id": source_id,
                                         "reason": "source_download_budget_exhausted"})
            self.persist()
            raise BudgetGateError("source download budget exhausted")
        request_id = f"source-{len(self.source_requests) + 1:02d}"
        self.source_requests.append({"global_request_id": request_id, "source_id": source_id,
            "phase": "source_downloads", "model_phase_before_download": self.phase,
            "case_id": self.case_id, "url": url, "status": "attempted", "transport_started": False,
            "upstream": {"status": "not_observed", "transport_started": False,
                         "host": urlsplit(url).hostname, "path": urlsplit(url).path, "http_status": None}})
        self.active_source_request_id = request_id
        self.persist()
        return request_id

    def mark_source_transport_started(self, request_id: str):
        row = self._source_row(request_id)
        row["transport_started"] = True
        self.persist()

    def finish_source_request(self, request_id: str, *, status: str, http_status: int | None = None,
                              failure_type: str | None = None):
        row = self._source_row(request_id)
        row.update(status=status, http_status=http_status, failure_type=failure_type)
        if self.active_source_request_id == request_id:
            self.active_source_request_id = None
        self.persist()

    def begin_remote_request(self, *, host: str, path: str, method: str) -> tuple[str, str] | None:
        request_id = self.active_model_request_id
        if request_id:
            row = self._model_row(request_id)
            if host.casefold() != UPSTREAM_HOST or method.upper() != "POST" or path != UPSTREAM_CHAT_PATH:
                row["upstream"].update(status="blocked_unexpected_route", transport_started=False)
                self.stop_reason = "unexpected_upstream_route"
                self.persist()
                raise BudgetGateError("non-WorkBuddy upstream network route blocked")
            row["upstream"].update(status="request_started", transport_started=True)
            self.upstream_requests.append({"global_request_id": request_id, "phase": self.phase,
                "layer": "proxy_to_workbuddy", "host": host, "path": path,
                "method": method.upper(), "transport_started": True, "status": "request_started",
                "http_status": None, "elapsed_seconds": None})
            self.persist()
            return "model", request_id

        request_id = self.active_source_request_id
        if request_id:
            source = self._source_row(request_id)
            expected = urlsplit(source["url"])
            if (host.casefold() != str(expected.hostname).casefold()
                    or method.upper() != "GET" or path != expected.path):
                source["upstream"].update(status="blocked_unexpected_source_route", transport_started=False)
                self.persist()
                raise BudgetGateError("source request left the four-page allowlist")
            source["upstream"].update(status="request_started", transport_started=True)
            source["transport_started"] = True
            self.persist()
            return "source", request_id

        self.blocked_actions.append({"phase": self.phase, "reason": "unattributed_outbound_https"})
        self.stop_reason = "unattributed_outbound_https"
        self.persist()
        raise BudgetGateError("unattributed outbound HTTPS is blocked")

    def finish_remote_request(self, token: tuple[str, str] | None, *, status: str,
                              http_status: int | None = None, elapsed_seconds: float | None = None):
        if token is None:
            return
        kind, request_id = token
        if kind == "model":
            row = self._model_row(request_id)
            row["upstream"].update(status=status, http_status=http_status,
                                   elapsed_seconds=round(elapsed_seconds, 3) if elapsed_seconds is not None else None)
            for request in reversed(self.upstream_requests):
                if request["global_request_id"] == request_id:
                    request.update(status=status, http_status=http_status,
                                   elapsed_seconds=round(elapsed_seconds, 3) if elapsed_seconds is not None else None)
                    break
        else:
            row = self._source_row(request_id)
            row["upstream"].update(status=status, http_status=http_status,
                                   elapsed_seconds=round(elapsed_seconds, 3) if elapsed_seconds is not None else None)
        self.persist()

    def proxy_handler_entered(self, request_id: str | None):
        if request_id:
            row = self._model_row(request_id)
            row["local_proxy"]["handler_entered"] = True
            self.persist()

    def _model_row(self, request_id: str):
        return next(row for row in self.model_requests if row["global_request_id"] == request_id)

    def _source_row(self, request_id: str):
        return next(row for row in self.source_requests if row["global_request_id"] == request_id)


class MeteredProxy:
    """Run the existing WorkBuddy proxy on loopback and meter both HTTP hops."""

    def __init__(self, settings, budget: LiveBudget):
        self.settings = settings
        self.budget = budget
        self.server = None
        self.thread: Thread | None = None
        self.patchers = []
        self.module = None
        self.base_url: str | None = None
        self.readiness: dict[str, Any] = {}

    def start(self):
        import uvicorn
        from unittest.mock import patch

        self.module = importlib.import_module("skillsmap.integrations.workbuddy_proxy")
        self._patch_transport()
        app = self.module.create_proxy(self.settings)
        config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical", access_log=False,
                                workers=1, loop="asyncio")
        self.server = uvicorn.Server(config)
        self.thread = Thread(target=self.server.run, name="skillsmap-acceptance-proxy", daemon=True)
        self.thread.start()
        deadline = perf_counter() + 10
        while not self.server.started and self.thread.is_alive() and perf_counter() < deadline:
            sleep(0.05)
        if not self.server.started:
            self.stop()
            raise RuntimeError("metered loopback proxy did not start")
        sockets = self.server.servers[0].sockets
        port = sockets[0].getsockname()[1]
        self.base_url = f"http://127.0.0.1:{port}/v1"
        self.budget.local_proxy_target = ("127.0.0.1", port)
        self.readiness = self._check_readiness(port)
        return self

    def _patch_transport(self):
        from unittest.mock import patch

        module = self.module
        budget = self.budget
        base_https = http.client.HTTPSConnection
        original_http_request = http.client.HTTPConnection.request
        original_http_getresponse = http.client.HTTPConnection.getresponse
        real_upstream_chat = module.upstream_chat
        source_hosts = {urlsplit(row[1]).hostname.casefold() for row in _source_rows()}

        class MeteredHTTPSConnection(base_https):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._meter_token = None
                self._meter_started = None

            def request(self, method, url, *args, **kwargs):
                host = str(self.host).casefold()
                if host != UPSTREAM_HOST and host not in source_hosts:
                    budget.stop_reason = "unexpected_upstream_host"
                    budget.persist()
                    raise BudgetGateError("unexpected outbound HTTPS host")
                self._meter_token = budget.begin_remote_request(host=host, path=url, method=method)
                self._meter_started = perf_counter()
                try:
                    return super().request(method, url, *args, **kwargs)
                except Exception:
                    budget.finish_remote_request(self._meter_token, status="transport_failed",
                        elapsed_seconds=perf_counter() - self._meter_started)
                    raise

            def getresponse(self, *args, **kwargs):
                try:
                    response = super().getresponse(*args, **kwargs)
                except Exception:
                    budget.finish_remote_request(self._meter_token, status="response_failed",
                        elapsed_seconds=perf_counter() - self._meter_started if self._meter_started else None)
                    raise
                budget.finish_remote_request(self._meter_token, status="response_received",
                    http_status=getattr(response, "status", None),
                    elapsed_seconds=perf_counter() - self._meter_started if self._meter_started else None)
                return response

        def metered_upstream_chat(body, settings, **kwargs):
            budget.proxy_handler_entered(budget.active_model_request_id)
            # Inject the metered subclass through the proxy's existing seam.
            # Replacing http.client.HTTPSConnection globally breaks Python
            # 3.12's HTTPSConnection.__init__, which resolves its super call
            # through that module global at runtime.
            kwargs.setdefault("connection_factory", MeteredHTTPSConnection)
            return real_upstream_chat(body, settings, **kwargs)

        def metered_http_request(connection, method, url, *args, **kwargs):
            # HTTPSConnection inherits HTTPConnection.request. Let the HTTPS
            # subclass meter/allowlist that hop independently below.
            if isinstance(connection, base_https):
                return original_http_request(connection, method, url, *args, **kwargs)
            request_id = budget.active_model_request_id
            host = str(getattr(connection, "host", "")).casefold()
            port = getattr(connection, "port", None) or 80
            expected = getattr(budget, "local_proxy_target", None)
            if host != "127.0.0.1":
                budget.stop_reason = "unexpected_cleartext_network_route"
                budget.persist()
                raise BudgetGateError("cleartext HTTP outside loopback is blocked")
            if request_id:
                row = budget._model_row(request_id)
                allowed = (expected == (host, port) and method.upper() == "POST"
                           and url == "/v1/chat/completions")
                if not allowed:
                    row["local_proxy"].update(status="blocked_unexpected_local_route",
                                                actual_host=host, actual_port=port, actual_path=url)
                    budget.stop_reason = "unexpected_local_proxy_route"
                    budget.persist()
                    raise BudgetGateError("model request left the measured loopback proxy route")
                row["local_proxy"].update(actual_host=host, actual_port=port, actual_path=url)
                budget.mark_local_started(request_id)
                connection._skillsmap_acceptance_request_id = request_id
            return original_http_request(connection, method, url, *args, **kwargs)

        def metered_http_getresponse(connection, *args, **kwargs):
            if isinstance(connection, base_https):
                return original_http_getresponse(connection, *args, **kwargs)
            response = original_http_getresponse(connection, *args, **kwargs)
            request_id = getattr(connection, "_skillsmap_acceptance_request_id", None)
            if request_id:
                budget.mark_local_response(request_id, getattr(response, "status", None))
            return response

        self.patchers = [
            patch.object(module, "upstream_chat", metered_upstream_chat),
            patch.object(http.client.HTTPConnection, "request", metered_http_request),
            patch.object(http.client.HTTPConnection, "getresponse", metered_http_getresponse),
        ]
        for item in self.patchers:
            item.start()

    def _check_readiness(self, port: int) -> dict[str, Any]:
        result = {"temporary_proxy_started": True, "host": "127.0.0.1", "port": port,
                  "health_checked": False, "desktop_login_present": False,
                  "local_auth_checked": False, "model_route_ready": False}
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            health = json.loads(response.read()) if response.status == 200 else {}
            result["health_checked"] = response.status == 200
            result["desktop_login_present"] = health.get("desktop_login_present") is True
            result["proxy_health_status"] = health.get("status")
        finally:
            connection.close()
        if result["desktop_login_present"] and self.settings.workbuddy_api_key:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                connection.request("GET", "/v1/models", headers={
                    "Authorization": "Bearer " + self.settings.workbuddy_api_key,
                })
                response = connection.getresponse()
                payload = json.loads(response.read()) if response.status == 200 else {}
                result["local_auth_checked"] = response.status in (200, 401)
                result["local_auth_accepted"] = response.status == 200
                result["model_route_ready"] = (response.status == 200 and any(
                    item.get("id") == WORKBUDDY_MODEL for item in payload.get("data", [])
                    if isinstance(item, dict)))
            finally:
                connection.close()
        result["ready"] = bool(result["health_checked"] and result["desktop_login_present"]
                                and result.get("local_auth_accepted") and result["model_route_ready"])
        return result

    def stop(self):
        if self.server is not None:
            self.server.should_exit = True
        if self.thread is not None:
            self.thread.join(timeout=10)
        for item in reversed(self.patchers):
            item.stop()
        self.patchers.clear()


def _source_rows():
    # Read the authoritative four-page allowlist without importing the network
    # runner during offline preflight.
    specs = (
        ("py-lists", "https://docs.python.org/3/tutorial/datastructures.html"),
        ("py-intro", "https://docs.python.org/3/tutorial/introduction.html"),
        ("py-csv", "https://docs.python.org/3/library/csv.html"),
        ("js-promise", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Promise"),
    )
    return tuple((source_id, url) for source_id, url in specs)


def probe_existing_loopback_proxy(settings) -> dict[str, Any]:
    """Check the configured local proxy's health without exposing its auth key."""
    parsed = urlsplit(settings.workbuddy_base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return {"status": "blocked_non_loopback_config", "host": parsed.hostname}
    port = parsed.port or 80
    result: dict[str, Any] = {"host": parsed.hostname, "port": port,
                              "health_checked": False, "desktop_login_present": False}
    connection = http.client.HTTPConnection(parsed.hostname, port, timeout=1.5)
    try:
        connection.request("GET", "/health")
        response = connection.getresponse()
        body = response.read(65536)
        result["health_http_status"] = response.status
        if response.status == 200:
            payload = json.loads(body)
            if isinstance(payload, Mapping):
                result["health_checked"] = True
                result["proxy_status"] = payload.get("status")
                result["desktop_login_present"] = payload.get("desktop_login_present") is True
        result["status"] = "healthy" if result["health_checked"] and result["desktop_login_present"] else "not_ready"
    except Exception as error:
        result.update(status="unavailable", failure_type=type(error).__name__)
    finally:
        connection.close()
    return result


def strict_loopback_opener(request, timeout):
    """Do not inherit process proxy variables for model traffic."""
    parsed = urlsplit(request.full_url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise BudgetGateError("acceptance model traffic must use the measured 127.0.0.1 proxy")
    from skillsmap.integrations.ai_provider import NoProxyRedirect
    return build_opener(ProxyHandler({}), NoProxyRedirect()).open(request, timeout=timeout)


def load_resumable_graph_report(report_path: str | Path) -> tuple[Path, list[str]]:
    """Validate an existing real graph artifact before resuming revisions only."""
    selected = Path(report_path).resolve()
    reports_root = (ROOT / "artifacts/reports").resolve()
    try:
        selected.relative_to(reports_root)
    except ValueError as error:
        raise ValueError("resume report must come from this workspace's artifacts/reports") from error
    if selected.name != "report.json" or not selected.parent.name.startswith("extended-acceptance-"):
        raise ValueError("resume report must be an extended-acceptance report.json")
    report = json.loads(selected.read_text(encoding="utf-8"))
    if (report.get("provider") != "workbuddy" or report.get("model") != WORKBUDDY_MODEL
            or report.get("live_enabled") is not True):
        raise ValueError("resume report does not identify a live WorkBuddy run")
    if not (selected.parent / "materials.json").is_file() or not (selected.parent / "body-evidence.json").is_file():
        raise ValueError("resume report is missing its original material/body evidence files")
    cases = []
    for item in report.get("domain_cases", []):
        if (isinstance(item, Mapping) and item.get("real_provider_success") is True
                and item.get("review_status") in {"pending", "blocked"}
                and isinstance(item.get("candidate"), Mapping)
                and item["candidate"].get("kind") == "initial"
                and item.get("generation_identity") == {"provider_id": "workbuddy", "model": WORKBUDDY_MODEL}):
            case_id = item.get("case_id")
            if case_id in {"python-containers", "python-csv", "javascript-promise"}:
                cases.append(case_id)
    cases = list(dict.fromkeys(cases))
    if not cases:
        raise ValueError("resume report has no validated live initial graph candidate")
    return selected, cases


def metered_runtime_post_scope(post_wrapper):
    """Install the same global request meter around revision model calls."""
    sys.path[:0] = [str(ROOT / "apps/api/src")]
    from skillsmap.integrations.ai_provider import AIRuntime
    return patch.object(AIRuntime, "_post", post_wrapper)


def offline_budget_plan(*, graph_attempts: int = 6, goal_turn_cap: int | None = None,
                       graph_case_ids: list[str] | tuple[str, ...] | None = None,
                       skip_initial_graph: bool = False) -> dict[str, Any]:
    if not 2 <= graph_attempts <= 6:
        raise ValueError("graph_attempts must respect the supported 2..6 setting")
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["frozen_model_cases"]
    frozen_goal_turns = sum(len(case["messages"]) for case in cases)
    goal_turns = frozen_goal_turns if goal_turn_cap is None else goal_turn_cap
    if type(goal_turns) is not int or not 0 <= goal_turns <= frozen_goal_turns:
        raise ValueError("goal turn allocation must be within the frozen turn count")
    frozen_graph_cases = ("python-containers", "python-csv", "javascript-promise")
    graph_cases = frozen_graph_cases if graph_case_ids is None else tuple(graph_case_ids)
    if (not graph_cases or len(graph_cases) != len(set(graph_cases))
            or set(graph_cases) - set(frozen_graph_cases)):
        raise ValueError("graph case selection must use unique frozen graph IDs")
    phase_caps = {
        "goal_full_rounds": goal_turns,
        "initial_graph_generation": 0 if skip_initial_graph else len(graph_cases) * graph_attempts,
        "local_requirement_revisions": len(graph_cases) * REVISION_ATTEMPTS,
        "full_regeneration_controls": len(graph_cases) * REVISION_ATTEMPTS,
    }
    model_total = sum(phase_caps.values())
    if model_total > MODEL_CAP:
        raise ValueError("computed live model budget exceeds 60")
    return {
        "goal_case_count": len(cases), "goal_turn_count": frozen_goal_turns,
        "planned_goal_turn_count": goal_turns,
        "graph_case_ids": list(graph_cases), "graph_max_attempts": graph_attempts,
        "revision_attempts_per_case": REVISION_ATTEMPTS,
        "model_attempt_phase_caps": phase_caps,
        "maximum_model_attempts": model_total,
        "global_model_cap": MODEL_CAP,
        "reserved_unallocated_model_attempts": MODEL_CAP - model_total,
        "maximum_white_listed_body_download_attempts": SOURCE_CAP,
        "maximum_search_requests": 0, "automatic_transport_retries": 0,
        "automatic_model_switches": 0, "maximum_concurrency": 1,
        "self_review_and_format_repairs": "count inside each graph candidate attempt cap",
        "skip_initial_graph_for_existing_candidate": skip_initial_graph,
    }


def collect_prior_budget_usage(reports_root: Path, *, exclude: Path | None = None) -> dict[str, Any]:
    """Carry actual task-wide attempts across interrupted/repaired CLI runs."""
    excluded = exclude.resolve() if exclude else None
    ledgers = []
    model_attempts = source_attempts = 0
    source_ids: set[str] = set()
    for path in sorted(reports_root.glob("workbuddy-algorithm-*/global-budget.json")):
        if excluded and path.parent.resolve() == excluded:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        models = data.get("model_requests") if isinstance(data, Mapping) else None
        sources = data.get("source_requests") if isinstance(data, Mapping) else None
        if not isinstance(models, list) or not isinstance(sources, list):
            continue
        model_attempts += len(models)
        source_attempts += len(sources)
        source_ids.update(str(row["source_id"]) for row in sources
                          if isinstance(row, Mapping) and isinstance(row.get("source_id"), str))
        ledgers.append(str(path.resolve()))
    return {"prior_model_attempts": model_attempts, "prior_source_attempts": source_attempts,
            "prior_source_ids": sorted(source_ids), "prior_report_paths": ledgers}


def allocate_remaining_budget(plan: dict[str, Any], prior_model_attempts: int) -> dict[str, Any]:
    if type(prior_model_attempts) is not int or prior_model_attempts < 0:
        raise ValueError("prior model attempt count must be a nonnegative integer")
    remaining = max(0, MODEL_CAP - prior_model_attempts)
    caps = {}
    for phase, requested in plan["model_attempt_phase_caps"].items():
        allocated = min(requested, remaining)
        caps[phase] = allocated
        remaining -= allocated
    plan["planned_phase_caps_before_prior_usage"] = dict(plan["model_attempt_phase_caps"])
    plan["model_attempt_phase_caps"] = caps
    plan["prior_model_request_attempts"] = prior_model_attempts
    plan["maximum_model_attempts"] = sum(caps.values())
    plan["cumulative_task_model_attempt_ceiling"] = prior_model_attempts + sum(caps.values())
    plan["remaining_global_model_attempts"] = max(0, MODEL_CAP - prior_model_attempts)
    return plan


def _write_json(path: Path, value: Any):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _safe_exception_frames(error: BaseException) -> list[dict[str, Any]]:
    """Capture code locations without serializing provider text or headers."""
    import traceback
    return [{"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
            for frame in traceback.extract_tb(error.__traceback__)[-8:]]


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _usage_token(usage: Mapping[str, Any], *names: str) -> int | None:
    for name in names:
        value = usage.get(name)
        if type(value) is int and value >= 0:
            return value
    return None


def aggregate_global_usage(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"input_tokens": None, "output_tokens": None, "complete": False,
                "known_request_count": 0, "request_count": 0}
    complete = all(type(row.get("input_tokens")) is int and type(row.get("output_tokens")) is int
                   for row in rows)
    return {
        "input_tokens": sum(row["input_tokens"] for row in rows) if complete else None,
        "output_tokens": sum(row["output_tokens"] for row in rows) if complete else None,
        "complete": complete,
        "known_request_count": sum(type(row.get("input_tokens")) is int
                                    and type(row.get("output_tokens")) is int for row in rows),
        "request_count": len(rows),
    }


def compare_graphs(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Pure structural delta. This does not judge whether a change is relevant."""
    result = {}
    for collection, key in (("nodes", "node_id"), ("edges", "edge_id")):
        old = {str(item.get(key)): dict(item) for item in before.get(collection, []) if isinstance(item, Mapping)}
        new = {str(item.get(key)): dict(item) for item in after.get(collection, []) if isinstance(item, Mapping)}
        result[collection] = {
            "added_ids": sorted(set(new) - set(old)),
            "removed_ids": sorted(set(old) - set(new)),
            "modified_ids": sorted(item for item in set(old) & set(new) if _canonical(old[item]) != _canonical(new[item])),
            "unchanged_ids": sorted(item for item in set(old) & set(new) if _canonical(old[item]) == _canonical(new[item])),
        }
    result["review_boundary"] = "All reported differences require human scope/relevance review."
    return result


def graph_inventory(graph: Mapping[str, Any], goal: Mapping[str, Any]) -> dict[str, Any]:
    spec = goal.get("spec", {}) if isinstance(goal.get("spec"), Mapping) else {}
    boundary = spec.get("boundary", {}) if isinstance(spec.get("boundary"), Mapping) else {}
    nodes = graph.get("nodes", []) if isinstance(graph.get("nodes"), list) else []
    edges = graph.get("edges", []) if isinstance(graph.get("edges"), list) else []
    rendered = _canonical({"nodes": nodes, "edges": edges})
    include = boundary.get("included_topics", []) if isinstance(boundary.get("included_topics"), list) else []
    exclude = boundary.get("excluded_topics", []) if isinstance(boundary.get("excluded_topics"), list) else []
    groups = {}
    relation_counts = {}
    for edge in edges:
        if not isinstance(edge, Mapping):
            continue
        relation = str(edge.get("relation", "unknown"))
        relation_counts[relation] = relation_counts.get(relation, 0) + 1
        group = edge.get("prerequisite_group")
        if isinstance(group, Mapping) and group.get("group_id"):
            groups.setdefault(group["group_id"], {"rule": group.get("rule"), "edge_ids": []})
            groups[group["group_id"]]["edge_ids"].append(edge.get("edge_id"))
    capability_scope = {}
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        scope = node.get("scope") if isinstance(node.get("scope"), Mapping) else {}
        capability = scope.get("capability_id")
        if capability:
            capability_scope.setdefault(str(capability), set()).add(_canonical(scope.get("coverage", [])))
    repeated_identity_scope = sorted(key for key, scopes in capability_scope.items() if len(scopes) > 1)
    return {
        "node_count": len(nodes), "edge_count": len(edges),
        "nodes": deepcopy(nodes), "edges": deepcopy(edges),
        "relation_counts": relation_counts, "prerequisite_groups": groups,
        "requested_included_topics": include, "requested_excluded_topics": exclude,
        "literal_include_matches": [topic for topic in include if isinstance(topic, str) and topic.casefold() in rendered.casefold()],
        "literal_exclusion_mentions": [topic for topic in exclude if isinstance(topic, str) and topic.casefold() in rendered.casefold()],
        "literal_scan_is_not_semantic_validation": True,
        "capability_id_with_multiple_coverage_sets": repeated_identity_scope,
        "semantic_relation_review": "pending_human_review",
    }


def is_complete_real_candidate(provider: Any, wrapped: Any, candidate: Any,
                               local_requests: list[Mapping[str, Any]]) -> bool:
    if not isinstance(candidate, Mapping):
        return False
    validation = candidate.get("validation", {})
    return bool(
        getattr(provider, "calls_used", 0) > 0
        and getattr(provider, "last_error", None) is None
        and getattr(wrapped, "last_failure", None) is None
        and validation.get("structural") == "passed"
        and not getattr(provider, "result_is_skeleton", False)
        and local_requests
        and all(item.get("transport_started") is True
                and item.get("status") == "response_received"
                and item.get("identity_matches_runtime") is True
                and item.get("endpoint_matches_proxy") is True for item in local_requests)
    )


def _identity(runtime) -> dict[str, str]:
    return {"provider_id": runtime.provider_id, "model": runtime.text_model}


def run_revisions(*, root: Path, initial_report_path: Path, settings, budget: LiveBudget,
                  post_wrapper) -> dict[str, Any]:
    """Run same-base local revision and one successful full-regeneration control."""
    sys.path[:0] = [str(ROOT / "apps/api/src"), str(ROOT / "algorithms/src"), str(ROOT),
                    str(ROOT / "algorithms/evaluation")]
    from skillsmap.integrations.ai_provider import AIRuntime, WorkBuddyGraphProvider, WORKBUDDY_MODEL
    from skillsmap.integrations.model_runtime import ContractJSONProvider
    from skillsmap_algorithms.graph_evolution.api import _apply_candidate, propose_revision_with_report
    from skillsmap_algorithms.graph_evolution.review import export_review_package
    from skillsmap_algorithms.graph_generation.api import generate_candidate
    from body_evidence import build_claim_segment_locators

    initial_path = Path(initial_report_path)
    initial = json.loads(initial_path.read_text(encoding="utf-8"))
    material_path = initial_path.parent / "materials.json"
    body_manifest_path = initial_path.parent / "body-evidence.json"
    materials_all = json.loads(material_path.read_text(encoding="utf-8")) if material_path.exists() else []
    body_evidence = json.loads(body_manifest_path.read_text(encoding="utf-8")) if body_manifest_path.exists() else {}
    manifests = body_evidence.get("source_snapshots", [])
    initial_by_id = {item.get("case_id"): item for item in initial.get("domain_cases", [])
                     if isinstance(item, Mapping)}
    report_dir = root / "graph-revisions"
    report_dir.mkdir(parents=True, exist_ok=False)
    stage_report: dict[str, Any] = {
        "status": "running", "provider": "workbuddy", "model": WORKBUDDY_MODEL,
        "local_revision_model_output": "complete_graph_then_program_computed_patch",
        "semantic_judgment": "pending_human_review",
        "independent_review": "unavailable; same-model self-review does not release pending",
        "learner_events_supplied": 0, "learner_state_mutated": False,
        "local_revisions": [], "full_regeneration_controls": [],
        "search_requests": 0, "automatic_transport_retries": 0,
        "maximum_attempts_per_candidate": REVISION_ATTEMPTS,
        "maximum_revision_attempts": len(initial_by_id) * REVISION_ATTEMPTS,
        "maximum_full_regeneration_attempts": len(initial_by_id) * REVISION_ATTEMPTS,
        "review_packages_signing_available": len(settings.review_attestation_key.encode()) >= 32,
    }
    _write_json(report_dir / "report.json", stage_report)
    completed_revisions: list[tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], dict[str, Any], str]] = []

    for case_id in ("python-containers", "python-csv", "javascript-promise"):
        row = initial_by_id.get(case_id)
        revision_row: dict[str, Any] = {"case_id": case_id, "status": "not_attempted"}
        stage_report["local_revisions"].append(revision_row)
        if not row or row.get("real_provider_success") is not True or not isinstance(row.get("candidate"), Mapping):
            revision_row.update(status="blocked_missing_successful_initial_graph",
                                 reason="No validated real initial candidate was available; no revision request sent.")
            continue
        materials = [item for item in materials_all if item.get("source_ref", {}).get("source_id") in
                     {source_id for _case, source_id in _case_source_ids(case_id)}]
        if not materials:
            revision_row.update(status="blocked_missing_source_body", reason="No full body snapshots for this case.")
            continue

        source_candidate = deepcopy(row["candidate"])
        base_graph, _removed = _apply_candidate(None, source_candidate)
        goal = deepcopy(row["goal"])
        goal_v2, instruction = _revised_goal(case_id, goal)
        source_versions = [{"goal_id": goal["goal_id"], "goal_version": goal["goal_version"],
                            "graph_version": base_graph["graph_version"]}]
        context = {"goal": goal_v2, "current_graph": base_graph, "graph": base_graph,
                   "base_graph_version": base_graph["graph_version"],
                   "source_versions": source_versions, "materials": deepcopy(materials),
                   "instruction": instruction}
        budget.set_phase("local_requirement_revisions", case_id)
        runtime_settings = replace(settings, graph_max_attempts=REVISION_ATTEMPTS, run_worker=False)

        class RecordedProvider(WorkBuddyGraphProvider):
            def __init__(self, selected_runtime):
                super().__init__(selected_runtime)
                self.raw_responses = []

            def _complete(self, task, payload):
                value = super()._complete(task, payload)
                self.raw_responses.append(deepcopy(value))
                return value

        provider = RecordedProvider(AIRuntime(runtime_settings))
        wrapped = ContractJSONProvider(provider, max_attempts=REVISION_ATTEMPTS)
        begin = len(budget.model_requests)
        revision_row.update({"goal_before": goal, "goal_after": goal_v2,
            "current_graph_snapshot": base_graph, "base_graph_version": base_graph["graph_version"],
            "materials": deepcopy(materials), "source_body_sha256": [m.get("body_text_sha256") for m in manifests
                if m.get("source_id") in {item["source_ref"]["source_id"] for item in materials}],
            "request_budget": REVISION_ATTEMPTS, "model_output_shape": "expected_full_graph"})
        # Keep a full-generation comparator target even if a local patch is
        # rejected. In that case compare against the original graph and label
        # the missing patch clearly; never invent a successful revision.
        completed_revisions.append((revision_row, goal_v2, materials, base_graph,
                                    "initial_graph_local_revision_unavailable"))
        _write_json(report_dir / "report.json", stage_report)
        try:
            with metered_runtime_post_scope(post_wrapper), \
                 provider.runtime.operation(model_calls=REVISION_ATTEMPTS, search_calls=0):
                candidate, analysis = propose_revision_with_report(context, provider=wrapped)
            revision_row["actual_model_outputs"] = deepcopy(provider.raw_responses)
            revision_row["actual_provider_transmissions"] = deepcopy(budget.model_requests[begin:])
            revision_row["candidate"] = deepcopy(candidate)
            revision_row["revision_analysis"] = deepcopy(analysis)
            revision_row["program_computed_patch"] = deepcopy(candidate.get("operations", []))
            revision_row["patch_origin"] = "graph_diff computed from model-returned complete graph by ContractJSONProvider"
            revision_row["self_review_with_same_model"] = any(
                isinstance(value, Mapping) for value in provider.raw_responses[1:])
            try:
                after, _ = _apply_candidate(base_graph, candidate)
                revision_row["resulting_graph"] = after
                revision_row["graph_delta"] = compare_graphs(base_graph, after)
                revision_row["graph_inventory"] = graph_inventory(after, goal_v2)
                revision_row["comparison_available"] = True
            except Exception as error:
                after = None
                revision_row["comparison_available"] = False
                revision_row["materialization_failure_type"] = type(error).__name__
            revision_row["identity"] = _identity(provider.runtime)
            revision_row["validation"] = deepcopy(candidate.get("validation", {}))
            revision_row["semantic_status"] = candidate.get("validation", {}).get("semantic", "pending")
            revision_row["review_status"] = "pending_human_review"
            revision_row["publication_authorized"] = False
            revision_row["learner_state_migration"] = "not_requested; no learner events were passed to graph revision"
            package = export_review_package(candidate, goal=goal_v2, base_graph=base_graph, materials=materials,
                generation_identity=_identity(provider.runtime),
                attestation_key=(settings.review_attestation_key.encode()
                                 if len(settings.review_attestation_key.encode()) >= 32 else None))
            revision_row["review_package"] = package
            revision_row["body_claim_locators"] = build_claim_segment_locators(
                package, materials, [manifest for manifest in manifests
                                     if manifest.get("source_id") in {item["source_ref"]["source_id"] for item in materials}],
                candidate,
            )
            success = is_complete_real_candidate(provider, wrapped, candidate, [
                {"transport_started": item.get("transport_started"),
                 "status": item.get("local_proxy", {}).get("status"),
                 "identity_matches_runtime": item.get("identity_matches_proxy_policy"),
                 "endpoint_matches_proxy": item.get("identity_matches_proxy_policy")}
                for item in budget.model_requests[begin:]
            ]) and budget.stop_reason is None
            revision_row["status"] = "model_revision_candidate_received" if success else "failed_or_invalid_candidate"
            revision_row["real_model_candidate_success"] = success
            revision_row["semantic_judgment"] = "pending_human_review"
            if success and after is not None:
                completed_revisions[-1] = (revision_row, goal_v2, materials, after,
                                           "successful_local_revision_result")
        except Exception as error:
            revision_row.update(status="failed", failure_type=type(error).__name__,
                actual_model_outputs=deepcopy(provider.raw_responses),
                actual_provider_transmissions=deepcopy(budget.model_requests[begin:]),
                real_model_candidate_success=False, review_status="pending_human_review",
                publication_authorized=False)
            if budget.stop_reason:
                stage_report["stop_reason"] = budget.stop_reason
        _write_json(report_dir / "report.json", stage_report)
        if budget.stop_reason:
            break

    # Full regeneration is a separate complete-graph baseline on the exact
    # revised goal and the same full source snapshots. Stop after the first
    # valid comparator; failed controls remain visible and consume their slots.
    regen_attempts = 0
    for revision_row, goal_v2, materials, comparison_graph, comparison_basis in completed_revisions:
        if budget.stop_reason or regen_attempts >= len(initial_by_id):
            break
        case_id = revision_row["case_id"]
        budget.set_phase("full_regeneration_controls", case_id)
        runtime_settings = replace(settings, graph_max_attempts=REVISION_ATTEMPTS, run_worker=False)

        class RecordedGenerator(WorkBuddyGraphProvider):
            def __init__(self, selected_runtime):
                super().__init__(selected_runtime)
                self.raw_responses = []

            def _complete(self, task, payload):
                value = super()._complete(task, payload)
                self.raw_responses.append(deepcopy(value))
                return value

        provider = RecordedGenerator(AIRuntime(runtime_settings))
        wrapped = ContractJSONProvider(provider, max_attempts=REVISION_ATTEMPTS)
        request = {"goal": deepcopy(goal_v2), "graph": None, "base_graph_version": 0,
                   "instruction": "重新从头生成完整技能图，严格覆盖当前 included/excluded 范围。"}
        begin = len(budget.model_requests)
        row = {"case_id": case_id, "status": "attempted", "control": "full_regeneration",
               "model_output_shape": "complete_graph", "request_goal": deepcopy(goal_v2),
               "comparison_basis": comparison_basis,
               "local_revision_status": revision_row.get("status"),
               "source_body_sha256": [m.get("body_text_sha256") for m in manifests
                   if m.get("source_id") in {item["source_ref"]["source_id"] for item in materials}],
               "request_budget": REVISION_ATTEMPTS, "materials": deepcopy(materials)}
        stage_report["full_regeneration_controls"].append(row)
        _write_json(report_dir / "report.json", stage_report)
        try:
            with metered_runtime_post_scope(post_wrapper), \
                 provider.runtime.operation(model_calls=REVISION_ATTEMPTS, search_calls=0):
                candidate = generate_candidate(request, provider=wrapped, materials=materials)
            row["actual_model_outputs"] = deepcopy(provider.raw_responses)
            row["actual_provider_transmissions"] = deepcopy(budget.model_requests[begin:])
            row["candidate"] = deepcopy(candidate)
            row["identity"] = _identity(provider.runtime)
            row["validation"] = deepcopy(candidate.get("validation", {}))
            row["review_status"] = "pending_human_review"
            row["publication_authorized"] = False
            success = is_complete_real_candidate(provider, wrapped, candidate,
                [{"transport_started": item.get("transport_started"), "status": item.get("local_proxy", {}).get("status"),
                  "identity_matches_runtime": item.get("identity_matches_proxy_policy"),
                  "endpoint_matches_proxy": item.get("identity_matches_proxy_policy")}
                 for item in budget.model_requests[begin:]])
            row["real_model_candidate_success"] = success
            row["status"] = "full_graph_candidate_received" if success else "failed_or_degraded"
            try:
                regenerated_graph, _ = _apply_candidate(None, candidate)
                row["regenerated_graph"] = regenerated_graph
                row["graph_inventory"] = graph_inventory(regenerated_graph, goal_v2)
                row["delta_vs_comparison_basis"] = compare_graphs(comparison_graph, regenerated_graph)
                row["comparison_available"] = True
                if comparison_basis == "successful_local_revision_result":
                    row["delta_vs_local_revision"] = row["delta_vs_comparison_basis"]
            except Exception as error:
                row["materialization_failure_type"] = type(error).__name__
                row["comparison_available"] = False
            package = export_review_package(candidate, goal=goal_v2, base_graph=None, materials=materials,
                generation_identity=_identity(provider.runtime),
                attestation_key=(settings.review_attestation_key.encode()
                                 if len(settings.review_attestation_key.encode()) >= 32 else None))
            row["review_package"] = package
            row["body_claim_locators"] = build_claim_segment_locators(
                package, materials, [manifest for manifest in manifests
                                     if manifest.get("source_id") in {item["source_ref"]["source_id"] for item in materials}],
                candidate,
            )
            if success:
                break
        except Exception as error:
            row.update(status="failed", failure_type=type(error).__name__,
                actual_model_outputs=deepcopy(provider.raw_responses),
                actual_provider_transmissions=deepcopy(budget.model_requests[begin:]),
                real_model_candidate_success=False)
        regen_attempts += 1
        _write_json(report_dir / "report.json", stage_report)
        if budget.stop_reason:
            break

    stage_report["actual_model_attempts"] = sum(
        1 for item in budget.model_requests if item.get("phase") in {
            "local_requirement_revisions", "full_regeneration_controls"})
    stage_report["completed_local_revision_count"] = sum(
        row.get("real_model_candidate_success") is True for row in stage_report["local_revisions"])
    stage_report["successful_full_regeneration_count"] = sum(
        row.get("real_model_candidate_success") is True for row in stage_report["full_regeneration_controls"])
    stage_report["full_regeneration_comparison_completed"] = any(
        row.get("real_model_candidate_success") is True and row.get("comparison_available") is True
        for row in stage_report["full_regeneration_controls"])
    stage_report["status"] = "completed_with_pending_semantics" if stage_report["full_regeneration_comparison_completed"] else "incomplete"
    stage_report["stop_reason"] = budget.stop_reason
    _write_json(report_dir / "report.json", stage_report)
    return stage_report


def _case_source_ids(case_id: str):
    return {
        "python-containers": (("Python Lists", "py-lists"), ("Python intro", "py-intro")),
        "python-csv": (("Python Lists", "py-lists"), ("Python csv", "py-csv")),
        "javascript-promise": (("MDN Promise", "js-promise"),),
    }[case_id]


def _revised_goal(case_id: str, original: Mapping[str, Any]):
    goal = deepcopy(dict(original))
    goal["goal_version"] = int(goal.get("goal_version", 1)) + 1
    boundary = goal["spec"].setdefault("boundary", {})
    included = list(boundary.get("included_topics", []))
    requests = {
        "python-containers": ("元组遍历", "把元组遍历也加入范围，列表和字典的原有范围保持不变。"),
        "python-csv": ("处理空单元格", "把处理 CSV 空单元格也加入范围，现有读取范围保持不变。"),
        "javascript-promise": ("Promise 错误处理与 finally", "把 Promise 错误处理与 finally 也加入范围，现有异步范围保持不变。"),
    }
    addition, instruction = requests[case_id]
    if addition not in included:
        included.append(addition)
    boundary["included_topics"] = included
    exclusions = list(boundary.get("excluded_topics", []))
    boundary["excluded_topics"] = exclusions
    instruction += " 继续排除：" + ("、".join(exclusions) if exclusions else "无额外排除")
    return goal, instruction


def _attach_global_ids(report: dict[str, Any], phase: str, budget: LiveBudget):
    global_rows = [row for row in budget.model_requests if row.get("phase") == phase]
    local_rows = report.get("provider_http_requests", [])
    for local, global_row in zip(local_rows, global_rows):
        local["global_request_id"] = global_row["global_request_id"]
        local["upstream_attempt"] = deepcopy(global_row.get("upstream"))
        if global_row.get("case_id") is None and isinstance(local.get("case_id"), str):
            global_row["case_id"] = local["case_id"]
        if global_row.get("turn_index") is None and type(local.get("turn_index")) is int:
            global_row["turn_index"] = local["turn_index"]
    report["global_request_ids"] = [row["global_request_id"] for row in global_rows]
    return report


def run_live(*, output_root: Path | None = None,
             resume_goal_case: str | None = None,
             skip_goal: bool = False,
             resume_graph_case_ids: list[str] | None = None,
             resume_revisions_from: str | Path | None = None) -> tuple[int, Path]:
    """Execute all model stages serially behind one global gate."""
    sys.path[:0] = [str(ROOT / "apps/api/src"), str(ROOT / "apps/api/tests"),
                    str(ROOT / "algorithms/src"), str(ROOT), str(ROOT / "algorithms/evaluation")]
    from skillsmap.core.config import Settings
    from skillsmap.integrations.ai_provider import AIRuntime, WORKBUDDY_MODEL as SELECTED_MODEL
    from unittest.mock import patch
    ai_provider_module = importlib.import_module("skillsmap.integrations.ai_provider")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    root = Path(output_root or ROOT / "artifacts/reports") / ("workbuddy-algorithm-" + run_id)
    root.mkdir(parents=True, exist_ok=False)
    report_path = root / "report.json"
    resume_revision_path = None
    resume_revision_case_ids = None
    if resume_revisions_from is not None:
        try:
            resume_revision_path, resume_revision_case_ids = load_resumable_graph_report(resume_revisions_from)
        except Exception as error:
            _write_json(report_path, {"status": "blocked_invalid_revision_resume",
                "failure_type": type(error).__name__, "actual_model_attempts": 0,
                "actual_source_attempts": 0, "search_requests": 0})
            return 2, root
        if not skip_goal or resume_goal_case is not None or resume_graph_case_ids is not None:
            _write_json(report_path, {"status": "blocked_conflicting_resume_modes",
                "actual_model_attempts": 0, "actual_source_attempts": 0, "search_requests": 0})
            return 2, root
    try:
        settings = Settings.environment()
    except Exception as error:
        _write_json(report_path, {"status": "blocked_settings", "failure_type": type(error).__name__,
            "actual_model_attempts": 0, "actual_source_attempts": 0, "search_requests": 0})
        return 2, root

    if skip_goal and resume_goal_case is not None:
        _write_json(report_path, {"status": "blocked_conflicting_resume_modes",
            "actual_model_attempts": 0, "actual_source_attempts": 0, "search_requests": 0})
        return 2, root
    selected_goal_case = None
    selected_goal_turn_cap = 0 if skip_goal else None
    if resume_goal_case is not None:
        frozen_cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["frozen_model_cases"]
        selected_goal_case = next((case for case in frozen_cases
                                   if case.get("case_id") == resume_goal_case), None)
        if selected_goal_case is None:
            _write_json(report_path, {"status": "blocked_unknown_resume_case",
                "failure_type": "UnknownFrozenCase", "actual_model_attempts": 0,
                "actual_source_attempts": 0, "search_requests": 0})
            return 2, root
        selected_goal_turn_cap = len(selected_goal_case["messages"])
    frozen_graph_ids = ["python-containers", "python-csv", "javascript-promise"]
    if resume_revision_case_ids is not None:
        selected_graph_ids = resume_revision_case_ids
    else:
        selected_graph_ids = list(resume_graph_case_ids) if resume_graph_case_ids is not None else frozen_graph_ids
    if (not selected_graph_ids or len(selected_graph_ids) != len(set(selected_graph_ids))
            or set(selected_graph_ids) - set(frozen_graph_ids)):
        _write_json(report_path, {"status": "blocked_unknown_graph_case",
            "actual_model_attempts": 0, "actual_source_attempts": 0, "search_requests": 0})
        return 2, root
    selected_graph_selector = ",".join(selected_graph_ids) if resume_graph_case_ids is not None else None

    if (settings.ai_provider != "workbuddy" or settings.search_provider != "workbuddy"
            or not settings.ai_enabled or settings.algorithm_mode != "member_b_live"
            or not settings.workbuddy_api_key):
        _write_json(report_path, {"status": "blocked_not_configured",
            "provider": settings.ai_provider, "model": SELECTED_MODEL,
            "algorithm_mode": settings.algorithm_mode, "ai_enabled": bool(settings.ai_enabled),
            "actual_model_attempts": 0, "actual_source_attempts": 0,
            "blocked_reason": "WorkBuddy member_b_live settings are not enabled"})
        return 2, root

    existing_proxy_probe = probe_existing_loopback_proxy(settings)
    reports_root = Path(output_root or ROOT / "artifacts/reports")
    prior_usage = collect_prior_budget_usage(reports_root, exclude=root)
    plan = offline_budget_plan(graph_attempts=settings.graph_max_attempts,
                               goal_turn_cap=selected_goal_turn_cap,
                               graph_case_ids=selected_graph_ids,
                               skip_initial_graph=resume_revision_path is not None)
    if skip_goal:
        plan["goal_execution_mode"] = "skip_previously_attempted_goal_stage"
    elif selected_goal_case is not None:
        plan["goal_execution_mode"] = "single_unattempted_frozen_case_continuation"
    if selected_goal_case is not None:
        plan["selected_goal_case_ids"] = [selected_goal_case["case_id"]]
    if resume_graph_case_ids is not None:
        plan["graph_execution_mode"] = "selected_not_yet_attempted_graph_cases"
        plan["selected_graph_case_ids"] = selected_graph_ids
    if resume_revision_path is not None:
        plan["graph_execution_mode"] = "reuse_saved_initial_candidate_then_run_revisions"
        plan["selected_graph_case_ids"] = selected_graph_ids
        plan["resumed_initial_graph_report"] = str(resume_revision_path)
    allocate_remaining_budget(plan, prior_usage["prior_model_attempts"])
    plan["prior_source_download_attempts"] = prior_usage["prior_source_attempts"]
    plan["remaining_global_source_download_attempts"] = max(
        0, SOURCE_CAP - prior_usage["prior_source_attempts"])
    plan["prior_source_ids_not_to_retry"] = prior_usage["prior_source_ids"]
    phase_caps = plan["model_attempt_phase_caps"]
    remaining_model_cap = max(0, MODEL_CAP - prior_usage["prior_model_attempts"])
    remaining_source_cap = max(0, SOURCE_CAP - prior_usage["prior_source_attempts"])
    if sum(phase_caps.values()) > remaining_model_cap:
        raise AssertionError("precomputed phases exceed the shared hard limit")
    source_bundle = ROOT / "artifacts/reports/extended-acceptance-20261009T092552Z"
    _write_json(report_path, {"status": "budget_prepared", "budget_plan": plan,
        "provider": "workbuddy", "model": SELECTED_MODEL,
        "configured_endpoint_host": urlsplit(settings.workbuddy_base_url).hostname,
        "existing_configured_proxy": existing_proxy_probe,
        "prior_budget_reports": prior_usage["prior_report_paths"],
        "source_snapshot_bundle": str(source_bundle) if source_bundle.exists() else None,
        "goal_execution_mode": plan.get("goal_execution_mode", "all_frozen_cases"),
        "selected_goal_case_ids": plan.get("selected_goal_case_ids"),
        "graph_execution_mode": plan.get("graph_execution_mode", "all_frozen_cases"),
        "selected_graph_case_ids": plan.get("selected_graph_case_ids", plan.get("graph_case_ids")),
        "resumed_initial_graph_report": str(resume_revision_path) if resume_revision_path else None,
        "daily_database_written": False, "api_worker_started": False,
        "raw_outputs_are_local_only": True, "semantic_accuracy_claim": None,
        "actual_model_attempts": 0, "actual_source_attempts": 0,
        "upstream_request_attempts": 0, "search_requests": 0, "token_totals": None})
    if remaining_model_cap <= 0:
        _write_json(report_path, {"status": "blocked_task_model_budget_exhausted",
            "budget_plan": plan, "prior_budget_reports": prior_usage["prior_report_paths"],
            "actual_model_attempts": 0, "actual_source_attempts": 0, "search_requests": 0})
        return 2, root
    budget = LiveBudget(report_path=root / "global-budget.json", model_cap=remaining_model_cap,
                        source_cap=remaining_source_cap, phase_caps=phase_caps,
                        prior_model_attempts=prior_usage["prior_model_attempts"],
                        prior_source_attempts=prior_usage["prior_source_attempts"],
                        prior_source_ids=set(prior_usage["prior_source_ids"]),
                        prior_report_paths=prior_usage["prior_report_paths"])

    # Start the existing proxy application on an isolated loopback port. This
    # measures its upstream hop without stopping or reconfiguring a listener.
    existing_proxy_healthy = existing_proxy_probe.get("health_checked") is True
    proxy = MeteredProxy(settings, budget)
    try:
        proxy.start()
    except Exception as error:
        _write_json(report_path, {"status": "proxy_start_failed", "failure_type": type(error).__name__,
            "existing_configured_proxy_healthy": existing_proxy_healthy, "actual_model_attempts": 0,
            "actual_source_attempts": 0, "search_requests": 0})
        return 2, root
    _write_json(root / "proxy-readiness.json", {**proxy.readiness,
        "existing_configured_proxy_healthy": existing_proxy_healthy,
        "existing_configured_proxy": existing_proxy_probe,
        "measurement_proxy_host": "127.0.0.1",
        "measurement_proxy_uses_existing_create_proxy": True})
    if not proxy.readiness.get("ready"):
        proxy.stop()
        _write_json(report_path, {"status": "blocked_proxy_or_login_not_ready",
            "provider": "workbuddy", "model": SELECTED_MODEL,
            "existing_configured_proxy_healthy": existing_proxy_healthy,
            "proxy_readiness": proxy.readiness, "actual_model_attempts": 0,
            "actual_source_attempts": 0, "search_requests": 0,
            "reason": "WorkBuddy desktop login or local proxy authentication must be restored by the user"})
        return 2, root

    settings = replace(settings, workbuddy_base_url=proxy.base_url, run_worker=False)
    local_opener_patch = patch.object(ai_provider_module, "proxy_open", strict_loopback_opener)
    local_opener_patch.start()
    runtime_status = AIRuntime(settings).status()
    if not runtime_status.get("text_ready") or runtime_status.get("provider") != "workbuddy":
        proxy.stop()
        local_opener_patch.stop()
        _write_json(report_path, {"status": "blocked_runtime_identity", "provider": "workbuddy",
            "model": SELECTED_MODEL, "runtime_ready": False, "actual_model_attempts": 0,
            "actual_source_attempts": 0})
        return 2, root

    original_post = AIRuntime._post
    def globally_metered_post(runtime, endpoint, key, payload, *, label, timeout=None, stage="text"):
        runtime_case_id = getattr(runtime, "_skillsmap_acceptance_case_id", None)
        if runtime_case_id is not None:
            budget.set_case(runtime_case_id, getattr(runtime, "_skillsmap_acceptance_turn_index", None))
        request_id = budget.begin_model_request(provider=runtime.provider_id, model=runtime.text_model,
            endpoint=endpoint, base_url=runtime.settings.workbuddy_base_url,
            payload=payload, label=label)
        started = perf_counter()
        http_status = None
        try:
            result = original_post(runtime, endpoint, key, payload, label=label, timeout=timeout, stage=stage)
            response_usage = result.get("usage") if isinstance(result, Mapping) else None
            budget.finish_model_request(request_id, status="response_received",
                                        elapsed_seconds=perf_counter() - started, http_status=200,
                                        usage=response_usage)
            return result
        except Exception as error:
            http_status = getattr(error, "status", None)
            if http_status is None:
                http_status = getattr(error, "status_code", None)
            budget.finish_model_request(request_id, status="transport_failed",
                elapsed_seconds=perf_counter() - started, http_status=http_status, error=error)
            stop_reason = terminal_workbuddy_failure_reason(error)
            if stop_reason:
                budget.stop_reason = stop_reason
                budget.persist()
            raise

    # Runner-specific wrappers remain in place and call this shared guard as
    # their only transport. There is no retry at either HTTP layer.
    from algorithms.evaluation import run_goal_quality_acceptance as goal_runner
    from algorithms.evaluation import run_extended_acceptance as graph_runner
    # The evaluation directory is also a script path in the supported CLI mode.
    if not hasattr(goal_runner, "run_full_rounds"):
        import run_goal_quality_acceptance as goal_runner
    if not hasattr(graph_runner, "run"):
        import run_extended_acceptance as graph_runner

    overall: dict[str, Any] = {
        "status": "running", "run_id": run_id, "provider": "workbuddy", "model": SELECTED_MODEL,
        "measurement_proxy_base_url": proxy.base_url,
        "existing_configured_proxy_healthy": existing_proxy_healthy,
        "proxy_readiness": proxy.readiness, "budget_plan": plan,
        "api_worker_started": False, "daily_database_written": False,
        "goal_phase": None, "initial_graph_phase": None, "revision_phase": None,
        "search_requests": 0, "token_totals": {"input_tokens": None, "output_tokens": None, "complete": False},
    }
    _write_json(report_path, overall)
    stop_all = False
    current_stage = "goal_full_rounds"
    try:
        if skip_goal:
            overall["goal_phase"] = {"status": "skipped_prior_attempted_stage",
                "selected_frozen_case_ids": [], "actual_model_requests": 0,
                "prior_goal_reports": prior_usage["prior_report_paths"],
                "reason": "No completed goal case was replayed during graph continuation."}
        else:
            budget.set_phase("goal_full_rounds")
            with patch.object(Settings, "environment", return_value=settings), patch.object(AIRuntime, "_post", globally_metered_post):
                if selected_goal_case is None:
                    goal_code = goal_runner.run_full_rounds(report_root=root)
                else:
                    goal_code = goal_runner.run_full_rounds(
                        report_root=root, case_ids=[selected_goal_case["case_id"]])
            goal_paths = sorted(root.glob("goal-quality-full-rounds-*/report.json"))
            goal_path = goal_paths[-1] if goal_paths else None
            goal_report = json.loads(goal_path.read_text(encoding="utf-8")) if goal_path else {}
            _attach_global_ids(goal_report, "goal_full_rounds", budget)
            if goal_path:
                _write_json(goal_path, goal_report)
            overall["goal_phase"] = {"exit_code": goal_code, "report": str(goal_path) if goal_path else None,
                                      "status": goal_report.get("status"),
                                      "selected_frozen_case_ids": goal_report.get("selected_frozen_case_ids"),
                                      "actual_model_requests": goal_report.get("actual_model_requests", 0),
                                      "mechanical_round_count": goal_report.get("mechanical_round_count", 0),
                                      "real_model_success_count": goal_report.get("real_model_success_count", 0),
                                      "semantic_review": "deferred_human_review"}
            if budget.stop_reason:
                stop_all = True

        if resume_revision_path is not None and not stop_all:
            saved_graph_report = json.loads(resume_revision_path.read_text(encoding="utf-8"))
            overall["initial_graph_phase"] = {
                "status": "resumed_saved_candidate_without_regeneration",
                "report": str(resume_revision_path), "model_requests_this_run": 0,
                "domain_cases": [{key: case.get(key) for key in (
                    "case_id", "status", "real_provider_success", "review_status",
                    "generation_identity", "domain_quality")}
                    for case in saved_graph_report.get("domain_cases", [])
                    if case.get("case_id") in selected_graph_ids],
            }
            current_stage = "local_revisions_and_full_regeneration_control"
            revision_report = run_revisions(root=root, initial_report_path=resume_revision_path,
                settings=settings, budget=budget, post_wrapper=globally_metered_post)
            overall["revision_phase"] = {"status": revision_report.get("status"),
                "report": str(root / "graph-revisions" / "report.json"),
                "local_revisions": revision_report.get("local_revisions", []),
                "full_regeneration_controls": revision_report.get("full_regeneration_controls", []),
                "full_regeneration_comparison_completed": revision_report.get("full_regeneration_comparison_completed")}
            if budget.stop_reason:
                stop_all = True
        elif not stop_all:
            current_stage = "initial_graph_generation_and_sources"
            budget.set_phase("initial_graph_generation")
            args = argparse.Namespace(live_fields=False, live_graphs=True, sources=True,
                                      field_cases=None, graph_cases=selected_graph_selector)
            try:
                with patch.object(AIRuntime, "_post", globally_metered_post):
                    graph_code = graph_runner.run(args, settings_loader=lambda: settings, report_root=root,
                                                  global_budget=budget,
                                                  source_snapshot_bundle=source_bundle if source_bundle.exists() else None)
            except Exception as error:
                partial_paths = sorted(root.glob("extended-acceptance-*/report.json"))
                if partial_paths:
                    partial_path = partial_paths[-1]
                    partial = json.loads(partial_path.read_text(encoding="utf-8"))
                    partial["status"] = "runner_exception"
                    partial["runner_failure"] = {"type": type(error).__name__,
                                                  "frames": _safe_exception_frames(error)}
                    partial["actual_model_http_requests"] = sum(
                        row.get("transport_started") is True for row in partial.get("provider_http_requests", []))
                    partial["actual_model_chat_attempts"] = len(partial.get("calls", []))
                    _attach_global_ids(partial, "initial_graph_generation", budget)
                    _write_json(partial_path, partial)
                raise
            graph_paths = sorted(root.glob("extended-acceptance-*/report.json"))
            graph_path = graph_paths[-1] if graph_paths else None
            graph_report = json.loads(graph_path.read_text(encoding="utf-8")) if graph_path else {}
            _attach_global_ids(graph_report, "initial_graph_generation", budget)
            if graph_path:
                _write_json(graph_path, graph_report)
            overall["initial_graph_phase"] = {"exit_code": graph_code,
                "report": str(graph_path) if graph_path else None, "status": graph_report.get("status"),
                "model_success_count": graph_report.get("model_success_count", 0),
                "model_failure_count": graph_report.get("model_failure_count", 0),
                "source_failure": graph_report.get("source_failure"),
                "sources": graph_report.get("sources", []), "domain_cases": graph_report.get("domain_cases", [])}
            if budget.stop_reason:
                stop_all = True
            elif graph_path and graph_report.get("sources") and graph_report.get("domain_cases"):
                current_stage = "local_revisions_and_full_regeneration_control"
                revision_report = run_revisions(root=root, initial_report_path=graph_path,
                                                settings=settings, budget=budget,
                                                post_wrapper=globally_metered_post)
                overall["revision_phase"] = {"status": revision_report.get("status"),
                    "report": str(root / "graph-revisions" / "report.json"),
                    "local_revisions": revision_report.get("local_revisions", []),
                    "full_regeneration_controls": revision_report.get("full_regeneration_controls", []),
                    "full_regeneration_comparison_completed": revision_report.get("full_regeneration_comparison_completed")}
            else:
                overall["revision_phase"] = {"status": "not_run",
                    "reason": "No complete source snapshot or initial graph candidate was available."}
    except Exception as error:
        overall["unexpected_failure"] = {"type": type(error).__name__, "stage": current_stage,
                                          "frames": _safe_exception_frames(error)}
        if not budget.stop_reason:
            budget.stop_reason = "acceptance_runner_failure"
    finally:
        proxy.stop()
        local_opener_patch.stop()

    model_rows = budget.model_requests
    token_totals = aggregate_global_usage(model_rows)
    overall.update({
        "status": "completed_with_review_pending" if not budget.stop_reason and overall.get("revision_phase", {}).get("full_regeneration_comparison_completed")
                  else "incomplete_or_blocked",
        "global_budget": str(root / "global-budget.json"),
        "actual_model_request_attempts": len(model_rows),
        "actual_loopback_proxy_requests": sum(row.get("transport_started") is True for row in model_rows),
        "actual_upstream_workbuddy_requests": sum(row.get("transport_started") is True
                                                  for row in budget.upstream_requests),
        "actual_source_download_attempts": len(budget.source_requests),
        "cumulative_task_model_request_attempts": prior_usage["prior_model_attempts"] + len(model_rows),
        "cumulative_task_source_download_attempts": prior_usage["prior_source_attempts"] + len(budget.source_requests),
        "actual_source_https_requests": sum(row.get("upstream", {}).get("transport_started") is True
                                            for row in budget.source_requests),
        "search_requests": 0, "automatic_transport_retries": 0,
        "model_concurrency": 1, "stop_reason": budget.stop_reason,
        "token_totals": token_totals,
    })
    budget.data["status"] = overall["status"]
    budget.persist()
    _write_json(report_path, overall)
    _write_json(root / "local-proxy-and-upstream-reconciliation.json", {
        "local_proxy_attempts": model_rows,
        "upstream_workbuddy_attempts": budget.upstream_requests,
        "source_download_attempts": budget.source_requests,
        "blocked_actions": budget.blocked_actions,
        "accounted_once_per_logical_model_request": True,
    })
    (root / "README.md").write_text(
        "# WorkBuddy算法真实联测\n\n"
        f"- Provider/model：workbuddy / {SELECTED_MODEL}\n"
        f"- 本次模型尝试：{overall['actual_model_request_attempts']}；"
        f"累计模型尝试：{overall['cumulative_task_model_request_attempts']}/{MODEL_CAP}；"
        f"上游请求：{overall['actual_upstream_workbuddy_requests']}；"
        f"本次正文下载：{overall['actual_source_download_attempts']}；"
        f"累计正文下载：{overall['cumulative_task_source_download_attempts']}/{SOURCE_CAP}；"
        f"usage：{token_totals}。\n"
        "- 搜索与自动传输重试：0；并发：1。\n"
        "- 图候选及复核包均保持待人工语义审核；机械检查、模型自查与正文定位不等于领域正确性。\n",
        encoding="utf-8")
    return (0 if overall["status"] == "completed_with_review_pending" else 1), root


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="Explicitly run one sequential <=60 WorkBuddy model request session and <=4 pinned body downloads")
    parser.add_argument("--validate-only", action="store_true",
                        help="Offline plan preview; no private Settings, network, proxy or database access")
    parser.add_argument("--resume-goal-case", metavar="CASE_ID",
                        help="Run one selected frozen goal case, then graph phases; for a previously blocked turn only")
    parser.add_argument("--skip-goal", action="store_true",
                        help="Do not replay goal turns already accounted for in earlier global ledgers")
    parser.add_argument("--resume-graph-cases", metavar="CASE_IDS",
                        help="Comma-separated frozen graph cases not previously sent; selected cases only")
    parser.add_argument("--resume-revisions-from", metavar="REPORT_JSON",
                        help="Reuse a saved live initial-graph report and run its local revision/full-regeneration stages only")
    args = parser.parse_args(argv)
    if args.live and args.validate_only:
        parser.error("--live and --validate-only cannot be combined")
    continuation_requested = (args.resume_goal_case or args.skip_goal or args.resume_graph_cases
                               or args.resume_revisions_from)
    if continuation_requested and not (args.live or args.validate_only):
        parser.error("continuation flags require --live or --validate-only")
    if args.skip_goal and args.resume_goal_case:
        parser.error("--skip-goal and --resume-goal-case cannot be combined")
    if args.resume_revisions_from and (not args.skip_goal or args.resume_goal_case or args.resume_graph_cases):
        parser.error("--resume-revisions-from requires --skip-goal and cannot be combined with other resume selectors")
    graph_ids = None
    if args.resume_graph_cases:
        graph_ids = [value.strip() for value in args.resume_graph_cases.split(",") if value.strip()]
        if not args.skip_goal:
            parser.error("--resume-graph-cases requires --skip-goal to prevent goal replay")
    revision_resume_path = None
    revision_graph_ids = None
    if args.resume_revisions_from:
        try:
            revision_resume_path, revision_graph_ids = load_resumable_graph_report(args.resume_revisions_from)
        except Exception as error:
            parser.error(f"invalid --resume-revisions-from report: {type(error).__name__}")
    if args.live:
        code, root = run_live(resume_goal_case=args.resume_goal_case,
                              skip_goal=args.skip_goal,
                              resume_graph_case_ids=graph_ids,
                              resume_revisions_from=revision_resume_path)
        print(f"REPORT {root}")
        return code
    goal_turn_cap = 0 if args.skip_goal else None
    if args.resume_goal_case:
        frozen_cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["frozen_model_cases"]
        selected = next((case for case in frozen_cases if case.get("case_id") == args.resume_goal_case), None)
        if selected is None:
            parser.error("--resume-goal-case must name a frozen case ID")
        goal_turn_cap = len(selected["messages"])
    plan = offline_budget_plan(goal_turn_cap=goal_turn_cap,
        graph_case_ids=revision_graph_ids if revision_resume_path is not None else graph_ids,
        skip_initial_graph=revision_resume_path is not None)
    if args.skip_goal:
        plan["goal_execution_mode"] = "skip_previously_attempted_goal_stage"
    if graph_ids is not None:
        plan["graph_execution_mode"] = "selected_not_yet_attempted_graph_cases"
        plan["selected_graph_case_ids"] = graph_ids
    if revision_resume_path is not None:
        plan["graph_execution_mode"] = "reuse_saved_initial_candidate_then_run_revisions"
        plan["selected_graph_case_ids"] = revision_graph_ids
        plan["resumed_initial_graph_report"] = str(revision_resume_path)
    if args.resume_goal_case:
        plan["goal_execution_mode"] = "single_unattempted_frozen_case_continuation"
        plan["selected_goal_case_ids"] = [args.resume_goal_case]
    prior = collect_prior_budget_usage(ROOT / "artifacts/reports")
    allocate_remaining_budget(plan, prior["prior_model_attempts"])
    plan["prior_source_download_attempts"] = prior["prior_source_attempts"]
    plan["remaining_global_source_download_attempts"] = max(
        0, SOURCE_CAP - prior["prior_source_attempts"])
    plan["prior_source_ids_not_to_retry"] = prior["prior_source_ids"]
    plan["prior_budget_reports"] = prior["prior_report_paths"]
    plan.update({"status": "offline_budget_preflight_passed", "private_settings_loaded": False,
                 "model_requests": 0, "source_requests": 0})
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
