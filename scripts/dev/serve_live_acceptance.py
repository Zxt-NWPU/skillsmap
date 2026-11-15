"""Opt-in isolated live acceptance API with a process-wide outbound ceiling.

Run only after explicit human authorization. --user-authorized is a prerequisite,
not permission by itself. Normal Settings loading never displays private values.
"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from threading import Lock
import time
from urllib.request import urlopen, build_opener

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))


class AuditedResponse:
    def __init__(self, response, audit, item, issued):
        self.response, self.audit, self.item, self.issued = response, audit, item, issued
        self.status = getattr(response, "status", 200)
        self.headers = getattr(response, "headers", {})

    def __enter__(self):
        self.response.__enter__()
        return self

    def __exit__(self, *args):
        self.audit.update(self.item, http_status=self.status,
                          seconds=round(self.audit.clock() - self.issued, 3))
        return self.response.__exit__(*args)

    def readline(self, *args):
        line = self.response.readline(*args)
        if line.startswith(b"data:"):
            try:
                data = json.loads(line[5:].strip())
                usage = data.get("usage", {})
                safe = {k: v for k, v in usage.items()
                        if k in ("prompt_tokens", "completion_tokens", "input_tokens", "output_tokens")
                        and type(v) is int and v >= 0}
                if safe:
                    self.audit.update(self.item, usage={**self.item.get("usage", {}), **safe})
                delta = data.get("delta")
                stop = delta.get("stop_reason") if isinstance(delta, dict) else None
                if stop in ("end_turn", "max_tokens", "pause_turn", "tool_use", "stop_sequence"):
                    self.audit.update(self.item, stop_reason=stop)
            except (ValueError, TypeError, AttributeError):
                pass
        return line

    def read(self, *args):
        raw = self.response.read(*args)
        self.audit.update(self.item, seconds=round(self.audit.clock() - self.issued, 3))
        try:
            data = json.loads(raw)
            usage = data.get("usage", {})
            safe = {k: v for k, v in usage.items()
                    if k in ("prompt_tokens", "completion_tokens", "credits", "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    and type(v) is int and v >= 0}
            self.audit.update(self.item, http_status=self.status, usage=safe)
        except (ValueError, TypeError, AttributeError):
            self.audit.update(self.item, http_status=self.status)
        return raw


class AcceptanceAudit:
    def __init__(self, output, *, opener=urlopen, clock=time.monotonic, resume=False,
                 model_limit=12, search_limit=2, session_minutes=20,
                 proxy_base_url="http://127.0.0.1:8787/v1"):
        if type(model_limit) is not int or not 0 <= model_limit <= 1000 or type(search_limit) is not int or not 0 <= search_limit <= 4:
            raise ValueError("Acceptance ceilings must be model0..1000/search0..4; model0 explicitly removes the ceiling")
        if type(session_minutes) is not int or not 1 <= session_minutes <= 120:
            raise ValueError("Session length must be1..120 minutes")
        self.session_seconds = session_minutes * 60
        self.output, self.opener, self.clock = Path(output), opener, clock
        self.proxy_base_url = proxy_base_url.rstrip("/")
        self.started = clock()
        self.lock = Lock()
        self.report = dict(profile="isolated-live-acceptance", model_limit=model_limit,
            search_limit=search_limit, model_calls=0, search_calls=0, requests=[],
            daily_database_accessed=False)
        if resume:
            saved = json.loads((self.output / "network-audit.json").read_text(encoding="utf-8"))
            if saved.get("profile") != "isolated-live-acceptance" or saved.get("model_limit") != model_limit or not saved.get("search_limit", 0) <= search_limit:
                raise ValueError("Cannot resume another profile")
            if not (saved["model_calls"] >= 0 and (model_limit == 0 or saved["model_calls"] <= model_limit) and 0 <= saved["search_calls"] <= search_limit):
                raise ValueError("Invalid saved counters")
            native = sum(r.get("provider") == "deepseek-native-search" for r in saved["requests"])
            if len(saved["requests"]) != saved["model_calls"] + saved["search_calls"] - native:
                raise ValueError("Saved audit does not match call counts")
            self.report = saved
            if search_limit != saved["search_limit"]:
                self.report.setdefault("ceiling_changes", []).append({"search_from": saved["search_limit"], "search_to": search_limit})
                self.report["search_limit"] = search_limit
            self.report["resume_count"] = saved.get("resume_count", 0) + 1

    def save(self):
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output / "network-audit.json").write_text(
            json.dumps(self.report, ensure_ascii=False, indent=2), encoding="utf-8")

    def update(self, item, **changes):
        with self.lock:
            item.update(changes)
            self.save()

    def __call__(self, request, timeout):
        from skillsmap.integrations.ai_provider import DEEPSEEK_ENDPOINT, TAVILY_ENDPOINT, DEEPSEEK_SEARCH_ENDPOINT
        with self.lock:
            if self.clock() - self.started > self.session_seconds:
                raise RuntimeError("Acceptance session expired")
            body = json.loads(request.data)
            if request.full_url == DEEPSEEK_ENDPOINT and body.get("model") == "deepseek-flash":
                fields, provider = ("model_calls",), "deepseek"
            elif request.full_url == TAVILY_ENDPOINT and body.get("search_depth") == "basic":
                fields, provider = ("search_calls",), "tavily-basic"
            elif request.full_url == DEEPSEEK_SEARCH_ENDPOINT and body.get("model") == "deepseek-flash" and body.get("tools") == [dict(type="web_search_20250305", name="web_search", max_uses=1)]:
                fields, provider = ("model_calls", "search_calls"), "deepseek-native-search"
            elif request.full_url == self.proxy_base_url+'/chat/completions' and body.get('model')=='deepseek-v4.1-flash':
                fields,provider=('model_calls',),'workbuddy-proxy'
            elif request.full_url == self.proxy_base_url+'/search' and set(body)<= {'query','max_results','allowed_domains'}:
                fields,provider=('search_calls',),'workbuddy-search'
            else:
                raise RuntimeError("Unexpected acceptance endpoint or model")
            for field in fields:
                limit = self.report["model_limit" if field == "model_calls" else "search_limit"]
                if not (field == "model_calls" and limit == 0) and self.report[field] >= limit:
                    raise RuntimeError("Acceptance call ceiling reached")
            for field in fields:
                self.report[field] += 1
            item = dict(ordinal=len(self.report["requests"]) + 1, provider=provider,
                started_at=datetime.now(timezone.utc).isoformat())
            if provider.startswith("deepseek"):
                item.update(model="deepseek-flash", thinking=body.get("thinking", {}).get("type"),
                    reasoning_effort=body.get("reasoning_effort"), max_tokens=body.get("max_tokens"),
                    image_input=any(isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"] if isinstance(p, dict)) for m in body.get("messages", [])))
            self.report["requests"].append(item)
            self.save()  # Reserve failed attempts too, before the network.
        issued = self.clock()
        try:
            opener = self.opener
            if provider == "deepseek-native-search" and opener is urlopen:
                from skillsmap.integrations.ai_provider import NoSearchRedirect
                opener = build_opener(NoSearchRedirect()).open
            response = opener(request, timeout=timeout)
            self.update(item, headers_seconds=round(self.clock() - issued, 3))
            return AuditedResponse(response, self, item, issued)
        except Exception as error:
            safe = {"error_type": type(error).__name__}
            code = getattr(error, "code", None)
            if type(code) is int:
                safe["http_status"] = code
            self.update(item, **safe)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-authorized", action="store_true")
    parser.add_argument("--output", required=True)
    parser.add_argument("--resume", action="store_true", help="Continue this test database with its original TOTAL counters; no retries")
    parser.add_argument("--model-limit", type=int, default=12, help="0 removes the local model ceiling; requires explicit authorization")
    parser.add_argument("--search-limit", type=int, default=2)
    parser.add_argument("--session-minutes", type=int, default=20)
    args = parser.parse_args()
    if not args.user_authorized:
        raise SystemExit("Explicit prior human authorization is required.")
    output = (ROOT / args.output).resolve()
    safe_root = (ROOT / "artifacts/reports").resolve()
    if not output.is_relative_to(safe_root) or output == safe_root or (output.exists() and not args.resume):
        raise SystemExit("Use a NEW folder inside artifacts/reports.")
    if args.resume and not (output / "network-audit.json").is_file():
        raise SystemExit("Resume requires the original bounded test audit.")

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    import uvicorn
    from skillsmap.api.application import create_app
    from skillsmap.core.config import Settings
    import skillsmap.integrations.ai_provider as provider

    configured = Settings.environment()
    permitted=(configured.ai_provider=='deepseek' and configured.deepseek_allow_calls and configured.deepseek_api_key) or (configured.ai_provider=='workbuddy' and configured.workbuddy_api_key)
    if not (permitted and configured.ai_enabled and configured.algorithm_mode=='member_b_live'):
        raise SystemExit("DeepSeek live configuration is not ready; zero calls.")
    output.mkdir(parents=True, exist_ok=args.resume)
    audit = AcceptanceAudit(output, resume=args.resume, model_limit=args.model_limit, search_limit=args.search_limit, session_minutes=args.session_minutes, proxy_base_url=configured.workbuddy_base_url)
    search_ready = provider.AIRuntime(configured).status()["search_ready"]
    audit.report.update(search_configured=search_ready,
        graph_search_requested=configured.graph_search_enabled,
        graph_search_effective=configured.graph_search_enabled and search_ready and args.search_limit > 0,
        search_authorized=args.search_limit > 0,
        agent_max_rounds=configured.agent_max_rounds, graph_max_attempts=configured.graph_max_attempts,
        reasoning_effort=configured.ai_reasoning_effort)
    audit.save()
    provider.urlopen = audit  # Covers every AIRuntime, including background jobs.
    provider.native_search_open = audit
    from skillsmap.integrations import workbuddy_runtime
    workbuddy_runtime.proxy_open = audit
    settings = replace(configured,
        database_url="sqlite:///" + (output / "isolated-live.sqlite").as_posix(),
        run_worker=True, secure_cookie=False,
        origins=("http://127.0.0.1:5175",),
        graph_search_enabled=configured.graph_search_enabled and search_ready and args.search_limit > 0,
        tavily_api_key=configured.tavily_api_key if args.search_limit > 0 else "",
        # A no-search audit must not advertise a native search just because its model key exists.
        search_provider=configured.search_provider if args.search_limit > 0 else "tavily",
        ai_budget_path=str(output / "search-budget.sqlite"),
        ai_lock_path=str(output / "model.lock"),
        human_reviewer_user_id="", review_attestation_key="",
    )
    engine = create_engine(settings.database_url)
    try:
        cfg = Config(str(ROOT / "apps/api/alembic.ini"))
        with engine.begin() as connection:
            if args.resume:
                from sqlalchemy import text
                from alembic.script import ScriptDirectory
                if set(connection.execute(text("SELECT version_num FROM alembic_version")).scalars()) != set(ScriptDirectory.from_config(cfg).get_heads()):
                    raise ValueError("Resume schema must match the current migration heads")
                if connection.execute(text("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')")).scalar():
                    raise ValueError("Do not resume while a job is queued or running")
            else:
                cfg.attributes["connection"] = connection
                command.upgrade(cfg, "head")
    finally:
        engine.dispose()
    app = create_app(settings)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8002,
        access_log=False, log_level="warning"))

    @app.get("/__test__/status")
    def test_status():
        with audit.lock:
            return dict(audit.report)

    @app.post("/__test__/stop")
    def stop():
        server.should_exit = True
        return {"stopping": True}

    print(f"Isolated acceptance API ready on loopback8002; model ceiling{args.model_limit}/search ceiling{args.search_limit}.", flush=True)
    try:
        server.run()
    finally:
        audit.save()


if __name__ == "__main__":
    main()
