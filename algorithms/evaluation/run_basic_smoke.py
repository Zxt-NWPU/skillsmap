"""Exercise the member B algorithm flow with explicitly simulated business inputs.

No model/network call, database write or real learner observation is performed.
Legacy review hints never authorize a generated candidate. Candidate-bound
review is exercised with a simulated reviewer and remains pending. This is an
integration check, not an effect study.
"""

from copy import deepcopy
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "algorithms" / "src"))

from packages.contracts.api.validation import validate, validate_graph  # noqa: E402
from skillsmap_algorithms.assessment.api import get_public_checks, grade_answer  # noqa: E402
from skillsmap_algorithms.goal_understanding.api import clarify_goal  # noqa: E402
from skillsmap_algorithms.graph_evolution.api import propose_revision, validate_revision, review_candidate, validate_review_binding  # noqa: E402
from skillsmap_algorithms.graph_generation.api import generate_candidate  # noqa: E402
from skillsmap_algorithms.learner_modeling.api import build_learner_state  # noqa: E402
from skillsmap_algorithms.planning.api import plan_next_actions  # noqa: E402
from skillsmap_algorithms.resource_ranking.api import rank_resources  # noqa: E402
from skillsmap_algorithms.wiki_compilation.api import compile_wiki  # noqa: E402


class ExplicitMaterialAdapter:
    """Read an explicit node/edge record supplied by the caller; no inference."""

    method_version = "explicit-record-adapter-1"

    def generate(self, request):
        return json.loads(request["materials"][0]["text"])


