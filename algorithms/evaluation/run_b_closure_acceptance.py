"""Bounded closure checks: real goal turns/revisions, four pinned source bodies.

Default preflight is offline. --live is explicit, uses one metered WorkBuddy
loopback proxy, no search/retries/worker and isolated goal API databases. Raw
outputs, source bodies and reviewer signatures remain local artifacts.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import json
import hashlib
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "apps/api/src"), str(ROOT / "algorithms/src"), str(Path(__file__).parent)]
GOAL_CASES = ["live-cross-turn-deixis-ambiguous", "live-correction-negation-and-clear", "live-domain-change-no-stale-scope"]
GRAPH_CASES = ["javascript-promise", "python-containers", "python-csv"]


def source_opener(proxy: str | None):
    from algorithms.evaluation.run_extended_acceptance import _NoRedirect
    if proxy:
        parsed = urlsplit(proxy)
        if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise ValueError("source proxy must be an unauthenticated loopback HTTP proxy")
    return build_opener(ProxyHandler({"https": proxy} if proxy else {}), _NoRedirect())


def load_initial_cases(paths):
    cases = {}
    for path in paths:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        if report.get("provider") != "workbuddy" or report.get("model") != "deepseek-v4.1-flash":
            raise ValueError("initial report must identify the actual WorkBuddy model")
        for row in report.get("domain_cases", []):
            if row.get("case_id") in GRAPH_CASES and row.get("real_provider_success") is True and row.get("candidate", {}).get("validation", {}).get("structural") == "passed":
                cases[row["case_id"]] = deepcopy(row)
    if set(cases) != set(GRAPH_CASES):
        raise ValueError("need saved, structurally valid real initial candidates for all three cases")
    return cases


def load_sources(folder):
    """Reuse immutable, provenance-verified bodies; never retry a captured URL."""
    from algorithms.evaluation.body_evidence import verify_material_snapshot
    from algorithms.evaluation.run_extended_acceptance import SOURCES
    folder = Path(folder)
    materials = json.loads((folder / "materials.json").read_text(encoding="utf-8"))
    manifests = json.loads((folder / "body-evidence.json").read_text(encoding="utf-8"))["source_snapshots"]
    expected = {source_id: url for source_id, url, *_ in SOURCES}
    by_id = {m["source_id"]: m for m in manifests}
    if len(materials) != 4 or len(manifests) != 4 or set(by_id) != set(expected):
        raise ValueError("source bundle must contain exactly the four pinned sources")
    seen = set()
    for material in materials:
        source_id = material["source_ref"]["source_id"]
        if source_id not in expected or source_id in seen: raise ValueError("source identity conflict")
        seen.add(source_id)
        manifest = by_id[source_id]
        if manifest.get("requested_url") != expected[source_id] or manifest.get("final_url_verified") is not True:
            raise ValueError("source provenance not verified")
        raw = (folder / (source_id + ".html")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest.get("raw_content_sha256"):
            raise ValueError("saved raw body changed")
        if verify_material_snapshot(material, manifest)["blockers"]: raise ValueError("saved body binding changed")
    return materials, manifests


def run_live(paths, source_proxy=None, sources_from=None, *, goal_cases=None, graph_cases=None, model_cap=16, regeneration=True):
    from algorithms.evaluation.body_evidence import build_claim_segment_locators, verify_material_snapshot
    from algorithms.evaluation.run_extended_acceptance import snapshot_sources
    from algorithms.evaluation.run_goal_quality_acceptance import run_full_rounds
    from algorithms.evaluation.run_workbuddy_algorithm_acceptance import LiveBudget, MeteredProxy, _revised_goal, compare_graphs, strict_loopback_opener
    from skillsmap.core.config import Settings
    from skillsmap.integrations import ai_provider
    from skillsmap.integrations.ai_provider import AIRuntime, WorkBuddyGraphProvider
    from skillsmap.integrations.model_runtime import ContractJSONProvider
    from skillsmap_algorithms.graph_evolution.api import _apply_candidate, propose_revision_with_report
    from skillsmap_algorithms.graph_evolution.review import export_review_package
    from skillsmap_algorithms.graph_generation.api import generate_candidate

    goal_cases = list(GOAL_CASES if goal_cases is None else goal_cases)
    graph_cases = list(GRAPH_CASES if graph_cases is None else graph_cases)
    if not set(goal_cases).issubset(GOAL_CASES) or not set(graph_cases).issubset(GRAPH_CASES):
        raise ValueError("only frozen closure cases can be selected")
    goal_cap = 2 * len(goal_cases)
    regeneration_cap = 2 if regeneration and graph_cases else 0
    revision_cap = model_cap - goal_cap - regeneration_cap
    if type(model_cap) is not int or not 1 <= model_cap <= 16 or revision_cap < 2 * len(graph_cases):
        raise ValueError("budget must cover selected goal turns and at least two calls per revision")
    seeds = load_initial_cases(paths) if graph_cases else {}
    folder = ROOT / "artifacts/reports" / ("b-closure-live-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
    folder.mkdir(parents=True)
    budget = LiveBudget(report_path=folder / "global-budget.json", model_cap=model_cap, source_cap=4,
                        phase_caps={"goal_full_rounds": goal_cap, "local_requirement_revisions": revision_cap, "full_regeneration_controls": regeneration_cap})
    report = dict(status="running", provider="workbuddy", model="deepseek-v4.1-flash", maximum_model_requests=model_cap,
                  selected_goal_cases=goal_cases, selected_graph_cases=graph_cases, regeneration_requested=regeneration,
                  maximum_source_downloads=4, search_calls=0, automatic_transport_retries=0, daily_database_written=False,
                  semantic_review="pending_human_review", revisions=[], full_regeneration=[], failures=[])
    def save():
        report["model_requests"] = len(budget.model_requests)
        report["source_requests"] = len(budget.source_requests)
        (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    save()
    proxy = None
    try:
        sources_folder = folder / "sources"
        sources_folder.mkdir()
        source_report = {"source_http_requests": [], "budget_blocked_count": 0}
        if sources_from:
            materials, manifests = load_sources(sources_from)
            report["reused_verified_sources"] = str(Path(sources_from).resolve())
        else:
            materials, _ = snapshot_sources(sources_folder, source_report, 4, global_budget=budget, opener=source_opener(source_proxy))
            manifests = source_report["body_evidence"]["source_snapshots"]
        by_id = {b["source_id"]: b for b in manifests}
        report["source_verification"] = [{"source_id": m["source_ref"]["source_id"], **verify_material_snapshot(m, by_id[m["source_ref"]["source_id"]])} for m in materials]
        if any(row["status"] != "body_snapshot_bound" for row in report["source_verification"]):
            # The helper's exact successful status is versioned; blockers are
            # the authority, not a convenient string or URL reachability alone.
            if any(row["blockers"] for row in report["source_verification"]):
                raise ValueError("fresh source snapshots failed body binding")
        settings = replace(Settings.environment(), run_worker=False)
        runtime = AIRuntime(settings)
        runtime.require_model()
        proxy = MeteredProxy(settings, budget).start()
        settings = replace(settings, workbuddy_base_url=proxy.base_url)
        original_post = AIRuntime._post
        def measured_post(runtime, endpoint, key, payload, *, label, timeout=None, stage="text"):
            case = getattr(runtime, "_skillsmap_acceptance_case_id", None)
            if case:
                budget.set_case(case, getattr(runtime, "_skillsmap_acceptance_turn_index", None))
            token = budget.begin_model_request(provider=runtime.provider_id, model=runtime.text_model,
                endpoint=endpoint, base_url=runtime.settings.workbuddy_base_url, payload=payload, label=label)
            started = perf_counter()
            try:
                value = original_post(runtime, endpoint, key, payload, label=label, timeout=timeout, stage=stage)
                choices = value.get("choices", [])
                choice = choices[0] if choices and isinstance(choices[0], dict) else {}
                message = choice.get("message", {})
                budget._model_row(token)["response_summary"] = dict(finish_reason=choice.get("finish_reason"),
                    content_characters=len(message.get("content", "")) if isinstance(message.get("content"), str) else None,
                    has_tool_calls=bool(message.get("tool_calls")))
                budget.finish_model_request(token, status="response_received", elapsed_seconds=perf_counter()-started, usage=value.get("usage"))
                return value
            except Exception as error:
                budget.finish_model_request(token, status="failed", elapsed_seconds=perf_counter()-started,
                    http_status=getattr(error, "status", None), error=error)
                raise
        class RecordedProvider(WorkBuddyGraphProvider):
            def __init__(self, runtime):
                super().__init__(runtime)
                self.outputs = []
            def _complete(self, task, payload):
                value = super()._complete(task, payload)
                self.outputs.append(deepcopy(value))
                return value

        with patch.object(ai_provider, "proxy_open", strict_loopback_opener), patch.object(AIRuntime, "_post", measured_post):
            report["goal_exit_code"] = 0
            if goal_cases:
                budget.set_phase("goal_full_rounds")
                with patch.object(Settings, "environment", return_value=settings):
                    report["goal_exit_code"] = run_full_rounds(case_ids=goal_cases, report_root=folder)
            save()
            for case_id in graph_cases:
                if budget.stop_reason: break
                row = seeds[case_id]
                base, _ = _apply_candidate(None, row["candidate"])
                goal, instruction = _revised_goal(case_id, row["goal"])
                ids = {s["source_id"] for s in base["sources"]}
                body = [m for m in materials if m["source_ref"]["source_id"] in ids]
                remaining = revision_cap - sum(r["phase"] == "local_requirement_revisions" for r in budget.model_requests)
                if remaining < 2:
                    report["failures"].append({"case_id": case_id, "failure": "revision_budget_exhausted"}); break
                budget.set_phase("local_requirement_revisions", case_id)
                provider = RecordedProvider(AIRuntime(replace(settings, graph_max_attempts=min(4, remaining))))
                wrapped = ContractJSONProvider(provider, max_attempts=min(4, remaining))
                context = dict(goal=goal, current_graph=base, graph=base, base_graph_version=base["graph_version"],
                    source_versions=[dict(goal_id=base["goal_id"], goal_version=base["goal_version"], graph_version=base["graph_version"])],
                    materials=body, instruction=instruction)
                result = dict(case_id=case_id, status="failed", goal=goal, base_graph=base)
                try:
                    with provider.runtime.operation(model_calls=min(4, remaining), search_calls=0):
                        candidate, analysis = propose_revision_with_report(context, provider=wrapped)
                    if candidate["validation"]["structural"] != "passed" or candidate["validation"]["semantic"] == "failed":
                        raise ValueError("revised candidate failed hard constraints")
                    after, _ = _apply_candidate(base, candidate)
                    package = export_review_package(candidate, goal=goal, base_graph=base, materials=body,
                        generation_identity={"provider_id": "workbuddy", "model": provider.runtime.text_model},
                        attestation_key=settings.review_attestation_key or None)
                    result.update(status="candidate_received", candidate=candidate, analysis=analysis, resulting_graph=after,
                        delta=compare_graphs(base, after), review_package=package,
                        body_claim_locators=build_claim_segment_locators(package, body, manifests, candidate), publication_authorized=False)
                except Exception as error:
                    result.update(failure_type=type(error).__name__, public_failure=getattr(wrapped.last_failure, "code", None),
                                  public_failure_message=getattr(wrapped.last_failure, "message", None),
                                  safe_validation_feedback=[x for step in wrapped.trace.public().get("steps", []) for x in step.get("codes", [])])
                    report["failures"].append({"case_id": case_id, "failure_type": type(error).__name__})
                result["model_outputs"] = provider.outputs
                report["revisions"].append(result)
                save()
            successes = [r for r in report["revisions"] if r["status"] == "candidate_received"]
            if regeneration and successes and not budget.stop_reason:
                selected = successes[0]
                budget.set_phase("full_regeneration_controls", selected["case_id"])
                body = [m for m in materials if m["source_ref"]["source_id"] in {s["source_id"] for s in selected["base_graph"]["sources"]}]
                provider = RecordedProvider(AIRuntime(replace(settings, graph_max_attempts=2)))
                wrapped = ContractJSONProvider(provider, max_attempts=2)
                with provider.runtime.operation(model_calls=2, search_calls=0):
                    candidate = generate_candidate(dict(goal=selected["goal"], graph=None, base_graph_version=0), provider=wrapped, materials=body)
                valid = candidate["validation"]["structural"] == "passed" and wrapped.last_failure is None
                control = dict(case_id=selected["case_id"], status="candidate_received" if valid else "failed", candidate=candidate,
                               same_goal_and_materials=True, semantic_review="pending_human_review")
                if valid:
                    after, _ = _apply_candidate(None, candidate)
                    control["delta"] = compare_graphs(selected["resulting_graph"], after)
                report["full_regeneration"].append(control)
    except Exception as error:
        report["failures"].append({"failure_type": type(error).__name__, "safe_code": getattr(error, "code", None)})
    finally:
        if proxy: proxy.stop()
        control_ok = not regeneration or not graph_cases or bool(report["full_regeneration"] and report["full_regeneration"][0]["status"] == "candidate_received")
        report["status"] = "completed_pending_human_review" if report.get("goal_exit_code") == 0 and len(report["revisions"]) == len(graph_cases) and all(r["status"] == "candidate_received" for r in report["revisions"]) and control_ok else "incomplete"
        save()
        (folder / "README.md").write_text("# B closure acceptance\n\nSee report.json and global-budget.json. Model outputs, bodies and signatures stay local. No publication, domain labels or learning-gain claim.\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "report": str(folder / "report.json"), "model_requests": len(budget.model_requests), "source_requests": len(budget.source_requests), "search_calls": 0}))
    return 0 if report["status"] == "completed_pending_human_review" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--initial-report", action="append", default=[])
    parser.add_argument("--source-proxy")
    parser.add_argument("--sources-from", help="Reuse a closure's four captured raw bodies after exact integrity and provenance validation")
    parser.add_argument("--goal-case", action="append", choices=GOAL_CASES)
    parser.add_argument("--graph-case", action="append", choices=GRAPH_CASES)
    parser.add_argument("--skip-goal", action="store_true")
    parser.add_argument("--skip-graph", action="store_true")
    parser.add_argument("--no-regeneration", action="store_true")
    parser.add_argument("--model-cap", type=int, default=16)
    args = parser.parse_args()
    if args.live:
        if not args.initial_report and not args.skip_graph: parser.error("--live graph checks require --initial-report")
        raise SystemExit(run_live(args.initial_report, args.source_proxy, args.sources_from,
            goal_cases=[] if args.skip_goal else args.goal_case, graph_cases=[] if args.skip_graph else args.graph_case,
            model_cap=args.model_cap, regeneration=not args.no_regeneration))
    source_opener(args.source_proxy)
    print(json.dumps({"status": "offline_plan", "goal_cases": GOAL_CASES, "graph_cases": GRAPH_CASES,
                      "maximum_model_requests": 16, "maximum_source_downloads": 4, "search_calls": 0}))
