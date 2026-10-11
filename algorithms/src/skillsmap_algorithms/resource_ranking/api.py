"""Rank supplied ResourceCandidate objects by task fit, keeping quality facts separate."""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any, Mapping
from urllib.parse import urlparse
from .difficulty_preference import adjust_difficulty_score
from .eligibility import resource_access_rejection


METHOD_VERSION = "resource-ranking-transparent-match-0.3.0"
RESOURCE_FIELDS = {
    "resource_id", "url", "type", "platform", "title", "difficulty",
    "quality_basis", "verification_status", "checked_at",
}
RESOURCE_TYPES = {"video", "article", "repository", "course", "other"}
DIFFICULTIES = {"beginner", "intermediate", "advanced", "unknown"}
VERIFICATION = {"unverified", "reachable", "unreachable"}
DEPTH_RANK = {"basic": 0, "application": 1, "deep": 2, "unspecified": 0}
_RANKING_WEIGHTS = {
    "explicit_node_match": 0.45,
    "scope_coverage": 0.25,
    "title_overlap": 0.10,
    "foundation_fit": 0.10,
    "preferred_type_fit": 0.025,
    "preferred_platform_fit": 0.025,
}
_TOKEN_PATTERN = re.compile(r"[^\W_]+|[+#]+", re.UNICODE)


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


def _tokens(values: list[Any]) -> list[str]:
    found: list[str] = []
    for value in values:
        if not isinstance(value, str):
            continue
        for token in _TOKEN_PATTERN.findall(value.casefold()):
            if token not in found:
                found.append(token)
    return found


def _scope_coverage_fit(
    target: Mapping[str, Any],
    match_context: Mapping[str, Any],
    target_scope_terms: list[Any] | None = None,
) -> tuple[float | None, list[str]]:
    """Measure declared target coverage against declared resource scope metadata.

    Resource titles are intentionally excluded: a title hit is reported as its own,
    weaker signal and cannot stand in for declared scope coverage.
    """
    scope = target.get("scope") if isinstance(target.get("scope"), Mapping) else {}
    coverage = [item for item in _list(scope.get("coverage")) if _s(item)]
    if not coverage and isinstance(target_scope_terms, list):
        coverage = [item for item in target_scope_terms if _s(item)]
    if not coverage:
        return None, []
    target_tokens = _tokens(coverage)
    if not target_tokens:
        return None, []
    resource_scope_terms = [item for item in _list(match_context.get("scope_terms")) if _s(item)]
    resource_tokens = set(_tokens(resource_scope_terms))
    matched_tokens = [item for item in target_tokens if item in resource_tokens]
    matched_coverage = [
        phrase for phrase in coverage
        if any(token in resource_tokens for token in _tokens([phrase]))
    ]
    return len(matched_tokens) / len(target_tokens), matched_coverage


def _title_overlap_fit(target: Mapping[str, Any], resource: Mapping[str, Any]) -> tuple[float | None, list[str]]:
    target_tokens = _tokens([target.get("title")])
    if not target_tokens:
        return None, []
    resource_tokens = set(_tokens([resource.get("title")]))
    matched = [token for token in target_tokens if token in resource_tokens]
    return len(matched) / len(target_tokens), matched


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


def _valid_scope(scope: Any) -> bool:
    return (
        isinstance(scope, Mapping)
        and isinstance(scope.get("capability_id"), str)
        and bool(scope["capability_id"].strip())
        and isinstance(scope.get("coverage"), list)
        and bool(scope["coverage"])
        and all(isinstance(item, str) and bool(item.strip()) for item in scope["coverage"])
        and scope.get("depth") in DEPTH_RANK
    )


def _legacy_verified_nodes(capability: Mapping[str, Any]) -> set[str]:
    verified = {str(item) for item in _list(capability.get("verified_node_ids")) if _s(item)}
    states = capability.get("states", capability.get("by_node", {}))
    if isinstance(states, Mapping):
        verified.update(
            str(node_id)
            for node_id, state in states.items()
            if isinstance(state, Mapping) and state.get("status") == "verified" and _s(node_id)
        )
    elif isinstance(states, list):
        verified.update(
            _s(state.get("node_id"))
            for state in states
            if isinstance(state, Mapping) and state.get("status") == "verified" and _s(state.get("node_id"))
        )
    return verified