def run_basic_smoke():
    checks = []

    def record(name, condition):
        checks.append({"check": name, "passed": bool(condition)})

    js_check = get_public_checks("check-js-click-listener")[0]
    css_check = get_public_checks("check-css-grid-gap")[0]
    spec = {
        "title": "做一个可点击且有间距的网页", "domain": "网页应用",
        "purpose": "验收条件：点击按钮有响应，布局有正确间距", "current_level": "会基础 HTML",
        "boundary": {"included_topics": ["JavaScript", "CSS"], "excluded_topics": [], "target_depth": "application", "notes": "无排除项；验收条件见用途。"},
        "explanation_preference": "步骤与示例",
    }
    goal = {"goal_id": "smoke-goal", "goal_version": 1, "spec": spec, "status": "confirmed", "confirmed_at": None, "graph_version": 0}
    request = {"task": "generate", "goal": goal, "graph": None, "base_graph_version": 0}
    clarification = clarify_goal(request)
    validate(clarification, "Clarification")
    record("complete_goal_ready_to_confirm", clarification["ready_to_confirm"])
    record("incomplete_goal_requests_clarification", not clarify_goal({"message": "想学编程"})["ready_to_confirm"])

    source = {"source_id": "smoke-authored-task", "url": "https://example.test/skillsmap-basic-smoke", "title": "本验收的手写任务与模拟审核输入", "verification_status": "unverified", "checked_at": None}

    def node(node_id, title, kind, scope):
        return {"node_id": node_id, "title": title, "description": title, "kind": kind, "scope": deepcopy(scope), "evidence_refs": [source["source_id"]]}

    def edge(edge_id, start, end, relation, requirement="required"):
        return {"edge_id": edge_id, "source_id": start, "target_id": end, "relation": relation, "requirement": requirement, "prerequisite_group": None, "evidence_refs": [source["source_id"]]}

    goal_scope = {"capability_id": "web-page", "coverage": [spec["title"]], "depth": "application", "context": "authored smoke task"}
    nodes = [node("web-js", "JavaScript 点击事件", "foundation", js_check["scope"]), node("web-css", "CSS 间距", "detail", css_check["scope"]), node("page", spec["title"], "goal", goal_scope), node("portfolio", "网页应用展示", "application", goal_scope)]
    edges = [edge("js-before-page", "web-js", "page", "prerequisite"), edge("css-before-page", "web-css", "page", "prerequisite"), edge("page-part-css", "page", "web-css", "composition"), edge("page-to-portfolio", "page", "portfolio", "application", "optional")]
    supplied_record = {"nodes": nodes, "edges": edges, "sources": [source], "reason": "从调用方明确提供的结构记录构造候选。"}
    materials = [{"source_ref": source, "text": json.dumps(supplied_record, ensure_ascii=False)}]
    # These records simulate the business layer's separate review input. They
    # are not an assertion that a model or external expert reviewed this demo.
    reviews = [
        {"claim_id": prefix + item[id_field], "status": "supported", "source_ids": [source["source_id"]], "basis": "模拟审核：与显式任务记录逐项对应", "reviewed_by": "simulated-authorized-caller"}
        for prefix, id_field, items in (("node:", "node_id", nodes), ("edge:", "edge_id", edges))
        for item in items
    ]
    provider = ExplicitMaterialAdapter()
    unreviewed = generate_candidate(request, provider=provider, materials=materials)
    record("unreviewed_candidate_stays_pending", unreviewed["validation"]["semantic"] == "pending")
    initial = generate_candidate(request, provider=provider, materials=materials, reviewed_claims=reviews)
    validate(initial, "PatchCandidate")
    record("pre_generation_review_cannot_authorize_initial", initial["validation"]["structural"] == "passed" and initial["validation"]["semantic"] == "pending")
    review_identity = {"reviewer_id": "smoke-simulated-review", "kind": "simulated", "method_version": "smoke-review-v1", "identity_source": "server", "independent_from_generator": False, "independence_basis": "Synthetic integration check only."}
    signing_key = b"synthetic-smoke-key-not-a-real-secret-32"

    def simulated_review(review_request):
        return {"decisions": [{"claim_id": claim["claim_id"], "decision": "insufficient", "reason": "Synthetic materials do not establish independent support.", "citations": []} for claim in review_request["claims"]]}

    initial_snapshot = deepcopy(initial)
    initial_review = review_candidate(initial, goal=goal, base_graph=None, materials=materials, reviewer=simulated_review, trusted_reviewer=review_identity, attestation_key=signing_key)
    initial_binding = validate_review_binding(initial_review, initial, goal=goal, base_graph=None, materials=materials, trusted_reviewer=review_identity, attestation_key=signing_key)
    record("post_generation_review_binds_same_initial_candidate", initial == initial_snapshot and initial_binding["status"] == "pending" and not initial_binding["authorized_for_publication"])
    tampered = deepcopy(initial)
    tampered["operations"][0]["value"]["description"] += " changed"
    record("changed_candidate_invalidates_review", validate_review_binding(initial_review, tampered, goal=goal, base_graph=None, materials=materials, trusted_reviewer=review_identity, attestation_key=signing_key)["status"] == "failed")
    # Materialize only this initial add-only preview, in memory. No business
    # acceptance, persistence, version transaction or private API is simulated.
    graph = {"goal_id": goal["goal_id"], "goal_version": 1, "graph_version": 1, "nodes": [deepcopy(op["value"]) for op in initial["operations"] if op["op"] == "add_node"], "edges": [deepcopy(op["value"]) for op in initial["operations"] if op["op"] == "add_edge"], "sources": deepcopy(initial["sources"]), "content_status": initial["content_status"], "warnings": initial["warnings"]}
    validate_graph(graph)
    record("all_three_relations_present", {item["relation"] for item in graph["edges"]} == {"prerequisite", "composition", "application"})
    fallback = generate_candidate(request)
    record("missing_provider_has_explicit_degradation", fallback["content_status"] == "source_missing" and fallback["validation"]["semantic"] == "pending")

    observation = {"help_capture_complete": True, "help_seen": False, "isolated_check": True}
    outcome = grade_answer({"check": js_check, "answer": {"answer": "button.onclick = handleClick;", "help_used": "none_reported"}, "trusted_observation": observation})
    event = {"event_id": "smoke-click-answer", "goal_id": goal["goal_id"], "node_id": "web-js", "scope": deepcopy(js_check["scope"]), "kind": "assessment", "assessment": outcome, "occurred_at": "2026-10-04T09:00:00Z", "recorded_at": "2026-10-04T09:01:00Z", "graph_version": 1}
    state_context = {"authorized_events": [event], "trusted_event_ids": [event["event_id"]], "current_graph": graph, "history_cutoff": "2026-10-04T12:00:00Z"}
    state = build_learner_state(state_context)
    record("valid_grade_updates_matching_capability", any(item["node_id"] == "web-js" and item["evidence_status"] == "verified_independent" for item in state["current_graph_targets"]))
    record("unrelated_css_stays_unverified", all(item["evidence_status"] != "verified_independent" for item in state["current_graph_targets"] if item["node_id"] == "web-css"))

    route_context = {"goal": goal, "graph": graph, "target_node_ids": ["page"], "budgets": {}, "action_catalog": {"web-css": {"estimated_minutes": 5}, "web-js": {"estimated_minutes": 5}}}
    before = plan_next_actions({**route_context, "capability_state": {}})
    after = plan_next_actions({**route_context, "capability_state": state})
    record("route_uses_latest_capability_evidence", any(a["kind"] == "learn" and a["target_node_id"] == "web-js" for a in before["actions"]) and not any(a["kind"] == "learn" and a["target_node_id"] == "web-js" for a in after["actions"]) and any(a["kind"] == "learn" and a["target_node_id"] == "web-css" for a in after["actions"]))

    seed = json.loads((REPO / "content" / "sources" / "member-b-resource-seed.json").read_text(encoding="utf-8"))
    resources = rank_resources({"target_node_id": "web-css", "target_node": nodes[1], "available_resources": seed["resources"], "capability_state": state})
    record("resource_candidates_can_be_ranked", resources["status"] == "ok" and bool(resources["items"]))
    summary = {"candidate_id": "smoke-summary", "claim_type": "event_summary", "visibility": "private", "owner_id": "smoke-user", "event_refs": [event["event_id"]], "source_refs": []}
    wiki = compile_wiki({"events": [event], "candidates": [summary], "authorization_context": {"can_write_private_wiki": True, "private_wiki_owner_id": "smoke-user", "authorized_event_owner_id": "smoke-user"}})
    record("wiki_preserves_real_event_id_from_flow", len(wiki["changes"]) == 1 and wiki["changes"][0]["item"]["evidence_refs"]["learning_event_ids"] == [event["event_id"]] and not wiki["write_performed"])

    # A local title refinement remains pending until candidate-bound review;
    # neither review path changes learner events.
    updated = deepcopy(nodes[1])
    updated["title"] = "CSS 布局间距"
    snapshot = deepcopy((graph, state_context["authorized_events"]))
    revision_context = {"goal": goal, "graph": graph, "materials": materials, "proposal": {"kind": "manual", "operations": [{"op": "update_node", "value": updated}], "sources": [source]}, "reviewed_claims": [review for review in reviews if review["claim_id"] == "node:web-css"]}
    revision = propose_revision(revision_context)
    validate(revision, "PatchCandidate")
    validation = validate_revision(graph, revision, goal)
    record("pre_generation_review_cannot_authorize_revision", validation["structural"] == "passed" and validation["semantic"] == "pending")
    revision_review = review_candidate(revision, goal=goal, base_graph=graph, materials=materials, reviewer=simulated_review, trusted_reviewer=review_identity, attestation_key=signing_key)
    record("post_generation_revision_review_stays_pending", validate_review_binding(revision_review, revision, goal=goal, base_graph=graph, materials=materials, trusted_reviewer=review_identity, attestation_key=signing_key)["status"] == "pending")
    record("revision_keeps_graph_and_learning_events_unchanged", snapshot == (graph, state_context["authorized_events"]))
    conflict = deepcopy(revision)
    conflict["base_graph_version"] = 99
    record("stale_version_is_rejected", validate_revision(graph, conflict, goal)["structural"] == "failed")
    return {"status": "passed" if all(item["passed"] for item in checks) else "failed", "input_kind": "hand_written_simulated_business_inputs", "model_or_network_calls": 0, "persistence_performed": False, "checks": checks, "limitations": "Module integration only. Review/authorization/telemetry inputs are simulated; no expert, model, frontend or learning-effect verification is claimed."}


def main():
    report = run_basic_smoke()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
