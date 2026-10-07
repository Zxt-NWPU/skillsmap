"""Authored local checks, private scoring and persistent practice-only results."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.integrations.member_b_algorithm import _modules
from skillsmap.models.entities import RulePractice, Patch
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import current_graph, goal_payload


def algorithm():
    _modules()
    from skillsmap_algorithms.assessment import api
    return api


def catalog():
    result = algorithm().get_practice_checks()
    for check in result:
        validate(check, "Check")
    return result


def matched_scope(target, offered):
    ranks = {"basic": 1, "application": 2, "deep": 3}
    return bool(target.get("capability_id")) and target["capability_id"] == offered["capability_id"] and set(offered["coverage"]).issubset(target["coverage"]) and ranks.get(offered["depth"], 99) <= ranks.get(target["depth"], 0)


def view(row):
    value = row.data
    result = {k: deepcopy(value[k]) for k in ("template_id", "goal_id", "node_id", "goal_version", "graph_version", "scope_match", "answer", "outcome", "created_at", "warnings")}
    result.update(practice_id=row.id, updated_at=row.updated_at,
                  check={**deepcopy(value["public_template"]), "check_id": row.id, "status": row.status})
    validate(result, "RulePractice")
    return result


def owned(s, owner, id, lock=False):
    query = select(RulePractice).where(RulePractice.id == id, RulePractice.owner_id == owner)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = s.scalar(query)
    if row is None:
        raise ApiFailure("NOT_FOUND", "找不到练习记录", 404)
    return row


def start(s, owner, body):
    checks = algorithm().get_public_checks(body["template_id"])
    if not checks:
        raise ApiFailure("SOURCE_INSUFFICIENT", "当前没有这道规则题目", 422)
    check = checks[0]
    goal_id, node_id = body["goal_id"], body["node_id"]
    if (goal_id is None) != (node_id is None):
        raise ApiFailure("VALIDATION_FAILED", "关联练习须同时指定目标和节点")
    scope_match, gv, graphv = "unlinked", None, None
    if goal_id is not None:
        goal = owned_goal(s, owner, goal_id)
        graph = current_graph(s, goal)
        node = next((n for n in (graph or {}).get("nodes", []) if n["node_id"] == node_id), None)
        if node is None:
            raise ApiFailure("NOT_FOUND", "找不到当前地图中的节点", 404)
        scope_match = "matched" if matched_scope(node["scope"], check["scope"]) else "unmatched"
        gv, graphv = goal.goal_version, goal.graph_version
    warnings = ["结果按题目范围保存到练习记录；独立作答未核验，不直接改变已掌握状态。"]
    if scope_match == "unmatched":
        warnings.append("这道题与当前节点的能力范围尚未对齐，请将结果作为独立练习参考。")
    now = timestamp()
    data = dict(template_id=body["template_id"], goal_id=goal_id, node_id=node_id,
                goal_version=gv, graph_version=graphv, scope_match=scope_match,
                public_template=check, answer=None, outcome=None, created_at=now, warnings=warnings)
    row = RulePractice(id=new_id(), owner_id=owner, goal_id=goal_id, status="offered", data=data, updated_at=now)
    s.add(row)
    s.flush()
    return view(row)


def answer(s, owner, id, body):
    row = owned(s, owner, id, True)
    if row.status != "offered":
        raise ApiFailure("VERSION_CONFLICT", "练习已经提交或结束，请查看原记录", 409)
    if not body["answer"].strip():
        raise ApiFailure("VALIDATION_FAILED", "请填写答案")
    result = algorithm().grade_business_answer(row.data["public_template"], body)
    result["check_id"] = row.id
    result["coverage"] = deepcopy(row.data["public_template"]["scope"]["coverage"])
    data = {**deepcopy(row.data), "answer": deepcopy(body), "outcome": result}
    if row.goal_id:
        goal = owned_goal(s, owner, row.goal_id)
        if goal.goal_version != data["goal_version"] or goal.graph_version != data["graph_version"]:
            data["scope_match"] = "unmatched"
            data["warnings"].append("关联目标或地图已更新，保留原题目范围与练习结果。")
    row.status, row.data, row.updated_at = "answered", data, timestamp()
    return view(row)


def decline(s, owner, id):
    row = owned(s, owner, id, True)
    if row.status == "answered":
        raise ApiFailure("VERSION_CONFLICT", "已提交的答案不能改为跳过", 409)
    row.status, row.updated_at = "declined", timestamp()
    return view(row)


def patch_rules(s, owner, id):
    row = s.scalar(select(Patch).where(Patch.id == id, Patch.owner_id == owner))
    if row is None:
        raise ApiFailure("NOT_FOUND", "找不到候选", 404)
    goal = owned_goal(s, owner, row.goal_id)
    _modules()
    from skillsmap_algorithms.graph_evolution.rule_review import review_candidate_rules
    from packages.contracts.api.validation import SCHEMA
    candidate = {k: deepcopy(v) for k, v in row.data.items() if k in SCHEMA["$defs"]["PatchCandidate"]["properties"]}
    candidate["method_version"] = "server-local-rule-review"
    result = review_candidate_rules(candidate, goal=goal_payload(goal), base_graph=current_graph(s, goal))
    validate(result, "RuleReview")
    return result
