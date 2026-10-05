"""Contract-shaped graph generation with a transparent offline fallback."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from functools import lru_cache
import importlib.util
from pathlib import Path
from typing import Any, Mapping, Protocol
from uuid import NAMESPACE_URL, uuid5


_DEFAULT_CONFIG = {
    "config_version": "graph-generation-pipeline-config-v2",
    "method_version": "graph-generation-pipeline-v2.0.0",
}
_NODE_FIELDS = (
    "node_id",
    "title",
    "description",
    "kind",
    "scope",
    "evidence_refs",
)
_EDGE_FIELDS = (
    "edge_id",
    "source_id",
    "target_id",
    "relation",
    "requirement",
    "prerequisite_group",
    "evidence_refs",
)
_SOURCE_FIELDS = (
    "source_id",
    "url",
    "title",
    "verification_status",
    "checked_at",
)


class GenerationProvider(Protocol):
    """Provider contract: return a structured node/edge candidate."""

    method_version: str

    def generate(self, request: Mapping[str, Any]) -> Mapping[str, Any]: ...


class CandidateUnavailable(ValueError):
    """The input cannot produce a non-empty contract-valid candidate."""


def generate_candidate(
    request: Mapping[str, Any], *, provider: GenerationProvider | Any | None = None,
    materials: list[Mapping[str, Any]] | None = None,
    reviewed_claims: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build an initial PatchCandidate without inventing domain knowledge.

    With no configured provider, return a deterministic target-only candidate
    marked ``source_missing`` and semantic ``pending``. A provider may be a
    callable or implement ``generate(request)``. Provider ``claim_checks`` are
    untrusted assertions and cannot set semantic=passed. ``reviewed_claims``
    must be supplied separately by the caller with reviewer and source details.
    """
    if not isinstance(request, Mapping):
        raise TypeError("request must be a mapping")
    goal, spec, goal_id, goal_version, base_graph_version = _request_parts(request)
    if request.get("task") not in (None, "generate"):
        raise CandidateUnavailable("generate_candidate requires task='generate'")
    existing_graph = request.get("graph")
    if existing_graph is not None and not isinstance(existing_graph, Mapping):
        raise CandidateUnavailable("graph must be a SkillGraph object or null")
    if isinstance(existing_graph, Mapping) and existing_graph.get("nodes"):
        raise CandidateUnavailable("已有图不能用 initial 候选覆盖；请走局部修订入口")
    try:
        _shared_contracts().validate(dict(spec), "GoalInput")
    except Exception as error:
        raise CandidateUnavailable(
            f"goal.spec 不符合 GoalInput；请先澄清/修正（{type(error).__name__}）。"
        ) from error

    if provider is None:
        return _fallback_candidate(
            spec, goal_id, goal_version, base_graph_version,
            warning="未配置模型或资料 provider；只保留用户目标作为图骨架。",
        )

    supplied_materials = _read_materials(materials or [])
    try:
        raw = _call_provider(provider, _provider_request(goal, spec, existing_graph, request, supplied_materials))
    except Exception as error:
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError

        if isinstance(error, CandidateUnavailable):
            raise
        if isinstance(error, ModelOutputError):
            raise CandidateUnavailable("model output rejected: invalid JSON/object response") from None
        return _fallback_candidate(
            spec,
            goal_id,
            goal_version,
            base_graph_version,
            warning=f"生成 provider 不可用（{type(error).__name__}）；已降级为目标骨架。",
        )
    return _candidate_from_provider(
        raw, goal, spec, goal_id, goal_version, base_graph_version, provider,
        request=request,
        materials=supplied_materials,
        reviewed_claims=reviewed_claims,
    )


