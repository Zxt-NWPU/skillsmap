"""Offline selection of explicit Wiki-backed policies on frozen validation cases.

Candidates are data, never Python or executable prompts. Mechanical comparison
produces a pending-review proposal, not an independent semantic-quality label.
"""

from __future__ import annotations

from hashlib import sha256
import json

from .common import (ResearchInputError, bounded_items, identifier, identifiers,
                     number, object_input, provenance)


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _policy(raw, approved_refs):
    key = identifier(raw.get("policy_id"), "policy_id")
    routes = object_input(raw.get("routes"))
    if len(routes) > 64:
        raise ResearchInputError("at most 64 routes permitted")
    clean = {}
    for issue, route in routes.items():
        identifier(issue, "issue_id")
        route = object_input(route)
        action = identifier(route.get("action_id"), "action_id")
        refs = identifiers(route.get("wiki_item_ids", []), "wiki_item_ids")
        if not refs or not set(refs).issubset(approved_refs):
            raise ResearchInputError("policy requires caller-authorized current Wiki references")
        clean[issue] = dict(action_id=action, minutes=number(route.get("minutes"), "minutes"),
                            wiki_item_ids=refs)
    evidence = object_input(raw.get("development_event_refs", {}))
    if set(evidence) - set(clean):
        raise ResearchInputError("experience references must bind existing routes")
    evidence = {issue: identifiers(value, "development_event_refs", limit=512) for issue, value in evidence.items()}
    return dict(policy_id=key, routes=clean, development_event_refs=evidence)


def compare_wiki_policies(context):
    ctx = object_input(context)
    refs = set(identifiers(ctx.get("authorized_wiki_item_ids", []), "authorized_wiki_item_ids"))
    baseline = _policy(object_input(ctx.get("current_policy")), refs)
    proposals = [_policy(x, refs) for x in bounded_items(ctx.get("candidate_policies", []), "candidate_policies", limit=16)]
    policies = [baseline] + proposals
    if len({x["policy_id"] for x in policies}) != len(policies):
        raise ResearchInputError("duplicate policy ID")
    cases = bounded_items(ctx.get("validation_cases", []), "validation_cases", limit=256)
    if not cases:
        raise ResearchInputError("frozen validation cases required")
    seen = set()
    for case in cases:
        key = identifier(case.get("case_id"), "case_id")
        if key in seen or case.get("split") != "validation":
            raise ResearchInputError("duplicate case or non-validation split supplied to selector")
        seen.add(key)
        identifier(case.get("issue_id"), "issue_id")
        if not identifiers(case.get("acceptable_action_ids", []), "acceptable_action_ids"):
            raise ResearchInputError("case has no expected action")
        number(case.get("minute_budget"), "minute_budget")
    evaluations = []
    for policy in policies:
        correct, cost, failures = 0, 0.0, []
        for case in cases:
            route = policy["routes"].get(case["issue_id"])
            passed = (route is not None and route["action_id"] in case["acceptable_action_ids"]
                      and route["minutes"] <= case["minute_budget"])
            correct += int(passed)
            cost += route["minutes"] if route else 0.0
            if not passed:
                failures.append(case["case_id"])
        evaluations.append(dict(policy_id=policy["policy_id"], numerator=correct, denominator=len(cases),
                                 mechanical_pass_rate=correct / len(cases), total_minutes=cost,
                                 failed_case_ids=failures))
    current = evaluations[0]
    # Require no per-case regression, improvement, and no extra total burden.
    eligible = [x for x in evaluations[1:] if
                set(x["failed_case_ids"]).issubset(current["failed_case_ids"])
                and x["total_minutes"] <= current["total_minutes"]
                and (x["numerator"] > current["numerator"] or
                     (x["numerator"] == current["numerator"] and x["total_minutes"] < current["total_minutes"]))]
    eligible.sort(key=lambda x: (-x["numerator"], x["total_minutes"], x["policy_id"]))
    chosen = eligible[0]["policy_id"] if eligible else None
    selected = next((x for x in proposals if x["policy_id"] == chosen), None)
    return provenance("frozen-wiki-policy-selection-0.1.0",
                      status="pending_review" if chosen else "retain_current",
                      proposed_policy=selected, current_policy_id=baseline["policy_id"],
                      base_policy_fingerprint=_digest(baseline),
                      validation_fingerprint=_digest(cases), evaluations=evaluations,
                      rollback_policy_id=baseline["policy_id"], independent_test_evaluated=False)
