"""Loopback model proxy based on Tom6814/WorkBuddy2API's wire protocol.

Upstream: https://github.com/Tom6814/WorkBuddy2API (MIT).
Reuse the user's desktop login read-only. Never log credentials, model text or
provider error bodies; no transport retries or shared upstream conversation ID.
The bounded search endpoint mirrors the desktop's ordinary web-search tool;
other desktop tools and financial/agentic search are not forwarded.
"""
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import ssl
from threading import Lock
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from skillsmap.core.config import Settings

MODEL = "deepseek-v4.1-flash"
UPSTREAM_HOST = "copilot.tencent.com"
CHAT_PATH = "/v2/chat/completions"
SEARCH_PATH = "/agenttool/v1/search"
# Wire identity verified against the installed desktop on 2026-10-10. This is
# protocol metadata, not a promise about the user's future installed version.
DESKTOP_VERSION = "5.3.14"
SEARCH_RESPONSE_LIMIT = 1048576
_slot = Lock()
_last_request = 0.0


def desktop_auth_path(settings):
    if settings.workbuddy_auth_file:
        return Path(settings.workbuddy_auth_file)
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info",
        Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming"))) / "CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info",
        Path.home() / "Library/Application Support/CodeBuddyExtension/Data/Public/auth/workbuddy-desktop.info",
        Path.home() / ".workbuddy/auth/workbuddy-desktop.info",
    ]
    return next((p for p in candidates if p.is_file()), candidates[0])


def load_login(settings):
    try:
        path = desktop_auth_path(settings)
        if path.stat().st_size > 131072:
            raise ValueError()
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        token = value["auth"]["accessToken"]
        if not isinstance(token, str) or not token or any(x in token for x in "\r\n"):
            raise ValueError()
        return value
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "WorkBuddy login unavailable; sign in to the desktop app") from None


