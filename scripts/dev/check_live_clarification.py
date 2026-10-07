"""Opt-in ONE real GLM clarification call, isolated database, forbidden search.

Credentials are loaded only through normal Settings.environment(). No config,
headers, raw responses, user records or credential values are displayed.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from dataclasses import replace
from unittest.mock import patch
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))


def main():
    if os.getenv("SKILLSMAP_LIVE_CLARIFICATION_TEST") != "1":
        raise SystemExit("Set SKILLSMAP_LIVE_CLARIFICATION_TEST=1 for one real clarification call.")
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient
    from skillsmap.api.application import create_app
    from skillsmap.core.config import Settings
    from skillsmap.integrations.ai_provider import GLM_ENDPOINT, AIRuntime
    from skillsmap.core.errors import ApiFailure

    settings = Settings.environment()
    if settings.algorithm_mode != "member_b_live" or not settings.ai_enabled or not settings.glm_api_key:
        raise SystemExit("Live text clarification is not configured.")
    report = dict(real=True, model_calls_attempted=0, search_calls=0, passed=False)
    started = time.monotonic()

    def audited_open(request, timeout):
        # Do not inspect Authorization. Fail BEFORE any unplanned external call.
        if request.full_url != GLM_ENDPOINT or report["model_calls_attempted"] >= 1:
            raise RuntimeError("This test permits one GLM call and no search.")
        report["model_calls_attempted"] += 1
        return urlopen(request, timeout=timeout)

    original_chat = AIRuntime.chat

    def audited_chat(runtime, *args, **kwargs):
        try:
            result = original_chat(runtime, *args, **kwargs)
            report["text_returned"] = True
            return result
        except ApiFailure as error:
            report["error_code"] = error.code
            raise

    try:
        with tempfile.TemporaryDirectory(prefix="skillsmap-clarification-") as directory:
            url = "sqlite:///" + (Path(directory) / "test.db").as_posix()
            with patch.dict(os.environ, {"SKILLSMAP_DATABASE_URL": url}):
                command.upgrade(Config(str(ROOT / "apps/api/alembic.ini")), "head")
            app = create_app(replace(settings, database_url=url, run_worker=False))
            with TestClient(app) as client, patch("skillsmap.integrations.ai_provider.urlopen", audited_open), patch.object(AIRuntime, "chat", audited_chat):
                session = client.get("/api/v1/auth/session").json()
                headers = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": session["csrf_token"]}
                login = client.post("/api/v1/auth/register", json={
                    "username": "synthetic_clarification", "password": "Synthetic-test-2026"
                }, headers=headers)
                assert login.status_code == 200
                headers.update({"X-CSRF-Token": login.json()["csrf_token"], "Idempotency-Key": "one-live-turn"})
                response = client.post("/api/v1/goal-conversations", json={
                    "message": "我想学习Python列表，现在会变量，只学遍历，不学模型训练，用例子说明，希望能够独立写出列表遍历程序。",
                    "draft_spec": {},
                }, headers=headers)
                report["http_status"] = response.status_code
                if response.status_code != 200:
                    report["error_code"] = response.json().get("code")
                    return 1
                value = response.json()
                clarification = value["turns"][-1]["clarification"]
                fallback = any("模型澄清不可用" in w for w in clarification["warnings"])
                # A configured mode alone cannot establish actual model success.
                report.update(mode=value["mode"], rules_fallback=fallback,
                    questions=len(clarification["questions"]), ready_to_confirm=clarification["ready_to_confirm"],
                    has_complete_suggestion=clarification["suggested_spec"] is not None,
                    draft_unchanged=value["draft_spec"] == {},
                    formal_goals=len(client.get("/api/v1/goals").json()),
                    learner_events=len(client.get("/api/v1/learner-events").json()["items"]))
                report["passed"] = (report["model_calls_attempted"] == 1 and value["mode"] == "model"
                    and not fallback and report["draft_unchanged"] and report["formal_goals"] == 0
                    and report["learner_events"] == 0)
                return 0 if report["passed"] else 1
    except Exception as error:
        report["error_type"] = type(error).__name__
        return 1
    finally:
        report["seconds"] = round(time.monotonic() - started, 2)
        out = ROOT / "artifacts/reports/ai-live-clarification-20261007"
        out.mkdir(parents=True, exist_ok=True)
        text = json.dumps(report, ensure_ascii=False, indent=2)
        (out / "results.json").write_text(text, encoding="utf-8")
        print(text)


if __name__ == "__main__":
    raise SystemExit(main())
