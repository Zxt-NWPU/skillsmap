"""Post-generation, candidate-bound independent graph review.

This module deliberately has no model/search client. A server injects an
authorized reviewer and trusted identity after it has generated one candidate.
The returned report is separate from PatchCandidate and is HMAC-bound to the
exact candidate, goal/base snapshots, and readable source-material snapshot.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import hmac
import json
import re
from typing import Any, Callable, Mapping, Protocol


METHOD_VERSION = "graph-independent-review-v1.1.0"
REPORT_SCHEMA_VERSION = "skillsmap.graph-review.v1"
REVIEW_PACKAGE_SCHEMA_VERSION = "skillsmap.graph-review-package.v1"
_SOURCE_FIELDS = (
    "source_id", "url", "title", "verification_status", "checked_at"
)
_TRUSTED_REVIEWER_KINDS = {"human", "independent_model"}
_REVIEWER_KINDS = _TRUSTED_REVIEWER_KINDS | {"simulated", "rule"}


class CandidateReviewer(Protocol):
    """Injected post-generation reviewer. It never supplies its own identity."""

    method_version: str

    def review(self, request: Mapping[str, Any]) -> Mapping[str, Any] | str: ...


def generate_and_review_candidate(
    candidate_factory: Callable[[], Mapping[str, Any]],
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    reviewer: CandidateReviewer | Callable[[Mapping[str, Any]], Any] | None,
    trusted_reviewer: Mapping[str, Any] | None,
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Generate exactly once, then structurally check and review that object.

    The callback is intentionally called once. A returned review never applies
    to a replacement candidate; callers should persist this pair together.
    """
    if not callable(candidate_factory):
        raise TypeError("candidate_factory must be callable")
    candidate = candidate_factory()
    if not isinstance(candidate, Mapping):
        raise TypeError("candidate_factory must return a PatchCandidate mapping")
    candidate_snapshot = deepcopy(dict(candidate))
    report = review_candidate(
        candidate_snapshot,
        goal=goal,
        base_graph=base_graph,
        materials=materials,
        reviewer=reviewer,
        trusted_reviewer=trusted_reviewer,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )
    return {"candidate": candidate_snapshot, "review": report}