def auth_headers(login, model):
    auth, account = login["auth"], login.get("account", {})
    headers = {
        "Authorization": "Bearer " + auth["accessToken"],
        "X-User-Id": str(account.get("uid", "")), "X-Product": "SaaS",
        "X-Request-ID": uuid.uuid4().hex, "X-Trace-ID": uuid.uuid4().hex,
        "X-Model-ID": model, "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    for field, name in [(auth.get("domain"), "X-Domain"), (account.get("enterpriseId"), "X-Enterprise-Id")]:
        if field and isinstance(field, str) and not any(x in field for x in "\r\n"):
            headers[name] = field
    return headers


def collect_sse(response):
    content, reasoning, usage, tools, annotations = [], [], {}, {}, []
    finished, finish, consumed = False, None, 0
    while True:
        line = response.readline(1048577)
        if not line:
            break
        consumed += len(line)
        if len(line) > 1048576 or consumed > 4 * 1048576:
            raise HTTPException(502, "WorkBuddy response exceeded the allowed size")
        if not line.startswith(b"data:"):
            continue  # conversationId events are deliberately not reused.
        raw = line[5:].strip()
        if raw == b"[DONE]":
            finished = True
            break
        try:
            chunk = json.loads(raw)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(chunk, dict):
            continue
        if chunk.get("error"):
            raise HTTPException(502, "WorkBuddy upstream reported a request failure")
        if isinstance(chunk.get("usage"), dict):
            usage.update(chunk["usage"])
        for choice in chunk.get("choices", []):
            delta = choice.get("delta") or choice.get("message") or {}
            for key, target in [("content", content), ("reasoning_content", reasoning)]:
                value = delta.get(key)
                if isinstance(value, str):
                    target.append(value)
            if isinstance(delta.get("annotations"), list):
                annotations.extend(delta["annotations"][:20])
            for tool in delta.get("tool_calls") or []:
                index = tool.get("index", 0)
                item = tools.setdefault(index, {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
                if tool.get("id"):
                    item["id"] = tool["id"]
                if tool.get("type"):
                    item["type"] = tool["type"]
                function = tool.get("function") or {}
                if function.get("name"):
                    item["function"]["name"] = function["name"]
                item["function"]["arguments"] += function.get("arguments") or ""
            finish = choice.get("finish_reason") or finish
    if not finished and not finish:
        raise HTTPException(502, "WorkBuddy response ended before completion")
    message = {"role": "assistant", "content": "".join(content)}
    if reasoning:
        message["reasoning_content"] = "".join(reasoning)
    if tools:
        message["tool_calls"] = list(tools.values())
    if annotations:
        message["annotations"] = annotations
    if not message["content"].strip() and not tools:
        raise HTTPException(502, "WorkBuddy did not return an answer")
    return {"choices": [{"index": 0, "message": message, "finish_reason": finish or "stop"}], "usage": usage}


def upstream_chat(body, settings, *, connection_factory=None):
    global _last_request
    model = body.get("model")
    if model != MODEL:
        raise HTTPException(422, "Only the configured DeepSeek-V4.1-Flash model is allowed")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages or len(messages) > 60:
        raise HTTPException(422, "messages must be a nonempty bounded list")
    maximum = body.get("max_tokens", 3000)
    if type(maximum) is not int or not 1 <= maximum <= 32768:
        raise HTTPException(422, "Invalid max_tokens")
    effort = body.get("reasoning_effort", "none")
    if effort not in ("none", "low", "medium", "high", "max"):
        raise HTTPException(422, "Invalid reasoning_effort")
    # Never forward unknown authentication/identity or upstream context fields.
    payload = {k: body[k] for k in ("messages", "max_tokens", "temperature", "tools", "tool_choice", "response_format") if k in body}
    payload.update(model=model, stream=True, reasoning_effort=effort)
    login = load_login(settings)
    if not _slot.acquire(blocking=False):
        raise HTTPException(429, "WorkBuddy proxy is handling another request")
    connection = None
    try:
        time.sleep(max(0, 1.5 - (time.monotonic() - _last_request)))
        _last_request = time.monotonic()
        connection = (connection_factory or http.client.HTTPSConnection)(
            UPSTREAM_HOST, context=ssl.create_default_context(), timeout=settings.ai_reasoning_timeout_seconds)
        connection.request("POST", CHAT_PATH, body=json.dumps(payload, ensure_ascii=False).encode(), headers=auth_headers(login, model))
        response = connection.getresponse()
        if response.status != 200:
            status = response.status if response.status in (401, 403, 402, 429) else 502
            raise HTTPException(status, "WorkBuddy upstream rejected the request; check login, account access or quota")
        result = collect_sse(response)
        return {"id": "chatcmpl-" + uuid.uuid4().hex, "object": "chat.completion", "created": int(time.time()), "model": model, **result}
    except (OSError, http.client.HTTPException):
        raise HTTPException(502, "WorkBuddy upstream connection failed") from None
    finally:
        if connection:
            connection.close()
        _slot.release()


def _search_failure(status, reason, message, provider_code=None):
    detail = {"message": message, "reason": reason}
    # Codes may be useful for diagnosis, but never copy provider prose, queries,
    # request IDs, auth headers or arbitrary JSON into errors.
    if ((type(provider_code) is int or isinstance(provider_code, str))
            and re.fullmatch(r"[0-9]{4,6}", str(provider_code))):
        detail["provider_code"] = str(provider_code)
    raise HTTPException(status, detail)


def search_headers(login):
    headers = auth_headers(login, MODEL)
    headers.pop("X-Model-ID", None)
    headers.update({
        "Accept": "application/json", "Content-Type": "application/json; charset=utf-8",
        "X-Requested-With": "XMLHttpRequest", "User-Agent": "WorkBuddy/" + DESKTOP_VERSION,
        "X-Agent-Intent": "craft", "X-IDE-Type": "WorkBuddy", "X-IDE-Name": "WorkBuddy",
        "X-IDE-Version": DESKTOP_VERSION, "X-Product-Version": DESKTOP_VERSION,
        "X-Conversation-ID": uuid.uuid4().hex,
        "X-Conversation-Request-ID": uuid.uuid4().hex,
        "X-Conversation-Message-ID": uuid.uuid4().hex,
    })
    return headers


def search_payload(body):
    query = body.get("query")
    maximum = body.get("max_results", 5)
    if (not isinstance(query, str) or not 2 <= len(query.strip()) <= 2000
            or any(ord(char) < 32 or ord(char) == 127 for char in query)):
        raise HTTPException(422, "query must be a bounded nonempty search phrase")
    if type(maximum) is not int or not 1 <= maximum <= 5:
        raise HTTPException(422, "max_results must be between 1 and 5")
    payload = {"query": query.strip(), "type": "text2text", "max_results": maximum}
    if "allowed_domains" in body:
        domains = body["allowed_domains"]
        if (not isinstance(domains, list) or len(domains) > 20 or any(
                not isinstance(domain, str) or len(domain) > 253
                or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", domain)
                for domain in domains)):
            raise HTTPException(422, "Invalid allowed_domains")
        if domains:
            payload["allowed_domains"] = domains
    if "freshness" in body:
        freshness = body["freshness"]
        if not isinstance(freshness, str) or not re.fullmatch(r"(?:d(?:[1-9]|[12]\d|30)?|m(?:[1-9]|1[0-2])?|y[1-5]?)", freshness):
            raise HTTPException(422, "Invalid freshness")
        payload["freshness"] = freshness
    return payload


def collect_search(response, maximum):
    raw = response.read(SEARCH_RESPONSE_LIMIT + 1)
    if len(raw) > SEARCH_RESPONSE_LIMIT:
        _search_failure(502, "invalid_output", "WorkBuddy search response exceeded the allowed size")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError):
        _search_failure(502, "invalid_output", "WorkBuddy search did not return valid JSON")
    if not isinstance(value, dict):
        _search_failure(502, "invalid_output", "WorkBuddy search response must be an object")
    code = value.get("code")
    if code not in (None, 0, "0", "") or type(code) is bool:
        # The provider's message is inspected only for safe classification.
        # It is never returned to clients, written to logs or used as content.
        message = value.get("msg", "")
        hint = message.casefold() if isinstance(message, str) else ""
        if code in (15001, "15001", 402, "402") or any(x in hint for x in ("quota", "balance", "credits", "额度", "余额", "配额", "次数用尽")):
            _search_failure(402, "quota", "WorkBuddy search quota is unavailable or exhausted", code)
        if code in (401, "401") or any(x in hint for x in ("unauthorized", "authentication", "未授权", "鉴权", "未登录")):
            _search_failure(401, "auth", "WorkBuddy search authentication was rejected; check desktop login", code)
        if code in (403, "403") or any(x in hint for x in ("forbidden", "permission", "无权限")):
            _search_failure(403, "model_permission", "WorkBuddy search access was denied; check account permissions", code)
        if code in (429, "429") or any(x in hint for x in ("rate limit", "too many", "频率", "限流", "过于频繁")):
            _search_failure(429, "busy", "WorkBuddy search was rate limited; try again later", code)
        _search_failure(502, "invalid_output", "WorkBuddy search provider rejected the request", code)
    results = value.get("results")
    if not isinstance(results, list) or len(results) > 20:
        _search_failure(502, "invalid_output", "WorkBuddy search returned invalid results")
    provider = value.get("provider", "")
    if not isinstance(provider, str) or len(provider) > 128 or any(ord(c) < 32 for c in provider):
        _search_failure(502, "invalid_output", "WorkBuddy search returned an invalid provider")
    cleaned = []
    for item in results:
        if not isinstance(item, dict):
            _search_failure(502, "invalid_output", "WorkBuddy search returned an invalid result entry")
        entry = {}
        for field, limit in (("title", 1000), ("url", 4096), ("snippet", 12000), ("site", 512), ("favicon", 4096)):
            field_value = item.get(field, "")
            if not isinstance(field_value, str) or len(field_value) > limit:
                _search_failure(502, "invalid_output", "WorkBuddy search returned an invalid result field")
            if field in ("title", "url", "snippet") or field_value:
                entry[field] = field_value
        cleaned.append(entry)
    stats = {}
    for field in ("total_results", "response_time_ms"):
        field_value = value.get(field, 0)
        if type(field_value) not in (int, float) or not 0 <= field_value <= 10 ** 12:
            _search_failure(502, "invalid_output", "WorkBuddy search returned invalid statistics")
        stats[field] = field_value
    return {"provider": provider, "results": cleaned[:maximum], **stats}


def upstream_search(body, settings, *, connection_factory=None):
    """Execute only the desktop's ordinary search, once, with bounded output."""
    global _last_request
    payload = search_payload(body)
    try:
        login = load_login(settings)
    except HTTPException:
        _search_failure(503, "not_configured", "WorkBuddy login unavailable; sign in to the desktop app")
    if not _slot.acquire(blocking=False):
        _search_failure(429, "busy", "WorkBuddy proxy is handling another request")
    connection = None
    try:
        time.sleep(max(0, 1.5 - (time.monotonic() - _last_request)))
        _last_request = time.monotonic()
        connection = (connection_factory or http.client.HTTPSConnection)(
            UPSTREAM_HOST, context=ssl.create_default_context(), timeout=20)
        connection.request("POST", SEARCH_PATH, body=json.dumps(payload, ensure_ascii=False).encode(), headers=search_headers(login))
        response = connection.getresponse()
        if response.status != 200:
            status = response.status if response.status in (401, 403, 402, 429) else 502
            reason = {401: "auth", 403: "model_permission", 402: "quota", 429: "busy"}.get(status, "network")
            _search_failure(status, reason, "WorkBuddy search request was rejected; check login, account access or quota")
        return collect_search(response, payload["max_results"])
    except TimeoutError:
        _search_failure(504, "timeout", "WorkBuddy search request timed out")
    except (OSError, http.client.HTTPException):
        _search_failure(502, "network", "WorkBuddy search connection failed")
    finally:
        if connection:
            connection.close()
        _slot.release()


def create_proxy(settings=None):
    settings = settings or Settings.environment()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def authorize(request):
        key = settings.workbuddy_api_key
        if not key or not hmac.compare_digest(request.headers.get("authorization", ""), "Bearer " + key):
            raise HTTPException(401, "Local proxy authentication required")

    @app.get("/health")
    def health():
        try:
            load_login(settings)
            signed_in = True
        except HTTPException:
            signed_in = False
        return {"status": "ok" if signed_in and settings.workbuddy_api_key else "not_configured", "desktop_login_present": signed_in}

    @app.get("/v1/models")
    def models(request: Request):
        authorize(request)
        return {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "workbuddy"}]}

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        authorize(request)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "JSON required")
        raw = await request.body()
        if len(raw) > 3 * 1048576:
            raise HTTPException(413, "Request too large")
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise HTTPException(422, "Invalid JSON") from None
        if not isinstance(value, dict):
            raise HTTPException(422, "JSON object required")
        if value.get("stream") is True:
            raise HTTPException(422, "This SkillsMap proxy aggregates SSE; use stream=false")
        return await run_in_threadpool(upstream_chat, value, settings)

    @app.post("/v1/search")
    async def search(request: Request):
        authorize(request)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "JSON required")
        # Read the stream with a small hard bound instead of buffering a huge
        # request; authorization above prevents anonymous credential access.
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 16384:
                raise HTTPException(413, "Search request too large")
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError):
            raise HTTPException(422, "Invalid JSON") from None
        if not isinstance(value, dict):
            raise HTTPException(422, "JSON object required")
        return await run_in_threadpool(upstream_search, value, settings)

    return app


app = create_proxy()
