"""Offline frozen supervisor checks; --live opts into a bounded WorkBuddy run."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "algorithms/src"), str(ROOT / "apps/api/src")]

from skillsmap_algorithms.agent_orchestration import decide_turn

GOAL = dict(goal_id="frozen-goal", goal_version=2, graph_version=1, status="confirmed",
            spec=dict(title="制作网页", domain="Web开发", purpose="制作交互表单"))
GRAPH = dict(nodes=[dict(node_id="python", title="Python"), dict(node_id="html", title="HTML")])
CASES = [
    ("new-goal", "我想学习摄影", None, None, "clarify_goal"),
    ("generate", "生成技能树", {**GOAL, "graph_version": 0}, None, "generate"),
    ("expand", "细分Python", GOAL, GRAPH, "expand"),
    ("negative", "不要生成技能树", GOAL, GRAPH, None),
    ("question", "怎么细分节点", GOAL, GRAPH, None),
    ("rollback", "回退到版本1", {**GOAL, "graph_version": 2}, GRAPH, "rollback"),
    ("next", "下一步学什么", GOAL, GRAPH, "next_steps"),
    ("unknown-node", "细分不存在的节点", GOAL, GRAPH, None),
    ("future-version", "回退到版本9", GOAL, GRAPH, None),
    ("multiple-nodes", "细分Python和HTML", GOAL, GRAPH, None),
]
LIVE_CASE_IDS = ("generate", "expand", "rollback", "next")
MAX_MODEL_CALLS_PER_LIVE_CASE = 2  # one action classification and at most one reply


def failure_reason(error):
    reason = getattr(error, "reason", None)
    if reason in {"auth", "quota", "budget", "cancelled", "busy", "not_configured"}:
        return reason
    if getattr(error, "code", None) in {"FORBIDDEN", "RATE_LIMITED"}:
        return str(error.code).lower()
    return reason or "provider_failure"


def aggregate_usage(calls):
    values = {}
    for key in ("input_tokens", "output_tokens"):
        samples = [call.get(key) for call in calls]
        values[key] = sum(samples) if samples and all(type(value) is int and value >= 0 for value in samples) else None
    values["complete"] = bool(calls) and all(values[key] is not None for key in ("input_tokens", "output_tokens"))
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly permit at most eight WorkBuddy chat requests")
    args = parser.parse_args(argv)

    live_cases = [case for case in CASES if case[0] in LIVE_CASE_IDS]
    maximum_calls = len(live_cases) * MAX_MODEL_CALLS_PER_LIVE_CASE if args.live else 0
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    output = ROOT / "artifacts/reports" / ("agent-acceptance-" + run_id)
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "run_id": run_id,
        "status": "running",
        "live": args.live,
        "provider": None,
        "model": None,
        "runtime_identity": None,
        "maximum_live_routing_cases": len(live_cases) if args.live else 0,
        "maximum_model_chat_calls": maximum_calls,
        "maximum_provider_http_requests": maximum_calls,
        "actual_model_call_attempts": 0,
        "actual_provider_request_attempts": 0,
        "actual_provider_http_requests": 0,
        "budget_blocked_count": 0,
        "not_attempted_after_stop_count": 0,
        "model_failure_count": 0,
        "model_success_count": 0,
        "search_calls": 0,
        "automatic_retries": 0,
        "daily_database_written": False,
        "label_origin": "repository-authored protocol expectations; not expert domain or learning-effect labels",
        "calls": [],
        "provider_http_requests": [],
        "rows": [],
        "token_totals": {"input_tokens": None, "output_tokens": None, "complete": False},
    }
    started = perf_counter()
    settings = None
    service = None
    runtime_identity = None
    if args.live:
        from skillsmap.core.config import Settings
        from skillsmap.integrations.ai_provider import AIRuntime, WORKBUDDY_CHAT_SUFFIX, WORKBUDDY_MODEL
        try:
            settings = Settings.environment()
            runtime = AIRuntime(settings)
            status = runtime.status()
            if (settings.algorithm_mode != "member_b_live" or not settings.ai_enabled
                    or not settings.workbuddy_api_key or not status["text_ready"]
                    or runtime.provider_id != "workbuddy" or runtime.text_model != WORKBUDDY_MODEL):
                raise RuntimeError("enabled WorkBuddy member_b_live is required")
            from skillsmap.services.bounded_agent_conversations import AgentService
            service = AgentService(settings, None)
            runtime_identity = {"provider_id": runtime.provider_id, "model": runtime.text_model}
            report.update(provider=runtime.provider_id, model=runtime.text_model,
                          runtime_identity=runtime_identity,
                          workbuddy_endpoint=settings.workbuddy_base_url + WORKBUDDY_CHAT_SUFFIX)
        except Exception as error:
            report.update(status="blocked_settings", settings_failure_type=type(error).__name__,
                          elapsed_seconds=round(perf_counter() - started, 3))
            (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(output)
            return 2

    abort_reason = None
    if args.live:
        from skillsmap.core.errors import ApiFailure
        from skillsmap.integrations.ai_provider import AIRuntime, AIRequestCancelled, WORKBUDDY_CHAT_SUFFIX, WORKBUDDY_MODEL
        original_chat = AIRuntime.chat
        original_post = AIRuntime._post

        def measured_chat(selected, *positional, **kwargs):
            nonlocal abort_reason
            if abort_reason:
                report["budget_blocked_count"] += 1
                raise RuntimeError("model calls stopped after a terminal provider failure")
            if len(report["calls"]) >= maximum_calls:
                report["budget_blocked_count"] += 1
                abort_reason = "budget_exhausted"
                raise RuntimeError("WorkBuddy acceptance call budget exhausted")
            messages = positional[0] if positional else kwargs.get("messages")
            call = {"case_id": active_case[0], "provider": selected.provider_id,
                    "model": selected.text_model, "status": "attempted",
                    "transport_kind": "workbuddy_proxy", "input_tokens": None,
                    "output_tokens": None,
                    "actual_input_messages": deepcopy(messages) if isinstance(messages, list) else None}
            report["calls"].append(call)
            call_started = perf_counter()
            try:
                value, usage = original_chat(selected, *positional, **kwargs)
                call.update(status="response_received", actual_output_raw=value,
                            input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
                return value, usage
            except Exception as error:
                call.update(status="failed", error_type=type(error).__name__,
                            error_code=getattr(error, "code", None), reason=getattr(error, "reason", None))
                abort_reason = "cancelled" if isinstance(error, AIRequestCancelled) else failure_reason(error)
                raise
            finally:
                call["elapsed_seconds"] = round(perf_counter() - call_started, 3)

        def measured_post(selected, endpoint, key, body, **kwargs):
            nonlocal abort_reason
            if abort_reason:
                report["budget_blocked_count"] += 1
                raise RuntimeError("provider requests stopped after a terminal failure")
            if len(report["provider_http_requests"]) >= report["maximum_provider_http_requests"]:
                report["budget_blocked_count"] += 1
                abort_reason = "budget_exhausted"
                raise RuntimeError("WorkBuddy acceptance HTTP budget exhausted")
            matches = (endpoint == selected.settings.workbuddy_base_url + WORKBUDDY_CHAT_SUFFIX
                       and body.get("model") == selected.text_model == WORKBUDDY_MODEL
                       and selected.provider_id == "workbuddy")
            request = {"case_id": active_case[0], "endpoint": endpoint,
                       "provider": selected.provider_id, "model": body.get("model"),
                       "identity_matches_runtime": matches, "transport_started": False,
                       "status": "attempted" if matches else "blocked_identity"}
            report["provider_http_requests"].append(request)
            if not matches:
                abort_reason = "unexpected_model_identity"
                raise RuntimeError("unexpected WorkBuddy provider identity or endpoint")
            request["transport_started"] = True
            request_started = perf_counter()
            try:
                result = original_post(selected, endpoint, key, body, **kwargs)
                request["status"] = "response_received"
                return result
            except Exception as error:
                request.update(status="failed", error_type=type(error).__name__,
                               error_code=getattr(error, "code", None), reason=getattr(error, "reason", None))
                abort_reason = failure_reason(error)
                raise
            finally:
                request["elapsed_seconds"] = round(perf_counter() - request_started, 3)

        active_case = [None]
        runtime_patches = [patch.object(AIRuntime, "chat", measured_chat),
                           patch.object(AIRuntime, "_post", measured_post),
                           patch.object(AIRuntime, "search", side_effect=AssertionError("Agent acceptance does not search")),
                           patch.object(AIRuntime, "search_with_usage", side_effect=AssertionError("Agent acceptance does not search"))]
    else:
        runtime_patches = []

    for case_id, message, goal, graph, expected in CASES:
        context = dict(conversation_id="acceptance", message_id=case_id, message=message,
                       goal=deepcopy(goal), graph=deepcopy(graph))
        actual_provider_rows = []
        if not args.live:
            result = decide_turn(context)
            action_kind = (result["action"] or {}).get("kind")
            passed = action_kind == expected
            report["rows"].append(dict(case_id=case_id, method="supervisor-rules", expected=expected,
                                        actual=action_kind, passed=passed, result=result))
        else:
            if case_id not in LIVE_CASE_IDS:
                continue
            if abort_reason:
                report["not_attempted_after_stop_count"] += 1
                report["rows"].append(dict(case_id=case_id, method="workbuddy-supervisor",
                    expected=expected, actual=None, passed=False, status="not_attempted_after_terminal_failure",
                    terminal_stop_reason=abort_reason, model_calls=[], provider_http_requests=[]))
                continue
            active_case[0] = case_id
            call_start = len(report["calls"])
            request_start = len(report["provider_http_requests"])
            try:
                with_stack = runtime_patches
                for item in with_stack:
                    item.__enter__()
                try:
                    result = service.decide(context)
                finally:
                    for item in reversed(with_stack):
                        item.__exit__(None, None, None)
                action_kind = (result.get("action") or {}).get("kind")
                actual_provider_rows = report["provider_http_requests"][request_start:]
                call_rows = report["calls"][call_start:]
                provider_ok = (result.get("status") == "proposed" and bool(result.get("action"))
                               and bool(call_rows) and all(row.get("status") == "response_received" for row in call_rows)
                               and bool(actual_provider_rows) and all(row.get("status") == "response_received"
                                   and row.get("identity_matches_runtime") for row in actual_provider_rows))
                passed = action_kind == expected and provider_ok
                report["model_success_count"] += int(provider_ok)
                report["model_failure_count"] += int(not provider_ok)
                report["rows"].append(dict(case_id=case_id, method="workbuddy-supervisor", expected=expected,
                    actual=action_kind, passed=passed, result=result, real_model_output_used=provider_ok,
                    generation_identity=deepcopy(runtime_identity),
                    model_calls=deepcopy(call_rows), provider_http_requests=deepcopy(actual_provider_rows)))
            except Exception as error:
                call_rows = report["calls"][call_start:]
                actual_provider_rows = report["provider_http_requests"][request_start:]
                if abort_reason is None:
                    abort_reason = failure_reason(error)
                report["model_failure_count"] += 1
                report["rows"].append(dict(case_id=case_id, method="workbuddy-supervisor", expected=expected,
                    actual=None, passed=False, status="failed", failure_type=type(error).__name__,
                    terminal_stop_reason=abort_reason, generation_identity=deepcopy(runtime_identity),
                    model_calls=deepcopy(call_rows), provider_http_requests=deepcopy(actual_provider_rows)))
                print("FAIL " + case_id + " WorkBuddy request failed", flush=True)
                continue
            print(("PASS " if passed else "FAIL ") + case_id, flush=True)

    # Always record the fixed generate-action baseline independently of live calls.
    for case_id, message, goal, graph, expected in CASES:
        baseline = "generate"
        report["rows"].append(dict(case_id=case_id, method="fixed-generate", expected=expected,
                                   actual=baseline, passed=baseline == expected))

    report["actual_model_call_attempts"] = len(report["calls"])
    report["actual_provider_request_attempts"] = len(report["provider_http_requests"])
    report["actual_provider_http_requests"] = sum(row.get("transport_started") is True
                                                    for row in report["provider_http_requests"])
    report["terminal_stop_reason"] = abort_reason
    report["token_totals"] = aggregate_usage(report["calls"])
    report["elapsed_seconds"] = round(perf_counter() - started, 3)
    methods = sorted({row["method"] for row in report["rows"]})
    report["metrics"] = {method: {"passed": sum(row["passed"] for row in report["rows"] if row["method"] == method),
                                  "total": sum(row["method"] == method for row in report["rows"])}
                         for method in methods}
    live_ok = (not args.live or (report["model_success_count"] == len(live_cases)
               and report["actual_model_call_attempts"] <= maximum_calls
               and report["actual_provider_http_requests"] == report["actual_provider_request_attempts"]
               and abort_reason is None))
    evaluated_rows = [row for row in report["rows"] if row["method"] != "fixed-generate"]
    report["status"] = "completed" if live_ok and all(row["passed"] for row in evaluated_rows) else "incomplete"
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["metrics"], ensure_ascii=False))
    print(output)
    return int(report["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