def _request_parts(request: Mapping[str, Any]):
    goal = request.get("goal")
    if not isinstance(goal, Mapping):
        goal = request
    spec = goal.get("spec")
    if not isinstance(spec, Mapping):
        spec = request.get("spec")
    if not isinstance(spec, Mapping):
        raise CandidateUnavailable("缺少结构化目标 spec；先调用 clarify_goal")
    goal_id = goal.get("goal_id") or request.get("goal_id")
    goal_version = goal.get("goal_version") or request.get("base_goal_version")
    graph = request.get("graph")
    graph_version = graph.get("graph_version", 0) if isinstance(graph, Mapping) else 0
    base_graph_version = request.get("base_graph_version", graph_version)
    if not goal_id:
        raise CandidateUnavailable("缺少业务分配的 goal_id")
    if not isinstance(goal_version, int) or goal_version < 1:
        raise CandidateUnavailable("缺少有效 goal_version")
    if not isinstance(base_graph_version, int) or base_graph_version < 0:
        raise CandidateUnavailable("base_graph_version 必须是非负整数")
    if not isinstance(spec.get("title"), str) or not spec["title"].strip():
        raise CandidateUnavailable("目标标题为空，不能生成目标节点")
    return goal, spec, str(goal_id), goal_version, base_graph_version


def _call_provider(provider: Any, request: Mapping[str, Any]) -> Mapping[str, Any]:
    if hasattr(provider, "generate"):
        result = provider.generate(request)
    elif callable(provider):
        result = provider(request)
    else:
        raise TypeError("provider must be callable or expose generate(request)")
    if not isinstance(result, Mapping):
        raise CandidateUnavailable("provider output must be a mapping")
    return result


def _provider_request(
    goal: Mapping[str, Any], spec: Mapping[str, Any], graph: Any,
    request: Mapping[str, Any], materials: list[dict[str, Any]],
):
    """Expose only the caller's explicit goal, graph and source materials."""
    safe_goal = {
        key: deepcopy(goal[key])
        for key in ("goal_id", "goal_version", "spec")
        if key in goal
    }
    return {
        "goal": safe_goal,
        "boundary": deepcopy(dict(spec.get("boundary", {}))),
        "current_graph": deepcopy(dict(graph)) if isinstance(graph, Mapping) else None,
        "materials": materials,
        "instruction": str(request.get("instruction", ""))[:2000],
        "focus_node_id": request.get("focus_node_id"),
    }


def _read_materials(value: Any) -> list[dict[str, Any]]:
    """Validate caller-supplied source records and their already-read text.

    This helper does not fetch URLs or open files. Material contents are
    deliberately capped before they cross a model/provider boundary.
    """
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
        clean_source = {key: deepcopy(source[key]) for key in _SOURCE_FIELDS if key in source}
        try:
            _shared_contracts().validate(clean_source, "SourceRef")
        except Exception as error:
            raise CandidateUnavailable(f"materials[{index}] SourceRef 无效") from error
        source_id = clean_source["source_id"]
        if source_id in seen:
            raise CandidateUnavailable(f"重复的 material source_id：{source_id}")
        seen.add(source_id)
        result.append({"source_ref": clean_source, "text": text[:50000]})
    return result


def _fallback_candidate(
    spec: Mapping[str, Any],
    goal_id: str,
    goal_version: int,
    base_graph_version: int,
    *,
    warning: str,
) -> dict[str, Any]:
    title = str(spec["title"]).strip()
    node = _target_node(spec, goal_id)
    candidate = _candidate_shell(
        goal_id,
        goal_version,
        base_graph_version,
        [{"op": "add_node", "value": node}],
        reason="透明降级：仅登记用户给出的目标，不声称完成领域拆解。",
        validation={
            "structural": "passed",
            "semantic": "pending",
            "issues": ["目标节点来自用户输入；先修、组成和应用关系尚无资料支持。"],
        },
        content_status="source_missing",
        warnings=[warning, "补充可读取且支持具体主張的资料后再生成关系；可由用户继续澄清。"],
        method_version=_pipeline_method_version(),
    )
    issues = _validate_candidate_graph(candidate, spec)
    if issues:
        candidate["validation"]["structural"] = "failed"
        candidate["validation"]["issues"].extend(issues)
    _validate_patch_candidate(candidate)
    return candidate


