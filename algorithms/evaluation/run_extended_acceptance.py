"""Offline state invariants and explicitly bounded WorkBuddy acceptance.

Default execution reads no private settings and performs no network requests.
Live model requests and source downloads require separate explicit flags. This
runner never searches, retries transport, writes business data, or labels model
judgments as human expert review.
"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps/api/src"), str(ROOT / "algorithms/src"), str(ROOT)]

from skillsmap.core.config import Settings
from skillsmap.integrations.ai_provider import (
    AIRuntime, AIRequestCancelled, WORKBUDDY_CHAT_SUFFIX, WORKBUDDY_MODEL,
)
from skillsmap_algorithms.goal_understanding.api import propose_goal_fields
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from body_evidence import (
    build_claim_segment_locators, extract_body_snapshot, load_existing_source_bundle,
)

REPORT_ROOT = ROOT / "artifacts/reports"
IDENTITY = {"provider_id": "workbuddy", "model": WORKBUDDY_MODEL}
FIELD_CASES = [
    ("partial", "目标：学习摄影。领域：摄影。", [], {}, "partial"),
    ("negative", "基础：会使用电子表格，但不会 Python。", [], {}, "negative"),
    ("correction", "用途：整理自己的 CSV。", ["用途：制作网页。"], {}, "correction"),
    ("clear", "清空基础。", ["基础：会 Python。"], {}, "clear"),
    ("clear-persisted", "范围：字典。", ["基础：会 Python。", "清空基础。"], {}, "clear"),
    ("contradiction", "基础：会 Python。基础：不会 Python。", [], {}, "contradiction"),
    ("ambiguous", "那个先不学吧。", ["目标：处理 CSV。范围：列表、字典。"], {}, "ambiguous"),
    ("boundary", "范围：列表、字典。不包括爬虫。", [], {}, "boundary"),
    ("nested-exclusion", "范围：Python。不包括 Python 中的爬虫。", [], {}, "nested"),
    ("same-turn-scope-conflict", "范围：爬虫。排除：爬虫。", [], {}, "scope-conflict"),
    ("vague-depth", "学一点，能用就行。", [], {}, "vague"),
    ("accepted-draft", "再给我一些建议。", ["用途：整理 CSV。"], {"purpose": "整理 CSV"}, "accepted"),
]
GRAPH_CASES = (
    ("python-containers", "理解Python列表和字典", ["列表", "字典"], ["机器学习", "爬虫"], ["py-lists", "py-intro"]),
    ("python-csv", "用Python读取CSV表格", ["CSV读取", "字典访问"], ["爬虫", "神经网络"], ["py-lists", "py-csv"]),
    ("javascript-promise", "理解JavaScript Promise异步处理", ["Promise", "异步状态"], ["React", "服务器部署"], ["js-promise"]),
)
SOURCES = [
    ("py-lists", "https://docs.python.org/3/tutorial/datastructures.html", "Python Data Structures", "PSF documentation license"),
    ("py-intro", "https://docs.python.org/3/tutorial/introduction.html", "Python Introduction", "PSF documentation license"),
    ("py-csv", "https://docs.python.org/3/library/csv.html", "Python csv", "PSF documentation license"),
    ("js-promise", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Promise", "MDN Promise", "CC-BY-SA documentation; source attribution retained"),
]


class AcceptanceBudgetBlocked(RuntimeError):
    pass


def payload(message, history, draft):
    return dict(base_conversation_version=len(history), draft_spec=deepcopy(draft),
                turns=[{"message": value} for value in history], current_message=message, field_state={})


def select_field_cases(selector=None):
    selected = set(selector.split(",")) if selector else None
    return [case for case in FIELD_CASES if selected is None or case[0] in selected]


def select_graph_cases(selector=None):
    selected = set(selector.split(",")) if selector else None
    return [case for case in GRAPH_CASES if selected is None or case[0] in selected]


def compute_call_budget(*, field_count, graph_count, graph_attempt_limit):
    """Conservative cap: one field call per row plus every repair/review slot per graph."""
    if min(field_count, graph_count) < 0 or not 1 <= graph_attempt_limit <= 6:
        raise ValueError("invalid acceptance budget inputs")
    return {
        "field_chat_attempts": field_count,
        "graph_chat_attempts": graph_count * graph_attempt_limit,
        "maximum_model_chat_attempts": field_count + graph_count * graph_attempt_limit,
        "maximum_model_http_requests": field_count + graph_count * graph_attempt_limit,
        "per_graph_attempt_limit": graph_attempt_limit,
        "maximum_search_requests": 0,
    }


def require_budget_slot(attempt_count, maximum_attempts):
    if attempt_count >= maximum_attempts:
        raise AcceptanceBudgetBlocked("acceptance request budget exhausted")


def report_request_options(options):
    """Keep serializable request settings while describing injected callbacks safely."""
    safe = {}
    for key, value in options.items():
        if key == "headers":
            continue
        if callable(value):
            safe[key] = {"kind": "callback", "name": getattr(value, "__name__", type(value).__name__)}
        elif value is None or type(value) in (str, int, float, bool):
            safe[key] = value
        elif isinstance(value, (list, tuple)) and all(
            item is None or type(item) in (str, int, float, bool) for item in value
        ):
            safe[key] = list(value)
        elif isinstance(value, dict) and all(
            isinstance(item_key, str) and (
                item is None or type(item) in (str, int, float, bool)
            ) for item_key, item in value.items()
        ):
            safe[key] = deepcopy(value)
        else:
            # The report must not stringify arbitrary objects: they may contain
            # secrets, prompt data or runtime-only state.
            safe[key] = {"kind": "omitted_non_json_option", "type": type(value).__name__}
    return safe


def generation_identity(provider):
    runtime = provider.runtime
    if runtime.provider_id != "workbuddy" or runtime.text_model != WORKBUDDY_MODEL:
        raise ValueError("candidate generation identity must match the WorkBuddy runtime")
    return {"provider_id": runtime.provider_id, "model": runtime.text_model}


def check_invariants(case, output, request):
    clarification = output["clarification"]
    by_path = {item["field_path"]: item for item in clarification.get("field_proposals", [])}
    states = output["field_state_updates"]
    raw = [turn["message"] for turn in request["turns"]] + [request["current_message"]]
    grounded = True
    for proposal in by_path.values():
        if proposal["status"] == "explicit":
            if not proposal["evidence"]:
                grounded = False
            for reference in proposal["evidence"]:
                try:
                    if raw[reference["turn_index"]][reference["start"]:reference["end"]] != reference["quote"]:
                        grounded = False
                except (KeyError, IndexError, TypeError):
                    grounded = False
    checks = {"bounded_questions": len(clarification["questions"]) <= 3,
              "explicit_evidence_grounded": grounded,
              "not_confirmed": not clarification["ready_to_confirm"]}
    kind = case[-1]
    if kind == "negative":
        checks["negation_retained"] = "不会 Python" in str(by_path.get("spec.current_level", {}).get("value", ""))
    if kind == "correction":
        checks["latest_value"] = by_path.get("spec.purpose", {}).get("value") == "整理自己的 CSV"
    if kind == "clear":
        checks["clear_not_revived"] = states.get("spec.current_level", {}).get("status") == "cleared"
    if kind == "contradiction":
        checks["conflict_not_mastery"] = states.get("spec.current_level", {}).get("status") == "needs_clarification"
    if kind == "ambiguous":
        checks["ambiguous_reference_did_not_remove_scope"] = by_path.get("spec.boundary.included_topics", {}).get("value") == ["列表", "字典"]
    if kind == "boundary":
        checks["excluded_separate"] = by_path.get("spec.boundary.excluded_topics", {}).get("value") == ["爬虫"]
    if kind == "nested":
        checks["nested_exclusion_retained"] = bool(by_path.get("spec.boundary.excluded_topics", {}).get("value"))
    if kind == "scope-conflict":
        checks["conflict_retained"] = any(value.get("status") == "needs_clarification" for key, value in states.items() if "topics" in key)
    if kind == "accepted":
        checks["accepted_value_not_overwritten"] = not by_path.get("spec.purpose") or by_path["spec.purpose"].get("value") == "整理 CSV"
    return checks


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def _source_opener():
    # One explicit attempt per white-listed URL. Do not inherit system proxy
    # variables, follow redirects, search, or recursively fetch linked pages.
    return build_opener(ProxyHandler({}), _NoRedirect())


def snapshot_sources(folder, report, request_cap, *, global_budget=None, opener=None):
    materials, metadata = [], []
    manifests = []
    selected_opener = opener or _source_opener()

    def persist():
        (folder / "materials.json").write_text(json.dumps(materials, ensure_ascii=False, indent=2), encoding="utf-8")
        (folder / "sources.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        evidence = {"source_snapshots": manifests, "claim_locators": []}
        report["body_evidence"] = evidence
        (folder / "body-evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    for source_id, url, title, license_note in SOURCES:
        if len(report["source_http_requests"]) >= request_cap:
            report["budget_blocked_count"] += 1
            raise AcceptanceBudgetBlocked("source download budget exhausted")
        entry = {"source_id": source_id, "url": url, "status": "attempted", "transport_started": False}
        report["source_http_requests"].append(entry)
        budget_token = global_budget.begin_source_request(source_id, url) if global_budget else None
        if budget_token:
            entry["global_request_id"] = budget_token
        started = perf_counter()
        source_status = "failed"
        source_code = None
        try:
            request = Request(url, headers={"User-Agent": "SkillsMap-local-acceptance/1.0"})
            entry["transport_started"] = True
            with selected_opener.open(request, timeout=30) as response:
                source_code = getattr(response, "status", None)
                final_url = response.geturl()
                if final_url != url:
                    raise ValueError("source redirected; exact pinned URL required")
                if getattr(response, "status", 200) != 200:
                    raise ValueError("source returned a non-success HTTP status")
                raw = response.read(2_000_001)
                content_type = response.headers.get("Content-Type", "unknown")
            if len(raw) > 2_000_000:
                raise ValueError("source exceeds bounded snapshot size")
            now = datetime.now(timezone.utc).isoformat()
            material, manifest = extract_body_snapshot(
                source_id=source_id, source_title=title, requested_url=url,
                final_url=final_url, fetched_at=now, raw_body=raw, content_type=content_type,
            )
            materials.append(material)
            manifest["license_note"] = license_note
            manifests.append(manifest)
            metadata.append(dict(source_id=source_id, url=url, final_url=final_url,
                title=title, license_note=license_note, fetched_at=now,
                http_status=source_code, content_type=content_type,
                raw_content_sha256=manifest["raw_content_sha256"],
                body_text_sha256=manifest["body_text_sha256"],
                characters=manifest["body_characters"], read_status="full", snapshot_complete=True))
            (folder / (source_id + ".html")).write_bytes(raw)
            entry["status"] = "response_received"
            entry["http_status"] = source_code
            entry["elapsed_seconds"] = round(perf_counter() - started, 3)
            source_status = "response_received"
            persist()
            if global_budget:
                global_budget.finish_source_request(budget_token, status=source_status, http_status=source_code)
        except Exception as error:
            if isinstance(error, HTTPError):
                source_code = error.code
            entry.update(status="failed", http_status=source_code,
                failure_type=type(error).__name__, elapsed_seconds=round(perf_counter() - started, 3))
            if isinstance(error, (TypeError, ValueError)):
                entry["failure_detail"] = str(error)[:300]
            metadata.append(dict(source_id=source_id, url=url, title=title,
                license_note=license_note, fetched_at=datetime.now(timezone.utc).isoformat(),
                http_status=source_code, read_status="failed", snapshot_complete=False,
                failure_type=type(error).__name__,
                failure_detail=str(error)[:300] if isinstance(error, (TypeError, ValueError)) else None))
            manifests.append(dict(source_id=source_id, requested_url=url, final_url=None,
                read_status="failed", failure_type=type(error).__name__, http_status=source_code,
                segments=[]))
            persist()
            if global_budget:
                global_budget.finish_source_request(budget_token, status="failed", http_status=source_code,
                    failure_type=type(error).__name__)
            raise
    persist()
    return materials, metadata


def aggregate_usage(calls):
    values = {}
    complete = bool(calls)
    for key in ("input_tokens", "output_tokens"):
        samples = [call.get(key) for call in calls]
        if not samples or any(value is None for value in samples):
            values[key] = None
            complete = False
        else:
            values[key] = sum(samples)
    values["complete"] = complete
    return values


def _safe_api_failure(error):
    return {
        "error_type": type(error).__name__,
        "error_code": getattr(error, "code", None),
        "stage": getattr(error, "stage", None),
        "reason": getattr(error, "reason", None),
        "http_status": getattr(error, "status", None),
    }


def terminal_stop_reason(error):
    """Classify failures after which this bounded run must issue no more I/O."""
    if isinstance(error, (AIRequestCancelled, AcceptanceBudgetBlocked)):
        return "cancelled" if isinstance(error, AIRequestCancelled) else "budget_exhausted"
    safe = _safe_api_failure(error)
    reason, code = safe.get("reason"), safe.get("error_code")
    if reason in {"auth", "quota", "budget", "cancelled", "busy", "not_configured"}:
        return reason
    if code in {"FORBIDDEN", "RATE_LIMITED"}:
        return str(code).lower()
    return None


def run(args, *, settings_loader=None, report_root=None, global_budget=None,
        source_snapshot_bundle=None):
    field_cases = select_field_cases(args.field_cases)
    graph_cases = select_graph_cases(args.graph_cases)
    live = args.live_fields or args.live_graphs
    download_sources = args.sources
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    folder = Path(report_root or REPORT_ROOT) / ("extended-acceptance-" + run_id)
    folder.mkdir(parents=True, exist_ok=False)
    report = {
        "run_id": run_id, "status": "running", "provider": None, "model": None,
        "runtime_identity": None, "live_enabled": live, "live_fields_enabled": args.live_fields,
        "live_graphs_enabled": args.live_graphs, "source_downloads_enabled": download_sources,
        "maximum_model_chat_attempts": 0, "maximum_model_http_requests": 0,
        "maximum_source_http_requests": len(SOURCES) if download_sources else 0,
        "actual_model_chat_attempts": 0, "actual_model_http_requests": 0,
        "actual_source_http_requests": 0, "search_calls": 0, "automatic_retries": 0,
        "budget_blocked_count": 0, "model_failure_count": 0, "model_success_count": 0,
        "daily_database_written": False,
        "label_origin": "repository-authored state invariants; domain labels pending independent human review",
        "real_model_quality_claim": "not_evaluated_by_mechanical_acceptance",
        "rows": [], "domain_cases": [], "calls": [], "provider_http_requests": [], "source_http_requests": [],
        "token_totals": {"input_tokens": None, "output_tokens": None, "complete": False},
    }
    def persist_report():
        temporary = folder / "report.json.tmp"
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(folder / "report.json")

    persist_report()
    timer_start = perf_counter()
    settings = None
    if live:
        try:
            settings = (settings_loader or Settings.environment)()
            runtime = AIRuntime(settings)
            status = runtime.status()
            if (runtime.provider_id != "workbuddy" or runtime.text_model != WORKBUDDY_MODEL
                    or not settings.ai_enabled or not settings.workbuddy_api_key
                    or settings.algorithm_mode != "member_b_live"):
                raise RuntimeError("enabled WorkBuddy proxy and a WorkBuddy model adapter are required")
            report.update(provider=runtime.provider_id, model=runtime.text_model,
                          runtime_identity={"provider_id": runtime.provider_id, "model": runtime.text_model})
            graph_attempt_limit = settings.graph_max_attempts if args.live_graphs else 1
            model_budget = compute_call_budget(field_count=len(field_cases) if args.live_fields else 0,
                                               graph_count=len(graph_cases) if args.live_graphs else 0,
                                               graph_attempt_limit=graph_attempt_limit)
            report.update(model_budget=model_budget,
                          maximum_model_chat_attempts=model_budget["maximum_model_chat_attempts"],
                          maximum_model_http_requests=model_budget["maximum_model_http_requests"],
                          runtime_ready=status["text_ready"])
            # Persist the calculated limits before creating a service or making
            # any network request, so an interrupted run still records its cap.
            folder.joinpath("report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as error:
            report.update(status="blocked_settings", settings_failure_type=type(error).__name__,
                          elapsed_seconds=round(perf_counter() - timer_start, 3))
            folder.joinpath("report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            return 2
    else:
        report["model_budget"] = compute_call_budget(field_count=0, graph_count=0, graph_attempt_limit=1)

    if args.live_fields:
        from skillsmap.services.goal_conversations import GoalConversationService
        service = GoalConversationService(settings)
    else:
        service = None
    abort_live_reason = None
    active_case = [None]
    active_call = [None]
    original_chat = AIRuntime.chat
    original_post = AIRuntime._post

    def measured_chat(runtime, *positional, **kwargs):
        nonlocal abort_live_reason
        runtime._skillsmap_acceptance_case_id = active_case[0]
        runtime._skillsmap_acceptance_turn_index = None
        if abort_live_reason:
            report["budget_blocked_count"] += 1
            raise AcceptanceBudgetBlocked("model work stopped after a prior terminal failure: " + abort_live_reason)
        try:
            require_budget_slot(len(report["calls"]), report["maximum_model_chat_attempts"])
        except AcceptanceBudgetBlocked:
            report["budget_blocked_count"] += 1
            abort_live_reason = "budget_exhausted"
            raise
        messages = positional[0] if positional else kwargs.get("messages")
        row = {"case_id": active_case[0], "identity": dict(provider_id=runtime.provider_id, model=runtime.text_model),
               "expected_identity": dict(provider_id="workbuddy", model=WORKBUDDY_MODEL),
               "status": "attempted", "transport_kind": "real_network", "input_tokens": None,
               "output_tokens": None, "actual_input_messages": deepcopy(messages) if isinstance(messages, list) else None,
               "request_options": report_request_options(kwargs)}
        report["calls"].append(row)
        active_call[0] = row
        started = perf_counter()
        try:
            value, usage = original_chat(runtime, *positional, **kwargs)
            row.update(status="response_received", actual_output_raw=value,
                       input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))
            return value, usage
        except Exception as error:
            safe = _safe_api_failure(error)
            row.update(status="failed", **safe)
            stop_reason = terminal_stop_reason(error)
            if stop_reason:
                abort_live_reason = stop_reason
            raise
        finally:
            row["elapsed_seconds"] = round(perf_counter() - started, 3)
            persist_report()

    def measured_post(runtime, endpoint, key, body, **kwargs):
        nonlocal abort_live_reason
        if abort_live_reason:
            report["budget_blocked_count"] += 1
            raise AcceptanceBudgetBlocked("provider request stopped after a terminal failure")
        try:
            require_budget_slot(len(report["provider_http_requests"]), report["maximum_model_http_requests"])
        except AcceptanceBudgetBlocked:
            report["budget_blocked_count"] += 1
            abort_live_reason = "budget_exhausted"
            raise
        identity_match = endpoint == runtime.settings.workbuddy_base_url + WORKBUDDY_CHAT_SUFFIX and body.get("model") == runtime.text_model
        record = {"case_id": active_case[0], "endpoint": endpoint,
                  "provider": runtime.provider_id, "model": body.get("model"),
                  "expected_provider": "workbuddy", "expected_model": WORKBUDDY_MODEL,
                  "identity_matches_runtime": body.get("model") == runtime.text_model,
                  "endpoint_matches_proxy": endpoint == runtime.settings.workbuddy_base_url + WORKBUDDY_CHAT_SUFFIX,
                  "status": "blocked_identity" if not identity_match else "attempted",
                  "transport_kind": "real_network", "transport_started": False}
        report["provider_http_requests"].append(record)
        if active_call[0] is not None:
            active_call[0]["provider_request_identity"] = deepcopy(record)
        if not identity_match:
            raise RuntimeError("Unexpected provider request identity or endpoint")
        record["transport_started"] = True
        started = perf_counter()
        try:
            result = original_post(runtime, endpoint, key, body, **kwargs)
            record["status"] = "response_received"
            return result
        except Exception as error:
            record.update(status="failed", **_safe_api_failure(error))
            stop_reason = terminal_stop_reason(error)
            if stop_reason:
                abort_live_reason = stop_reason
            raise
        finally:
            record["elapsed_seconds"] = round(perf_counter() - started, 3)
            persist_report()

    with patch.object(AIRuntime, "chat", measured_chat), patch.object(AIRuntime, "_post", measured_post), \
         patch.object(AIRuntime, "search", side_effect=AssertionError("Acceptance permits zero search calls")), \
         patch.object(AIRuntime, "search_with_usage", side_effect=AssertionError("Acceptance permits zero search calls")):
        for case in field_cases:
            case_id, message, history, draft, _kind = case
            request = payload(message, history, draft)
            for method, current in (("rules_full_history", request),
                                    ("rules_last_turn_only", {**request, "turns": []})):
                result = propose_goal_fields(current)
                report["rows"].append({"case_id": case_id, "method": method,
                                       "checks": check_invariants(case, result, request), "output": result})
            if args.live_fields:
                if abort_live_reason:
                    report["rows"].append({"case_id": case_id, "method": "workbuddy_full_history",
                        "input": request, "checks": {"real_model_output_used": False},
                        "status": "not_attempted_after_terminal_failure", "terminal_failure": abort_live_reason})
                    continue
                start_calls = len(report["calls"])
                start_http = len(report["provider_http_requests"])
                snapshot = {"message": message, "current_message": message, "base_version": len(history),
                            "draft": draft, "old": {"turns": request["turns"]} if history else None,
                            "field_state": {}}
                active_case[0] = case_id
                try:
                    output = service.clarify(snapshot)
                    checks = check_invariants(case, output, request)
                    call_rows = report["calls"][start_calls:]
                    http_rows = report["provider_http_requests"][start_http:]
                    provider_success = (output.get("mode") == "model" and bool(call_rows)
                        and all(call.get("status") == "response_received" for call in call_rows)
                        and bool(http_rows) and all(item.get("status") == "response_received"
                            and item.get("identity_matches_runtime") and item.get("endpoint_matches_proxy")
                            for item in http_rows)
                        and not any(str(warning).startswith("目标模型") for warning in output["clarification"].get("warnings", [])))
                    checks["real_model_output_used"] = provider_success
                    row = {"case_id": case_id, "method": "workbuddy_full_history", "input": request,
                           "checks": checks, "output": output, "actual_model_calls": deepcopy(call_rows),
                           "actual_provider_http_requests": deepcopy(http_rows),
                           "generation_identity": dict(report["runtime_identity"] or {})}
                    report["rows"].append(row)
                    if provider_success:
                        report["model_success_count"] += 1
                    else:
                        report["model_failure_count"] += 1
                except Exception as error:
                    call_rows = report["calls"][start_calls:]
                    http_rows = report["provider_http_requests"][start_http:]
                    report["rows"].append({"case_id": case_id, "method": "workbuddy_full_history",
                        "input": request, "checks": {"real_model_output_used": False},
                        "failure": _safe_api_failure(error), "actual_model_calls": deepcopy(call_rows),
                        "actual_provider_http_requests": deepcopy(http_rows),
                        "generation_identity": dict(report["runtime_identity"] or {})})
                    report["model_failure_count"] += 1
                if abort_live_reason:
                    # Remaining rows still receive offline rules, but no more live request is made.
                    continue

        if download_sources and not abort_live_reason:
            if source_snapshot_bundle is not None:
                try:
                    bundle = load_existing_source_bundle(
                        source_snapshot_bundle,
                        expected_sources={source_id: url for source_id, url, _title, _license in SOURCES},
                    )
                    copied_raw_sources = []
                    bundle_dir = Path(bundle["body_evidence"]["bundle_directory"])
                    for manifest in bundle["body_evidence"]["source_snapshots"]:
                        source_id = manifest["source_id"]
                        raw_path = bundle_dir / (source_id + ".html")
                        raw_body = raw_path.read_bytes()
                        if hashlib.sha256(raw_body).hexdigest() != manifest.get("raw_content_sha256"):
                            raise ValueError("copied source body no longer matches its recorded raw hash")
                        copied_path = folder / (source_id + ".html")
                        copied_path.write_bytes(raw_body)
                        copied_raw_sources.append({"source_id": source_id, "file": copied_path.name,
                                                   "raw_content_sha256": manifest["raw_content_sha256"]})
                    bundle["body_evidence"]["copied_raw_source_files"] = copied_raw_sources
                    materials, metadata = bundle["materials"], bundle["sources"]
                    report["sources"] = metadata
                    report["source_snapshot_reuse"] = bundle["body_evidence"]
                    report["body_evidence"] = bundle["body_evidence"]
                    (folder / "materials.json").write_text(
                        json.dumps(materials, ensure_ascii=False, indent=2), encoding="utf-8")
                    (folder / "sources.json").write_text(
                        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
                    (folder / "body-evidence.json").write_text(
                        json.dumps(bundle["body_evidence"], ensure_ascii=False, indent=2), encoding="utf-8")
                    persist_report()
                except Exception as error:
                    report["source_failure"] = _safe_api_failure(error)
                    report["source_snapshot_reuse_failure_type"] = type(error).__name__
                    report["source_snapshot_reuse_blocked"] = True
                    materials = []
            else:
                try:
                    materials, metadata = snapshot_sources(folder, report, report["maximum_source_http_requests"],
                        global_budget=global_budget)
                    report["sources"] = metadata
                except Exception as error:
                    report["source_failure"] = _safe_api_failure(error)
                    materials = []
        else:
            materials = []
            if download_sources and abort_live_reason:
                report["source_downloads_skipped_reason"] = abort_live_reason

        if args.live_graphs and not abort_live_reason and download_sources and len(materials) != len(SOURCES):
            report["source_material_gate"] = "blocked_missing_or_incomplete_source_body"
            report["domain_cases"] = [{"case_id": case[0], "status": "blocked_missing_source_body",
                "candidate": None, "review_status": "pending", "semantic_review_status": "pending_human_review"}
                for case in graph_cases]

        if args.live_graphs and not abort_live_reason and (not download_sources or len(materials) == len(SOURCES)):
            from skillsmap_algorithms.graph_generation.api import generate_candidate
            from skillsmap_algorithms.graph_evolution.review import export_review_package
            report["domain_cases"] = []
            for case in graph_cases:
                if abort_live_reason:
                    report["domain_cases"].append({"case_id": case[0], "status": "not_attempted_after_terminal_failure"})
                    continue
                case_id, title, topics, excluded, source_ids = case
                available = [item for item in materials if item["source_ref"]["source_id"] in source_ids]
                spec = {"title": title, "domain": "编程", "purpose": title,
                        "current_level": "刚接触此主题", "explanation_preference": "示例",
                        "boundary": {"included_topics": topics, "excluded_topics": excluded,
                                     "target_depth": "basic", "notes": "本轮只学习上述主题，不要求部署或其他应用"}}
                goal = {"goal_id": case_id, "goal_version": 1, "graph_version": 0,
                        "status": "confirmed", "confirmed_at": datetime.now(timezone.utc).isoformat(), "spec": spec}
                request = {"goal": goal, "graph": None, "base_graph_version": 0}
                from skillsmap.integrations.ai_provider import WorkBuddyGraphProvider
                from skillsmap.integrations.model_runtime import ContractJSONProvider

                class RecordedProvider(WorkBuddyGraphProvider):
                    def __init__(self, selected_runtime):
                        super().__init__(selected_runtime)
                        self.raw_responses = []

                    def _complete(self, task, body):
                        result = super()._complete(task, body)
                        self.raw_responses.append(result)
                        return result

                provider = RecordedProvider(AIRuntime(settings))
                wrapped_provider = ContractJSONProvider(provider, max_attempts=provider.max_attempts)
                active_case[0] = case_id
                start_calls = len(report["calls"])
                start_http = len(report["provider_http_requests"])
                status = "failed"
                try:
                    with provider.runtime.operation(model_calls=provider.max_attempts, search_calls=0):
                        candidate = generate_candidate(request, provider=wrapped_provider, materials=available)
                    actual_identity = generation_identity(provider)
                    package = export_review_package(candidate, goal=goal, base_graph=None, materials=available,
                        generation_identity=actual_identity,
                        attestation_key=(settings.review_attestation_key.encode()
                                         if len(settings.review_attestation_key.encode()) >= 32 else None))
                    body_evidence = build_claim_segment_locators(package, available,
                        [item for item in report.get("body_evidence", {}).get("source_snapshots", [])
                         if item.get("source_id") in {m["source_ref"]["source_id"] for m in available}], candidate)
                    call_rows = report["calls"][start_calls:]
                    http_rows = report["provider_http_requests"][start_http:]
                    model_success = (provider.calls_used > 0 and provider.last_error is None
                        and candidate.get("validation", {}).get("structural") == "passed"
                        and not getattr(provider, "result_is_skeleton", False)
                        and all(row.get("status") == "response_received" for row in call_rows)
                        and bool(http_rows) and all(row.get("status") == "response_received"
                            and row.get("identity_matches_runtime") and row.get("endpoint_matches_proxy") for row in http_rows))
                    status = "model_candidate_received" if model_success else "degraded_or_invalid"
                    report["domain_cases"].append({"case_id": case_id, "status": status,
                        "goal": goal, "candidate": candidate, "raw_model_outputs": deepcopy(provider.raw_responses),
                        "actual_model_calls": deepcopy(call_rows), "actual_provider_http_requests": deepcopy(http_rows),
                        "shared_model_calls": provider.calls_used, "candidate_validation": candidate["validation"],
                        "generation_identity": dict(actual_identity), "review_package": package,
                        "body_claim_locators": body_evidence,
                        "review_status": package.get("status", "pending"),
                        "real_provider_success": model_success, "domain_quality": "pending_human_annotation",
                        "learning_effect": "not_measured"})
                    if model_success:
                        report["model_success_count"] += 1
                    else:
                        report["model_failure_count"] += 1
                    persist_report()
                except Exception as error:
                    call_rows = report["calls"][start_calls:]
                    http_rows = report["provider_http_requests"][start_http:]
                    report["domain_cases"].append({"case_id": case_id, "status": status,
                        "failure": _safe_api_failure(error), "actual_model_calls": deepcopy(call_rows),
                        "actual_provider_http_requests": deepcopy(http_rows),
                        "generation_identity": generation_identity(provider), "domain_quality": "not_evaluated"})
                    report["model_failure_count"] += 1
                    stop_reason = terminal_stop_reason(error)
                    if stop_reason:
                        abort_live_reason = stop_reason
                    persist_report()

            report["body_evidence"] = json.loads((folder / "body-evidence.json").read_text(encoding="utf-8"))
            report["body_evidence"]["claim_locators"] = [
                {"case_id": item.get("case_id"), "locators": item.get("body_claim_locators", {})}
                for item in report["domain_cases"] if item.get("body_claim_locators")
            ]
            (folder / "body-evidence.json").write_text(
                json.dumps(report["body_evidence"], ensure_ascii=False, indent=2), encoding="utf-8")

    report["actual_model_chat_attempts"] = len(report["calls"])
    report["actual_model_http_requests"] = sum(row.get("transport_started") is True for row in report["provider_http_requests"])
    report["actual_source_http_requests"] = sum(row.get("transport_started") is True for row in report["source_http_requests"])
    report["search_calls"] = 0
    report["token_totals"] = aggregate_usage(report["calls"])
    report["abort_reason"] = abort_live_reason
    report["elapsed_seconds"] = round(perf_counter() - timer_start, 3)
    # Only the authored mechanical checks determine invariant completion.
    invariant_rows = [row for row in report["rows"] if row["method"] != "rules_last_turn_only"]
    report["mechanical_pass_count"] = sum(all(row.get("checks", {}).values()) for row in invariant_rows)
    report["mechanical_check_count"] = len(invariant_rows)
    report["metrics"] = {}
    for method in sorted({row["method"] for row in report["rows"]}):
        values = [row for row in report["rows"] if row["method"] == method]
        report["metrics"][method] = {"passed": sum(all(row.get("checks", {}).values()) for row in values), "total": len(values)}
    status_ok = report["mechanical_pass_count"] == report["mechanical_check_count"]
    source_ok = not report.get("source_failure")
    model_rows_ok = not live or (report["model_failure_count"] == 0 and not abort_live_reason)
    report["status"] = "completed" if status_ok and source_ok and model_rows_ok else "incomplete"
    persist_report()
    folder.joinpath("README.md").write_text(
        "# 扩展算法验收\n\n"
        f"- 模型身份：{report['provider'] or 'offline'} / {report['model'] or 'not_loaded'}。\n"
        f"- 模型请求：{report['actual_model_http_requests']}/{report['maximum_model_http_requests']}；"
        f"尝试：{report['actual_model_chat_attempts']}；预算阻断：{report['budget_blocked_count']}。\n"
        f"- 正文请求：{report['actual_source_http_requests']}/{report['maximum_source_http_requests']}；搜索：0；自动传输重试：0。\n"
        "- 机械约束检查不等于目标理解/图谱语义准确率；模型候选仍需独立复核或授权人工审核。\n",
        encoding="utf-8")
    print(json.dumps({"status": report["status"], "report": str(folder),
                      "provider": report["provider"], "model": report["model"],
                      "model_http_requests": f"{report['actual_model_http_requests']}/{report['maximum_model_http_requests']}",
                      "source_http_requests": f"{report['actual_source_http_requests']}/{report['maximum_source_http_requests']}",
                      "search_calls": 0, "tokens": report["token_totals"]}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "completed" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-fields", action="store_true", help="Explicitly call WorkBuddy once per selected field case")
    parser.add_argument("--live-graphs", action="store_true", help="Explicitly call WorkBuddy for selected graph cases within GRAPH_MAX_ATTEMPTS")
    parser.add_argument("--sources", action="store_true", help="Explicitly download the four pinned source pages")
    parser.add_argument("--field-cases", help="Comma-separated case IDs")
    parser.add_argument("--graph-cases", help="Comma-separated case IDs")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