def export_review_package(
    candidate: Mapping[str, Any],
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Create a signed, read-only package for an authorized human to review.

    The package is a presentation of the existing candidate-bound claims, not
    a new review authority. It contains the exact supplied material bodies so
    a reviewer can cite content, and an unsigned decision template with no
    default approval. A caller must keep the candidate and this package paired.
    """
    from skillsmap_algorithms.graph_evolution.api import validate_revision

    candidate_copy = deepcopy(dict(candidate)) if isinstance(candidate, Mapping) else {}
    goal_copy = deepcopy(dict(goal)) if isinstance(goal, Mapping) else {}
    base_copy = deepcopy(dict(base_graph)) if isinstance(base_graph, Mapping) else None
    source_snapshot, source_problem = _snapshot_materials(materials)
    binding = _make_binding(
        candidate_copy, goal_copy, base_copy, source_snapshot, generation_identity
    )
    structural = validate_revision(base_copy, candidate_copy, goal_copy)
    claims, claim_problem = _collect_claims(candidate_copy, goal_copy, base_copy)
    source_problem = source_problem or _candidate_source_problem(
        candidate_copy, base_copy, source_snapshot, claims
    )
    issues: list[str] = []
    if structural.get("structural") != "passed":
        issues.append("候选未通过结构、契约或版本校验。")
    if structural.get("semantic") == "failed":
        issues.append("候选违反目标或图语义硬约束。")
    if source_problem:
        issues.append(source_problem)
    if claim_problem:
        issues.append(claim_problem)
    if not binding.get("candidate_fingerprint") or not binding.get("source_snapshot_fingerprint"):
        issues.append("候选或来源快照无法规范化。")
    if not _key_bytes(attestation_key):
        issues.append("缺少服务器复核签名密钥，不能签发可提交的待审包。")

    package = {
        "schema_version": REVIEW_PACKAGE_SCHEMA_VERSION,
        "status": "blocked" if issues else "ready",
        "reason": "; ".join(dict.fromkeys(issues)) if issues else "待授权人工逐项核对。",
        "binding": binding,
        "candidate": candidate_copy,
        "goal": _safe_goal(goal_copy),
        "base_graph": _safe_graph(base_copy),
        "claims": deepcopy(claims),
        "materials": [
            {"source_ref": deepcopy(item["source_ref"]), "text": item["text"]}
            for item in source_snapshot
        ],
        "decision_template": [
            {"claim_id": claim["claim_id"], "decision": None, "reason": "", "citations": []}
            for claim in claims
        ],
        "instructions": {
            "allowed_decisions": ["supported", "contradicted", "insufficient"],
            "citation_rule": "supported/contradicted 必须引用候选声明关联的实际正文区间；标题、URL、可访问状态不能代替正文证据。",
            "source_offsets": "0-based Python Unicode character offsets into the exact materials[].text body.",
            "identity_rule": "reviewer identity and signing key are supplied by the server when decisions are submitted; do not add reviewer identity or status fields.",
            "claim_rule": "Every listed claim is reviewed separately. Omitted claims remain pending.",
        },
        "integrity": {"algorithm": "none", "signature": None},
    }
    try:
        return _seal(package, attestation_key)
    except (TypeError, ValueError):
        # A malformed in-memory value must not make an unsigned, partially
        # serializable package look usable. Return only a safe blocked shell.
        fallback = {
            "schema_version": REVIEW_PACKAGE_SCHEMA_VERSION,
            "status": "blocked",
            "reason": "待审包包含无法规范化的候选或来源数据。",
            "binding": None,
            "claims": [],
            "materials": [],
            "decision_template": [],
            "integrity": {"algorithm": "none", "signature": None},
        }
        return _seal(fallback, attestation_key)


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
    """Submit human decisions against the server's current exact snapshots.

    The caller must supply current server-owned candidate/goal/graph/materials
    and server-resolved reviewer identity. The browser only supplies decisions;
    it cannot supply a publication status, identity, or signing key.
    """
    if not isinstance(review_package, Mapping):
        raise ValueError("review_package must be an object")
    if not _verify_signature(review_package, attestation_key):
        raise ValueError("待审包缺少有效服务器签名或内容已被篡改。")
    if (
        review_package.get("schema_version") != REVIEW_PACKAGE_SCHEMA_VERSION
        or review_package.get("status") != "ready"
    ):
        raise ValueError("待审包版本无效或当前不可提交。")

    candidate_copy = deepcopy(dict(candidate)) if isinstance(candidate, Mapping) else {}
    goal_copy = deepcopy(dict(goal)) if isinstance(goal, Mapping) else {}
    base_copy = deepcopy(dict(base_graph)) if isinstance(base_graph, Mapping) else None
    source_snapshot, source_problem = _snapshot_materials(materials)
    expected_binding = _make_binding(
        candidate_copy, goal_copy, base_copy, source_snapshot, generation_identity
    )
    claims, claim_problem = _collect_claims(candidate_copy, goal_copy, base_copy)
    expected_materials = [
        {"source_ref": deepcopy(item["source_ref"]), "text": item["text"]}
        for item in source_snapshot
    ]
    if source_problem or claim_problem:
        raise ValueError(source_problem or claim_problem)
    if (
        review_package.get("binding") != expected_binding
        or review_package.get("candidate") != candidate_copy
        or review_package.get("goal") != _safe_goal(goal_copy)
        or review_package.get("base_graph") != _safe_graph(base_copy)
        or review_package.get("claims") != claims
        or review_package.get("materials") != expected_materials
    ):
        raise ValueError("待审包与服务器当前候选、目标、图或来源正文不一致，必须重新导出。")

    class _HumanDecisionSubmission:
        method_version = "human-decision-submission-v1"

        def review(self, request):
            if (
                request.get("candidate_fingerprint") != expected_binding.get("candidate_fingerprint")
                or request.get("claims") != claims
                or request.get("materials") != expected_materials
            ):
                raise ValueError("复核请求与签名待审包内容不一致。")
            return deepcopy(decisions)

    report = review_candidate(
        candidate_copy,
        goal=goal_copy,
        base_graph=base_copy,
        materials=materials,
        reviewer=_HumanDecisionSubmission(),
        trusted_reviewer=server_trusted_reviewer,
        generation_identity=generation_identity,
        attestation_key=attestation_key,
    )
    return {"candidate": candidate_copy, "review": report}


def review_candidate(
    candidate: Mapping[str, Any],
    *,
    goal: Mapping[str, Any],
    base_graph: Mapping[str, Any] | None,
    materials: list[Mapping[str, Any]],
    reviewer: CandidateReviewer | Callable[[Mapping[str, Any]], Any] | None,
    trusted_reviewer: Mapping[str, Any] | None,
    generation_identity: Mapping[str, Any] | None = None,
    attestation_key: bytes | str | None = None,
) -> dict[str, Any]:
    """Review the supplied candidate without mutating it or rerunning generation.

    Reviewer output is only a set of per-claim decisions and source locators.
    Reviewer names, ``passed`` fields, and generator ``claim_checks`` are not
    accepted as identity or proof. The trusted identity and signing key must be
    supplied by the server, never copied from a browser or candidate.
    """
    from skillsmap_algorithms.graph_evolution.api import validate_revision

    candidate_copy = deepcopy(dict(candidate)) if isinstance(candidate, Mapping) else {}
    goal_copy = deepcopy(dict(goal)) if isinstance(goal, Mapping) else {}
    base_copy = deepcopy(dict(base_graph)) if isinstance(base_graph, Mapping) else None
    source_snapshot, source_problem = _snapshot_materials(materials)
    binding = _make_binding(
        candidate_copy, goal_copy, base_copy, source_snapshot, generation_identity
    )
    reviewer_identity = _trusted_identity(trusted_reviewer)
    review_method_version = (
        reviewer_identity.get("method_version", "server-identity-unavailable")
        if reviewer_identity else "server-identity-unavailable"
    )
    structural = validate_revision(base_copy, candidate_copy, goal_copy)

    report = _report_shell(
        binding=binding,
        reviewer_identity=reviewer_identity,
        method_version=review_method_version,
    )
    if structural.get("structural") != "passed":
        report["status"] = "failed"
        report["reason"] = "候选未通过结构、契约或版本校验，未调用复核器。"
        report["checks"] = [{
            "claim_id": "candidate:structure",
            "claim_type": "structural_validation",
            "status": "failed",
            "reason": "; ".join(structural.get("issues", []))[:1000]
                or "结构校验失败。",
            "evidence": [],
        }]
        return _seal(report, attestation_key)
    if structural.get("semantic") == "failed":
        report["status"] = "failed"
        report["reason"] = "候选违反目标或图语义硬约束，未调用复核器。"
        report["checks"] = [{
            "claim_id": "candidate:semantics",
            "claim_type": "semantic_validation",
            "status": "failed",
            "reason": "; ".join(structural.get("issues", []))[:1000]
                or "语义硬约束失败。",
            "evidence": [],
        }]
        return _seal(report, attestation_key)

    claims, claim_problem = _collect_claims(candidate_copy, goal_copy, base_copy)
    report["checks"] = [_pending_check(claim, claim_problem or "等待独立复核。") for claim in claims]
    if not binding.get("candidate_fingerprint") or not binding.get("source_snapshot_fingerprint"):
        report["reason"] = "候选或来源快照无法规范化，保留 pending。"
        return _seal(report, attestation_key)
    if source_problem:
        report["reason"] = source_problem
        return _seal(report, attestation_key)
    if claim_problem:
        report["reason"] = claim_problem
        return _seal(report, attestation_key)
    identity_problem = _identity_problem(reviewer_identity, generation_identity, reviewer)
    is_simulated_identity = reviewer_identity is not None and reviewer_identity.get("kind") in {"simulated", "rule"}
    if identity_problem and not is_simulated_identity:
        report["reason"] = identity_problem
        return _seal(report, attestation_key)
    if not _key_bytes(attestation_key):
        report["reason"] = "缺少服务器复核签名密钥；结果只能预览，不能作为发布授权。"
        return _seal(report, attestation_key)

    # A source ref alone (including a title or URL) is not evidence. Every
    # changed domain claim needs a body locator from one of its explicit refs.
    source_ref_problem = _candidate_source_problem(candidate_copy, base_copy, source_snapshot, claims)
    if source_ref_problem:
        report["reason"] = source_ref_problem
        return _seal(report, attestation_key)

    reviewer_request = {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "candidate_fingerprint": binding["candidate_fingerprint"],
        "goal": _safe_goal(goal_copy),
        "base_graph": _safe_graph(base_copy),
        "candidate": deepcopy(candidate_copy),
        "claims": deepcopy(claims),
        "materials": [
            {"source_ref": deepcopy(item["source_ref"]), "text": item["text"]}
            for item in source_snapshot
        ],
        "instruction": (
            "逐条核对完整节点标题/范围/深度、关系语义、必需或可选、"
            "all/any 组与目标边界。candidate_relation_completeness 还要检查"
            "受影响邻域是否漏掉必要先修、加入过度先修、错误表达替代关系或重新纳入排除内容。"
            "先修须由正文支持其必要性；概念共现、推荐顺序或有用性不能证明先修。"
            "每条支持或反证必须定位到材料正文；来源标题或 URL 不足以证明节点范围或关系。"
            "资料不足时选择 insufficient。"
        ),
    }
    try:
        raw = _call_reviewer(reviewer, reviewer_request)
        decisions = _parse_decisions(raw, claims, source_snapshot)
    except TimeoutError:
        report["reason"] = "独立复核超时；候选保留，状态为 pending。"
        return _seal(report, attestation_key)
    except Exception as error:
        report["reason"] = f"复核输出不可用（{type(error).__name__}）；候选保留，状态为 pending。"
        return _seal(report, attestation_key)

    report["checks"] = _checks_from_decisions(claims, decisions, source_snapshot)
    _enforce_separate_scope_evidence(report["checks"])
    if is_simulated_identity:
        for check in report["checks"]:
            if check["status"] == "passed":
                check["status"] = "pending"
                check["reason"] = ("模拟复核不能确认为独立通过。 " + check["reason"])[:1000]

    # The pre-review validator marks source_missing and missing evidence refs as
    # pending. These are discharged only by the separately bound per-claim
    # decisions above. Other semantic uncertainties (for example cyclic any
    # alternatives) remain pending and cannot be overridden by the reviewer.
    unrelated_pending = [
        issue for issue in structural.get("issues", [])
        if "内容尚未由可追溯来源完成语义支持核验" not in issue
        and "缺少证据引用" not in issue
    ] if structural.get("semantic") == "pending" else []
    report["checks"].extend(
        _pending_check({"claim_id": "candidate:semantic_pending", "claim_type": "semantic_constraint"}, issue)
        for issue in unrelated_pending
    )
    statuses = [item["status"] for item in report["checks"]]
    if "failed" in statuses:
        report["status"] = "failed"
        report["reason"] = "至少一项候选声明被明确反证或违反硬约束。"
    elif not statuses or any(status != "passed" for status in statuses):
        report["status"] = "pending"
        report["reason"] = identity_problem or "存在资料不足或未完成的逐条复核，候选仅可预览。"
    else:
        report["status"] = "passed"
        report["reason"] = "绑定候选的全部声明均有独立复核及可定位证据。"
    return _seal(report, attestation_key)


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
    """Validate the signature and exact candidate/version/material binding."""
    issues: list[str] = []
    if not isinstance(review_result, Mapping):
        return {"status": "failed", "issues": ["review_result 必须是对象。"], "binding_valid": False, "authorized_for_publication": False}
    source_snapshot, source_problem = _snapshot_materials(materials)
    expected = _make_binding(
        deepcopy(dict(candidate)) if isinstance(candidate, Mapping) else {},
        deepcopy(dict(goal)) if isinstance(goal, Mapping) else {},
        deepcopy(dict(base_graph)) if isinstance(base_graph, Mapping) else None,
        source_snapshot,
        generation_identity,
    )
    if source_problem:
        issues.append(source_problem)
    if review_result.get("schema_version") != REPORT_SCHEMA_VERSION:
        issues.append("复核结果版本无效。")
    if review_result.get("binding") != expected:
        issues.append("候选内容、目标/图版本或来源材料快照已变化；旧复核不能授权当前候选。")
    identity = _trusted_identity(trusted_reviewer)
    if review_result.get("reviewer") != identity:
        issues.append("复核身份与服务器当前授权身份不一致。")
    if review_result.get("method", {}).get("version") != METHOD_VERSION:
        issues.append("复核规则版本不匹配。")
    integrity = review_result.get("integrity")
    key = _key_bytes(attestation_key)
    if not key or not isinstance(integrity, Mapping) or integrity.get("algorithm") != "HMAC-SHA256":
        issues.append("缺少有效的服务器复核签名。")
    else:
        unsigned = {key_name: deepcopy(value) for key_name, value in review_result.items() if key_name != "integrity"}
        expected_signature = hmac.new(key, _canonical_json(unsigned).encode("utf-8"), hashlib.sha256).hexdigest()
        supplied_signature = integrity.get("signature")
        if (not isinstance(supplied_signature, str)
                or not re.fullmatch(r"[a-f0-9]{64}", supplied_signature)
                or not hmac.compare_digest(expected_signature, supplied_signature)):
            issues.append("复核结果签名无效；浏览器自报状态不能授权候选。")
    if review_result.get("status") not in {"passed", "failed", "pending"}:
        issues.append("复核状态无效。")
    if review_result.get("status") == "passed":
        if identity is None or identity.get("kind") not in _TRUSTED_REVIEWER_KINDS:
            issues.append("复核身份不是服务器授权的独立身份。")
        if _identity_problem(identity, generation_identity, None):
            issues.append("复核身份与生成者不独立，或独立身份材料不完整。")
        if not isinstance(review_result.get("checks"), list) or not review_result["checks"]:
            issues.append("通过结果缺少逐条复核记录。")
        elif any(not isinstance(item, Mapping) or item.get("status") != "passed" for item in review_result["checks"]):
            issues.append("通过结果含有未通过或待复核的声明。")
    return {
        "status": "failed" if issues else review_result.get("status", "pending"),
        "issues": list(dict.fromkeys(issues)),
        "binding_valid": not issues,
        "authorized_for_publication": not issues and review_result.get("status") == "passed",
    }


def _report_shell(*, binding, reviewer_identity, method_version):
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "status": "pending",
        "reason": "",
        "binding": binding,
        "checks": [],
        "method": {"name": "candidate-bound-independent-review", "version": METHOD_VERSION,
                   "reviewer_method_version": method_version},
        "reviewer": reviewer_identity,
        "integrity": {"algorithm": "none", "signature": None},
    }


def _seal(report: dict[str, Any], key_value: bytes | str | None) -> dict[str, Any]:
    key = _key_bytes(key_value)
    if key is None:
        report["integrity"] = {"algorithm": "none", "signature": None}
        if report.get("status") == "passed":
            report["status"] = "pending"
            report["reason"] = "缺少服务器签名密钥，不能将复核结果用于授权。"
        return report
    unsigned = {name: deepcopy(value) for name, value in report.items() if name != "integrity"}
    signature = hmac.new(key, _canonical_json(unsigned).encode("utf-8"), hashlib.sha256).hexdigest()
    report["integrity"] = {"algorithm": "HMAC-SHA256", "signature": signature}
    return report


def _verify_signature(payload: Mapping[str, Any], key_value: bytes | str | None) -> bool:
    key = _key_bytes(key_value)
    integrity = payload.get("integrity")
    if key is None or not isinstance(integrity, Mapping) or integrity.get("algorithm") != "HMAC-SHA256":
        return False
    supplied = integrity.get("signature")
    if not isinstance(supplied, str) or not re.fullmatch(r"[a-f0-9]{64}", supplied):
        return False
    try:
        unsigned = {name: deepcopy(value) for name, value in payload.items() if name != "integrity"}
        expected = hmac.new(key, _canonical_json(unsigned).encode("utf-8"), hashlib.sha256).hexdigest()
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(expected, supplied)


def _make_binding(candidate, goal, base_graph, source_snapshot, generation_identity=None):
    goal_id = goal.get("goal_id")
    goal_version = goal.get("goal_version", goal.get("base_goal_version"))
    base_graph_version = (base_graph or {}).get("graph_version", 0)
    goal_payload = _safe_goal(goal)
    return {
        "candidate_fingerprint": _fingerprint(candidate),
        "goal_id": goal_id,
        "goal_version": goal_version,
        "goal_fingerprint": _fingerprint(goal_payload),
        "generation_identity": _safe_generation_identity(generation_identity),
        "base_graph_version": base_graph_version,
        "base_graph_fingerprint": _fingerprint(base_graph) if base_graph is not None else _fingerprint(None),
        "source_snapshot_fingerprint": _fingerprint(source_snapshot),
        "source_materials": [
            {"source_id": item["source_ref"]["source_id"],
             "fingerprint": _fingerprint({"source_ref": item["source_ref"], "text": item["text"]})}
            for item in source_snapshot
        ],
    }


def _snapshot_materials(materials):
    if not isinstance(materials, list):
        return [], "来源材料快照无效，保留 pending。"
    result = []
    by_id = {}
    try:
        validator = _contract_validator()
    except Exception:
        return [], "共享 SourceRef 校验器不可用，保留 pending。"
    for index, item in enumerate(materials):
        if not isinstance(item, Mapping):
            return [], f"materials[{index}] 不是对象，保留 pending。"
        source = item.get("source_ref", item.get("source"))
        text = item.get("text", item.get("content"))
        if not isinstance(source, Mapping):
            return [], f"materials[{index}] 缺少 SourceRef，保留 pending。"
        if _is_private_material(item, source):
            return [], f"materials[{index}] 标记为私有资料，未发送给复核器，保留 pending。"
        clean_source = {field: deepcopy(source[field]) for field in _SOURCE_FIELDS if field in source}
        try:
            validator.validate(clean_source, "SourceRef")
        except Exception:
            return [], f"materials[{index}] SourceRef 无效，保留 pending。"
        if not isinstance(text, str) or not text.strip():
            return [], f"来源 {clean_source.get('source_id')} 正文不可读或为空，保留 pending。"
        if item.get("read_status") in {"unreadable", "summary_only", "summary", "abstract_only", "failed"}:
            return [], f"来源 {clean_source['source_id']} 标记为摘要不足或不可读，保留 pending。"
        source_id = clean_source["source_id"]
        normalized = {"source_ref": clean_source, "text": text}
        if source_id in by_id:
            if by_id[source_id] != normalized:
                return [], f"来源 {source_id} 存在正文或元数据冲突，保留 pending。"
            continue
        by_id[source_id] = normalized
        result.append(normalized)
    return result, None


def _collect_claims(candidate, goal, base_graph):
    claims: list[dict[str, Any]] = []
    spec = goal.get("spec") if isinstance(goal.get("spec"), Mapping) else goal
    boundary = spec.get("boundary") if isinstance(spec.get("boundary"), Mapping) else {}
    boundary_paths = ["spec.title", "spec.domain", "spec.purpose", "spec.current_level"]
    boundary_paths.extend((
        "spec.boundary.target_depth", "spec.boundary.notes",
        *(f"spec.boundary.included_topics[{i}]" for i, _ in enumerate(boundary.get("included_topics", []))),
        *(f"spec.boundary.excluded_topics[{i}]" for i, _ in enumerate(boundary.get("excluded_topics", []))),
    ))
    claims.append({
        "claim_id": "goal:boundary",
        "claim_type": "goal_boundary",
        "content": {key: deepcopy(spec.get(key)) for key in ("title", "domain", "purpose", "current_level", "boundary")},
        "source_refs": [],
        "goal_paths": boundary_paths,
    })
    base_nodes = {item.get("node_id"): item for item in (base_graph or {}).get("nodes", []) if isinstance(item, Mapping)}
    base_edges = {item.get("edge_id"): item for item in (base_graph or {}).get("edges", []) if isinstance(item, Mapping)}
    operations = candidate.get("operations", [])
    if not isinstance(operations, list):
        return claims, "候选 operations 无效。"
    for operation in operations:
        if not isinstance(operation, Mapping):
            return claims, "候选操作格式无效。"
        op = operation.get("op")
        value = operation.get("value")
        if op in {"add_node", "update_node"} and isinstance(value, Mapping):
            node_id = str(value.get("node_id", ""))
            refs = value.get("evidence_refs", [])
            refs = [item for item in refs if isinstance(item, str)] if isinstance(refs, list) else []
            if value.get("kind") == "goal":
                claims.append({
                    "claim_id": f"node:{node_id}:goal_alignment", "claim_type": "goal_node_alignment",
                    "content": deepcopy(dict(value)), "source_refs": [],
                    "goal_paths": boundary_paths,
                })
            else:
                claims.append({
                    "claim_id": f"node:{node_id}:title", "claim_type": "node_title",
                    "content": {"node_id": node_id, "title": value.get("title")},
                    "source_refs": refs, "goal_paths": [],
                })
                claims.append({
                    "claim_id": f"node:{node_id}:scope", "claim_type": "node_scope_and_depth",
                    "content": {key: deepcopy(value.get(key)) for key in ("title", "description", "kind", "scope")},
                    "source_refs": refs, "goal_paths": [],
                })
        elif op == "add_edge" and isinstance(value, Mapping):
            edge_id = str(value.get("edge_id", ""))
            refs = value.get("evidence_refs", [])
            refs = [item for item in refs if isinstance(item, str)] if isinstance(refs, list) else []
            claims.append({
                "claim_id": f"edge:{edge_id}", "claim_type": "graph_relation",
                "content": {key: deepcopy(value.get(key)) for key in (
                    "edge_id", "source_id", "target_id", "relation", "requirement", "prerequisite_group"
                )},
                "source_refs": refs, "goal_paths": [],
            })
        elif op == "remove_node":
            node_id = str(operation.get("node_id", ""))
            claims.append({
                "claim_id": f"remove_node:{node_id}", "claim_type": "node_removal_impact",
                "content": deepcopy(base_nodes.get(node_id, {"node_id": node_id})),
                "source_refs": [], "goal_paths": [], "base_paths": [f"nodes[{node_id}]"],
            })
        elif op == "remove_edge":
            edge_id = str(operation.get("edge_id", ""))
            claims.append({
                "claim_id": f"remove_edge:{edge_id}", "claim_type": "relation_removal_impact",
                "content": deepcopy(base_edges.get(edge_id, {"edge_id": edge_id})),
                "source_refs": [], "goal_paths": [], "base_paths": [f"edges[{edge_id}]"],
            })

    # The all/any rule is itself a graph claim, in addition to each edge claim.
    from skillsmap_algorithms.graph_evolution.api import _apply_candidate
    materialized, _removed = _apply_candidate(base_graph, candidate)
    groups: dict[str, list[Mapping[str, Any]]] = {}
    changed_edge_ids = {
        str(operation.get("value", {}).get("edge_id"))
        for operation in operations
        if isinstance(operation, Mapping) and operation.get("op") == "add_edge"
        and isinstance(operation.get("value"), Mapping)
    }
    for edge in materialized.get("edges", []):
        group = edge.get("prerequisite_group") if isinstance(edge, Mapping) else None
        if isinstance(group, Mapping) and group.get("group_id"):
            groups.setdefault(str(group["group_id"]), []).append(edge)
    for group_id, edges in groups.items():
        if not any(edge.get("edge_id") in changed_edge_ids for edge in edges):
            continue
        refs = sorted({ref for edge in edges for ref in edge.get("evidence_refs", []) if isinstance(ref, str)})
        claims.append({
            "claim_id": f"prerequisite_group:{group_id}", "claim_type": "all_any_prerequisite_group",
            "content": {"group_id": group_id,
                        "rule": edges[0].get("prerequisite_group", {}).get("rule"),
                        "edges": [deepcopy(dict(edge)) for edge in edges]},
            "source_refs": refs, "goal_paths": [],
        })
    # Reviewing only proposed edges cannot find a missing necessary
    # prerequisite. Add one aggregate, candidate-bound completeness claim so
    # the reviewer must inspect the affected neighborhood for omitted or
    # excessive prerequisite relations and target-boundary exclusions.
    changed_node_ids = sorted({
        str(operation.get("value", {}).get("node_id"))
        for operation in operations
        if isinstance(operation, Mapping)
        and operation.get("op") in {"add_node", "update_node"}
        and isinstance(operation.get("value"), Mapping)
        and operation["value"].get("kind") != "goal"
    })
    changed_edge_ids = sorted(changed_edge_ids)
    changed_refs = sorted({
        ref for claim in claims
        if claim["claim_type"] in {
            "node_title", "node_scope_and_depth", "graph_relation", "all_any_prerequisite_group"
        }
        for ref in claim.get("source_refs", [])
    })
    if changed_node_ids or changed_edge_ids:
        affected_ids = set(changed_node_ids)
        for edge in materialized.get("edges", []):
            if not isinstance(edge, Mapping):
                continue
            if edge.get("edge_id") in changed_edge_ids:
                affected_ids.update((edge.get("source_id"), edge.get("target_id")))
        affected_edges = [
            deepcopy(dict(edge)) for edge in materialized.get("edges", [])
            if isinstance(edge, Mapping)
            and (edge.get("source_id") in affected_ids or edge.get("target_id") in affected_ids)
        ]
        boundary = goal.get("spec", {}).get("boundary", {}) if isinstance(goal.get("spec"), Mapping) else {}
        claims.append({
            "claim_id": "candidate:relation_and_boundary_completeness",
            "claim_type": "candidate_relation_completeness",
            "content": {
                "changed_node_ids": changed_node_ids,
                "changed_edge_ids": changed_edge_ids,
                "affected_relations": affected_edges,
                "included_topics": deepcopy(boundary.get("included_topics", [])),
                "excluded_topics": deepcopy(boundary.get("excluded_topics", [])),
                "target_depth": deepcopy(boundary.get("target_depth")),
            },
            "source_refs": changed_refs,
            "goal_paths": [
                "spec.boundary.included_topics", "spec.boundary.excluded_topics", "spec.boundary.target_depth"
            ],
        })
    if not any(
        operation.get("op") in {"add_node", "update_node"}
        and isinstance(operation.get("value"), Mapping)
        and operation["value"].get("kind") != "goal"
        for operation in operations if isinstance(operation, Mapping)
    ) and not any(operation.get("op") == "add_edge" for operation in operations if isinstance(operation, Mapping)):
        return claims, "候选只有目标骨架，没有可复核的领域拆解；保留 pending。"
    return claims, None


def _candidate_source_problem(candidate, base_graph, source_snapshot, claims):
    materials_by_id = {item["source_ref"]["source_id"]: item for item in source_snapshot}
    source_refs = {item.get("source_id"): item for item in candidate.get("sources", []) if isinstance(item, Mapping)}
    source_refs.update({item.get("source_id"): item for item in (base_graph or {}).get("sources", []) if isinstance(item, Mapping)})
    for claim in claims:
        if claim["claim_type"] in {"goal_boundary", "goal_node_alignment", "node_removal_impact", "relation_removal_impact"}:
            continue
        refs = claim.get("source_refs", [])
        if not refs:
            return f"{claim['claim_id']} 没有候选 evidence_refs，不能由来源标题或 URL 补足。"
        for source_id in refs:
            if source_id not in materials_by_id:
                return f"{claim['claim_id']} 引用来源 {source_id} 未提供可读正文，保留 pending。"
            if source_id not in source_refs:
                return f"{claim['claim_id']} 的来源 {source_id} 不在候选/基础图 SourceRef 中，保留 pending。"
            if dict(source_refs[source_id]) != materials_by_id[source_id]["source_ref"]:
                return f"{claim['claim_id']} 的来源元数据与材料快照冲突，保留 pending。"
    return None


def _call_reviewer(reviewer, request):
    if reviewer is None:
        raise ValueError("未配置独立复核器")
    if hasattr(reviewer, "review"):
        return reviewer.review(deepcopy(request))
    if callable(reviewer):
        return reviewer(deepcopy(request))
    raise TypeError("reviewer must be callable or implement review(request)")


def _parse_decisions(raw, claims, source_snapshot):
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, Mapping) or set(raw) != {"decisions"}:
        raise ValueError("reviewer output must be a strict decisions object; status/reviewed_by are forbidden")
    decisions_raw = raw.get("decisions")
    if not isinstance(decisions_raw, list):
        raise ValueError("reviewer decisions must be a list")
    known = {claim["claim_id"]: claim for claim in claims}
    seen = set()
    decisions = {}
    material_map = {item["source_ref"]["source_id"]: item for item in source_snapshot}
    for index, decision in enumerate(decisions_raw):
        if not isinstance(decision, Mapping) or set(decision) != {"claim_id", "decision", "reason", "citations"}:
            raise ValueError(f"decision[{index}] contains invalid fields")
        claim_id = decision.get("claim_id")
        if not isinstance(claim_id, str) or claim_id not in known or claim_id in seen:
            raise ValueError("reviewer referenced an unknown or duplicate claim")
        if decision.get("decision") not in {"supported", "contradicted", "insufficient"}:
            raise ValueError("decision value is invalid")
        reason = decision.get("reason")
        citations = decision.get("citations")
        if not isinstance(reason, str) or not reason.strip() or not isinstance(citations, list):
            raise ValueError("review decision needs a reason and citations list")
        claim = known[claim_id]
        clean_citations = []
        for citation in citations:
            if not isinstance(citation, Mapping):
                raise ValueError("citation must be an object")
            if set(citation) in (
                {"source_id", "start", "end"},
                {"source_id", "start", "end", "quote"},
                {"source_id", "quote"},
            ):
                source_id = citation["source_id"]
                if source_id not in material_map or source_id not in claim.get("source_refs", []):
                    raise ValueError("citation source is not referenced by this candidate claim")
                body = material_map[source_id]["text"]
                quote = citation.get("quote")
                if set(citation) == {"source_id", "quote"}:
                    if not isinstance(quote, str) or not quote.strip() or len(quote) > 2000:
                        raise ValueError("exact quote citation is invalid")
                    start = body.find(quote)
                    if start < 0 or body.find(quote, start + 1) >= 0:
                        raise ValueError("exact quote citation is missing or ambiguous in the source body")
                    end = start + len(quote)
                else:
                    start, end = citation["start"], citation["end"]
                    if (
                        type(start) is not int or type(end) is not int
                        or start < 0 or end <= start or end > len(body)
                    ):
                        raise ValueError("citation source or body offsets are invalid")
                    if quote is not None and (not isinstance(quote, str) or body[start:end] != quote):
                        raise ValueError("quote does not match the supplied source offsets")
                if (
                    not isinstance(source_id, str) or source_id not in material_map
                    or type(start) is not int or type(end) is not int or start < 0 or end <= start
                    or end > len(body)
                ):
                    raise ValueError("citation source or body offsets are invalid")
                text = body[start:end]
                source_metadata = material_map[source_id]["source_ref"]
                metadata_only = {
                    value.strip()
                    for value in (
                        source_metadata.get("title"), source_metadata.get("url"),
                        source_metadata.get("verification_status"), source_metadata.get("checked_at"),
                    )
                    if isinstance(value, str) and value.strip()
                }
                if not text.strip() or text.strip() in metadata_only:
                    raise ValueError("source title, URL or access metadata alone is not evidence for a graph claim")
                clean_citations.append({
                    "kind": "source_body", "source_id": source_id, "start": start, "end": end,
                    "quote_fingerprint": _fingerprint(text),
                })
            elif set(citation) == {"kind", "path"} and citation.get("kind") == "goal_input":
                path = citation.get("path")
                if not isinstance(path, str) or path not in claim.get("goal_paths", []):
                    raise ValueError("goal-input locator does not match this claim")
                clean_citations.append({"kind": "goal_input", "path": path})
            elif set(citation) == {"kind", "path"} and citation.get("kind") == "base_graph":
                path = citation.get("path")
                if not isinstance(path, str) or path not in claim.get("base_paths", []):
                    raise ValueError("base-graph locator does not match this claim")
                clean_citations.append({"kind": "base_graph", "path": path})
            else:
                raise ValueError("citation locator has unknown fields or kind")
        if decision["decision"] in {"supported", "contradicted"} and not clean_citations:
            raise ValueError("supported/contradicted decision needs an exact evidence locator")
        if decision["decision"] == "supported" and claim.get("claim_type") not in {
            "goal_boundary", "goal_node_alignment", "node_removal_impact", "relation_removal_impact"
        } and not any(item["kind"] == "source_body" for item in clean_citations):
            raise ValueError("domain claim needs a source-body locator")
        if decision["decision"] != "insufficient" and claim.get("claim_type") in {"goal_boundary", "goal_node_alignment"} and not any(
            item["kind"] == "goal_input" for item in clean_citations
        ):
            raise ValueError("goal alignment needs a user-goal locator")
        decisions[claim_id] = {
            "decision": decision["decision"], "reason": reason.strip()[:1000],
            "evidence": clean_citations,
        }
        seen.add(claim_id)
    # Omitted decisions are not a malformed report; they remain pending.
    return decisions


def _checks_from_decisions(claims, decisions, source_snapshot):
    checks = []
    for claim in claims:
        claim_id = claim["claim_id"]
        decision = decisions.get(claim_id)
        if decision is None:
            checks.append(_pending_check(claim, "复核器未返回该声明的判断。"))
            continue
        status = {
            "supported": "passed", "contradicted": "failed", "insufficient": "pending"
        }[decision["decision"]]
        checks.append({
            "claim_id": claim_id, "claim_type": claim["claim_type"], "status": status,
            "reason": decision["reason"], "evidence": deepcopy(decision["evidence"]),
        })
    return checks


def _enforce_separate_scope_evidence(checks):
    title_refs: dict[str, set[tuple[Any, ...]]] = {}
    for check in checks:
        if check.get("claim_type") != "node_title":
            continue
        node_id = check["claim_id"].removeprefix("node:").removesuffix(":title")
        title_refs[node_id] = {_locator_key(item) for item in check.get("evidence", [])}
    for check in checks:
        if check.get("claim_type") != "node_scope_and_depth" or check.get("status") != "passed":
            continue
        node_id = check["claim_id"].removeprefix("node:").removesuffix(":scope")
        scope_refs = {_locator_key(item) for item in check.get("evidence", [])}
        if scope_refs and scope_refs.issubset(title_refs.get(node_id, set())):
            check["status"] = "pending"
            check["reason"] = "范围/深度复核重复使用标题证据定位；需要指向能支持完整范围的正文段落。"


def _locator_key(item):
    if item.get("kind") == "source_body":
        return ("source_body", item.get("source_id"), item.get("start"), item.get("end"))
    return (item.get("kind"), item.get("path"))


def _pending_check(claim, reason):
    return {
        "claim_id": str(claim.get("claim_id", "unknown")),
        "claim_type": str(claim.get("claim_type", "unknown")),
        "status": "pending",
        "reason": str(reason)[:1000],
        "evidence": [],
    }


def _trusted_identity(value):
    if not isinstance(value, Mapping):
        return None
    allowed = {
        "reviewer_id", "kind", "method_version", "identity_source",
        "independent_from_generator", "independence_basis", "provider_id", "model",
    }
    if set(value) - allowed:
        return None
    reviewer_id = value.get("reviewer_id")
    kind = value.get("kind")
    method_version = value.get("method_version")
    if (
        not isinstance(reviewer_id, str) or not reviewer_id.strip()
        or kind not in _REVIEWER_KINDS
        or not isinstance(method_version, str) or not method_version.strip()
        or value.get("identity_source") != "server"
        or type(value.get("independent_from_generator")) is not bool
        or not isinstance(value.get("independence_basis"), str)
    ):
        return None
    result = {
        "reviewer_id": reviewer_id[:200], "kind": kind,
        "method_version": method_version[:160], "identity_source": "server",
        "independent_from_generator": value["independent_from_generator"],
        "independence_basis": value["independence_basis"][:500],
    }
    for field in ("provider_id", "model"):
        if field in value:
            if not isinstance(value[field], str) or not value[field].strip():
                return None
            result[field] = value[field][:200]
    return result


def _identity_problem(identity, generation_identity, reviewer):
    if identity is None:
        return "缺少由服务器注入的可信复核身份；reviewed_by 或 reviewer 自报身份无效。"
    if getattr(reviewer, "is_test_fixture", False) and identity.get("kind") != "simulated":
        return "测试 reviewer 必须标记为 simulated，不能生成独立通过结果。"
    if identity.get("kind") == "simulated" or identity.get("kind") == "rule":
        return "当前 reviewer 属于模拟或规则检查；结果只能保持 pending。"
    if identity.get("kind") not in _TRUSTED_REVIEWER_KINDS:
        return "复核身份不具备独立语义复核资格。"
    if identity.get("independent_from_generator") is not True or not identity.get("independence_basis", "").strip():
        return "服务器未确认复核者独立于生成者，结果保持 pending。"
    if identity.get("kind") == "independent_model":
        if not isinstance(generation_identity, Mapping):
            return "缺少生成模型身份快照，无法证明独立模型复核。"
        generated_provider = generation_identity.get("provider_id")
        generated_model = generation_identity.get("model")
        review_provider = identity.get("provider_id")
        review_model = identity.get("model")
        if not all(isinstance(item, str) and item.strip() for item in (
            generated_provider, generated_model, review_provider, review_model
        )):
            return "生成者或复核者 provider/model 身份不完整，结果保持 pending。"
        if (_canonical_provider_id(generated_provider), generated_model.casefold()) == (
            _canonical_provider_id(review_provider), review_model.casefold()
        ):
            return "生成者与复核者使用同一 provider/model；更换提示词不构成独立复核。"
    return None


def _canonical_provider_id(value):
    provider = value.strip().casefold().rstrip("/")
    # Business routes historically use the short `glm` alias while model
    # runtime snapshots use the GLM API hostname. Treat both as one provider
    # so a hostname spelling difference cannot forge reviewer independence.
    if provider == "glm" or provider == "bigmodel.cn" or provider.endswith(".bigmodel.cn"):
        return "glm"
    return provider


def _key_bytes(value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    if not isinstance(value, bytes) or len(value) < 32:
        return None
    return value


def _safe_goal(goal):
    if not isinstance(goal, Mapping):
        return {}
    spec = goal.get("spec") if isinstance(goal.get("spec"), Mapping) else {}
    safe_spec = {
        key: deepcopy(spec[key])
        for key in (
            "title", "domain", "purpose", "current_level", "boundary",
            "explanation_preference",
        )
        if key in spec
    }
    return {
        key: deepcopy(goal[key])
        for key in ("goal_id", "goal_version", "base_goal_version")
        if key in goal
    } | {"spec": safe_spec}


def _safe_generation_identity(value):
    if not isinstance(value, Mapping):
        return None
    safe = {}
    for field in ("provider_id", "model", "method_version"):
        item = value.get(field)
        if isinstance(item, str) and item.strip():
            safe[field] = item[:200]
    return safe or None


def _safe_graph(graph):
    if not isinstance(graph, Mapping):
        return None
    node_fields = ("node_id", "title", "description", "kind", "scope", "evidence_refs")
    edge_fields = (
        "edge_id", "source_id", "target_id", "relation", "requirement",
        "prerequisite_group", "evidence_refs",
    )
    source_fields = _SOURCE_FIELDS
    return {
        key: deepcopy(graph[key])
        for key in ("goal_id", "goal_version", "graph_version", "content_status", "warnings")
        if key in graph
    } | {
        "nodes": [
            {key: deepcopy(item[key]) for key in node_fields if key in item}
            for item in graph.get("nodes", []) if isinstance(item, Mapping)
        ],
        "edges": [
            {key: deepcopy(item[key]) for key in edge_fields if key in item}
            for item in graph.get("edges", []) if isinstance(item, Mapping)
        ],
        "sources": [
            {key: deepcopy(item[key]) for key in source_fields if key in item}
            for item in graph.get("sources", []) if isinstance(item, Mapping) and not _is_private_material({}, item)
        ],
    }


def _is_private_material(item, source):
    visibility = str(source.get("visibility", item.get("visibility", ""))).casefold()
    source_kind = str(source.get("source_kind", item.get("source_kind", ""))).casefold()
    source_id = str(source.get("source_id", "")).casefold()
    return (
        item.get("is_private") is True or source.get("is_private") is True
        or visibility in {"private", "user_private"}
        or "private_wiki" in source_kind or "private_wiki" in source_id
    )


def _fingerprint(value):
    try:
        return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        return None


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _contract_validator():
    from skillsmap_algorithms.graph_generation.api import _shared_contracts
    return _shared_contracts()