def _target_node(spec: Mapping[str, Any], goal_id: str) -> dict[str, Any]:
    title = str(spec["title"]).strip()
    boundary = spec.get("boundary") if isinstance(spec.get("boundary"), Mapping) else {}
    depth = boundary.get("target_depth", "unspecified")
    if depth not in ("basic", "application", "deep", "unspecified"):
        depth = "unspecified"
    context_parts = [
        str(spec.get("domain", "")).strip(),
        str(spec.get("purpose", "")).strip(),
        str(boundary.get("notes", "")).strip(),
    ]
    context = "；".join(part for part in context_parts if part) or "目标范围待澄清"
    return {
        "node_id": _stable_id("node", f"{goal_id}:target"),
        "title": title[:200],
        "description": "用户提出的目标；领域分解和关系待实际资料支持。",
        "kind": "goal",
        "scope": {
            "capability_id": None,
            "coverage": [title[:300]],
            "depth": depth,
            "context": context[:1000],
        },
        "evidence_refs": [],
    }


def _candidate_from_provider(
    raw: Mapping[str, Any],
    goal: Mapping[str, Any],
    spec: Mapping[str, Any],
    goal_id: str,
    goal_version: int,
    base_graph_version: int,
    provider: Any,
    *,
    request: Mapping[str, Any],
    materials: list[dict[str, Any]],
    reviewed_claims: list[Mapping[str, Any]] | None,
) -> dict[str, Any]:
    allowed_fields = {
        "nodes", "edges", "sources", "claim_checks", "reason", "warnings", "is_test_fixture"
    }
    if set(raw) - allowed_fields:
        raise CandidateUnavailable("provider 输出包含未知字段")
    if not isinstance(raw.get("is_test_fixture", False), bool):
        raise CandidateUnavailable("provider is_test_fixture 必须是布尔值")
    if "reason" in raw and not isinstance(raw["reason"], str):
        raise CandidateUnavailable("provider reason 必须是字符串")
    nodes_raw = raw.get("nodes", [])
    edges_raw = raw.get("edges", [])
    sources_raw = raw.get("sources", [])
    if not all(isinstance(items, list) for items in (nodes_raw, edges_raw, sources_raw)):
        raise CandidateUnavailable("provider nodes/edges/sources must be lists")
    if any(not isinstance(item, Mapping) for item in sources_raw):
        raise CandidateUnavailable("provider sources 必须全部是 SourceRef 对象")
    if "warnings" in raw and (
        not isinstance(raw["warnings"], list)
        or any(not isinstance(item, str) or not item.strip() for item in raw["warnings"])
    ):
        raise CandidateUnavailable("provider warnings 必须是非空字符串列表")
    nodes = [_clean_node(item, goal_id, index) for index, item in enumerate(nodes_raw)]
    edges = [_clean_edge(item, index) for index, item in enumerate(edges_raw)]
    provided_sources = {item["source_ref"]["source_id"]: item["source_ref"] for item in materials}
    returned_source_ids = {
        str(item.get("source_id")) for item in sources_raw if isinstance(item, Mapping)
    }
    if len(returned_source_ids) != len(sources_raw):
        raise CandidateUnavailable("provider sources 含重复 source_id")
    if returned_source_ids - set(provided_sources):
        raise CandidateUnavailable("provider 引用了未由调用方提供的来源；拒绝补造 SourceRef")
    for item in sources_raw:
        if set(item) - set(_SOURCE_FIELDS):
            raise CandidateUnavailable("provider SourceRef 含有未知字段")
        source_id = str(item.get("source_id", ""))
        if dict(item) != provided_sources.get(source_id):
            raise CandidateUnavailable("provider 不得修改调用方提供的 SourceRef")
    sources = list(provided_sources.values())

    if not nodes and not edges:
        raise CandidateUnavailable("provider 返回空图；拒绝伪装成有效生成结果")
    if not any(node["kind"] == "goal" or node["title"].casefold() == spec["title"].strip().casefold() for node in nodes):
        nodes.insert(0, _target_node(spec, goal_id))

    operations = [{"op": "add_node", "value": node} for node in nodes]
    operations.extend({"op": "add_edge", "value": edge} for edge in edges)
    source_ids = {source["source_id"] for source in sources}
    _validate_model_claim_checks(raw.get("claim_checks"), nodes, edges, source_ids)
    _validate_reviewed_claims(reviewed_claims, nodes, edges, source_ids)
    checks = _review_status(nodes, edges, source_ids, reviewed_claims)
    is_mock = bool(raw.get("is_test_fixture", False)) or bool(
        getattr(provider, "is_test_fixture", False)
    )
    if is_mock:
        semantic_status = "pending"
        content_status = "mock"
        issues = ["固定测试资料只能用于离线联调，不能证明真实领域关系。"]
    else:
        semantic_status = checks["status"]
        content_status = "sourced" if semantic_status == "passed" and sources else "source_missing"
        issues = list(checks["issues"])
        if raw.get("claim_checks"):
            issues.append("provider 自报的 claim_checks 未视为独立核验；需调用方显式提供 reviewed_claims。")

    candidate = _candidate_shell(
        goal_id,
        goal_version,
        base_graph_version,
        operations,
        reason=str(raw.get("reason") or "按目标和 provider 提供的资料生成候选关系。")[:2000],
        validation={"structural": "pending", "semantic": semantic_status, "issues": issues},
        content_status=content_status,
        warnings=list(raw.get("warnings", [])) if isinstance(raw.get("warnings", []), list) else [],
        method_version=_pipeline_method_version(
            str(getattr(provider, "method_version", None) or "graph-generation-provider-v1")
        ),
    )
    candidate["sources"] = sources

    structural_issues = _validate_candidate_graph(candidate, spec)
    if structural_issues:
        candidate["validation"]["structural"] = "failed"
        candidate["validation"]["issues"].extend(structural_issues)
    else:
        candidate["validation"]["structural"] = "passed"
    if candidate["validation"]["structural"] == "passed":
        from skillsmap_algorithms.graph_evolution.api import validate_revision

        report = validate_revision(None, candidate, goal)
        candidate["validation"] = report
    _validate_patch_candidate(candidate)
    return candidate


