"""Budget-aware expansion ranking after the existing full patch validator."""

from __future__ import annotations

from copy import deepcopy

from skillsmap_algorithms.graph_evolution.api import validate_revision

from .common import (ResearchInputError, bounded_items, identifier, number,
                     object_input, probability, provenance)


def rank_expansions(context):
    ctx = object_input(context)
    goal, graph = object_input(ctx.get("goal")), object_input(ctx.get("graph"))
    limit = ctx.get("new_node_budget", 0)
    if type(limit) is not int or limit < 0:
        raise ResearchInputError("new_node_budget must be a nonnegative integer")
    minutes = number(ctx.get("minutes_remaining", 0), "minutes_remaining")
    seen, ranked, rejected = set(), [], []
    for entry in bounded_items(ctx.get("candidates", []), "candidates", limit=32):
        key = identifier(entry.get("candidate_id"), "candidate_id")
        if key in seen:
            raise ResearchInputError("duplicate candidate_id")
        seen.add(key)
        patch = object_input(entry.get("patch"))
        report = validate_revision(graph, patch, goal)
        if report["structural"] != "passed" or report["semantic"] == "failed":
            rejected.append(dict(candidate_id=key, reason="hard_validation_failed", validation=report))
            continue
        additions = sum(op.get("op") == "add_node" for op in patch.get("operations", []))
        cost = number(entry.get("estimated_minutes"), "estimated_minutes")
        if additions > limit or cost > minutes:
            rejected.append(dict(candidate_id=key, reason="budget_exceeded"))
            continue
        relevance = probability(entry.get("goal_relevance"), "goal_relevance")
        gap = probability(entry.get("evidence_gap"), "evidence_gap")
        checkability = probability(entry.get("checkability"), "checkability")
        overshoot = probability(entry.get("scope_overshoot", 0), "scope_overshoot")
        score = (0.4 * relevance + 0.3 * gap + 0.2 * checkability - 0.1 * overshoot
                 - 0.1 * cost / max(minutes, 1) - 0.1 * additions / max(limit, 1))
        ranked.append(dict(candidate_id=key, score=score, patch=deepcopy(dict(patch)),
                           new_nodes=additions, estimated_minutes=cost, validation=report,
                           semantic_review_status="pending_authorized_review"))
    ranked.sort(key=lambda x: (-x["score"], x["new_nodes"], x["candidate_id"]))
    return provenance("validated-multiscale-expansion-0.1.0", candidates=ranked, rejected=rejected,
                      status="proposal_ready" if ranked else "needs_input",
                      selected_candidate=ranked[0] if ranked else None)
