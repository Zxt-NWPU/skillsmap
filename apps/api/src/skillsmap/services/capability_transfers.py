"""Account-owned, version-bound mappings with revocation and provenance."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.models.entities import CapabilityTransfer
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import current_graph, check_base
from skillsmap.integrations.member_b_algorithm import _modules


def node_snapshot(s, owner, goal_id, node_id, lock=False):
    goal = owned_goal(s, owner, goal_id, lock)
    graph = current_graph(s, goal)
    if graph and graph["goal_version"] != goal.goal_version:
        raise ApiFailure("VERSION_CONFLICT", "目标范围已更新，请先修订地图", 409)
    node = next((n for n in (graph or {}).get("nodes", []) if n["node_id"] == node_id), None)
    if node is None:
        raise ApiFailure("NOT_FOUND", "找不到当前节点", 404)
    return goal, node


def start(s, owner, value):
    if value["source_goal_id"] == value["target_goal_id"]:
        raise ApiFailure("VALIDATION_FAILED", "请选择不同目标的能力")
    # Lock goals in stable order across opposite-direction requests.
    for id in sorted((value["source_goal_id"], value["target_goal_id"])):
        owned_goal(s, owner, id, True)
    source, source_node = node_snapshot(s, owner, value["source_goal_id"], value["source_node_id"])
    target, target_node = node_snapshot(s, owner, value["target_goal_id"], value["target_node_id"])
    for prefix, goal in (("source", source), ("target", target)):
        check_base(goal, value[prefix + "_goal_version"], value[prefix + "_graph_version"])
    _modules()
    from skillsmap_algorithms.learner_modeling.transfers import same_scope
    if not same_scope(source_node["scope"], target_node["scope"], identity=False):
        raise ApiFailure("VALIDATION_FAILED", "范围、深度和情境必须一致；不能按名称或父子关系迁移")
    existing = s.scalars(select(CapabilityTransfer).where(CapabilityTransfer.owner_id == owner,
        CapabilityTransfer.source_goal_id == source.id, CapabilityTransfer.target_goal_id == target.id,
        CapabilityTransfer.status == "active")).all()
    if any(item.data["source_node_id"] == source_node["node_id"] and item.data["target_node_id"] == target_node["node_id"] for item in existing):
        raise ApiFailure("VERSION_CONFLICT", "这项映射已存在", 409)
    data = {**deepcopy(value), "transfer_id": new_id(), "status": "active", "created_at": timestamp(),
        "source_scope": deepcopy(source_node["scope"]), "target_scope": deepcopy(target_node["scope"]),
        "reviewed_equivalence": False,
        "warning": "仅复用相同范围的学习自述，不授予独立掌握；版本或范围变化即暂停，原记录保留。"}
    row = CapabilityTransfer(id=data["transfer_id"], owner_id=owner, source_goal_id=source.id,
        target_goal_id=target.id, data=data, status="active", updated_at=data["created_at"])
    s.add(row)
    return view(row)


def view(row):
    keys = ("source_goal_id", "source_node_id", "target_goal_id", "target_node_id", "source_goal_version", "source_graph_version",
        "target_goal_version", "target_graph_version", "transfer_id", "source_scope", "target_scope", "reviewed_equivalence", "warning", "created_at")
    return {**{k: deepcopy(row.data[k]) for k in keys}, "status": row.status, "updated_at": row.updated_at}


def review(s, owner, id, value, settings):
    from skillsmap.services.human_reviews import dependencies_for
    from skillsmap.services.formal_checks import signature
    dependencies_for(s, owner, settings)
    row = s.scalar(select(CapabilityTransfer).where(CapabilityTransfer.id == id, CapabilityTransfer.owner_id == owner).with_for_update())
    if row is None:
        raise ApiFailure("NOT_FOUND", "找不到映射", 404)
    target, node = node_snapshot(s, owner, row.target_goal_id, row.data["target_node_id"], True)
    valid, _ = active_inputs(s, owner, target, current_graph(s, target))
    if row.status != "active" or not any(item.id == id for item in valid) or any(value[k] != row.data[k] for k in ("source_graph_version", "target_graph_version")):
        raise ApiFailure("VERSION_CONFLICT", "映射版本已经变化", 409)
    if not value["rationale"].strip():
        raise ApiFailure("VALIDATION_FAILED", "请说明两个范围等价的审核依据")
    binding = {"mapping": view(row), "reviewer_id": owner, "rationale": value["rationale"]}
    row.data = {**deepcopy(row.data), "reviewed_equivalence": True, "review_binding": binding,
        "review_signature": signature(binding, settings)}
    row.updated_at = timestamp()
    return view(row)


def reviewed(row, s, settings):
    from skillsmap.services.human_reviews import dependencies_for
    from skillsmap.services.formal_checks import signature
    import hmac
    binding = row.data.get("review_binding")
    if not binding or not settings:
        return False
    try:
        dependencies_for(s, binding["reviewer_id"], settings)
        current = view(row)
        for k in ("updated_at", "reviewed_equivalence"):
            current.pop(k, None)
        snapshot = {k:v for k,v in binding["mapping"].items() if k not in ("updated_at", "reviewed_equivalence")}
        return current == snapshot and hmac.compare_digest(row.data["review_signature"], signature(binding, settings))
    except (ApiFailure, KeyError, TypeError):
        return False


def revoke(s, owner, id):
    row = s.scalar(select(CapabilityTransfer).where(CapabilityTransfer.id == id,
        CapabilityTransfer.owner_id == owner).with_for_update())
    if row is None:
        raise ApiFailure("NOT_FOUND", "找不到能力映射", 404)
    row.status, row.updated_at = "revoked", timestamp()
    return view(row)


def active_inputs(s, owner, target, graph):
    """Recheck both snapshots at every read; no silent rebase of mappings."""
    valid, warnings = [], []
    rows = s.scalars(select(CapabilityTransfer).where(CapabilityTransfer.owner_id == owner,
        CapabilityTransfer.target_goal_id == target.id, CapabilityTransfer.status == "active").limit(501)).all()
    if len(rows) > 500:
        raise ApiFailure("VALIDATION_FAILED", "能力映射过多，请撤销不用的映射")
    for row in rows:
        try:
            source, sn = node_snapshot(s, owner, row.source_goal_id, row.data["source_node_id"])
            tn = next(n for n in graph["nodes"] if n["node_id"] == row.data["target_node_id"])
            for prefix, goal in (("source", source), ("target", target)):
                check_base(goal, row.data[prefix + "_goal_version"], row.data[prefix + "_graph_version"])
            if sn["scope"] != row.data["source_scope"] or tn["scope"] != row.data["target_scope"]:
                raise ValueError("scope changed")
            valid.append(row)
        except (ApiFailure, StopIteration, ValueError):
            warnings.append("映射 " + row.id + " 已因版本或范围变化暂停，请重新确认。")
    return valid, warnings