def _clean_node(node: Any, goal_id: str, index: int) -> dict[str, Any]:
    if not isinstance(node, Mapping):
        raise CandidateUnavailable(f"provider node[{index}] must be an object")
    value = deepcopy(dict(node))
    candidate_key = value.pop("candidate_key", value.pop("_candidate_key", None))
    if set(value) - set(_NODE_FIELDS):
        raise CandidateUnavailable(f"provider node[{index}] 含有未知字段")
    if candidate_key is not None and (
        not isinstance(candidate_key, str) or not candidate_key.strip()
    ):
        raise CandidateUnavailable(f"provider node[{index}] candidate_key 无效")
    if not value.get("node_id"):
        identity = candidate_key or f"{index}:{value.get('title', '')}:{value.get('description', '')}"
        value["node_id"] = _stable_id("node", f"{goal_id}:candidate:{identity}")
    return {key: deepcopy(value[key]) for key in _NODE_FIELDS if key in value}


def _clean_edge(edge: Any, index: int) -> dict[str, Any]:
    if not isinstance(edge, Mapping):
        raise CandidateUnavailable(f"provider edge[{index}] must be an object")
    value = deepcopy(dict(edge))
    if set(value) - set(_EDGE_FIELDS):
        raise CandidateUnavailable(f"provider edge[{index}] 含有未知字段")
    if not value.get("edge_id"):
        identity = ":".join(
            str(value.get(key, "")) for key in ("source_id", "target_id", "relation", "prerequisite_group")
        )
        value["edge_id"] = _stable_id("edge", f"{index}:{identity}")
    return {key: deepcopy(value[key]) for key in _EDGE_FIELDS if key in value}


