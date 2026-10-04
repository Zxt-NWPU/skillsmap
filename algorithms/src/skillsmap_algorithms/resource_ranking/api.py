"""Rank supplied ResourceCandidate objects by task fit, keeping quality facts separate."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping
from urllib.parse import urlparse


METHOD_VERSION = "resource-ranking-transparent-match-0.1.0"
RESOURCE_FIELDS = {
    "resource_id", "url", "type", "platform", "title", "difficulty",
    "quality_basis", "verification_status", "checked_at",
}
RESOURCE_TYPES = {"video", "article", "repository", "course", "other"}
DIFFICULTIES = {"beginner", "intermediate", "advanced", "unknown"}
VERIFICATION = {"unverified", "reachable", "unreachable"}


def _s(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _target_terms(node: Mapping[str, Any]) -> list[str]:
    scope = node.get("scope") if isinstance(node.get("scope"), Mapping) else {}
    fields = [node.get("title"), node.get("description"), scope.get("context"), *_list(scope.get("coverage"))]
    terms: list[str] = []
    for field in fields:
        value = _s(field).casefold()
        if value and value not in terms:
            terms.append(value)
    return terms


def _validate_resource(resource: Any) -> list[str]:
    if not isinstance(resource, Mapping):
        return ["resource_must_be_object"]
    issues: list[str] = []
    missing = RESOURCE_FIELDS.difference(resource.keys())
    extra = set(resource.keys()).difference(RESOURCE_FIELDS)
    if missing:
        issues.append("missing_fields:" + ",".join(sorted(missing)))
    if extra:
        issues.append("unexpected_formal_fields:" + ",".join(sorted(extra)))
    for field in ("resource_id", "platform", "title"):
        if field in resource and not _s(resource.get(field)):
            issues.append(f"empty_{field}")
    url = _s(resource.get("url"))
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        issues.append("invalid_http_url")
    if resource.get("type") not in RESOURCE_TYPES:
        issues.append("invalid_resource_type")
    if resource.get("difficulty") not in DIFFICULTIES:
        issues.append("invalid_difficulty")
    if resource.get("verification_status") not in VERIFICATION:
        issues.append("invalid_verification_status")
    if not isinstance(resource.get("quality_basis"), list) or any(not _s(item) for item in _list(resource.get("quality_basis"))):
        issues.append("quality_basis_must_be_string_list")
    status = resource.get("verification_status")
    checked_at = resource.get("checked_at")
    if status in {"reachable", "unreachable"} and not _s(checked_at):
        issues.append("verified_access_state_missing_checked_at")
    if status == "unverified" and checked_at is not None and not _s(checked_at):
        issues.append("invalid_checked_at")
    return issues


def _candidate_wrapper(candidate: Any) -> tuple[Any, Mapping[str, Any], Mapping[str, Any]]:
    if not isinstance(candidate, Mapping):
        return candidate, {}, {}
    resource = candidate.get("resource", candidate)
    match_context = candidate.get("match_context") if isinstance(candidate.get("match_context"), Mapping) else {}
    supplied_rank = candidate.get("ranking") if isinstance(candidate.get("ranking"), Mapping) else {}
    return resource, match_context, supplied_rank


def rank_resources(context: Mapping[str, Any]) -> dict[str, Any]:
    """Return ranked wrappers: ``resource`` remains schema-shaped; metadata stays beside it.

    Internal candidates may be ``{"resource": ResourceCandidate, "match_context": {...}}``.
    Match context is adapter metadata (node IDs, scope terms, and prerequisite IDs), never
    written into the shared ResourceCandidate contract. Existing rank metadata is accepted
    so the planner can consume a prior ranking without assigning quality scores.
    """
    if not isinstance(context, Mapping):
        return {"status": "needs_input", "items": [], "rejected": [], "warnings": ["context_must_be_object"], "method_version": METHOD_VERSION}
    target = context.get("target_node") if isinstance(context.get("target_node"), Mapping) else {}
    target_id = _s(context.get("target_node_id", target.get("node_id")))
    target_terms = _target_terms(target)
    target_terms.extend(_s(item).casefold() for item in _list(context.get("target_scope_terms")) if _s(item))
    target_terms = list(dict.fromkeys(target_terms))
    capability = context.get("capability_state") if isinstance(context.get("capability_state"), Mapping) else {}
    verified = {str(item) for item in _list(capability.get("verified_node_ids"))}
    states = capability.get("states", capability.get("by_node", {}))
    if isinstance(states, Mapping):
        verified.update(str(node_id) for node_id, state in states.items() if isinstance(state, Mapping) and state.get("status") == "verified")
    elif isinstance(states, list):
        verified.update(_s(state.get("node_id")) for state in states if isinstance(state, Mapping) and state.get("status") == "verified" and _s(state.get("node_id")))

    preferences = context.get("user_preferences") if isinstance(context.get("user_preferences"), Mapping) else {}
    preferred_types = set(str(item) for item in _list(preferences.get("preferred_types")))
    preferred_platforms = {str(item).casefold() for item in _list(preferences.get("preferred_platforms"))}
    declined_ids = {str(item) for item in _list(preferences.get("declined_resource_ids"))}
    wrappers: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    warnings: list[str] = []
    seen_ids: set[str] = set()

    candidates = context.get("available_resources", context.get("resource_candidates", []))
    for index, candidate in enumerate(_list(candidates)):
        resource, match_context, prior_rank = _candidate_wrapper(candidate)
        issues = _validate_resource(resource)
        if issues:
            rejected.append({"candidate_index": index, "resource_id": _s(resource.get("resource_id")) if isinstance(resource, Mapping) else None, "issues": issues})
            continue
        resource_id = str(resource["resource_id"])
        if resource_id in seen_ids:
            rejected.append({"candidate_index": index, "resource_id": resource_id, "issues": ["duplicate_resource_id"]})
            continue
        seen_ids.add(resource_id)
        if resource_id in declined_ids:
            rejected.append({"candidate_index": index, "resource_id": resource_id, "issues": ["user_declined_resource"]})
            continue

        mapped_nodes = {str(item) for item in _list(match_context.get("node_ids"))}
        exact_node = bool(target_id and target_id in mapped_nodes)
        scope_terms = [_s(item).casefold() for item in _list(match_context.get("scope_terms")) if _s(item)]
        haystack = " ".join([_s(resource.get("title")).casefold(), *scope_terms])
        matched_terms = [term for term in target_terms if term and term in haystack]
        lexical = min(1.0, len(matched_terms) / max(1, min(3, len(target_terms))))
        relevance = 1.0 if exact_node else lexical

        prerequisite_ids = [str(item) for item in _list(match_context.get("required_foundation_node_ids"))]
        unknown_prerequisites = [node_id for node_id in prerequisite_ids if node_id not in verified]
        foundation_fit = 1.0 if not prerequisite_ids else max(0.0, 1.0 - len(unknown_prerequisites) / len(prerequisite_ids))

        difficulty = resource["difficulty"]
        preferred_difficulty = _s(preferences.get("preferred_difficulty"))
        difficulty_fit: float | None = None
        if difficulty != "unknown" and preferred_difficulty:
            difficulty_fit = 1.0 if difficulty == preferred_difficulty else 0.5

        type_fit = 1.0 if not preferred_types or resource["type"] in preferred_types else 0.0
        platform_fit = 1.0 if not preferred_platforms or _s(resource["platform"]).casefold() in preferred_platforms else 0.0
        verification = resource["verification_status"]
        access_fit = {"reachable": 1.0, "unverified": 0.5, "unreachable": 0.0}[verification]
        # Match score intentionally contains no quality rating. Quality basis is reported separately.
        match_score = 0.55 * relevance + 0.15 * foundation_fit + 0.10 * type_fit + 0.10 * platform_fit + 0.10 * access_fit
        reasons: list[str] = []
        if exact_node:
            reasons.append("explicit_node_match")
        elif matched_terms:
            reasons.append("scope_term_match")
        else:
            reasons.append("no_explicit_scope_match")
        if prerequisite_ids:
            reasons.append("foundations_verified" if not unknown_prerequisites else "foundation_evidence_incomplete")
        if difficulty == "unknown":
            reasons.append("difficulty_unknown")
        if verification == "unreachable":
            reasons.append("access_unreachable")
        elif verification == "unverified":
            reasons.append("access_unverified")
        if not resource["quality_basis"]:
            reasons.append("quality_basis_unknown")
        else:
            reasons.append("quality_basis_recorded_not_quality_score")

        rank_data = {
            "match_score": round(match_score, 6),
            "signals": {
                "explicit_node_match": exact_node,
                "matched_scope_terms": matched_terms,
                "foundation_fit": round(foundation_fit, 6),
                "unverified_foundations": unknown_prerequisites,
                "preferred_type_fit": type_fit,
                "preferred_platform_fit": platform_fit,
                "access_fit": access_fit,
                "difficulty_fit": difficulty_fit,
            },
            "reasons": reasons,
            "access_state": verification,
            "quality_observation": "basis_recorded_not_quality_score" if resource["quality_basis"] else "unknown",
            "resource_quality_basis": list(resource["quality_basis"]),
            "prior_match_score": prior_rank.get("match_score"),
        }
        wrappers.append({"resource": deepcopy(dict(resource)), "ranking": rank_data})

    wrappers.sort(key=lambda item: (-item["ranking"]["match_score"], item["resource"]["resource_id"]))
    for position, item in enumerate(wrappers, 1):
        item["ranking"]["position"] = position
    if not target_id and not target_terms:
        warnings.append("target_scope_missing; ordering reflects preferences and access status only")
    return {
        "status": "ok" if wrappers else "needs_input",
        "target_node_id": target_id or None,
        "items": wrappers,
        "rejected": rejected,
        "warnings": warnings,
        "method_version": METHOD_VERSION,
        "score_interpretation": "resource-task match proxy only; not an evidence-based quality or learning-effect score",
    }
