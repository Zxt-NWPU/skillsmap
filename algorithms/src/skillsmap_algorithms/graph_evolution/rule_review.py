"""Offline candidate checks. Structural rules never authorize semantic publication."""
from copy import deepcopy
import hashlib
import json
from typing import Any, Mapping

METHOD_VERSION = "candidate-local-rules-v1"


def review_candidate_rules(candidate: Mapping[str, Any], *, goal: Mapping[str, Any], base_graph: Mapping[str, Any] | None) -> dict[str, Any]:
    from .api import validate_revision

    snapshot = deepcopy(dict(candidate))
    validation = validate_revision(base_graph, snapshot, goal)
    structural = validation["structural"]
    hard_failed = validation["semantic"] == "failed"
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {
        "method_version": METHOD_VERSION,
        "candidate_fingerprint": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "status": "failed" if structural == "failed" or hard_failed else "pending",
        "structural": structural,
        "semantic": "failed" if hard_failed else "pending",
        "authorized_for_publication": False,
        "checks": [
            {"name": "结构与版本", "status": structural, "message": "检查共享契约、节点引用、版本和必要先修/组成环。"},
            {"name": "目标硬约束", "status": "failed" if hard_failed else "pending" if structural != "passed" else "passed", "message": "检查目标范围、排除项和节点映射，不自动转移学习状态。"},
            {"name": "资料与关系含义", "status": "pending", "message": "规则不能证明引用正文支持技能或关系，仍需人工内容复核。"},
        ],
        "issues": [str(issue)[:4000] for issue in validation["issues"][:1000]],
        "warnings": ["这是本地规则检查；结果不会将候选变成语义通过或自动发布。"],
    }