def _review_status(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    source_ids: set[str],
    reviewed_claims: Any,
) -> dict[str, Any]:
    claims = [
        *(('node:' + node["node_id"], node) for node in nodes
          if node.get("kind") != "goal" or node.get("evidence_refs")),
        *(('edge:' + edge["edge_id"], edge) for edge in edges),
    ]
    checks = {
        str(item.get("claim_id")): item for item in reviewed_claims
        if isinstance(item, Mapping) and item.get("reviewed_by")
    } if isinstance(reviewed_claims, list) else {}

    issues: list[str] = []
    has_unsupported = False
    all_supported = bool(claims)
    if not claims:
        issues.append("没有待复核的领域节点或关系主张，不能据此声明已完成来源支持的图生成。")
    for claim_id, value in claims:
        check = checks.get(claim_id)
        refs = set(value.get("evidence_refs", []))
        if not isinstance(check, Mapping):
            all_supported = False
            issues.append(f"{claim_id} 缺少调用方提供的独立复核记录，保持 pending。")
            continue
        if check.get("review_kind") == "simulated":
            all_supported = False
            issues.append(f"{claim_id} 的复核被标记为模拟审核，不能作为专家复核。")
            continue
        status = check.get("status")
        check_sources = set(check.get("source_ids", [])) if isinstance(check.get("source_ids"), list) else set()
        if status == "unsupported":
            has_unsupported = True
            all_supported = False
            issues.append(f"{claim_id} 的资料核验未支持该主张。")
        elif status != "supported":
            all_supported = False
            issues.append(f"{claim_id} 的复核未确认支持，保持 pending。")
        elif not refs or not check_sources or not refs.issubset(source_ids) or not refs.issubset(check_sources):
            all_supported = False
            issues.append(f"{claim_id} 的 evidence_refs 未与实际支持它的来源对应，保持 pending。")
        elif not str(check.get("basis", "")).strip() or not str(check.get("reviewed_by", "")).strip():
            all_supported = False
            issues.append(f"{claim_id} 缺少复核者或来源支持说明，保持 pending。")

    return {
        "status": "failed" if has_unsupported else "passed" if all_supported else "pending",
        "issues": issues,
    }


def _validate_model_claim_checks(
    value: Any,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    source_ids: set[str],
) -> None:
    if value is None:
        return
    if not isinstance(value, list):
        raise CandidateUnavailable("model claim_checks 必须是列表")
    claims = {"node:" + node["node_id"] for node in nodes}
    claims.update("edge:" + edge["edge_id"] for edge in edges)
    seen: set[str] = set()
    for index, check in enumerate(value):
        if not isinstance(check, Mapping) or set(check) - {
            "claim_id", "status", "source_ids", "basis"
        }:
            raise CandidateUnavailable(f"model claim_checks[{index}] 结构无效")
        claim_id = check.get("claim_id")
        refs = check.get("source_ids", [])
        if not isinstance(claim_id, str) or claim_id not in claims:
            raise CandidateUnavailable("model claim_checks 引用了未知主张")
        if claim_id in seen:
            raise CandidateUnavailable("model claim_checks 含重复主张")
        if check.get("status") not in {"supported", "unsupported", "pending"}:
            raise CandidateUnavailable("model claim_checks status 无效")
        if not isinstance(refs, list) or any(
            not isinstance(ref, str) or ref not in source_ids for ref in refs
        ):
            raise CandidateUnavailable("model claim_checks 引用了未知来源")
        if not isinstance(check.get("basis", ""), str):
            raise CandidateUnavailable("model claim_checks basis 必须是字符串")
        seen.add(str(claim_id))


def _validate_reviewed_claims(
    reviewed_claims: Any,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    source_ids: set[str],
) -> None:
    if reviewed_claims is None:
        return
    if not isinstance(reviewed_claims, list):
        raise CandidateUnavailable("reviewed_claims 必须是列表")
    claims = {"node:" + node["node_id"] for node in nodes}
    claims.update("edge:" + edge["edge_id"] for edge in edges)
    for index, check in enumerate(reviewed_claims):
        if not isinstance(check, Mapping) or set(check) - {
            "claim_id", "status", "source_ids", "basis", "reviewed_by", "review_kind"
        }:
            raise CandidateUnavailable(f"reviewed_claims[{index}] 结构无效")
        refs = check.get("source_ids", [])
        claim_id = check.get("claim_id")
        if not isinstance(claim_id, str) or claim_id not in claims:
            raise CandidateUnavailable("reviewed_claims 引用了候选中不存在的主张")
        if check.get("status") not in {"supported", "unsupported", "pending"}:
            raise CandidateUnavailable("reviewed_claims status 无效")
        if not isinstance(refs, list) or any(
            not isinstance(ref, str) or ref not in source_ids for ref in refs
        ):
            raise CandidateUnavailable("reviewed_claims 引用了未知来源")
        if not all(isinstance(check.get(key), str) for key in ("basis", "reviewed_by")):
            raise CandidateUnavailable("reviewed_claims 缺少复核者或依据")
        if check.get("review_kind") not in (None, "independent", "simulated"):
            raise CandidateUnavailable("reviewed_claims review_kind 无效")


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
        raise CandidateUnavailable(f"materials[{index}] 标记为私有资料，拒绝发送给 provider")


