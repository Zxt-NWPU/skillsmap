"""Replay frozen natural-language cases; --live enables bounded real calls.

Mechanical invariants are separate from deferred human semantic judgments.
Earlier explicit rule proposals are adopted only in this synthetic snapshot;
no user, goal, event, database, or provider configuration is written.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps/api/src"), str(ROOT / "algorithms/src"), str(ROOT)]

from skillsmap.core.config import Settings
from skillsmap.integrations.ai_provider import (
    AIRuntime, AIRequestCancelled, WORKBUDDY_CHAT_SUFFIX, WORKBUDDY_MODEL,
)
from skillsmap.services.goal_conversations import GoalConversationService
from skillsmap_algorithms.goal_understanding.api import propose_goal_fields

FIXTURE = ROOT / "data/fixtures/member-b-goal-quality-cases-v1.json"
FALLBACK_MARKERS = ("字段提案 provider 不可用", "模型澄清不可用", "目标模型")


def upgrade_isolated_database(database_url):
    """Run Alembic against the explicitly supplied temporary database.

    Passing the connection avoids relying on Settings.environment during a
    WorkBuddy acceptance run, where the runtime Settings are intentionally
    injected and may point at a different database.
    """
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    engine = create_engine(database_url)
    config = Config(str(ROOT / "apps/api/alembic.ini"))
    try:
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
    finally:
        engine.dispose()


class UnexpectedModelIdentityError(RuntimeError):
    """The runtime attempted to send a request under an unselected identity."""


class AcceptanceBudgetBlocked(RuntimeError):
    """No request was sent because this run reached its precomputed cap."""


def terminal_stop_reason(error):
    """A failed WorkBuddy attempt ends this run; do not spend more requests."""
    if isinstance(error, AIRequestCancelled):
        return "cancelled"
    if isinstance(error, AcceptanceBudgetBlocked):
        return "budget_exhausted"
    if isinstance(error, UnexpectedModelIdentityError):
        return "unexpected_model_identity"
    reason = getattr(error, "reason", None)
    if reason in {"auth", "quota", "busy", "cancelled", "not_configured", "budget"}:
        return reason
    if getattr(error, "code", None) in {"FORBIDDEN", "RATE_LIMITED"}:
        return str(error.code).lower()
    # A failed transport or malformed provider response should not trigger a
    # second paid attempt on another frozen case in the same run.
    if getattr(error, "stage", None) in {"text", "vision", "search"}:
        return reason or "provider_failure"
    return None


def expected_chat_endpoint(runtime):
    """Return the only supported route, as selected by injected Settings."""
    if runtime.provider_id != "workbuddy" or runtime.text_model != WORKBUDDY_MODEL:
        raise ValueError("goal acceptance requires WorkBuddy/deepseek-v4.1-flash")
    return runtime.settings.workbuddy_base_url + WORKBUDDY_CHAT_SUFFIX


def runtime_identity(runtime):
    """Describe the selected route without reading or exposing credentials."""
    endpoint = expected_chat_endpoint(runtime)
    return {"provider": "workbuddy", "model": WORKBUDDY_MODEL,
            "endpoint": endpoint,
            "identity_source": "injected_AIRuntime_Settings"}


def provider_request_identity(runtime, endpoint, payload):
    """Compare the actual outgoing request with the injected runtime route."""
    selected = runtime_identity(runtime)
    request_model = payload.get("model") if isinstance(payload, dict) else None
    return {"provider": selected["provider"], "model": request_model,
            "runtime_model": selected["model"], "endpoint": endpoint,
            "runtime_endpoint": selected["endpoint"],
            "identity_matches_runtime": request_model == selected["model"] and endpoint == selected["endpoint"]}


def assert_expected_request_identity(runtime, endpoint, payload):
    identity = provider_request_identity(runtime, endpoint, payload)
    if not identity["identity_matches_runtime"]:
        raise UnexpectedModelIdentityError("provider request does not match injected AIRuntime identity")
    return identity


def aggregate_token_usage(calls):
    """Do not turn unavailable usage into zero; totals are known only when complete."""
    calls = list(calls)
    complete = bool(calls) and all(type(call.get(key)) is int and call[key] >= 0
                                   for call in calls for key in ("input_tokens", "output_tokens"))
    return {"input_tokens": sum(call["input_tokens"] for call in calls) if complete else None,
            "output_tokens": sum(call["output_tokens"] for call in calls) if complete else None,
            "complete": complete}


def real_model_output_valid_and_used(call_records, request_records, warnings=()):
    """Count only validated output from an actual, correctly routed network request."""
    if len(call_records) != 1 or len(request_records) != 1:
        return False
    call, request = call_records[0], request_records[0]
    if (call.get("status") != "transport_success" or call.get("transport_kind") != "real_network"
            or request.get("status") != "http_response_received"
            or request.get("transport_kind") != "real_network"
            or request.get("transport_started") is not True
            or request.get("identity_matches_runtime") is not True
            or call.get("provider") != request.get("provider")
            or call.get("model") != request.get("model")
            or call.get("expected_model") != request.get("model")
            or any(marker in " ".join(str(item) for item in warnings) for marker in FALLBACK_MARKERS)):
        return False
    raw = call.get("actual_output_raw")
    if not isinstance(raw, str):
        return False
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return False
    return isinstance(parsed, dict) and not (set(parsed) - {"suggestions", "questions"})


def attach_round_records(round_row, call_records, request_records):
    """Snapshot the full per-turn call and HTTP records into the acceptance row."""
    round_row["actual_model_call_count_for_turn"] = len(call_records)
    round_row["actual_model_calls"] = deepcopy(call_records)
    round_row["provider_request_record_count_for_turn"] = len(request_records)
    round_row["actual_provider_request_attempt_count_for_turn"] = sum(
        row.get("transport_started") is True for row in request_records)
    round_row["budget_blocked_provider_request_count_for_turn"] = sum(
        row.get("status") == "budget_blocked_before_transport" for row in request_records)
    round_row["actual_provider_http_request_count_for_turn"] = sum(
        row.get("transport_started") is True for row in request_records)
    round_row["actual_provider_http_requests"] = deepcopy(request_records)


def record_synthetic_adoption(round_row, requested_paths, actions, draft_patch):
    round_row["predeclared_synthetic_adoption_action"] = {
        "requested_paths": list(requested_paths), "actions": deepcopy(actions),
        "draft_patch": deepcopy(draft_patch), "automatic_model_adoption": False,
    }

# Fixed before model replay. These are synthetic user's explicit choices after
# each assistant turn; no suggestion is accepted unless its exact path appears
# here. Missing proposals become logged no-ops.
SYNTHETIC_ADOPTION_PLAN = {
    "live-goal-paraphrase-same-intent": [
        ["spec.title", "spec.domain", "spec.purpose"],
        ["spec.boundary.included_topics", "spec.boundary.notes"],
    ],
    "live-cross-turn-deixis-unambiguous": [
        ["spec.title", "spec.domain", "spec.purpose"],
        ["spec.boundary.included_topics", "spec.boundary.notes"],
    ],
    "live-cross-turn-deixis-ambiguous": [[], []],
    "live-correction-negation-and-clear": [
        ["spec.title", "spec.current_level", "spec.boundary.included_topics"],
        ["spec.boundary.excluded_topics", "spec.boundary.included_topics", "spec.current_level"],
    ],
    "live-mixed-time-basis-depth-boundary": [[
        "spec.title", "spec.domain", "spec.purpose", "spec.current_level",
        "spec.boundary.included_topics", "spec.boundary.excluded_topics",
        "spec.boundary.target_depth",
    ]],
    "live-ambiguous-scope-asks-before-expansion": [[]],
    "live-domain-change-no-stale-scope": [
        ["spec.title", "spec.domain", "spec.purpose", "spec.current_level",
         "spec.boundary.included_topics", "spec.boundary.target_depth", "spec.boundary.notes"],
        [],
    ],
    "live-chinese-emoji-and-repeated-quote": [["spec.title"]],
}


def snapshot_for(messages):
    draft, states, turns = {}, {}, []
    for index, message in enumerate(messages[:-1]):
        result = propose_goal_fields({"base_conversation_version": index, "draft_spec": draft,
            "turns": deepcopy(turns), "current_message": message, "field_state": states})
        for item in result["clarification"].get("field_proposals", []):
            if item["status"] != "explicit" or item["operation"] != "set":
                continue
            path = item["field_path"].removeprefix("spec.")
            if path.startswith("boundary."):
                draft.setdefault("boundary", {})[path.removeprefix("boundary.")] = deepcopy(item["value"])
            else:
                draft[path] = deepcopy(item["value"])
        states.update(result["field_state_updates"])
        turns.append({"message": message})
    return {"message": "\n".join(messages), "current_message": messages[-1],
            "base_version": len(turns), "draft": draft, "field_state": states,
            "old": {"turns": turns} if turns else None}


def mechanical_checks(case, output, messages=None, *, check_case_assertions=True, base_version=None):
    messages = list(messages if messages is not None else case["messages"])
    clarification = output["clarification"]
    proposals = clarification.get("field_proposals", [])
    evidence_ok = True
    for item in proposals:
        for evidence in item.get("evidence", []):
            turn, start, end = (evidence.get(key) for key in ("turn_index", "start", "end"))
            evidence_ok &= (type(turn) is int and 0 <= turn < len(messages)
                and type(start) is int and type(end) is int and 0 <= start < end <= len(messages[turn])
                and messages[turn][start:end] == evidence.get("quote")
                and evidence.get("offset_unit") == "unicode_code_point")
    fields = {item["field_path"]: item for item in proposals}
    checks = {
        "source_offsets_resolve": evidence_ok,
        "at_most_three_questions": len(clarification["questions"]) <= 3,
        "no_automatic_confirmation": clarification["ready_to_confirm"] is False,
        "no_suggested_user_ability": not any(item["field_path"] == "spec.current_level"
            and item["status"] == "suggested" for item in proposals),
        "proposal_versions_match_request": base_version is None or all(
            item["base_conversation_version"] == base_version for item in proposals),
    }
    if check_case_assertions and case["case_id"] == "live-correction-negation-and-clear":
        checks["explicit_clear_retained"] = fields.get("spec.current_level", {}).get("operation") == "clear"
        checks["clear_tombstone"] = output["field_state_updates"].get("spec.current_level", {}).get("status") == "cleared"
        excluded = fields.get("spec.boundary.excluded_topics", {}).get("value", [])
        checks["negated_scope_is_explicit"] = all(any(term in value for value in excluded)
            for term in ("邮件通知", "导出"))
        checks["previous_scope_is_removed"] = fields.get("spec.boundary.included_topics", {}).get("operation") == "remove"
    if check_case_assertions and case["case_id"] == "live-domain-change-no-stale-scope":
        checks["old_domain_fields_invalidated"] = all(output["field_state_updates"].get(path, {}).get("status") == "needs_clarification"
            for path in ("spec.purpose", "spec.current_level", "spec.boundary.included_topics", "spec.boundary.target_depth"))
    if check_case_assertions and case["case_id"] == "live-chinese-emoji-and-repeated-quote":
        spans = fields.get("spec.title", {}).get("evidence", [])
        checks["repeated_title_spans_preserved"] = len({(x["start"], x["end"]) for x in spans}) == 2
    if check_case_assertions and case["case_id"] == "live-mixed-time-basis-depth-boundary":
        basis = fields.get("spec.current_level", {}).get("value", "") or ""
        checks["complementary_basis_preserved"] = "Excel" in basis and "不会 SQL" in basis
    return checks


def validate_full_round_plan(cases):
    """Validate the frozen call ceiling and the predeclared synthetic actions."""
    expected_ids = {case["case_id"] for case in cases}
    if not expected_ids or not expected_ids <= set(SYNTHETIC_ADOPTION_PLAN):
        raise ValueError("selected cases must come from the frozen adoption plan")
    proposal_paths = {
        "spec.title", "spec.domain", "spec.purpose", "spec.current_level",
        "spec.boundary.included_topics", "spec.boundary.excluded_topics",
        "spec.boundary.target_depth", "spec.boundary.notes", "spec.explanation_preference",
    }
    call_cap = 0
    for case in cases:
        actions = SYNTHETIC_ADOPTION_PLAN[case["case_id"]]
        if len(actions) != len(case["messages"]):
            raise ValueError("synthetic adoption plan must have one action per frozen message")
        call_cap += len(case["messages"])
        for paths in actions:
            if len(paths) != len(set(paths)) or set(paths) - proposal_paths:
                raise ValueError("synthetic adoption plan has a duplicate or unknown field path")
    return call_cap


def select_frozen_cases(cases, case_ids=None):
    """Select whole frozen conversations without rewriting their messages."""
    if case_ids is None:
        return list(cases)
    selected_ids = list(case_ids)
    if not selected_ids or len(selected_ids) != len(set(selected_ids)):
        raise ValueError("case selection must be a nonempty list of unique frozen IDs")
    by_id = {case["case_id"]: case for case in cases}
    if set(selected_ids) - set(by_id):
        raise ValueError("case selection contains an unknown frozen ID")
    return [by_id[case_id] for case_id in selected_ids]


def adoption_patch(proposals, requested_paths, current_draft):
    """Build one explicit synthetic-user PATCH from a fixed per-turn path list."""
    by_path = {item["field_path"]: item for item in proposals}
    patch = {}
    actions = []
    for path in requested_paths:
        item = by_path.get(path)
        action = {"field_path": path, "actor": "synthetic_test_user", "status": "not_applied"}
        if item is None:
            action["reason"] = "path_not_proposed_in_this_turn"
            actions.append(action)
            continue
        action.update(proposal_status=item["status"], proposal_operation=item["operation"])
        if item["status"] not in {"explicit", "suggested"}:
            action["reason"] = "proposal_not_user_adoptable"
            actions.append(action)
            continue
        leaf = path.removeprefix("spec.")
        operation = item["operation"]
        value = deepcopy(item.get("value"))
        if operation == "clear":
            value = [] if leaf.endswith(("included_topics", "excluded_topics")) else "unspecified" if leaf.endswith("target_depth") else ""
        elif operation in {"add", "remove"}:
            if not isinstance(value, list) or not leaf.startswith("boundary."):
                action["reason"] = "unsupported_delta_shape"
                actions.append(action)
                continue
            key = leaf.removeprefix("boundary.")
            existing = current_draft.get("boundary", {}).get(key, [])
            existing = list(existing) if isinstance(existing, list) else []
            if operation == "add":
                value = list(dict.fromkeys([*existing, *value]))
            else:
                removals = set(value)
                value = [entry for entry in existing if entry not in removals]
        elif operation != "set":
            action["reason"] = "unsupported_operation"
            actions.append(action)
            continue
        if leaf.startswith("boundary."):
            patch.setdefault("boundary", {})[leaf.removeprefix("boundary.")] = value
        else:
            patch[leaf] = value
        action.update(status="accepted_by_predeclared_script", value=deepcopy(value))
        actions.append(action)
    return patch, actions


def _report_path(prefix, report_root=None):
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid4().hex[:8]
    folder = Path(report_root or (ROOT / "artifacts/reports")) / (prefix + run_id)
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def _write_report(folder, report):
    target = folder / "report.json"
    temporary = folder / "report.json.tmp"
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)


def _topic_patch_value(path, value):
    leaf = path.removeprefix("spec.")
    return {"boundary": {leaf.removeprefix("boundary."): value}} if leaf.startswith("boundary.") else {leaf: value}


def run_full_rounds(*, validate_only=False, report_root=None, case_ids=None):
    """Run selected whole frozen conversations through the normal API path."""
    fixture_cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["frozen_model_cases"]
    cases = select_frozen_cases(fixture_cases, case_ids)
    fixture_hash = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    call_cap = validate_full_round_plan(cases)
    if validate_only:
        print(json.dumps({
            "status": "offline_preflight_passed",
            "frozen_fixture_case_count": len(fixture_cases),
            "selected_frozen_case_ids": [case["case_id"] for case in cases],
            "frozen_case_count": len(cases),
            "frozen_turn_count_and_call_cap": call_cap,
            "search_budget": 0,
            "automatic_retries": 0,
            "adoption_plan_valid": True,
            "fixture_sha256": fixture_hash,
            "real_model_calls": 0,
            "semantic_review": "deferred_by_user",
        }, ensure_ascii=False, indent=2))
        return 0

    run_started = perf_counter()
    folder = _report_path("goal-quality-full-rounds-", report_root=report_root)
    report = {
        "run_id": folder.name.removeprefix("goal-quality-full-rounds-"),
        "status": "preflight",
        "fixture_sha256_before": fixture_hash,
        "frozen_fixture_case_count": len(fixture_cases),
        "selected_frozen_case_ids": [case["case_id"] for case in cases],
        "frozen_case_count": len(cases),
        "frozen_turn_count": call_cap,
        "maximum_model_calls_precomputed_before_requests": call_cap,
        "provider": None,
        "model": None,
        "runtime_identity": None,
        "mode": "normal_goal_conversation_api_isolated_sqlite",
        "synthetic_user": True,
        "synthetic_adoption_plan": deepcopy(SYNTHETIC_ADOPTION_PLAN),
        "automatic_retries": 0,
        "search_call_cap": 0,
        "actual_search_calls": 0,
        "provider_http_requests": [],
        "actual_model_requests": 0,
        "daily_database_written": False,
        "isolated_database_only": True,
        "human_semantic_labels": "deferred_by_user",
        "mechanical_checks_are_not_semantic_accuracy": True,
        "settings_status": None,
        "calls": [],
        "rows": [],
        "token_totals": {"input_tokens": None, "output_tokens": None, "complete": False},
        "elapsed_seconds": 0,
    }
    _write_report(folder, report)
    print(f"PRECOMPUTED_MODEL_CALL_CAP {call_cap}", flush=True)
    print(f"REPORT {folder}", flush=True)

    try:
        settings = Settings.environment()
    except Exception as error:
        report.update(status="blocked_settings", settings_status={"loaded": False, "error_type": type(error).__name__},
                      elapsed_seconds=round(perf_counter() - run_started, 3))
        _write_report(folder, report)
        (folder / "README.md").write_text("# 完整逐轮目标理解验收\n\n本次在模型调用前因 Settings 无法加载而停止。未调用模型、未搜索、未访问日常数据库。\n", encoding="utf-8")
        return 2

    selected_runtime = AIRuntime(settings)
    selected_identity = runtime_identity(selected_runtime)
    runtime_status = selected_runtime.status()
    report.update(provider=selected_identity["provider"], model=selected_identity["model"],
                  runtime_identity=selected_identity)
    ready = settings.algorithm_mode == "member_b_live" and bool(runtime_status["text_ready"])
    report["settings_status"] = {
        "loaded": True,
        "algorithm_mode": settings.algorithm_mode,
        "ai_enabled": bool(settings.ai_enabled),
        "provider": selected_identity["provider"],
        "model": selected_identity["model"],
        "text_ready": bool(runtime_status["text_ready"]),
        "calls_allowed": bool(runtime_status["calls_allowed"]),
        "ready_for_real_rounds": ready,
    }
    if not ready:
        reasons = []
        if settings.algorithm_mode != "member_b_live":
            reasons.append("algorithm_mode_must_be_member_b_live")
        if not settings.ai_enabled:
            reasons.append("ai_disabled_in_settings")
        if not runtime_status["text_ready"]:
            reasons.append("selected_text_provider_not_ready")
        report.update(status="blocked_not_configured", blocked_reasons=reasons)
        report["elapsed_seconds"] = round(perf_counter() - run_started, 3)
        _write_report(folder, report)
        (folder / "README.md").write_text("# 完整逐轮目标理解验收\n\n运行配置未满足真实调用条件；没有自动切换模型，也没有使用规则输出冒充真实模型结果。\n", encoding="utf-8")
        print("BLOCKED: injected runtime Settings do not enable the selected text provider", flush=True)
        return 2

    from dataclasses import replace
    from fastapi.testclient import TestClient
    from skillsmap.api.application import create_app

    original_chat = AIRuntime.chat
    original_post = AIRuntime._post
    active = {"case_id": None, "turn_index": None, "call": None}
    timer_start = run_started

    def measured_chat(runtime, messages, **kwargs):
        runtime._skillsmap_acceptance_case_id = active["case_id"]
        runtime._skillsmap_acceptance_turn_index = active["turn_index"]
        if len(report["calls"]) >= call_cap:
            raise RuntimeError("precomputed full-round model call cap exhausted")
        call = {
            "case_id": active["case_id"],
            "turn_index": active["turn_index"],
            **runtime_identity(runtime),
            "expected_model": runtime.text_model,
            "status": "started",
            "transport_kind": "real_network",
            "input_tokens": None,
            "output_tokens": None,
            "actual_input_messages": deepcopy(messages),
            "request_options": {key: value for key, value in kwargs.items() if key != "headers"},
        }
        report["calls"].append(call)
        active["call"] = call
        _write_report(folder, report)
        started = perf_counter()
        try:
            content, usage = original_chat(runtime, messages, **kwargs)
            call.update(status="transport_success", actual_output_raw=content,
                        input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
            return content, usage
        except Exception as error:
            call.update(status="transport_failed", error_type=type(error).__name__,
                         error_code=getattr(error, "code", None),
                         failure_reason=getattr(error, "reason", None),
                         failure_stage=getattr(error, "stage", None),
                         failure_status=getattr(error, "status", None))
            raise
        finally:
            call["elapsed_seconds"] = round(perf_counter() - started, 3)
            _write_report(folder, report)

    def measured_post(runtime, endpoint, key, payload, **kwargs):
        if len(report["provider_http_requests"]) >= call_cap:
            raise RuntimeError("precomputed provider HTTP request cap exhausted")
        identity = provider_request_identity(runtime, endpoint, payload)
        request_row = {
            "case_id": active["case_id"],
            "turn_index": active["turn_index"],
            "status": "started",
            **identity,
            "transport_kind": "real_network",
            "transport_started": False,
        }
        report["provider_http_requests"].append(request_row)
        if active.get("call") is not None:
            active["call"]["provider_request_identity"] = deepcopy(identity)
        _write_report(folder, report)
        started = perf_counter()
        try:
            if not identity["identity_matches_runtime"]:
                request_row.update(status="blocked_unexpected_model_identity", failure="unexpected_model_identity")
                raise UnexpectedModelIdentityError("provider request does not match injected AIRuntime identity")
            result = original_post(runtime, endpoint, key, payload, **kwargs)
            request_row.update(status="http_response_received", transport_started=True)
            return result
        except Exception as error:
            if request_row["status"] == "started":
                blocked = (type(error).__name__ in {"BudgetGateError", "AcceptanceBudgetBlocked"}
                           or getattr(error, "reason", None) == "budget"
                           or getattr(error, "stage", None) == "admission")
                request_row.update(status="budget_blocked_before_transport" if blocked else "http_request_failed",
                                   transport_started=not blocked, budget_blocked_before_transport=blocked,
                                   error_type=type(error).__name__, error_code=getattr(error, "code", None),
                                   failure_reason=getattr(error, "reason", None),
                                   failure_stage=getattr(error, "stage", None))
            raise
        finally:
            request_row["elapsed_seconds"] = round(perf_counter() - started, 3)
            _write_report(folder, report)

    def forbidden_search(*args, **kwargs):
        report["actual_search_calls"] += 1
        _write_report(folder, report)
        raise AssertionError("goal field acceptance does not permit search")

    temp_dir = tempfile.TemporaryDirectory(prefix="skillsmap-goal-full-rounds-")
    temp_path = Path(temp_dir.name) / "isolated.sqlite"
    database_url = "sqlite:///" + temp_path.as_posix()
    isolated_settings = replace(settings, database_url=database_url, run_worker=False)
    app = None
    failure_stage = "isolated_database_upgrade"
    try:
        upgrade_isolated_database(database_url)
        failure_stage = "create_isolated_api_app"
        app = create_app(isolated_settings)
        report["status"] = "running"
        _write_report(folder, report)
        with patch.object(AIRuntime, "chat", measured_chat), patch.object(AIRuntime, "_post", measured_post), patch.object(AIRuntime, "search", forbidden_search):
            failure_stage = "test_client_startup"
            with TestClient(app) as client:
                failure_stage = "create_csrf_session"
                csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
                failure_stage = "register_synthetic_account"
                register = client.post("/api/v1/auth/register", json={
                    "username": "synthetic_goal_" + uuid4().hex[:14],
                    "password": "Synthetic-only-acceptance-2026!",
                }, headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf})
                if register.status_code != 200:
                    raise RuntimeError("isolated synthetic account registration failed")

                def api(method, path, payload=None):
                    current_csrf = client.get("/api/v1/auth/session").json()["csrf_token"]
                    headers = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": current_csrf,
                               "Idempotency-Key": uuid4().hex}
                    return client.request(method, "/api/v1" + path, json=payload, headers=headers)

                hard_failure = None
                for case in cases:
                    conversation = None
                    case_row = {"case_id": case["case_id"], "synthetic_user": True,
                                "frozen_expected_assertions": case["expected_assertions"], "rounds": []}
                    report["rows"].append(case_row)
                    for turn_index, message in enumerate(case["messages"]):
                        failure_stage = f"conversation_turn:{case['case_id']}:{turn_index}"
                        before = deepcopy(conversation)
                        base_version = before["conversation_version"] if before else 0
                        body = {"message": message, "draft_spec": {}}
                        path = "/goal-conversations"
                        if before:
                            body["base_conversation_version"] = base_version
                            path += "/" + before["conversation_id"] + "/turns"
                        active.update(case_id=case["case_id"], turn_index=turn_index)
                        call_start = len(report["calls"])
                        http_start = len(report["provider_http_requests"])
                        request_started = perf_counter()
                        round_row = {
                            "turn_index": turn_index,
                            "original_user_message": message,
                            "api_request": deepcopy(body),
                            "conversation_before": before,
                            "base_conversation_version": base_version,
                            "api_status_code": None,
                            "mechanical_checks": {},
                        }
                        case_row["rounds"].append(round_row)
                        active["call"] = None
                        try:
                            response = api("POST", path, body)
                        except Exception as error:
                            attach_round_records(round_row, report["calls"][call_start:],
                                                 report["provider_http_requests"][http_start:])
                            failed_plan = SYNTHETIC_ADOPTION_PLAN[case["case_id"]][turn_index]
                            record_synthetic_adoption(round_row, failed_plan, [
                                {"field_path": field_path, "actor": "synthetic_test_user",
                                 "status": "not_applied", "reason": "turn_failed_before_adoption"}
                                for field_path in failed_plan], {})
                            round_row.update(failure="goal_conversation_api_raised", failure_type=type(error).__name__,
                                             mechanical_checks={"api_turn_accepted": False})
                            hard_failure = f"{case['case_id']} turn {turn_index} API raised {type(error).__name__}"
                            _write_report(folder, report)
                            break
                        round_row["api_elapsed_seconds"] = round(perf_counter() - request_started, 3)
                        round_row["api_status_code"] = response.status_code
                        if response.status_code != 200:
                            attach_round_records(round_row, report["calls"][call_start:],
                                                 report["provider_http_requests"][http_start:])
                            failed_plan = SYNTHETIC_ADOPTION_PLAN[case["case_id"]][turn_index]
                            record_synthetic_adoption(round_row, failed_plan, [
                                {"field_path": field_path, "actor": "synthetic_test_user",
                                 "status": "not_applied", "reason": "turn_rejected_before_adoption"}
                                for field_path in failed_plan], {})
                            round_row["failure"] = "goal_conversation_api_rejected_turn"
                            round_row["mechanical_checks"] = {"api_turn_accepted": False}
                            round_row["failure_body"] = response.json() if response.headers.get("content-type", "").startswith("application/json") else None
                            hard_failure = f"{case['case_id']} turn {turn_index} API status {response.status_code}"
                            _write_report(folder, report)
                            break
                        conversation = response.json()
                        round_row.update({
                            "conversation_after_turn": deepcopy(conversation),
                            "draft_spec_after_turn": deepcopy(conversation["draft_spec"]),
                            "field_state_after_turn": deepcopy(conversation.get("field_state", {})),
                            "conversation_version_after_turn": conversation["conversation_version"],
                        })
                        call_delta = report["calls"][call_start:]
                        http_delta = report["provider_http_requests"][http_start:]
                        attach_round_records(round_row, call_delta, http_delta)
                        try:
                            restored_response = client.get("/api/v1/goal-conversations/" + conversation["conversation_id"])
                            restored_ok = restored_response.status_code == 200 and restored_response.json() == conversation
                            round_row["session_restore_matches_saved_turn"] = restored_ok
                        except Exception as error:
                            round_row["session_restore_matches_saved_turn"] = False
                            round_row["session_restore_failure_type"] = type(error).__name__
                            round_row["mechanical_checks"] = {"session_restore_matches_saved_turn": False}
                            failed_plan = SYNTHETIC_ADOPTION_PLAN[case["case_id"]][turn_index]
                            record_synthetic_adoption(round_row, failed_plan, [
                                {"field_path": field_path, "actor": "synthetic_test_user",
                                 "status": "not_applied", "reason": "session_restore_failed_before_adoption"}
                                for field_path in failed_plan], {})
                            hard_failure = f"{case['case_id']} turn {turn_index} session restore raised {type(error).__name__}"
                            _write_report(folder, report)
                            break
                        warning_text = " ".join(conversation["turns"][-1]["clarification"].get("warnings", []))
                        model_ok = real_model_output_valid_and_used(call_delta, http_delta, [warning_text])
                        round_row["real_model_output_valid_and_used"] = model_ok
                        messages_so_far = case["messages"][:turn_index + 1]
                        outcome = {"clarification": conversation["turns"][-1]["clarification"],
                                   "field_state_updates": conversation.get("field_state", {})}
                        checks = mechanical_checks(case, outcome, messages_so_far,
                            check_case_assertions=turn_index == len(case["messages"]) - 1,
                            base_version=base_version)
                        checks["one_real_provider_call_for_turn"] = len(call_delta) == 1
                        started_http = [row for row in http_delta if row.get("transport_started") is True]
                        checks["one_http_request_for_turn"] = (
                            len(started_http) == 1
                            and started_http[0].get("status") == "http_response_received"
                            and started_http[0].get("identity_matches_runtime") is True
                        )
                        checks["real_model_output_valid_and_used"] = model_ok
                        checks["session_restore_matches_saved_turn"] = restored_ok
                        round_row["mechanical_checks"] = checks

                        plan = SYNTHETIC_ADOPTION_PLAN[case["case_id"]][turn_index]
                        proposals = conversation["turns"][-1]["clarification"].get("field_proposals", [])
                        adoption, action_log = adoption_patch(proposals, plan, conversation["draft_spec"])
                        record_synthetic_adoption(round_row, plan, action_log, adoption)
                        if adoption:
                            adoption_response = api("PATCH", "/goal-conversations/" + conversation["conversation_id"] + "/draft", {
                                "base_conversation_version": conversation["conversation_version"],
                                "draft_spec": adoption,
                            })
                            round_row["adoption_http_status"] = adoption_response.status_code
                            if adoption_response.status_code == 200:
                                conversation = adoption_response.json()
                                round_row["conversation_after_adoption"] = deepcopy(conversation)
                                round_row["draft_spec_after_adoption"] = deepcopy(conversation["draft_spec"])
                                round_row["field_state_after_adoption"] = deepcopy(conversation.get("field_state", {}))
                                round_row["conversation_version_after_adoption"] = conversation["conversation_version"]
                            else:
                                round_row["adoption_failure_body"] = adoption_response.json()
                                hard_failure = f"{case['case_id']} turn {turn_index} synthetic adoption rejected"
                        else:
                            round_row["adoption_http_status"] = None
                            round_row["conversation_after_adoption"] = deepcopy(conversation)
                        _write_report(folder, report)
                        print(f"ROUND {case['case_id']} {turn_index + 1}/{len(case['messages'])} call={len(call_delta)} model_ok={model_ok}", flush=True)
                    if hard_failure:
                        break

        report["actual_model_invocations"] = len(report["calls"])
        report["actual_model_requests"] = sum(row.get("transport_started") is True
                                               for row in report["provider_http_requests"])
        report["actual_provider_request_attempts"] = report["actual_model_requests"]
        report["provider_request_record_count"] = len(report["provider_http_requests"])
        report["budget_blocked_provider_requests"] = sum(
            row.get("status") == "budget_blocked_before_transport"
            for row in report["provider_http_requests"])
        report["token_totals"] = aggregate_token_usage(report["calls"])
        report["elapsed_seconds"] = round(perf_counter() - timer_start, 3)
        report["fixture_sha256_after"] = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
        all_rounds = [turn for row in report["rows"] for turn in row["rounds"]]
        report["mechanical_pass_count"] = sum(all(checks.values()) for turn in all_rounds
                                                for checks in [turn.get("mechanical_checks", {})])
        report["mechanical_round_count"] = len(all_rounds)
        report["real_model_success_count"] = sum(bool(turn.get("real_model_output_valid_and_used")) for turn in all_rounds)
        report["search_calls"] = report["actual_search_calls"]
        fixture_unchanged = report["fixture_sha256_before"] == report["fixture_sha256_after"]
        report["fixture_unchanged"] = fixture_unchanged
        report["all_round_checks_passed"] = (
            not hard_failure
            and len(all_rounds) == call_cap
            and report["actual_model_requests"] == call_cap
            and report["actual_model_invocations"] == call_cap
            and report["real_model_success_count"] == call_cap
            and report["mechanical_pass_count"] == report["mechanical_round_count"]
            and report["actual_search_calls"] == 0
            and fixture_unchanged
        )
        if report["all_round_checks_passed"]:
            report["status"] = "completed"
        elif not hard_failure and len(all_rounds) == call_cap:
            report["status"] = "completed_with_failures"
        else:
            report["status"] = "incomplete"
        if hard_failure:
            report["failure"] = hard_failure
        _write_report(folder, report)
        (folder / "README.md").write_text(
            "# 冻结目标案例完整逐轮验收\n\n"
            f"- 冻结案例：{len(cases)}；预先计算的逐轮模型调用上限：{call_cap}。\n"
            f"- 实际模型请求：{report['actual_model_requests']}；搜索：{report['actual_search_calls']}；自动重试：0。\n"
            f"- 合成测试用户：是；每轮采纳动作按预定义字段白名单执行并逐条记录。\n"
            "- 机械定位、状态、版本和调用边界检查不等于自然语言语义准确率；人工语义判断按要求暂缓。\n"
            "- 本地仅使用隔离临时 SQLite；模型密钥不写入报告。\n",
            encoding="utf-8",
        )
        print(f"REPORT {folder}", flush=True)
        print(f"MODEL_REQUESTS {report['actual_model_requests']}/{call_cap}; INVOCATIONS {report['actual_model_invocations']}; TOKENS {report['token_totals']}; ELAPSED {report['elapsed_seconds']}s; SEARCH {report['actual_search_calls']}", flush=True)
        return 0 if report["all_round_checks_passed"] else 1
    except Exception as error:
        failure_detail = None
        if type(error).__name__ == "OperationalError":
            original = getattr(error, "orig", None)
            if original is not None:
                failure_detail = str(original)[:300]
        report.update(status="aborted", failure_type=type(error).__name__, failure_stage=failure_stage,
                      actual_model_invocations=len(report["calls"]),
                      actual_model_requests=len(report["provider_http_requests"]))
        if failure_detail is not None:
            report["failure_detail"] = failure_detail
        report["token_totals"] = aggregate_token_usage(report["calls"])
        report["elapsed_seconds"] = round(perf_counter() - timer_start, 3)
        _write_report(folder, report)
        (folder / "README.md").write_text("# 冻结目标案例完整逐轮验收\n\n执行中断，详见report.json。失败、超时或回退没有计为真实模型成功；未重试或切换模型。\n", encoding="utf-8")
        print(f"ABORTED {type(error).__name__}; report={folder}", flush=True)
        return 1
    finally:
        if app is not None:
            try:
                app.state.db.close()
            except Exception:
                report["isolated_database_disposal"] = "failed"
        try:
            temp_dir.cleanup()
        except PermissionError:
            # Preserve the primary acceptance result while making Windows file
            # handle cleanup visible; no database lives outside this temp dir.
            report["isolated_database_cleanup"] = "deferred_open_file_handle"
            _write_report(folder, report)


def run(live=False):
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["frozen_model_cases"]
    call_cap = len(cases) if live else 0
    report = {"fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "provider": None, "model": None, "runtime_identity": None,
        "live": live, "maximum_model_calls": call_cap, "maximum_provider_http_requests": call_cap,
        "search_calls": 0, "actual_search_calls": 0, "actual_model_requests": 0,
        "daily_database_written": False, "automatic_retries": 0,
        "earlier_turns": "raw user history; explicit rule proposals adopted in synthetic snapshots only",
        "live_scope": "one final-turn model call per case; not every historical turn called live",
        "human_semantic_labels": "deferred_by_user", "rows": [], "calls": [],
        "provider_http_requests": [], "real_model_success_count": 0,
        "model_failure_count": 0, "budget_blocked_count": 0,
        "not_attempted_after_stop_count": 0,
        "terminal_stop_reason": None,
        "token_totals": {"input_tokens": None, "output_tokens": None, "complete": False}}
    timer_start = perf_counter()
    folder = _report_path("goal-quality-acceptance-")
    report["run_id"] = folder.name.removeprefix("goal-quality-acceptance-")
    report["status"] = "running"
    _write_report(folder, report)
    try:
        settings = Settings.environment() if live else None
    except Exception as error:
        report.update(status="blocked_settings", failure_type=type(error).__name__,
                      elapsed_seconds=round(perf_counter() - timer_start, 3))
        report["token_totals"] = aggregate_token_usage(report["calls"])
        _write_report(folder, report)
        return 2
    if live:
        selected_runtime = AIRuntime(settings)
        runtime_status = selected_runtime.status()
        report.update(provider=selected_runtime.provider_id, model=selected_runtime.text_model,
                      runtime_identity=runtime_identity(selected_runtime))
        if (settings.algorithm_mode != "member_b_live" or not settings.ai_enabled
                or not runtime_status["text_ready"]):
            report.update(status="blocked_settings", failure_type="WorkBuddyNotConfigured",
                          elapsed_seconds=round(perf_counter() - timer_start, 3))
            report["token_totals"] = aggregate_token_usage(report["calls"])
            _write_report(folder, report)
            return 2
    service = GoalConversationService(settings) if live else None
    if live:
        selected_runtime = AIRuntime(settings)
        report.update(provider=selected_runtime.provider_id, model=selected_runtime.text_model,
                      runtime_identity=runtime_identity(selected_runtime))
    original_chat = AIRuntime.chat
    original_post = AIRuntime._post
    current_case = [None]
    active_call = [None]
    abort_live_reason = None

    def measured(runtime, *args, **kwargs):
        nonlocal abort_live_reason
        if len(report["calls"]) >= call_cap:
            report["budget_blocked_count"] += 1
            abort_live_reason = "budget_exhausted"
            raise AcceptanceBudgetBlocked("frozen acceptance call budget exhausted")
        messages = args[0] if args else kwargs.get("messages")
        row = {"case_id": current_case[0], **runtime_identity(runtime),
               "expected_model": runtime.text_model, "status": "started", "transport_kind": "real_network",
               "input_tokens": None, "output_tokens": None,
               "actual_input_messages": deepcopy(messages) if isinstance(messages, list) else None,
               "request_options": {key: value for key, value in kwargs.items() if key != "headers"}}
        report["calls"].append(row)
        active_call[0] = row
        started = perf_counter()
        try:
            value, usage = original_chat(runtime, *args, **kwargs)
            row.update(status="transport_success", actual_output_raw=value,
                       input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
            return value, usage
        except Exception as error:
            row.update(status="transport_failed", error_code=getattr(error, "code", type(error).__name__),
                       provider_code=getattr(error, "provider_code", None))
            abort_live_reason = terminal_stop_reason(error) or "provider_failure"
            raise
        finally:
            row["elapsed_seconds"] = round(perf_counter() - started, 3)

    def measured_post(runtime, endpoint, key, payload, **kwargs):
        nonlocal abort_live_reason
        if len(report["provider_http_requests"]) >= report["maximum_provider_http_requests"]:
            report["budget_blocked_count"] += 1
            abort_live_reason = "budget_exhausted"
            raise AcceptanceBudgetBlocked("frozen acceptance provider request budget exhausted")
        identity = provider_request_identity(runtime, endpoint, payload)
        row = {"case_id": current_case[0], **identity, "status": "started",
               "transport_kind": "real_network", "transport_started": False}
        report["provider_http_requests"].append(row)
        if active_call[0] is not None:
            active_call[0]["provider_request_identity"] = deepcopy(identity)
        started = perf_counter()
        try:
            if not identity["identity_matches_runtime"]:
                row.update(status="blocked_unexpected_model_identity", failure="unexpected_model_identity")
                raise UnexpectedModelIdentityError("provider request does not match injected AIRuntime identity")
            row["transport_started"] = True
            result = original_post(runtime, endpoint, key, payload, **kwargs)
            row["status"] = "http_response_received"
            return result
        except Exception as error:
            if row["status"] == "started":
                blocked = (type(error).__name__ in {"BudgetGateError", "AcceptanceBudgetBlocked"}
                           or getattr(error, "reason", None) == "budget"
                           or getattr(error, "stage", None) == "admission")
                row.update(status="budget_blocked_before_transport" if blocked else "http_request_failed",
                           budget_blocked_before_transport=blocked,
                           transport_started=not blocked,
                           error_type=type(error).__name__, error_code=getattr(error, "code", None),
                           failure_reason=getattr(error, "reason", None),
                           failure_stage=getattr(error, "stage", None))
            abort_live_reason = terminal_stop_reason(error) or "provider_failure"
            raise
        finally:
            row["elapsed_seconds"] = round(perf_counter() - started, 3)

    timer_start = perf_counter()
    with patch.object(AIRuntime, "chat", measured), patch.object(AIRuntime, "_post", measured_post), patch.object(AIRuntime, "search", side_effect=AssertionError("No search permitted")):
        for case in cases:
            current_case[0] = case["case_id"]
            snapshot = snapshot_for(case["messages"])
            request = {"base_conversation_version": snapshot["base_version"], "draft_spec": snapshot["draft"],
                "turns": (snapshot["old"] or {}).get("turns", []), "current_message": snapshot["current_message"],
                "field_state": snapshot["field_state"]}
            rules = propose_goal_fields(request)
            if live and abort_live_reason:
                report["not_attempted_after_stop_count"] += 1
                report["rows"].append({"case_id": case["case_id"], "input": snapshot,
                    "frozen_expected_assertions": case["expected_assertions"], "rules_output": rules,
                    "output": None, "checks": {"real_model_call_succeeded": False},
                    "status": "not_attempted_after_terminal_failure",
                    "terminal_stop_reason": abort_live_reason,
                    "semantic_review_status": "deferred_by_user",
                    "actual_model_calls": [], "actual_provider_http_requests": []})
                continue
            call_start = len(report["calls"])
            req_start = len(report["provider_http_requests"])
            active_call[0] = None
            try:
                output = service.clarify(snapshot) if live else rules
            except Exception as error:
                if live and abort_live_reason is None:
                    abort_live_reason = terminal_stop_reason(error) or "service_failure"
                calls = report["calls"][call_start:]
                requests = report["provider_http_requests"][req_start:]
                report["rows"].append({"case_id": case["case_id"], "input": snapshot,
                    "frozen_expected_assertions": case["expected_assertions"], "rules_output": rules,
                    "output": None, "status": "failed", "checks": {"model_output_available": False},
                    "semantic_review_status": "deferred_by_user", "failure_type": type(error).__name__,
                    "terminal_stop_reason": abort_live_reason,
                    "actual_model_calls": deepcopy(calls),
                    "actual_provider_http_requests": deepcopy(requests)})
                print("FAIL " + case["case_id"] + " model or service call raised", flush=True)
                continue
            calls = report["calls"][call_start:]
            requests = report["provider_http_requests"][req_start:]
            checks = mechanical_checks(case, output)
            if live:
                checks["real_model_call_succeeded"] = real_model_output_valid_and_used(
                    calls, requests, output["clarification"].get("warnings", []))
            report["rows"].append({"case_id": case["case_id"], "input": snapshot,
                "frozen_expected_assertions": case["expected_assertions"], "rules_output": rules,
                "output": output, "checks": checks, "semantic_review_status": "deferred_by_user",
                "actual_model_calls": deepcopy(calls), "actual_provider_http_requests": deepcopy(requests)})
            print(("PASS " if all(checks.values()) else "FAIL ") + case["case_id"], flush=True)
    report["actual_model_calls"] = len(report["calls"])
    report["actual_model_call_attempts"] = len(report["calls"])
    report["actual_provider_request_attempts"] = len(report["provider_http_requests"])
    report["actual_model_requests"] = sum(row.get("transport_started") is True for row in report["provider_http_requests"])
    report["mechanical_pass_count"] = sum(all(row["checks"].values()) for row in report["rows"])
    report["real_model_success_count"] = sum(bool(row.get("checks", {}).get("real_model_call_succeeded"))
                                             for row in report["rows"])
    attempted_live_rows = [row for row in report["rows"]
                           if row.get("status") != "not_attempted_after_terminal_failure"]
    report["model_failure_count"] = sum(
        not bool(row.get("checks", {}).get("real_model_call_succeeded")) for row in attempted_live_rows
    ) if live else 0
    report["token_totals"] = aggregate_token_usage(report["calls"])
    report["elapsed_seconds"] = round(perf_counter() - timer_start, 3)
    report["terminal_stop_reason"] = abort_live_reason
    successful_live_run = (not live or (report["real_model_success_count"] == call_cap
        and report["actual_model_call_attempts"] == call_cap
        and report["actual_model_requests"] == call_cap and abort_live_reason is None))
    report["status"] = "completed" if report["mechanical_pass_count"] == len(cases) and successful_live_run else "incomplete"
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "README.md").write_text("# 冻结多轮案例验收\n\n机械检查与真实调用结果见report.json；自然语言语义人工判定按用户要求暂缓。历史轮次是合成输入，非全轮真实会话。\n", encoding="utf-8")
    print(folder)
    return int(report["mechanical_pass_count"] != len(cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Legacy mode: one final-turn model call per frozen case")
    parser.add_argument("--mode", choices=("legacy", "full-rounds"), default="legacy",
                        help="Keep the original one-call mode or explicitly select all frozen turns")
    parser.add_argument("--validate-only", action="store_true",
                        help="Offline full-round plan validation; performs zero model/API calls")
    parser.add_argument("--case-id", action="append", dest="case_ids",
                        help="Run a selected whole frozen case; may be repeated, does not change its messages")
    args = parser.parse_args()
    if args.mode == "full-rounds":
        if args.validate_only:
            raise SystemExit(run_full_rounds(validate_only=True, case_ids=args.case_ids))
        if not args.live:
            parser.error("full-rounds requires --live; use --validate-only for offline validation")
        raise SystemExit(run_full_rounds(case_ids=args.case_ids))
    if args.validate_only:
        parser.error("--validate-only is available only with --mode full-rounds")
    raise SystemExit(run(args.live))