def _ledger_verified_nodes(
    capability: Mapping[str, Any],
    graph: Mapping[str, Any] | None,
) -> tuple[set[str], set[str], list[str]]:
    """Return verified nodes plus ledger-authoritative IDs that block stale fallback.

    A target row is trusted only when it names a matched, well-scoped current
    graph target and references a live, trusted independent passing assessment
    in this same ledger. Rows for unknown/conflicted targets still suppress
    legacy `verified_node_ids` for that node.
    """
    raw_targets = capability.get("current_graph_targets")
    targets = raw_targets if isinstance(raw_targets, list) else []
    authoritative: set[str] = set()
    by_node: dict[str, list[Mapping[str, Any]]] = {}
    warnings: list[str] = []
    for item in targets:
        if not isinstance(item, Mapping) or not _s(item.get("node_id")):
            continue
        node_id = _s(item.get("node_id"))
        authoritative.add(node_id)
        by_node.setdefault(node_id, []).append(item)

    graph_nodes: dict[str, Mapping[str, Any]] = {}
    graph_version_matches = True
    if isinstance(graph, Mapping):
        graph_version = graph.get("graph_version", graph.get("version"))
        graph_version_matches = graph_version is not None and capability.get("graph_version") == graph_version
        if not graph_version_matches:
            warnings.append("ledger_graph_version_mismatch")
        raw_nodes = graph.get("nodes", [])
        if isinstance(raw_nodes, list):
            for item in raw_nodes:
                if isinstance(item, Mapping) and _s(item.get("node_id")):
                    graph_nodes.setdefault(_s(item.get("node_id")), item)

    raw_ledger = capability.get("event_ledger")
    ledger_rows: dict[str, Mapping[str, Any]] = {}
    if isinstance(raw_ledger, list):
        for item in raw_ledger:
            if isinstance(item, Mapping) and _s(item.get("event_id")):
                ledger_rows.setdefault(_s(item.get("event_id")), item)

    verified: set[str] = set()
    for node_id, rows in by_node.items():
        if len(rows) != 1:
            warnings.append(f"ambiguous_ledger_target:{node_id}")
            continue
        target = rows[0]
        if not graph_version_matches:
            continue
        if target.get("evidence_status") != "verified_independent":
            continue
        if target.get("coverage_status") != "matched" or target.get("conflicts"):
            warnings.append(f"unmatched_or_conflicted_ledger_target:{node_id}")
            continue

        target_scope = target.get("matched_scope")
        if not _valid_scope(target_scope):
            target_scope = target.get("scope")
        if not _valid_scope(target_scope):
            warnings.append(f"ledger_target_scope_invalid:{node_id}")
            continue
        capability_id = _s(target.get("capability_id")) or _s(target_scope.get("capability_id"))
        if not capability_id or _s(target_scope.get("capability_id")) != capability_id:
            warnings.append(f"ledger_target_identity_mismatch:{node_id}")
            continue

        graph_node = graph_nodes.get(node_id)
        if isinstance(graph, Mapping):
            graph_scope = graph_node.get("scope") if isinstance(graph_node, Mapping) else None
            if not _valid_scope(graph_scope) or dict(graph_scope) != dict(target.get("scope", {})):
                warnings.append(f"ledger_target_graph_scope_mismatch:{node_id}")
                continue

        refs = target.get("event_refs")
        if not isinstance(refs, list) or not refs:
            warnings.append(f"ledger_target_has_no_evidence_refs:{node_id}")
            continue
        corroborated = False
        for event_id in refs:
            evidence = ledger_rows.get(_s(event_id))
            if not isinstance(evidence, Mapping):
                continue
            assessment = evidence.get("assessment") if isinstance(evidence.get("assessment"), Mapping) else {}
            evidence_scope = evidence.get("scope")
            if (
                evidence.get("effective") is True
                and evidence.get("kind") == "assessment"
                and evidence.get("evidence_status") == "verified_independent"
                and evidence.get("capability_id") == capability_id
                and isinstance(evidence_scope, Mapping)
                and evidence_scope.get("capability_id") == capability_id
                and isinstance(evidence_scope.get("coverage"), list)
                and bool(evidence_scope["coverage"])
                and evidence_scope.get("depth") in DEPTH_RANK
                and assessment.get("result") == "passed"
                # The upstream evidence ledger has already validated this
                # formal outcome and marked the event with server trust. Keep
                # every independent grading mode accepted by that owner; the
                # mode string alone can never grant trust here.
                and assessment.get("grading_mode") in {"deterministic", "model_reviewed", "human_reviewed"}
                and assessment.get("independence") == "independent"
                and isinstance(assessment.get("coverage"), list)
                and bool(assessment["coverage"])
            ):
                corroborated = True
                break
        if corroborated:
            verified.add(node_id)
        else:
            warnings.append(f"ledger_target_lacks_trusted_independent_pass:{node_id}")
    return verified, authoritative, warnings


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
    verified, ledger_authoritative, ledger_warnings = _ledger_verified_nodes(
        capability,
        context.get("graph") if isinstance(context.get("graph"), Mapping) else None,
    )
    # Legacy identifiers remain supported only for nodes absent from the newer
    # ledger response. An explicit unknown/conflicted ledger row wins.
    verified.update(_legacy_verified_nodes(capability).difference(ledger_authoritative))

    preferences = context.get("user_preferences") if isinstance(context.get("user_preferences"), Mapping) else {}
    preferred_types = set(str(item) for item in _list(preferences.get("preferred_types")))
    preferred_platforms = {str(item).casefold() for item in _list(preferences.get("preferred_platforms"))}
    declined_ids = {str(item) for item in _list(preferences.get("declined_resource_ids"))}
    wrappers: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    warnings: list[str] = list(ledger_warnings)
    seen_ids: set[str] = set()
    preferred_difficulty = _s(preferences.get("preferred_difficulty")).casefold()
    if preferred_difficulty and preferred_difficulty not in DIFFICULTIES:
        warnings.append("preferred_difficulty_invalid; ignored")
        preferred_difficulty = ""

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
        access_rejection = resource_access_rejection(resource)
        if access_rejection:
            rejected.append({"candidate_index": index, "resource_id": resource_id, "issues": [access_rejection]})
            continue

        mapped_nodes = {str(item) for item in _list(match_context.get("node_ids"))}
        exact_node = bool(target_id and target_id in mapped_nodes)
        mapping_complete = match_context.get("node_mapping_complete") is True
        mapping_conflict = bool(target_id and mapping_complete and target_id not in mapped_nodes)
        coverage_fit, matched_coverage_terms = _scope_coverage_fit(
            target,
            match_context,
            _list(context.get("target_scope_terms")),
        )
        title_fit, matched_title_terms = _title_overlap_fit(target, resource)
        effective_coverage_fit = 0.0 if mapping_conflict else (coverage_fit or 0.0)
        effective_title_fit = 0.0 if mapping_conflict else (title_fit or 0.0)

        prerequisite_ids = [str(item) for item in _list(match_context.get("required_foundation_node_ids"))]
        unknown_prerequisites = [node_id for node_id in prerequisite_ids if node_id not in verified]
        foundation_fit = 1.0 if not prerequisite_ids else max(0.0, 1.0 - len(unknown_prerequisites) / len(prerequisite_ids))

        difficulty = resource["difficulty"]

        type_fit = 1.0 if not preferred_types or resource["type"] in preferred_types else 0.0
        platform_fit = 1.0 if not preferred_platforms or _s(resource["platform"]).casefold() in preferred_platforms else 0.0
        verification = resource["verification_status"]
        access_fit = {"reachable": 1.0, "unverified": 0.5, "unreachable": 0.0}[verification]
        # Scope coverage, explicit identity, and title overlap stay distinct. Access and
        # quality observations are not relevance credit: access has a shared admission
        # rule, while quality_basis is descriptive and is not independently graded.
        match_score = (
            _RANKING_WEIGHTS["explicit_node_match"] * float(exact_node)
            + _RANKING_WEIGHTS["scope_coverage"] * effective_coverage_fit
            + _RANKING_WEIGHTS["title_overlap"] * effective_title_fit
            + _RANKING_WEIGHTS["foundation_fit"] * foundation_fit
            + _RANKING_WEIGHTS["preferred_type_fit"] * type_fit
            + _RANKING_WEIGHTS["preferred_platform_fit"] * platform_fit
        )
        difficulty_result = adjust_difficulty_score(match_score, difficulty, preferred_difficulty)
        match_score = difficulty_result["match_score"]
        difficulty_fit = difficulty_result["difficulty_fit"]
        reasons: list[str] = []
        if mapping_conflict:
            reasons.append("explicit_mapping_conflict")
        elif exact_node:
            reasons.append("explicit_node_match")
        if not mapping_conflict and matched_coverage_terms:
            reasons.append("scope_term_match")
            if coverage_fit is not None and coverage_fit < 1.0:
                reasons.append("target_scope_coverage_partial")
        elif not mapping_conflict and matched_title_terms:
            reasons.append("title_term_match_only")
        elif not mapping_conflict and not exact_node:
            reasons.append("no_explicit_scope_match")
        if prerequisite_ids:
            reasons.append("foundations_verified" if not unknown_prerequisites else "foundation_evidence_incomplete")
        if difficulty == "unknown":
            reasons.append("difficulty_unknown")
        if difficulty_result["difficulty_status"] == "matched":
            reasons.append("difficulty_preference_match")
        elif difficulty_result["difficulty_status"] == "mismatched":
            reasons.append("difficulty_preference_mismatch")
        if verification == "unverified":
            reasons.append("access_unverified")
        if not resource["quality_basis"]:
            reasons.append("quality_basis_unknown")
        else:
            reasons.append("quality_basis_recorded_not_quality_score")

        rank_data = {
            "match_score": round(match_score, 6),
            "signals": {
                "explicit_node_match": exact_node,
                "explicit_mapping_conflict": mapping_conflict,
                "matched_scope_terms": [] if mapping_conflict else matched_coverage_terms,
                "declared_scope_coverage_fit": round(coverage_fit, 6) if coverage_fit is not None else None,
                "scope_coverage_fit": round(effective_coverage_fit, 6) if coverage_fit is not None else None,
                "matched_title_terms": [] if mapping_conflict else matched_title_terms,
                "observed_title_overlap_fit": round(title_fit, 6) if title_fit is not None else None,
                "title_overlap_fit": round(effective_title_fit, 6) if title_fit is not None else None,
                "foundation_fit": round(foundation_fit, 6),
                "unverified_foundations": unknown_prerequisites,
                "preferred_type_fit": type_fit,
                "preferred_platform_fit": platform_fit,
                "access_fit": access_fit,
                "access_used_for_match_score": False,
                "difficulty_fit": difficulty_fit,
            },
            "reasons": reasons,
            "access_state": verification,
            "quality_observation": "basis_recorded_not_quality_score" if resource["quality_basis"] else "unknown",
            "resource_quality_basis": list(resource["quality_basis"]),
            "prior_match_score": prior_rank.get("match_score"),
        }
        wrappers.append({"resource": deepcopy(dict(resource)), "ranking": rank_data})

    # The bonus is capped at 1.0. An explicit difficulty match must still win
    # a score tie at that ceiling; without a preference the old ID order stays.
    wrappers.sort(key=lambda item: (
        -item["ranking"]["match_score"],
        -int(item["ranking"]["signals"]["explicit_node_match"]),
        -(item["ranking"]["signals"]["scope_coverage_fit"] or 0.0),
        -(item["ranking"]["signals"]["title_overlap_fit"] or 0.0),
        -int(item["ranking"]["signals"]["difficulty_fit"] == 1.0),
        item["resource"]["resource_id"],
    ))
    for position, item in enumerate(wrappers, 1):
        item["ranking"]["position"] = position
    if not target_id and not target_terms:
        warnings.append("target_scope_missing; ordering reflects preferences and access status only")
    if not wrappers and any("access_unreachable" in entry["issues"] for entry in rejected):
        warnings.append("no_eligible_resources; unreachable candidates were excluded")
    return {
        "status": "ok" if wrappers else "needs_input",
        "target_node_id": target_id or None,
        "items": wrappers,
        "rejected": rejected,
        "warnings": warnings,
        "method_version": METHOD_VERSION,
        "score_interpretation": "resource-task match proxy only; not an evidence-based quality or learning-effect score",
    }
