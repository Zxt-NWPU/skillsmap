from copy import deepcopy
import hashlib, json
from sqlalchemy import select, text
from skillsmap.models.entities import GoalRevision, GraphVersion, Idempotency
from skillsmap.core.errors import ApiFailure
from skillsmap.core.contracts import validate_graph


def goal_payload(goal):
    return {
        "goal_id": goal.id,
        "goal_version": goal.goal_version,
        "graph_version": goal.graph_version,
        "spec": deepcopy(goal.spec),
        "status": goal.status,
        "confirmed_at": goal.confirmed_at,
    }


def revision(session, goal):
    session.add(
        GoalRevision(
            id=f"{goal.id}:{goal.goal_version}",
            goal_id=goal.id,
            data=goal_payload(goal),
        )
    )


def current_graph(session, goal):
    if not goal.graph_version:
        return None
    return deepcopy(
        session.scalar(
            select(GraphVersion).where(
                GraphVersion.goal_id == goal.id,
                GraphVersion.version == goal.graph_version,
            )
        ).data
    )


def check_base(goal, goal_version, graph_version):
    if goal.goal_version != goal_version or goal.graph_version != graph_version:
        raise ApiFailure(
            "VERSION_CONFLICT",
            "目标或地图已更新，请刷新后重新提出变更",
            409,
            False,
            goal.goal_version,
            goal.graph_version,
        )


def idempotency_identity(owner, operation, key, body):
    if not key or len(key) > 160:
        raise ApiFailure("VALIDATION_FAILED", "缺少有效的Idempotency-Key")
    token = hashlib.sha256(json.dumps([owner, operation, key]).encode()).hexdigest()
    request_hash = hashlib.sha256(
        json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    return token, request_hash


def replay_idempotent(session, owner, operation, key, body):
    token, request_hash = idempotency_identity(owner, operation, key, body)
    record = session.get(Idempotency, token)
    if record:
        if record.request_hash != request_hash:
            raise ApiFailure("IDEMPOTENCY_CONFLICT", "相同请求标识不能用于不同内容", 409)
        return deepcopy(record.response)
    return None


def idempotent(session, owner, operation, key, body, action):
    token, request_hash = idempotency_identity(owner, operation, key, body)
    if session.bind.dialect.name == "postgresql":
        session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": int(token[:15], 16)}
        )
    replay = replay_idempotent(session, owner, operation, key, body)
    if replay is not None:
        return replay
    result = action()
    session.add(
        Idempotency(
            id=token,
            owner_id=owner,
            operation=operation,
            key=key,
            request_hash=request_hash,
            response=deepcopy(result),
        )
    )
    return result


def apply_operations(goal, graph, candidate):
    nodes = {n["node_id"]: deepcopy(n) for n in graph["nodes"]} if graph else {}
    edges = {e["edge_id"]: deepcopy(e) for e in graph["edges"]} if graph else {}
    sources = {s["source_id"]: deepcopy(s) for s in graph["sources"]} if graph else {}
    for operation in candidate["operations"]:
        kind = operation["op"]
        if kind in ("add_node", "update_node"):
            item = operation["value"]
            id = item["node_id"]
            if (kind == "add_node" and id in nodes) or (
                kind == "update_node" and id not in nodes
            ):
                raise ApiFailure("INVALID_GRAPH", "候选节点身份无效")
            nodes[id] = deepcopy(item)
        elif kind == "add_edge":
            item = operation["value"]
            id = item["edge_id"]
            if id in edges:
                raise ApiFailure("INVALID_GRAPH", "边身份重复")
            edges[id] = deepcopy(item)
        elif kind == "remove_node":
            if operation["node_id"] not in nodes:
                raise ApiFailure("INVALID_GRAPH", "候选节点不存在")
            del nodes[operation["node_id"]]
        elif kind == "remove_edge":
            if operation["edge_id"] not in edges:
                raise ApiFailure("INVALID_GRAPH", "候选边不存在")
            del edges[operation["edge_id"]]
    for source in candidate["sources"]:
        sources[source["source_id"]] = deepcopy(source)
    result = dict(
        goal_id=goal.id,
        goal_version=goal.goal_version,
        graph_version=goal.graph_version + 1,
        nodes=list(nodes.values()),
        edges=list(edges.values()),
        sources=list(sources.values()),
        content_status=candidate["content_status"],
        warnings=deepcopy(candidate["warnings"]),
    )
    validate_graph(result)
    return result


def default_view():
    return dict(
        view_version=0,
        layout="map",
        positions=[],
        viewport=dict(x=0, y=0, zoom=0.65),
        focused_node_id=None,
    )
