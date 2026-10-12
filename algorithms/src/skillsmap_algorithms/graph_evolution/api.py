"""Evidence-aware graph patch review and local evolution proposal handling."""

from __future__ import annotations

from copy import deepcopy
import hashlib
from itertools import product
from functools import lru_cache
import importlib.util
import json
from pathlib import Path
import re
from typing import Any, Mapping, Protocol


_DEFAULT_RANKING_CONFIG = {
    "config_version": "graph-revision-ranking-config-v2",
    "method_version": "graph-evolution-rules-v2.0.0",
    "maximum_any_group_combinations": 4096,
    "ranking_weights": {
        "target_coverage": 2.0,
        "unverified_operation": -0.5,
        "unrelated_change": -0.25,
    },
}
MAX_ANY_GROUP_COMBINATIONS = 4096
_ALIASES = {
    "ecmascript": "javascript",
    "js": "javascript",
    "javascript": "javascript",
    "py": "python",
    "python": "python",
    "node js": "node.js",
    "nodejs": "node.js",
}
_VERSION_PATTERN = re.compile(
    r"\b(?:v|version\s*)?\d+(?:\.\d+)+\b|"
    r"\b(?:react|vue|python|node(?:\.js)?|java|swift|angular|django|flask)\s+v?\d+\b",
    re.IGNORECASE,
)


class RevisionProvider(Protocol):
    """Provider contract: return operations and private claim_checks."""

    method_version: str

    def propose(self, context: Mapping[str, Any]) -> Mapping[str, Any]: ...


class CandidateUnavailable(ValueError):
    """No safe, non-empty patch could be produced from the available input."""


def classify_identity(old_node: Mapping[str, Any], new_node: Mapping[str, Any]) -> str:
    """Conservatively classify a possible old/new node identity.

    Titles are aliases for search only. Equivalence additionally requires
    matching coverage, depth and context, with explicit version differences
    treated as different identities. ``refines`` is directional: new is a
    narrower child of old and must never inherit the old node's progress.
    """
    old_title = _canonical_label(old_node.get("title", ""))
    new_title = _canonical_label(new_node.get("title", ""))
    old_scope = old_node.get("scope") if isinstance(old_node.get("scope"), Mapping) else {}
    new_scope = new_node.get("scope") if isinstance(new_node.get("scope"), Mapping) else {}
    old_versions = _version_markers(old_node, old_scope)
    new_versions = _version_markers(new_node, new_scope)
    if old_versions and new_versions and old_versions != new_versions:
        return "different"

    old_coverage = _canonical_coverage(old_scope.get("coverage", []))
    new_coverage = _canonical_coverage(new_scope.get("coverage", []))
    old_context = _normalize(old_scope.get("context", ""))
    new_context = _normalize(new_scope.get("context", ""))
    old_depth = old_scope.get("depth")
    new_depth = new_scope.get("depth")
    old_capability = old_scope.get("capability_id")
    new_capability = new_scope.get("capability_id")
    if old_capability and new_capability and old_capability != new_capability:
        return "different"
    scope_equal = (
        old_coverage == new_coverage
        and old_depth == new_depth
        and old_context == new_context
        and old_capability == new_capability
    )

    same_capability = bool(old_capability) and old_capability == new_capability
    if scope_equal and ((old_title and old_title == new_title) or same_capability):
        return "equivalent"
    if old_coverage and new_coverage and new_coverage < old_coverage and _context_compatible(old_scope, new_scope):
        return "refines"

    overlap = _scope_overlap(old_scope, new_scope)
    if old_title and old_title == new_title:
        return "related" if overlap >= 0.35 else "different"
    if overlap >= 0.45:
        return "related"
    # A one-letter label appearing inside an unrelated title is not a scope
    # relationship. Known aliases were canonicalized above; very short labels
    # need actual scope overlap rather than accidental substring containment.
    if min(len(old_title), len(new_title)) >= 3 and (old_title in new_title or new_title in old_title):
        return "related"
    return "different"


def propose_revision(
    context: Mapping[str, Any], *, provider: RevisionProvider | Any | None = None
) -> dict[str, Any]:
    """Return only the contract-shaped PatchCandidate."""
    candidate, _internal_report = propose_revision_with_report(context, provider=provider)
    return candidate


