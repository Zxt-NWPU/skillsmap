"""One opt-in, bounded DeepSeek smoke test in the requested local time window.

The --user-ready flag requires prior human confirmation; it is not permission
by itself. Credentials are loaded by Settings only and never printed. No daily
database, existing account, background worker or browser is used here.
"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))
ZONE = timezone(timedelta(hours=8))
OUT = ROOT / "artifacts/reports/deepseek-window-20261009"


def in_window(now=None):
    value = (now or datetime.now(timezone.utc)).astimezone(ZONE)
    return value.date().isoformat() == "2026-10-09" and 12 <= value.hour < 14


class AuditTransport:
    def __init__(self, report, *, opener=urlopen, now=None):
        self.report, self.opener, self.now = report, opener, now

    def __call__(self, request, timeout):
        from skillsmap.integrations.ai_provider import DEEPSEEK_ENDPOINT, TAVILY_ENDPOINT
        if not in_window(self.now() if self.now else None):
            raise RuntimeError("Requested test window has ended")
        endpoint = request.full_url
        if endpoint == DEEPSEEK_ENDPOINT:
            field, limit = "model_calls_attempted", 3
            payload = json.loads(request.data)
            if payload.get("model") != "deepseek-flash":
                raise RuntimeError("Unexpected model")
        elif endpoint == TAVILY_ENDPOINT:
            field, limit = "search_calls_attempted", 1
            if json.loads(request.data).get("search_depth") != "basic":
                raise RuntimeError("Unexpected search depth")
        else:
            raise RuntimeError("Unexpected external endpoint")
        if self.report[field] >= limit:
            raise RuntimeError("Test call ceiling reached")
        # Persist BEFORE outbound transport; failed calls still occupy the budget.
        self.report[field] += 1
        self.save()
        return self.opener(request, timeout=timeout)

    def save(self):
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "results.json").write_text(
            json.dumps(self.report, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-ready", action="store_true")
    args = parser.parse_args()
    if not args.user_ready:
        print("Human confirmation is required before using --user-ready.")
        return 2
    if not in_window():
        print("Outside 2026-10-09 12:00-14:00 Asia/Shanghai; zero calls.")
        return 2
    if (OUT / "attempt-started.json").exists():
        print("This one-off test was already started; no repeat calls.")
        return 2
    report = dict(
        real=True, passed=False, model="deepseek-flash",
        model_calls_attempted=0, search_calls_attempted=0,
        daily_database_accessed=False, worker_running=False, checks=[],
        started_at=datetime.now(ZONE).isoformat(),
    )
    audit = AuditTransport(report)
    try:
        from alembic import command
        from alembic.config import Config
        from fastapi.testclient import TestClient
        from sqlalchemy import create_engine
        from skillsmap.api.application import create_app
        from skillsmap.core.config import Settings
        from skillsmap.core.contracts import validate

        configured = Settings.environment()  # Normal loading; never inspect .env.
        if not (configured.ai_provider == "deepseek" and configured.ai_enabled
                and configured.deepseek_allow_calls and configured.deepseek_api_key
                and configured.algorithm_mode == "member_b_live"):
            report["error_code"] = "CONFIGURATION_NOT_READY"
            return 1
        report["configured_worker_enabled"] = configured.run_worker
        report["configured_graph_search_enabled"] = configured.graph_search_enabled
        search_available = bool(configured.tavily_api_key)
        report["search_configured"] = search_available
        OUT.mkdir(parents=True, exist_ok=True)
        # Atomic one-off claim. Never migrate the daily/experience database.
        with (OUT / "attempt-started.json").open("x", encoding="utf-8") as handle:
            json.dump({"started_at": report["started_at"], "model_limit": 3, "search_limit": 1}, handle)
        db_path = OUT / "isolated-test.sqlite"
        if db_path.exists():
            raise RuntimeError("Test database must be new")
        settings = replace(
            configured, database_url="sqlite:///" + db_path.as_posix(),
            run_worker=False, ai_timeout_seconds=30,
            ai_budget_path=str(OUT / "search-budget.sqlite"),
            ai_lock_path=str(OUT / "model.lock"),
            human_reviewer_user_id="", review_attestation_key="",
        )
        engine = create_engine(settings.database_url)
        try:
            cfg = Config(str(ROOT / "apps/api/alembic.ini"))
            with engine.begin() as connection:
                cfg.attributes["connection"] = connection
                command.upgrade(cfg, "head")
        finally:
            engine.dispose()

        def checked(response, name, definition=None):
            entry = dict(name=name, http_status=response.status_code)
            report["checks"].append(entry)
            value = response.json()
            if response.status_code not in (200, 201):
                entry["error_code"] = value.get("code", "HTTP_FAILURE")
                raise RuntimeError("Smoke check failed")
            if definition:
                validate(value, definition)
            return value

        with patch("skillsmap.integrations.ai_provider.urlopen", audit):
            app = create_app(settings)
            with TestClient(app) as client:
                session = checked(client.get("/api/v1/auth/session"), "session")
                headers = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": session["csrf_token"]}
                login = checked(client.post("/api/v1/auth/register", json={
                    "username": "synthetic_deepseek_window", "password": "SyntheticWindow20261009!",
                }, headers=headers), "isolated_account")
                headers["X-CSRF-Token"] = login["csrf_token"]

                def post(path, value, key):
                    return client.post("/api/v1" + path, json=value,
                        headers={**headers, "Idempotency-Key": key})

                answer = checked(post("/ai/chat", dict(
                    message="用Markdown简短解释Python列表和元组的区别，给一个代码示例。",
                    history=[], images=[], use_search=False, search_query=None,
                    explanation_preference="先看代码示例", goal_id=None, node_id=None,
                    context={"topic": "Python列表", "description": "基础学习"},
                ), "text"), "text_markdown", "AIChatResponse")
                assert answer["model"] == "deepseek-flash" and answer["answer"].strip()
                report["checks"][-1].update(
                    input_tokens=answer["usage"]["input_tokens"],
                    output_tokens=answer["usage"]["output_tokens"],
                    markdown_present=any(x in answer["answer"] for x in ("```", "#", "**")),
                )
                draft = checked(post("/goal-conversations", dict(
                    message="我想学Python列表；会变量和if，每周学习三小时，仅学习遍历和增删，不学习模型训练。希望能够独立完成一个列表整理脚本。",
                    draft_spec={},
                ), "draft"), "goal_field_proposal", "GoalConversation")
                clarification = draft["turns"][-1]["clarification"]
                fallback = any("模型澄清不可用" in x for x in clarification["warnings"])
                report["checks"][-1].update(mode=draft["mode"], rules_fallback=fallback,
                    ready_to_confirm=clarification["ready_to_confirm"],
                    has_suggestion=clarification["suggested_spec"] is not None,
                    field_proposal_count=len(clarification.get("field_proposals", [])),
                    questions_count=len(clarification["questions"]))
                assert draft["mode"] == "model" and not fallback and clarification.get("field_proposals")
                thread = checked(post("/agent-conversations", {"goal_id": None}, "thread"),
                    "agent_thread", "AgentConversation")
                result = checked(post("/agent-conversations/" + thread["conversation_id"] + "/messages", dict(
                    base_conversation_version=thread["conversation_version"],
                    message=("请联网找Python官方的列表教程，简短讲解并引用来源。这里只回答，不创建目标、地图或任何任务。"
                        if search_available else "简短解释Python列表的append和extend区别。这里只回答，不创建目标、地图或任何任务。"),
                    node_id=None, images=[], use_search=search_available, explanation_preference="简洁",
                ), "agent-search"), "agent_with_search" if search_available else "agent_without_search", "AgentConversation")
                latest = result["messages"][-1]
                report["checks"][-1].update(
                    action_kinds=[x["kind"] for x in latest["actions"]],
                    source_count=len((latest.get("result") or {}).get("sources", [])),
                    model_calls=result["runs"][-1]["model_calls"],
                    search_calls=result["runs"][-1]["search_calls"],
                )
                assert all(x["kind"] == "answer" for x in latest["actions"])
                assert latest["content"].strip()
                assert len(client.get("/api/v1/goals").json()) == 0
                assert len(client.get("/api/v1/learner-events").json()["items"]) == 0
                restored = client.get("/api/v1/agent-conversations/" + thread["conversation_id"]).json()
                assert restored["messages"] == result["messages"]
                report["checks"].append(dict(name="read_only_restore_no_learning_write", passed=True))
        report["model_checks_passed"] = report["model_calls_attempted"] == 3
        report["search_check_passed"] = search_available and report["search_calls_attempted"] == 1
        report["passed"] = report["model_checks_passed"] and report["search_check_passed"]
        return 0 if report["passed"] else 1
    except Exception as error:
        # Do not emit traceback, provider body, headers, configuration or raw reply.
        report["error_type"] = type(error).__name__
        return 1
    finally:
        report["finished_at"] = datetime.now(ZONE).isoformat()
        audit.save()
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