def _candidate_shell(
    goal_id: str,
    goal_version: int,
    base_graph_version: int,
    operations: list[dict[str, Any]],
    *,
    reason: str,
    validation: dict[str, Any],
    content_status: str,
    warnings: list[str],
    method_version: str,
) -> dict[str, Any]:
    return {
        "goal_id": goal_id,
        "base_goal_version": goal_version,
        "base_graph_version": base_graph_version,
        "kind": "initial",
        "operations": operations,
        "sources": [],
        "source_versions": [],
        "node_mappings": [],
        "reason": reason,
        "validation": validation,
        "content_status": content_status,
        "warnings": warnings,
        "orphaned_node_ids": [],
        "method_version": method_version,
    }


def _validate_candidate_graph(candidate: Mapping[str, Any], spec: Mapping[str, Any]) -> list[str]:
    nodes = [operation["value"] for operation in candidate["operations"] if operation["op"] == "add_node"]
    edges = [operation["value"] for operation in candidate["operations"] if operation["op"] == "add_edge"]
    graph = {
        "goal_id": candidate["goal_id"],
        "goal_version": candidate["base_goal_version"],
        "graph_version": max(1, candidate["base_graph_version"] + 1),
        "nodes": nodes,
        "edges": edges,
        "sources": list(candidate.get("sources", [])),
        "content_status": candidate["content_status"],
        "warnings": candidate["warnings"],
    }
    try:
        _shared_contracts().validate_graph(graph)
    except Exception as error:
        return [f"结构校验失败：{type(error).__name__}: {error}"]
    return []


def _validate_patch_candidate(candidate: dict[str, Any]) -> None:
    try:
        _shared_contracts().validate(candidate, "PatchCandidate")
    except Exception as error:
        raise CandidateUnavailable(
            f"provider 输出不符合 PatchCandidate schema：{type(error).__name__}: {error}"
        ) from error


def _stable_id(prefix: str, seed: str) -> str:
    return f"{prefix}-{uuid5(NAMESPACE_URL, 'skillsmap:' + seed).hex}"


def _pipeline_method_version(provider_version: str | None = None) -> str:
    from skillsmap_algorithms.graph_evolution.api import METHOD_VERSION as validation_version

    generation_version = METHOD_VERSION
    if provider_version:
        return (provider_version[:60] + "+" + generation_version + "+" + validation_version)[-200:]
    return (generation_version + "+" + validation_version)[-200:]


def _load_config(default: dict[str, Any]) -> dict[str, Any]:
    path = Path(__file__).resolve().parents[4] / "algorithms" / "configs" / "graph-generation-baseline.json"
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return deepcopy(default)
    if (
        not isinstance(loaded, dict)
        or not isinstance(loaded.get("method_version"), str)
        or not isinstance(loaded.get("config_version"), str)
    ):
        return deepcopy(default)
    return loaded


@lru_cache(maxsize=1)
def _shared_contracts():
    path = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "api" / "validation.py"
    spec = importlib.util.spec_from_file_location("skillsmap_graph_generation_contract_validation", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("shared contract validator is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _config_signature(config: Mapping[str, Any]) -> str:
    encoded = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:12]


BASELINE_CONFIG = _load_config(_DEFAULT_CONFIG)
METHOD_VERSION = (
    BASELINE_CONFIG["method_version"]
    + "+"
    + BASELINE_CONFIG["config_version"]
    + "+"
    + _config_signature(BASELINE_CONFIG)
)