def propose_revision_with_report(
    context: Mapping[str, Any], *, provider: RevisionProvider | Any | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a PatchCandidate and its non-contract impact/evidence report.

    For deterministic user-authored proposals, ``context['proposal']`` may
    contain operations. They remain source-missing and pending until evidence
    and relation semantics are reviewed. With neither provider nor proposal,
    raise CandidateUnavailable instead of emitting an empty/no-op patch.
    """
    if not isinstance(context, Mapping):
        raise TypeError("context must be a mapping")
    goal, graph = _context_goal_graph(context)
    candidate_context = context
    if provider is None:
        proposal_input = context.get("proposal")
        raw = proposal_input
        if isinstance(raw, Mapping):
            raw = _normalize_explicit_proposal(raw)
            candidate_context = _legacy_rollback_source_versions_context(
                context, proposal_input, raw, goal, graph
            )
    else:
        try:
            raw = _call_provider(provider, _provider_context(context, goal, graph))
        except Exception as error:
            raise CandidateUnavailable(
                f"修订 provider 不可用（{type(error).__name__}）；保留当前图并重试。"
            ) from error
    if not isinstance(raw, Mapping):
        raise CandidateUnavailable("未配置修订 provider，也没有用户提供的结构候选")
    if isinstance(raw.get("candidates"), list):
        if set(raw) - {"candidates", "is_test_fixture"}:
            raise CandidateUnavailable("provider candidate envelope contains unknown fields")
        if not isinstance(raw.get("is_test_fixture", False), bool):
            raise CandidateUnavailable("provider is_test_fixture must be boolean")
    else:
        _validate_proposal_fields(raw, allow_kind=provider is None)

    proposals = raw.get("candidates")
    if isinstance(proposals, list):
        if not proposals:
            raise CandidateUnavailable("provider 返回空 candidates；拒绝制造空操作补丁")
        candidate_items = proposals
    else:
        candidate_items = [raw]

    reviewed: list[tuple[float, int, dict[str, Any], dict[str, Any]]] = []
    failed: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    for index, item in enumerate(candidate_items):
        if not isinstance(item, Mapping):
            continue
        candidate = _candidate_from_proposal(item, candidate_context, goal, graph, provider)
        report = validate_revision(graph, candidate, goal)
        candidate["validation"] = report
        analysis = analyze_revision(
            graph, candidate, goal, provider_report=item.get("claim_checks")
        )
        if report["structural"] == "passed" and report["semantic"] != "failed":
            score = _ranking_score(candidate, context, goal, graph)
            analysis["ranking"] = {
                "applied": True,
                "rule_version": METHOD_VERSION,
                "score": score,
                "weights": deepcopy(RANKING_CONFIG["ranking_weights"]),
            }
            reviewed.append((score, index, candidate, analysis))
        else:
            analysis["ranking"] = {"applied": False, "reason": "硬约束失败；未评分。"}
            failed.append((index, candidate, analysis))

    if reviewed:
        # Stable tie-break by provider order; scores are a transparent proxy,
        # applied only after hard structure and semantic constraints.
        score, _, chosen, analysis = sorted(reviewed, key=lambda row: (-row[0], row[1]))[0]
        chosen["reason"] = _append_reason(
            chosen["reason"],
            f"通过硬约束后按 {METHOD_VERSION} 排序，代理分={score:.3f}；不代表学习收益。",
        )
        return chosen, analysis
    if failed:
        # Preserve one concrete rejected proposal and its issues for preview.
        return failed[0][1], failed[0][2]
    raise CandidateUnavailable("provider 未返回可识别的 PatchCandidate 操作")


def validate_revision(
    base_graph: Mapping[str, Any] | None,
    candidate: Mapping[str, Any],
    goal: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate schema, graph structure and hard goal/identity semantics.

    The returned object is exactly the shared ValidationReport shape. Detailed
    impact/ranking calculations stay internal; no extra PatchCandidate fields
    are introduced.
    """
    issues: list[str] = []
    structural_failed = False
    semantic_failed = False
    semantic_pending = False
    if not isinstance(candidate, Mapping):
        return _report("failed", "pending", ["candidate 必须是对象。"])
    if not isinstance(goal, Mapping):
        return _report("failed", "pending", ["goal 快照必须是对象。"])
    goal_spec = goal.get("spec") if isinstance(goal.get("spec"), Mapping) else goal
    try:
        _shared_contracts().validate(dict(goal_spec), "GoalInput")
    except Exception as error:
        return _report(
            "failed", "pending", [f"目标 spec 不符合 GoalInput：{type(error).__name__}: {error}"]
        )

    try:
        _shared_contracts().validate(dict(candidate), "PatchCandidate")
    except Exception as error:
        return _report(
            "failed", "pending", [f"PatchCandidate schema 校验失败：{type(error).__name__}: {error}"]
        )

    goal_id = goal.get("goal_id")
    goal_version = goal.get("goal_version")
    if not isinstance(goal_version, int):
        goal_version = goal.get("base_goal_version")
    if candidate.get("goal_id") != goal_id:
        structural_failed = True
        issues.append("候选 goal_id 与目标快照不一致。")
    if isinstance(goal_version, int) and candidate.get("base_goal_version") != goal_version:
        structural_failed = True
        issues.append("候选 base_goal_version 与目标快照不一致。")

    base = deepcopy(dict(base_graph)) if isinstance(base_graph, Mapping) else None
    if base is not None:
        try:
            _shared_contracts().validate_graph(base)
        except Exception as error:
            structural_failed = True
            issues.append(f"base graph 无效：{type(error).__name__}: {error}")
        if base.get("goal_id") != goal_id:
            structural_failed = True
            issues.append("base graph 不属于当前 goal。")
        if candidate.get("base_graph_version") != base.get("graph_version"):
            structural_failed = True
            issues.append("候选 base_graph_version 与图快照不一致。")
    elif candidate.get("base_graph_version") != 0:
        structural_failed = True
        issues.append("没有 base graph 时 base_graph_version 必须为 0。")

    try:
        materialized, removed_nodes = _apply_candidate(base, candidate)
        _check_node_removal_edges(base, candidate, removed_nodes)
        _shared_contracts().validate_graph(materialized)
        _check_effective_change(base, materialized)
    except ImportError as error:  # pragma: no cover - packaging fallback
        raise RuntimeError("shared graph validator is unavailable") from error
    except Exception as error:
        structural_failed = True
        issues.append(f"图结构/操作校验失败：{type(error).__name__}: {error}")
        materialized = None
        removed_nodes = set()

    if not structural_failed and materialized is not None:
        semantic_issues, pending_issues = _semantic_checks(
            base, materialized, candidate, goal, removed_nodes
        )
        if semantic_issues:
            semantic_failed = True
            issues.extend(semantic_issues)
        if pending_issues:
            semantic_pending = True
            issues.extend(pending_issues)
        producer_status = candidate.get("validation", {}).get("semantic")
        if producer_status == "failed":
            semantic_failed = True
            issues.extend(candidate.get("validation", {}).get("issues", []))
        elif producer_status != "passed":
            semantic_pending = True
            issues.extend(candidate.get("validation", {}).get("issues", []))
        if candidate.get("content_status") == "mock":
            semantic_pending = True
            issues.append("固定测试内容不能证明真实领域语义。")
        if candidate.get("content_status") == "source_missing":
            semantic_pending = True
        if not issues and candidate.get("validation", {}).get("issues"):
            # Preserve provider's explanatory pending notes when there were no
            # hard failures from the independent checks.
            issues.extend(candidate["validation"]["issues"])

    if structural_failed:
        return _report("failed", "pending", issues)
    semantic = "failed" if semantic_failed else "pending" if semantic_pending else "passed"
    return _report("passed", semantic, issues)


def analyze_revision(
    base_graph: Mapping[str, Any] | None,
    candidate: Mapping[str, Any],
    goal: Mapping[str, Any],
    *,
    provider_report: Any = None,
) -> dict[str, Any]:
    """Return an internal impact/evidence report beside the shared validation.

    This report is deliberately not embedded in PatchCandidate because that
    contract has ``additionalProperties: false``. Callers may log or display it
    internally without treating it as a committed graph or learner-state edit.
    """
    validation = validate_revision(base_graph, candidate, goal)
    operations = candidate.get("operations", []) if isinstance(candidate, Mapping) else []
    added_nodes: set[str] = set()
    updated_nodes: set[str] = set()
    removed_nodes: set[str] = set()
    added_edges: set[str] = set()
    removed_edges: set[str] = set()
    affected_nodes: set[str] = set()
    unverified_claims: list[str] = []
    known_sources = {
        item.get("source_id")
        for item in (base_graph or {}).get("sources", [])
        if isinstance(item, Mapping)
    }
    known_sources.update(
        item.get("source_id")
        for item in candidate.get("sources", [])
        if isinstance(item, Mapping)
    )
    changed_claim_ids: list[str] = []
    for operation in operations if isinstance(operations, list) else []:
        if not isinstance(operation, Mapping):
            continue
        op = operation.get("op")
        if op in ("add_node", "update_node", "add_edge"):
            value = operation.get("value", {})
            if not isinstance(value, Mapping):
                continue
            if op == "add_node":
                added_nodes.add(str(value.get("node_id", "")))
                affected_nodes.add(str(value.get("node_id", "")))
            elif op == "update_node":
                updated_nodes.add(str(value.get("node_id", "")))
                affected_nodes.add(str(value.get("node_id", "")))
            else:
                added_edges.add(str(value.get("edge_id", "")))
                affected_nodes.update((str(value.get("source_id", "")), str(value.get("target_id", ""))))
            refs = value.get("evidence_refs", [])
            claim_id = "node:" + str(value.get("node_id", "")) if op in ("add_node", "update_node") else "edge:" + str(value.get("edge_id", ""))
            changed_claim_ids.append(claim_id)
            if not refs or any(ref not in known_sources for ref in refs):
                claim_id = value.get("node_id", value.get("edge_id", "unknown"))
                unverified_claims.append(str(claim_id))
        elif op == "remove_node":
            removed_nodes.add(str(operation.get("node_id", "")))
            affected_nodes.add(str(operation.get("node_id", "")))
        elif op == "remove_edge":
            removed_edges.add(str(operation.get("edge_id", "")))
            old_edges = {edge.get("edge_id"): edge for edge in (base_graph or {}).get("edges", [])}
            edge = old_edges.get(operation.get("edge_id"), {})
            affected_nodes.update((str(edge.get("source_id", "")), str(edge.get("target_id", ""))))

    semantic_status = candidate.get("validation", {}).get("semantic", "pending") if isinstance(candidate, Mapping) else "pending"
    if semantic_status != "passed":
        unverified_claims.extend(changed_claim_ids)

    return {
        "method_version": METHOD_VERSION,
        "validation": validation,
        "impact": {
            "added_node_ids": sorted(added_nodes),
            "updated_node_ids": sorted(updated_nodes),
            "removed_node_ids": sorted(removed_nodes),
            "added_edge_ids": sorted(added_edges),
            "removed_edge_ids": sorted(removed_edges),
            "affected_node_ids": sorted(item for item in affected_nodes if item),
            "node_mappings": deepcopy(candidate.get("node_mappings", [])) if isinstance(candidate, Mapping) else [],
            "orphaned_node_ids": deepcopy(candidate.get("orphaned_node_ids", [])) if isinstance(candidate, Mapping) else [],
        },
        "evidence": {
            "content_status": candidate.get("content_status") if isinstance(candidate, Mapping) else None,
            "known_source_ids": sorted(str(item) for item in known_sources if item),
            "unverified_claim_ids": sorted(set(unverified_claims)),
            "semantic_status": semantic_status,
            "semantic_issues": deepcopy(candidate.get("validation", {}).get("issues", [])) if isinstance(candidate, Mapping) else [],
            "provider_claim_checks": _normalize_claim_checks(provider_report),
            "learner_events_modified": False,
        },
    }


def _normalize_claim_checks(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, Mapping):
        items = [(str(claim_id), check) for claim_id, check in value.items()]
    elif isinstance(value, list):
        items = [
            (str(item.get("claim_id", "")), item)
            for item in value if isinstance(item, Mapping)
        ]
    else:
        return []
    result = []
    for claim_id, check in items:
        if not isinstance(check, Mapping):
            continue
        basis = check.get("basis", "")
        result.append({
            "claim_id": claim_id,
            "status": check.get("status", "pending"),
            "source_ids": sorted(str(source_id) for source_id in check.get("source_ids", []) if source_id)
            if isinstance(check.get("source_ids"), list) else [],
            "basis": str(basis)[:500] if basis else "",
        })
    return result


def _context_goal_graph(context: Mapping[str, Any]):
    goal = context.get("goal")
    if not isinstance(goal, Mapping):
        goal = context
    graph = context.get("graph")
    if graph is not None and not isinstance(graph, Mapping):
        raise CandidateUnavailable("graph snapshot 必须是对象或 null")
    if not goal.get("goal_id"):
        raise CandidateUnavailable("context 缺少 goal.goal_id")
    spec = goal.get("spec")
    if not isinstance(spec, Mapping):
        raise CandidateUnavailable("context 缺少 goal.spec")
    try:
        _shared_contracts().validate(dict(spec), "GoalInput")
    except Exception as error:
        raise CandidateUnavailable(f"context goal.spec 不符合 GoalInput：{type(error).__name__}") from error
    return goal, graph


def _call_provider(provider: Any, context: Mapping[str, Any]) -> Mapping[str, Any]:
    if hasattr(provider, "propose"):
        output = provider.propose(context)
    elif callable(provider):
        output = provider(context)
    else:
        raise CandidateUnavailable("provider must be callable or implement propose(context)")
    if not isinstance(output, Mapping):
        raise CandidateUnavailable("provider output must be a mapping")
    return output


def _provider_context(context: Mapping[str, Any], goal: Mapping[str, Any], graph: Mapping[str, Any] | None):
    """Pass explicit materials and the local graph, never reviewer decisions/events."""
    materials = _read_materials(context.get("materials", []))
    source_versions = _clean_source_versions(context.get("source_versions", []))
    spec = goal.get("spec", {})
    return {
        "goal": {
            key: deepcopy(goal[key])
            for key in ("goal_id", "goal_version", "spec")
            if key in goal
        },
        "boundary": deepcopy(dict(spec.get("boundary", {}))) if isinstance(spec, Mapping) else {},
        "current_graph": _provider_safe_graph(graph),
        "kind": context.get("kind", "expand"),
        "node_id": context.get("node_id"),
        "focus_node_id": context.get("focus_node_id", context.get("node_id")),
        "instruction": str(context.get("instruction", ""))[:2000],
        "base_graph_version": context.get("base_graph_version", graph.get("graph_version", 0) if graph else 0),
        "source_versions": source_versions,
        "materials": materials,
    }


def _provider_safe_graph(graph: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(graph, Mapping):
        return None
    node_fields = ("node_id", "title", "description", "kind", "scope", "evidence_refs")
    edge_fields = (
        "edge_id", "source_id", "target_id", "relation", "requirement",
        "prerequisite_group", "evidence_refs",
    )
    source_fields = ("source_id", "url", "title", "verification_status", "checked_at")
    graph_sources = [
        source for source in graph.get("sources", [])
        if isinstance(source, Mapping)
    ]
    private_source_ids = {
        str(source.get("source_id"))
        for source in graph_sources
        if _is_private_source(source)
    }
    public_sources = [source for source in graph_sources if not _is_private_source(source)]
    safe_nodes = []
    for node in graph.get("nodes", []):
        if not isinstance(node, Mapping):
            continue
        clean_node = {key: deepcopy(node[key]) for key in node_fields if key in node}
        if isinstance(clean_node.get("evidence_refs"), list):
            clean_node["evidence_refs"] = [
                ref for ref in clean_node["evidence_refs"]
                if isinstance(ref, str) and ref not in private_source_ids
            ]
        safe_nodes.append(clean_node)
    safe_edges = []
    for edge in graph.get("edges", []):
        if not isinstance(edge, Mapping):
            continue
        clean_edge = {key: deepcopy(edge[key]) for key in edge_fields if key in edge}
        if isinstance(clean_edge.get("evidence_refs"), list):
            clean_edge["evidence_refs"] = [
                ref for ref in clean_edge["evidence_refs"]
                if isinstance(ref, str) and ref not in private_source_ids
            ]
        safe_edges.append(clean_edge)
    return {
        key: deepcopy(graph[key])
        for key in ("goal_id", "goal_version", "graph_version", "content_status", "working_patch_id")
        if key in graph
    } | {
        "nodes": safe_nodes,
        "edges": safe_edges,
        # Preserve the required SkillGraph shape without sending private/local
        # warning text. ContractJSONProvider validates this same projection.
        "warnings": [],
        "sources": [
            {key: deepcopy(source[key]) for key in source_fields if key in source}
            for source in public_sources
        ],
    }


def _is_private_source(source: Mapping[str, Any]) -> bool:
    visibility = str(source.get("visibility", "")).casefold()
    source_kind = str(source.get("source_kind", "")).casefold()
    source_id = str(source.get("source_id", "")).casefold()
    return (
        source.get("is_private") is True
        or visibility in {"private", "user_private"}
        or "private_wiki" in source_kind
        or "private_wiki" in source_id
    )


def _clean_source_versions(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise CandidateUnavailable("source_versions must be a list")
    clean = []
    seen: set[tuple[str, int, int]] = set()
    for index, item in enumerate(value):
        if not isinstance(item, Mapping) or set(item) != {
            "goal_id", "goal_version", "graph_version"
        }:
            raise CandidateUnavailable(f"source_versions[{index}] has invalid fields")
        if (
            not isinstance(item["goal_id"], str) or not item["goal_id"].strip()
            or type(item["goal_version"]) is not int or item["goal_version"] < 1
            or type(item["graph_version"]) is not int or item["graph_version"] < 1
        ):
            raise CandidateUnavailable(f"source_versions[{index}] has invalid version values")
        identity = (item["goal_id"], item["goal_version"], item["graph_version"])
        if identity in seen:
            raise CandidateUnavailable("source_versions contains duplicate history entries")
        seen.add(identity)
        clean.append({
            "goal_id": item["goal_id"],
            "goal_version": item["goal_version"],
            "graph_version": item["graph_version"],
        })
    return clean


def _legacy_rollback_source_versions_context(
    context: Mapping[str, Any],
    proposal_input: Any,
    normalized_proposal: Mapping[str, Any],
    goal: Mapping[str, Any],
    graph: Mapping[str, Any] | None,
) -> Mapping[str, Any]:
    """Bridge A's explicit rollback proposal without loosening provider paths.

    A supplies one authorized historical SourceVersion inside proposal while
    older context builders omit the top-level key. Only that exact call shape
    is accepted; an explicit top-level value, provider response, or candidate
    envelope never enters this compatibility branch.
    """
    if (
        context.get("kind") != "rollback"
        or "source_versions" in context
        or not isinstance(proposal_input, Mapping)
        or isinstance(proposal_input.get("candidates"), list)
        or "source_versions" not in normalized_proposal
        or not normalized_proposal["source_versions"]
    ):
        return context

    versions = _validate_rollback_history_versions(
        normalized_proposal["source_versions"], goal, graph
    )
    compatible = dict(context)
    compatible["source_versions"] = versions
    return compatible


def _validate_rollback_history_versions(
    value: Any,
    goal: Mapping[str, Any],
    graph: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    """Validate the single historical version accepted for rollback input.

    This validates the metadata shape and ordering only. B does not have the
    authorized historical graph snapshot here and does not claim to verify its
    database existence or compare every operation with that snapshot.
    """
    versions = _clean_source_versions(value)
    if len(versions) != 1:
        raise CandidateUnavailable("rollback source_versions must contain exactly one history entry")
    if graph is None or type(graph.get("graph_version")) is not int:
        raise CandidateUnavailable("rollback requires a current graph version")
    if type(goal.get("goal_version")) is not int:
        raise CandidateUnavailable("rollback requires a current goal version")
    history = versions[0]
    if history["goal_id"] != goal.get("goal_id"):
        raise CandidateUnavailable("rollback source_versions must belong to the current goal")
    if history["graph_version"] >= graph["graph_version"]:
        raise CandidateUnavailable("rollback history graph_version must precede the current graph")
    if history["goal_version"] > goal["goal_version"]:
        raise CandidateUnavailable("rollback history goal_version cannot be newer than the current goal")
    return versions


def _read_materials(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise CandidateUnavailable("materials 必须是显式提供的列表")
    result = []
    seen = set()
    for index, item in enumerate(value):
        if not isinstance(item, Mapping):
            raise CandidateUnavailable(f"materials[{index}] 必须包含 source_ref 和 text")
        _reject_private_material(item, index)
        source = item.get("source_ref", item.get("source"))
        text = item.get("text", item.get("content"))
        if not isinstance(source, Mapping) or not isinstance(text, str) or not text.strip():
            raise CandidateUnavailable(f"materials[{index}] 需要 SourceRef 与非空 text")
        clean = {key: deepcopy(source[key]) for key in ("source_id", "url", "title", "verification_status", "checked_at") if key in source}
        try:
            _shared_contracts().validate(clean, "SourceRef")
        except Exception as error:
            raise CandidateUnavailable(f"materials[{index}] SourceRef 无效") from error
        source_id = clean["source_id"]
        if source_id in seen:
            raise CandidateUnavailable(f"重复的 material source_id：{source_id}")
        seen.add(source_id)
        result.append({"source_ref": clean, "text": text[:50000]})
    return result


def _candidate_from_proposal(
    raw: Mapping[str, Any],
    context: Mapping[str, Any],
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    provider: Any,
) -> dict[str, Any]:
    _validate_proposal_fields(raw, allow_kind=provider is None)
    operations = deepcopy(raw.get("operations"))
    if not isinstance(operations, list) or not operations:
        raise CandidateUnavailable("局部修订必须至少包含一项真实 PatchOperation")
    if "warnings" in raw and (
        not isinstance(raw["warnings"], list)
        or any(not isinstance(item, str) or not item.strip() for item in raw["warnings"])
    ):
        raise CandidateUnavailable("provider warnings must be a list of non-empty strings")
    goal_id = str(goal["goal_id"])
    goal_version = goal.get("goal_version", context.get("base_goal_version"))
    graph_version = base_graph.get("graph_version", 0) if base_graph else 0
    base_graph_version = context.get("base_graph_version", graph_version)
    kind = context.get("kind") or raw.get("kind") or "expand"
    if kind not in ("initial", "expand", "manual", "merge", "rollback", "replan"):
        raise CandidateUnavailable(f"PatchCandidate.kind 不支持：{kind}")

    materials = _read_materials(context.get("materials", []))
    provided_sources = {item["source_ref"]["source_id"]: item["source_ref"] for item in materials}
    returned_sources = raw.get("sources", [])
    if not isinstance(returned_sources, list):
        raise CandidateUnavailable("provider sources 必须是列表")
    if any(not isinstance(item, Mapping) for item in returned_sources):
        raise CandidateUnavailable("provider sources 必须全部是 SourceRef 对象")
    returned_source_ids = {
        str(item.get("source_id")) for item in returned_sources if isinstance(item, Mapping)
    }
    if len(returned_source_ids) != len(returned_sources):
        raise CandidateUnavailable("provider sources 含重复 source_id")
    if returned_source_ids - set(provided_sources):
        raise CandidateUnavailable("provider 引用了未由调用方提供的来源；拒绝补造 SourceRef")
    for item in returned_sources:
        if set(item) - {"source_id", "url", "title", "verification_status", "checked_at"}:
            raise CandidateUnavailable("provider SourceRef 含有未知字段")
        source_id = str(item.get("source_id", ""))
        if dict(item) != provided_sources.get(source_id):
            raise CandidateUnavailable("provider 不得修改调用方提供的 SourceRef")
    sources = list(provided_sources.values())
    context_has_source_versions = "source_versions" in context
    source_versions = _clean_source_versions(context.get("source_versions", []))
    if context_has_source_versions and (
        "source_versions" not in raw or raw["source_versions"] != source_versions
    ):
        raise CandidateUnavailable("proposal source_versions must exactly match explicit context.source_versions")
    if "source_versions" in raw and _clean_source_versions(raw["source_versions"]) != source_versions:
        raise CandidateUnavailable("provider 不得修改调用方提供的 source_versions")
    if kind == "rollback" and source_versions:
        source_versions = _validate_rollback_history_versions(source_versions, goal, base_graph)
    mappings = deepcopy(raw.get("node_mappings", []))
    if not all(isinstance(value, list) for value in (sources, source_versions, mappings)):
        raise CandidateUnavailable("sources/source_versions/node_mappings 必须是列表")

    source_ids = {
        item.get("source_id") for item in (base_graph or {}).get("sources", [])
        if isinstance(item, Mapping)
    }
    source_ids.update(item.get("source_id") for item in sources if isinstance(item, Mapping))
    _validate_provider_claim_checks(raw.get("claim_checks"), operations, source_ids)
    _validate_reviewed_claims(context.get("reviewed_claims"), operations, source_ids)

    mappings.extend(_infer_safe_mappings(base_graph, operations, mappings, goal_id))
    removed = {op.get("node_id") for op in operations if isinstance(op, Mapping) and op.get("op") == "remove_node"}
    mapped_old = {item.get("old_node_id") for item in mappings if isinstance(item, Mapping) and item.get("old_goal_id") == goal_id}
    orphaned = sorted(item for item in removed if isinstance(item, str) and item not in mapped_old)

    checks = _review_status(operations, source_ids, context.get("reviewed_claims"))
    is_mock = bool(raw.get("is_test_fixture", False)) or bool(getattr(provider, "is_test_fixture", False))
    if is_mock:
        content_status = "mock"
        semantic_status = "pending"
        issues = ["固定测试输入只用于离线联调，不代表真实来源支持。"]
    else:
        semantic_status = checks["status"]
        content_status = "sourced" if semantic_status == "passed" else "source_missing"
        issues = checks["issues"]
        if raw.get("claim_checks"):
            issues = [*issues, "provider 自报的 claim_checks 未视为独立核验；需调用方显式提供 reviewed_claims。"]

    provider_version = str(getattr(provider, "method_version", None) or "provider-unspecified")
    method_version = (provider_version[:60] + "+" + METHOD_VERSION)[-200:]
    candidate = {
        "goal_id": goal_id,
        "base_goal_version": goal_version,
        "base_graph_version": base_graph_version,
        "kind": kind,
        "operations": operations,
        "sources": sources,
        "source_versions": source_versions,
        "node_mappings": mappings,
        "reason": str(raw.get("reason") or context.get("instruction") or "按当前图和目标提出局部修订。")[:2000],
        "validation": {"structural": "pending", "semantic": semantic_status, "issues": list(issues)},
        "content_status": content_status,
        "warnings": deepcopy(raw.get("warnings", [])) if isinstance(raw.get("warnings", []), list) else [],
        "orphaned_node_ids": orphaned,
        "method_version": method_version,
    }
    try:
        _shared_contracts().validate(candidate, "PatchCandidate")
    except Exception as error:
        raise CandidateUnavailable(f"provider PatchCandidate schema 无效：{type(error).__name__}: {error}") from error
    return candidate


def _review_status(operations: list[Any], known_sources: set[Any], reviewed_claims: Any):
    # A currently resolves these records before candidate construction. They
    # cannot independently review that later candidate, even when they contain
    # a reviewer string and matching claim/source ids.
    del operations, known_sources, reviewed_claims
    return {
        "status": "pending",
        "issues": [
            "预生成 reviewed_claims 未绑定实际候选及来源正文，不能作为独立复核；请生成后调用 review_candidate。"
        ],
    }


def _validate_proposal_fields(raw: Mapping[str, Any], *, allow_kind: bool = False) -> None:
    allowed = {
        "operations", "sources", "source_versions", "node_mappings", "reason",
        "warnings", "claim_checks", "is_test_fixture",
    }
    if allow_kind:
        allowed.add("kind")
    if set(raw) - allowed:
        raise CandidateUnavailable("provider proposal contains unknown fields")
    if "is_test_fixture" in raw and not isinstance(raw["is_test_fixture"], bool):
        raise CandidateUnavailable("provider is_test_fixture must be boolean")
    if "reason" in raw and not isinstance(raw["reason"], str):
        raise CandidateUnavailable("provider reason must be a string")


def _normalize_explicit_proposal(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Keep the pre-existing caller-authored PatchCandidate compatibility path.

    The caller's validation/content status is not trusted or reused; the
    operations and optional source/mapping data are rechecked below.
    """
    allowed = {
        "operations", "sources", "source_versions", "node_mappings", "reason",
        "warnings", "claim_checks", "kind", "goal_id", "base_goal_version",
        "base_graph_version", "validation", "content_status", "orphaned_node_ids",
        "method_version",
    }
    if set(raw) - allowed:
        raise CandidateUnavailable("explicit proposal contains unknown fields")
    return {
        key: deepcopy(raw[key])
        for key in (
            "operations", "sources", "source_versions", "node_mappings",
            "reason", "warnings", "claim_checks", "kind",
        )
        if key in raw
    }


def _validate_provider_claim_checks(
    value: Any, operations: list[Any], source_ids: set[Any]
) -> None:
    if value is None:
        return
    if not isinstance(value, list):
        raise CandidateUnavailable("model claim_checks must be a list")
    claims: set[str] = set()
    for operation in operations:
        if not isinstance(operation, Mapping) or operation.get("op") not in {
            "add_node", "update_node", "add_edge"
        }:
            continue
        item = operation.get("value")
        if not isinstance(item, Mapping):
            continue
        identity_key = "edge_id" if "edge_id" in item else "node_id"
        if item.get(identity_key):
            claims.add(("edge:" if identity_key == "edge_id" else "node:") + str(item[identity_key]))
    seen: set[str] = set()
    for index, check in enumerate(value):
        if not isinstance(check, Mapping) or set(check) - {
            "claim_id", "status", "source_ids", "basis"
        }:
            raise CandidateUnavailable(f"model claim_checks[{index}] is invalid")
        claim_id = check.get("claim_id")
        refs = check.get("source_ids", [])
        if not isinstance(claim_id, str) or claim_id not in claims:
            raise CandidateUnavailable("model claim_checks references an unknown claim")
        if claim_id in seen:
            raise CandidateUnavailable("model claim_checks contains a duplicate claim")
        if check.get("status") not in {"supported", "unsupported", "pending"}:
            raise CandidateUnavailable("model claim_checks status is invalid")
        if not isinstance(refs, list) or any(
            not isinstance(ref, str) or ref not in source_ids for ref in refs
        ):
            raise CandidateUnavailable("model claim_checks references an unknown source")
        if not isinstance(check.get("basis", ""), str):
            raise CandidateUnavailable("model claim_checks basis must be a string")
        seen.add(claim_id)


def _validate_reviewed_claims(
    value: Any, operations: list[Any], source_ids: set[Any]
) -> None:
    if value is None:
        return
    if not isinstance(value, list):
        raise CandidateUnavailable("reviewed_claims must be a list")
    claims: set[str] = set()
    for operation in operations:
        if not isinstance(operation, Mapping) or operation.get("op") not in {
            "add_node", "update_node", "add_edge"
        }:
            continue
        item = operation.get("value")
        if not isinstance(item, Mapping):
            continue
        identity_key = "edge_id" if "edge_id" in item else "node_id"
        if item.get(identity_key):
            claims.add(("edge:" if identity_key == "edge_id" else "node:") + str(item[identity_key]))
    for index, check in enumerate(value):
        if not isinstance(check, Mapping) or set(check) - {
            "claim_id", "status", "source_ids", "basis", "reviewed_by", "review_kind"
        }:
            raise CandidateUnavailable(f"reviewed_claims[{index}] is invalid")
        claim_id = check.get("claim_id")
        refs = check.get("source_ids", [])
        if not isinstance(claim_id, str) or claim_id not in claims:
            raise CandidateUnavailable("reviewed_claims references an unknown claim")
        if check.get("status") not in {"supported", "unsupported", "pending"}:
            raise CandidateUnavailable("reviewed_claims status is invalid")
        if not isinstance(refs, list) or any(
            not isinstance(ref, str) or ref not in source_ids for ref in refs
        ):
            raise CandidateUnavailable("reviewed_claims references an unknown source")
        if not all(isinstance(check.get(key), str) for key in ("basis", "reviewed_by")):
            raise CandidateUnavailable("reviewed_claims needs reviewer and basis text")
        if check.get("review_kind") not in (None, "independent", "simulated"):
            raise CandidateUnavailable("reviewed_claims review_kind is invalid")


def _reject_private_material(item: Mapping[str, Any], index: int) -> None:
    source = item.get("source_ref", item.get("source"))
    if not isinstance(source, Mapping):
        return
    visibility = str(source.get("visibility", item.get("visibility", ""))).casefold()
    source_kind = str(source.get("source_kind", item.get("source_kind", ""))).casefold()
    if (
        source.get("is_private") is True
        or item.get("is_private") is True
        or visibility in {"private", "user_private"}
        or "private_wiki" in source_kind
        or "private_wiki" in str(source.get("source_id", "")).casefold()
    ):
        raise CandidateUnavailable(f"materials[{index}] is marked private and cannot be sent to a provider")


def _apply_candidate(base_graph: Mapping[str, Any] | None, candidate: Mapping[str, Any]):
    nodes = {node["node_id"]: deepcopy(node) for node in (base_graph or {}).get("nodes", [])}
    edges = {edge["edge_id"]: deepcopy(edge) for edge in (base_graph or {}).get("edges", [])}
    sources = {source["source_id"]: deepcopy(source) for source in (base_graph or {}).get("sources", [])}
    removed_nodes: set[str] = set()
    touched_nodes: set[tuple[str, str]] = set()
    touched_edges: set[tuple[str, str]] = set()
    for operation in candidate.get("operations", []):
        op = operation.get("op")
        if op in ("add_node", "update_node"):
            value = deepcopy(operation["value"])
            node_id = value["node_id"]
            token = (op, node_id)
            if token in touched_nodes:
                raise ValueError(f"duplicate node operation {node_id}")
            if op == "add_node" and node_id in nodes:
                raise ValueError(f"duplicate node id {node_id}")
            if op == "update_node" and node_id not in nodes:
                raise ValueError(f"cannot update missing node {node_id}")
            if any(existing == node_id for _, existing in touched_nodes):
                raise ValueError(f"conflicting node operations for {node_id}")
            touched_nodes.add(token)
            nodes[node_id] = value
        elif op == "add_edge":
            value = deepcopy(operation["value"])
            edge_id = value["edge_id"]
            token = (op, edge_id)
            if any(existing == edge_id for _, existing in touched_edges) or edge_id in edges:
                raise ValueError(f"duplicate edge id {edge_id}")
            touched_edges.add(token)
            edges[edge_id] = value
        elif op == "remove_edge":
            edge_id = operation["edge_id"]
            token = (op, edge_id)
            if any(existing == edge_id for _, existing in touched_edges) or edge_id not in edges:
                raise ValueError(f"invalid remove_edge {edge_id}")
            touched_edges.add(token)
            del edges[edge_id]
        elif op == "remove_node":
            node_id = operation["node_id"]
            token = (op, node_id)
            if token in touched_nodes or node_id not in nodes:
                raise ValueError(f"invalid remove_node {node_id}")
            if any(existing == node_id for _, existing in touched_nodes):
                raise ValueError(f"conflicting node operations for {node_id}")
            touched_nodes.add(token)
            removed_nodes.add(node_id)
            del nodes[node_id]
        else:
            raise ValueError(f"unsupported operation {op}")
    for source in candidate.get("sources", []):
        sources[source["source_id"]] = deepcopy(source)

    goal_id = candidate["goal_id"]
    goal_version = candidate["base_goal_version"]
    graph_version = (base_graph or {}).get("graph_version", 0) + 1
    materialized = {
        "goal_id": goal_id,
        "goal_version": goal_version,
        "graph_version": max(1, graph_version),
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "sources": list(sources.values()),
        "content_status": candidate["content_status"],
        "warnings": deepcopy(candidate["warnings"]),
    }
    return materialized, removed_nodes


def _check_node_removal_edges(base: Mapping[str, Any] | None, candidate: Mapping[str, Any], removed: set[str]):
    if not base or not removed:
        return
    removed_edges = {operation.get("edge_id") for operation in candidate["operations"] if operation.get("op") == "remove_edge"}
    required = {
        edge["edge_id"] for edge in base["edges"]
        if edge["source_id"] in removed or edge["target_id"] in removed
    }
    missing = required - removed_edges
    if missing:
        raise ValueError("remove_node must remove attached edges first: " + ", ".join(sorted(missing)))


def _check_effective_change(base: Mapping[str, Any] | None, result: Mapping[str, Any]):
    if base is None:
        if not result["nodes"]:
            raise ValueError("initial graph patch has no node")
        return
    before = tuple(
        repr(sorted(base[key], key=lambda item: str(item.get(id_key))))
        for key, id_key in (("nodes", "node_id"), ("edges", "edge_id"))
    )
    after = tuple(
        repr(sorted(result[key], key=lambda item: str(item.get(id_key))))
        for key, id_key in (("nodes", "node_id"), ("edges", "edge_id"))
    )
    if before == after:
        raise ValueError("no-op 操作不能作为有效补丁")


def _semantic_checks(base, graph, candidate, goal, removed_nodes):
    failed: list[str] = []
    pending: list[str] = []
    _prerequisite_cycles(graph, failed, pending)
    _composition_cycles(graph, failed)
    goal_spec = goal.get("spec") if isinstance(goal.get("spec"), Mapping) else goal
    title = str(goal_spec.get("title", "")).strip()
    if title and not any(
        node.get("kind") == "goal" and _normalize(node.get("title", "")) == _normalize(title)
        for node in graph["nodes"]
    ):
        failed.append("图中缺少与目标标题对应的 goal 节点。")
    boundary = goal_spec.get("boundary") if isinstance(goal_spec.get("boundary"), Mapping) else {}
    node_text = {node["node_id"]: _node_text(node) for node in graph["nodes"]}
    base_nodes = {node["node_id"]: node for node in (base or {}).get("nodes", [])}
    for operation in candidate.get("operations", []):
        if operation.get("op") == "add_node":
            new_node = operation["value"]
            for old_id, old_node in base_nodes.items():
                if classify_identity(old_node, new_node) == "equivalent":
                    failed.append(
                        f"新增节点 {new_node['node_id']} 与既有节点 {old_id} 等价；应保留既有 ID 并更新节点。"
                    )
        elif operation.get("op") == "update_node":
            updated = operation["value"]
            old = base_nodes.get(updated["node_id"])
            if old is not None and classify_identity(old, updated) != "equivalent":
                failed.append(
                    f"update_node {updated['node_id']} 改变了能力身份/范围；应拆成删除、新增与 no_automatic_transfer 映射。"
                )
    for item in boundary.get("included_topics", []):
        phrase = _normalize(item)
        if phrase and not any(phrase in text for text in node_text.values()):
            failed.append(f"目标明确要求的内容未覆盖：{item}。")
    for item in boundary.get("excluded_topics", []):
        phrase = _normalize(item)
        if phrase and any(phrase in text for text in node_text.values()):
            failed.append(f"候选包含目标排除内容：{item}。")
    for edge in graph["edges"]:
        if edge["relation"] == "application" and edge["requirement"] != "optional":
            failed.append(f"application edge {edge['edge_id']} 必须保持 optional。")

    _check_mappings(base, graph, candidate, goal, removed_nodes, failed, pending)
    if candidate.get("content_status") != "sourced":
        pending.append("内容尚未由可追溯来源完成语义支持核验。")
    for operation in candidate.get("operations", []):
        if operation.get("op") in ("add_node", "update_node", "add_edge"):
            value = operation.get("value", {})
            if not value.get("evidence_refs"):
                pending.append(f"{operation['op']} {value.get('node_id', value.get('edge_id', ''))} 缺少证据引用。")
    return list(dict.fromkeys(failed)), list(dict.fromkeys(pending))


def _prerequisite_cycles(graph, failed: list[str], pending: list[str]):
    nodes = {node["node_id"] for node in graph["nodes"]}
    groups: dict[str, list[Mapping[str, Any]]] = {}
    ungrouped: list[Mapping[str, Any]] = []
    for edge in graph["edges"]:
        if edge["relation"] != "prerequisite":
            continue
        group = edge.get("prerequisite_group")
        if group is None:
            if edge["requirement"] == "required":
                ungrouped.append(edge)
            continue
        group_id = group.get("group_id")
        groups.setdefault(group_id, []).append(edge)

    all_groups: list[list[Mapping[str, Any]]] = []
    any_groups: list[list[Mapping[str, Any]]] = []
    for group_id, edges in groups.items():
        targets = {edge["target_id"] for edge in edges}
        rules = {edge["prerequisite_group"].get("rule") for edge in edges}
        sources = {edge["source_id"] for edge in edges}
        if len(edges) < 2 or len(targets) != 1 or len(rules) != 1 or len(sources) != len(edges):
            failed.append(f"先修组 {group_id} 必须有至少两个不同前项、同一目标和一致规则。")
            continue
        if any(edge["requirement"] != "required" for edge in edges):
            failed.append(f"先修组 {group_id} 的成员必须标为 required，由组规则表达 all/any。")
        rule = next(iter(rules))
        if rule == "all":
            all_groups.append(edges)
        elif rule == "any":
            any_groups.append(edges)
        else:
            failed.append(f"先修组 {group_id} 规则无效。")

    mandatory_edges = [*ungrouped, *(edge for group in all_groups for edge in group)]
    if _has_cycle(nodes, mandatory_edges):
        failed.append("必要先修依赖形成循环。")
        return

    if not any_groups:
        return
    combinations = 1
    for group in any_groups:
        combinations *= len(group)
    if combinations > MAX_ANY_GROUP_COMBINATIONS:
        pending.append("多个 any 先修组的组合过多，无法穷举确认必要循环，需人工/服务端复核。")
        return
    cyclic = 0
    for choices in product(*any_groups):
        if _has_cycle(nodes, [*mandatory_edges, *choices]):
            cyclic += 1
    if cyclic == combinations:
        failed.append("所有 any 先修替代组合都会形成必要循环。")
    elif cyclic:
        pending.append("any 先修组中存在循环替代组合；保留 pending，需删除或复核该分支。")


def _composition_cycles(graph, failed: list[str]):
    nodes = {node["node_id"] for node in graph["nodes"]}
    edges = [edge for edge in graph["edges"] if edge["relation"] == "composition"]
    if _has_cycle(nodes, edges):
        failed.append("composition 组成层级形成循环。")


def _has_cycle(nodes: set[str], edges: list[Mapping[str, Any]]) -> bool:
    adjacency = {node: [] for node in nodes}
    for edge in edges:
        adjacency.setdefault(edge["source_id"], []).append(edge["target_id"])
    visiting: set[str] = set()
    done: set[str] = set()

    for start in nodes:
        if start in done:
            continue
        visiting.add(start)
        stack = [(start, iter(adjacency.get(start, [])))]
        while stack:
            node, targets = stack[-1]
            target = next(targets, None)
            if target is None:
                stack.pop()
                visiting.remove(node)
                done.add(node)
            elif target in visiting:
                return True
            elif target not in done:
                visiting.add(target)
                stack.append((target, iter(adjacency.get(target, []))))
    return False


def _check_mappings(base, graph, candidate, goal, removed, failed, pending):
    before = {node["node_id"]: node for node in (base or {}).get("nodes", [])}
    after = {node["node_id"]: node for node in graph["nodes"]}
    mappings = candidate.get("node_mappings", [])
    seen_pairs: set[tuple[str, str, str]] = set()
    mapped_old: set[str] = set()
    goal_id = goal.get("goal_id")
    for mapping in mappings:
        pair = (mapping["old_goal_id"], mapping["old_node_id"], mapping["new_node_id"])
        if pair in seen_pairs:
            failed.append(f"重复旧新映射：{pair[1]} -> {pair[2]}。")
        seen_pairs.add(pair)
        if mapping["new_node_id"] not in after:
            failed.append(f"映射目标节点不存在：{mapping['new_node_id']}。")
        if mapping["transfer_policy"] != "no_automatic_transfer":
            failed.append("图修订不能自动迁移掌握状态。")
        if mapping["old_goal_id"] == goal_id:
            old = before.get(mapping["old_node_id"])
            if old is None:
                failed.append(f"映射源节点不存在：{mapping['old_node_id']}。")
                continue
            mapped_old.add(mapping["old_node_id"])
            new = after.get(mapping["new_node_id"])
            if new is not None:
                actual = classify_identity(old, new)
                if mapping["relation"] != actual:
                    failed.append(
                        f"映射 {old['node_id']} -> {new['node_id']} 声明 {mapping['relation']}，范围判断为 {actual}。"
                    )
        elif not any(version.get("goal_id") == mapping["old_goal_id"] for version in candidate.get("source_versions", [])):
            failed.append(f"跨目标映射缺少 source_versions：{mapping['old_goal_id']}。")
        else:
            pending.append(f"跨目标旧节点 {mapping['old_node_id']} 未随 context 提供，映射语义待复核。")

    for old_id in removed:
        if old_id in mapped_old:
            continue
        old = before.get(old_id)
        if old is None:
            continue
        for new_id, new in after.items():
            if new_id == old_id:
                continue
            identity = classify_identity(old, new)
            if identity in ("equivalent", "refines"):
                failed.append(f"删除节点 {old_id} 后存在 {identity} 新节点 {new_id}，必须提供 NodeMapping。")

    expected_orphans = sorted(old_id for old_id in removed if old_id not in mapped_old)
    if sorted(candidate.get("orphaned_node_ids", [])) != expected_orphans:
        failed.append("orphaned_node_ids 必须精确列出未映射的已删除节点。")


def _infer_safe_mappings(base, operations, supplied, goal_id):
    if not base:
        return []
    removed = {op.get("node_id") for op in operations if isinstance(op, Mapping) and op.get("op") == "remove_node"}
    new_nodes = [
        op["value"] for op in operations
        if isinstance(op, Mapping) and op.get("op") in ("add_node", "update_node") and isinstance(op.get("value"), Mapping)
    ]
    supplied_sources = {
        (item.get("old_goal_id"), item.get("old_node_id"))
        for item in supplied if isinstance(item, Mapping)
    }
    mappings = []
    for old_id in sorted(item for item in removed if isinstance(item, str)):
        if (goal_id, old_id) in supplied_sources:
            continue
        old = next((node for node in base.get("nodes", []) if node["node_id"] == old_id), None)
        if old is None:
            continue
        matches = []
        for new in new_nodes:
            if new.get("node_id") == old_id:
                continue
            relation = classify_identity(old, new)
            if relation in ("equivalent", "refines"):
                matches.append((new, relation))
        equivalent = [item for item in matches if item[1] == "equivalent"]
        selected = equivalent[:1] if len(equivalent) == 1 else [item for item in matches if item[1] == "refines"]
        for new, relation in selected:
            mappings.append({
                "old_goal_id": goal_id,
                "old_node_id": old_id,
                "new_node_id": new["node_id"],
                "relation": relation,
                "transfer_policy": "no_automatic_transfer",
            })
    return mappings


def _ranking_score(candidate, context, goal, base):
    """Explainable proxy score; all hard legality checks ran before this call."""
    spec = goal.get("spec", {})
    boundary = spec.get("boundary", {}) if isinstance(spec, Mapping) else {}
    target_phrases = [spec.get("title", ""), *boundary.get("included_topics", [])]
    target_phrases = [_normalize(value) for value in target_phrases if isinstance(value, str) and value.strip()]
    touched_text = " ".join(
        _normalize(operation.get("value", {}).get("title", ""))
        + " "
        + _normalize(operation.get("value", {}).get("description", ""))
        for operation in candidate["operations"] if operation.get("op") in ("add_node", "update_node")
    )
    covered = sum(1 for phrase in target_phrases if phrase and phrase in touched_text)
    coverage = covered / max(1, len(target_phrases))
    unverified = sum(
        1 for operation in candidate["operations"]
        if operation.get("op") in ("add_node", "update_node", "add_edge")
        and not operation.get("value", {}).get("evidence_refs")
    )
    if candidate.get("content_status") != "sourced":
        unverified += 1
    focus = context.get("focus_node_id") or context.get("node_id")
    unrelated = 0
    if focus and base:
        neighbors = {focus}
        for edge in base.get("edges", []):
            if edge["source_id"] == focus:
                neighbors.add(edge["target_id"])
            if edge["target_id"] == focus:
                neighbors.add(edge["source_id"])
        proposed_neighbors = set(neighbors)
        for operation in candidate["operations"]:
            if operation.get("op") != "add_edge":
                continue
            edge_value = operation.get("value", {})
            if edge_value.get("source_id") in neighbors:
                proposed_neighbors.add(edge_value.get("target_id"))
            if edge_value.get("target_id") in neighbors:
                proposed_neighbors.add(edge_value.get("source_id"))
        unrelated = sum(
            1 for operation in candidate["operations"]
            if operation.get("op") in ("add_node", "remove_node", "update_node")
            and operation.get("node_id", operation.get("value", {}).get("node_id")) not in proposed_neighbors
        )
    weights = RANKING_CONFIG["ranking_weights"]
    return (
        float(weights["target_coverage"]) * coverage
        + float(weights["unverified_operation"]) * unverified
        + float(weights["unrelated_change"]) * unrelated
    )


def _scope_overlap(left: Mapping[str, Any], right: Mapping[str, Any]) -> float:
    a = _scope_terms(left)
    b = _scope_terms(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _context_compatible(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    if left.get("depth") not in (right.get("depth"), "unspecified") and right.get("depth") != "unspecified":
        return False
    left_versions = _version_markers({}, left)
    right_versions = _version_markers({}, right)
    return not (left_versions and right_versions and left_versions != right_versions)


def _canonical_label(value: Any) -> str:
    label = _normalize(value)
    return _ALIASES.get(label, label)


def _canonical_coverage(values: Any) -> frozenset[str]:
    if not isinstance(values, list):
        return frozenset()
    return frozenset(_canonical_label(value) for value in values if isinstance(value, str) and value.strip())


def _normalize(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(re.findall(r"[\w.]+", value.casefold(), flags=re.UNICODE))


def _scope_terms(scope: Mapping[str, Any]) -> set[str]:
    values = [*scope.get("coverage", [])] if isinstance(scope.get("coverage"), list) else []
    values.append(scope.get("context", ""))
    terms: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        normalized = _normalize(value)
        if normalized:
            terms.update(normalized.split())
            terms.add(normalized)
    return terms


def _version_markers(node: Mapping[str, Any], scope: Mapping[str, Any]) -> frozenset[str]:
    text = " ".join(
        [str(node.get("title", "")), str(node.get("description", "")), str(scope.get("context", ""))]
        + [str(item) for item in scope.get("coverage", []) if isinstance(item, str)]
    )
    return frozenset(match.casefold().replace("version ", "").lstrip("v") for match in _VERSION_PATTERN.findall(text))


def _node_text(node: Mapping[str, Any]) -> str:
    scope = node.get("scope", {})
    values = [node.get("title", ""), node.get("description", "")]
    if isinstance(scope, Mapping):
        values.extend(scope.get("coverage", []))
        values.append(scope.get("context", ""))
    return _normalize(" ".join(str(value) for value in values if isinstance(value, str)))


def _report(structural: str, semantic: str, issues: list[str]) -> dict[str, Any]:
    return {
        "structural": structural,
        "semantic": semantic,
        "issues": list(dict.fromkeys(str(issue)[:500] for issue in issues if str(issue).strip()))[:1000],
    }


def _append_reason(reason: str, note: str) -> str:
    return (reason + " " + note)[:2000]


def _load_ranking_config(default: dict[str, Any]) -> dict[str, Any]:
    path = Path(__file__).resolve().parents[4] / "algorithms" / "configs" / "graph-revision-baseline.json"
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return deepcopy(default)
    if (
        not isinstance(loaded, dict)
        or not isinstance(loaded.get("ranking_weights"), dict)
        or not isinstance(loaded.get("config_version"), str)
        or not isinstance(loaded.get("method_version"), str)
        or not isinstance(loaded.get("maximum_any_group_combinations"), int)
        or loaded["maximum_any_group_combinations"] < 1
        or any(
            not isinstance(loaded["ranking_weights"].get(name), (int, float))
            or isinstance(loaded["ranking_weights"].get(name), bool)
            for name in ("target_coverage", "unverified_operation", "unrelated_change")
        )
    ):
        return deepcopy(default)
    return loaded


@lru_cache(maxsize=1)
def _shared_contracts():
    path = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "api" / "validation.py"
    spec = importlib.util.spec_from_file_location("skillsmap_graph_evolution_contract_validation", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("shared contract validator is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def review_candidate(
    candidate: Mapping[str, Any],
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    reviewer: Any,
    trusted_reviewer: Mapping[str, Any] | None,
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Review the already-generated candidate and return a separate report."""
    from skillsmap_algorithms.graph_evolution.review import review_candidate as _review

    return _review(
        candidate,
        goal=goal,
        base_graph=base_graph,
        materials=materials,
        reviewer=reviewer,
        trusted_reviewer=trusted_reviewer,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )


def generate_and_review_candidate(
    candidate_factory: Any,
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    reviewer: Any,
    trusted_reviewer: Mapping[str, Any] | None,
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Call one generation/revision function once, then review that candidate."""
    from skillsmap_algorithms.graph_evolution.review import generate_and_review_candidate as _run

    return _run(
        candidate_factory,
        goal=goal,
        base_graph=base_graph,
        materials=materials,
        reviewer=reviewer,
        trusted_reviewer=trusted_reviewer,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )


def export_review_package(
    candidate: Mapping[str, Any],
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Export one exact candidate and its reviewable claims/material bodies."""
    from skillsmap_algorithms.graph_evolution.review import export_review_package as _export

    return _export(
        candidate,
        goal=goal,
        base_graph=base_graph,
        materials=materials,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )


def submit_review_decisions(
    review_package: Mapping[str, Any],
    decisions: Any,
    *,
    candidate: Mapping[str, Any],
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    server_trusted_reviewer: Mapping[str, Any] | None,
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Validate browser-supplied decisions against server-owned snapshots.

    ``server_trusted_reviewer`` and ``attestation_key`` are server-only
    dependencies; callers must resolve them outside the request body.
    """
    from skillsmap_algorithms.graph_evolution.review import submit_review_decisions as _submit

    return _submit(
        review_package,
        decisions,
        candidate=candidate,
        goal=goal,
        base_graph=base_graph,
        materials=materials,
        server_trusted_reviewer=server_trusted_reviewer,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )


def validate_review_binding(
    review_result: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    trusted_reviewer: Mapping[str, Any] | None,
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None,
) -> dict[str, Any]:
    """Verify exact candidate/version/material hashes, server identity and HMAC."""
    from skillsmap_algorithms.graph_evolution.review import validate_review_binding as _validate

    return _validate(
        review_result,
        candidate,
        goal=goal,
        base_graph=base_graph,
        materials=materials,
        trusted_reviewer=trusted_reviewer,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )


RANKING_CONFIG = _load_ranking_config(_DEFAULT_RANKING_CONFIG)
MAX_ANY_GROUP_COMBINATIONS = int(RANKING_CONFIG.get("maximum_any_group_combinations", 4096))
METHOD_VERSION = (
    RANKING_CONFIG["method_version"]
    + "+"
    + RANKING_CONFIG["config_version"]
    + "+"
    + hashlib.sha256(
        json.dumps(RANKING_CONFIG, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
)
