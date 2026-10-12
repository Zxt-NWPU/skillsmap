"""Scoped checks, opt-in independent observation, and append-only evidence."""
from copy import deepcopy
import hashlib
import hmac
import json
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.core.contracts import validate
from skillsmap.models.entities import FormalCheck, LearnerEvent, User
from skillsmap.services.graph_service import check_base
from skillsmap.services.capability_transfers import node_snapshot
from skillsmap.services.rule_practice import algorithm, matched_scope
from skillsmap.services.human_reviews import dependencies_for


def owned(s, user, id, settings, lock=False, observer=False):
    query = select(FormalCheck).where(FormalCheck.id == id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = s.scalar(query)
    if row is None or (row.owner_id != user and row.observer_id != user):
        raise ApiFailure("NOT_FOUND", "找不到检查", 404)
    if observer or row.owner_id != user:
        dependencies_for(s, user, settings)
        if row.observer_id != user or row.owner_id == user:
            raise ApiFailure("NOT_FOUND", "没有独立检查审核权限", 404)
    return row


def view(row, user=None):
    d = row.data
    value = {k: deepcopy(d[k]) for k in ("goal_id", "node_id", "goal_version", "graph_version",
        "answer", "outcome", "event_ids", "created_at", "warnings")}
    value.update(check_id=row.id, check_version=d["check_version"], updated_at=row.updated_at,
        check={**deepcopy(d["public_template"]), "check_id": row.id, "status": row.status},
        observer_assigned=bool(row.observer_id), can_review=bool(user and user==row.observer_id),
        review_materials=deepcopy(d.get("review_materials")) if user == row.observer_id else None)
    validate(value, "FormalCheckRecord")
    return value


def start(s, owner, body, settings, custom=False):
    goal, node = node_snapshot(s, owner, body["goal_id"], body["node_id"], True)
    if body["scope"] != node["scope"]:
        raise ApiFailure("VALIDATION_FAILED", "检查范围必须来自当前节点，不能由浏览器替换")
    observer = None
    username = body.get("observer_username")
    if username:
        observer = s.scalar(select(User).where(User.username == username.casefold()))
        if observer is None:
            raise ApiFailure("NOT_FOUND", "找不到可授权的审核者", 404)
        dependencies_for(s, observer.id, settings)
        if observer.id == owner:
            raise ApiFailure("VALIDATION_FAILED", "独立审核者必须是另一位用户")
    if custom:
        if not observer:
            raise ApiFailure("VALIDATION_FAILED", "自定义检查需要明确授权另一位审核者出题")
        check = dict(check_id="custom-pending", scope=deepcopy(node["scope"]), question="等待指定审核者为此范围编写题目。",
            choices=[], rubric_version="pending", status="draft", grading_mode="human_reviewed")
    else:
        matches = [c for c in algorithm().get_practice_checks() if matched_scope(node["scope"], c["scope"])
            and node["scope"]["context"] == c["scope"]["context"]]
        if not matches:
            raise ApiFailure("SOURCE_INSUFFICIENT", "此范围没有已编写规则题；可授权审核者创建自定义检查", 422)
        check = matches[0]
    now = timestamp()
    d = dict(goal_id=goal.id, node_id=node["node_id"], goal_version=goal.goal_version, graph_version=goal.graph_version,
        public_template=check, answer=None, outcome=None, event_ids=[], created_at=now, check_version=1,
        warnings=["普通作答独立性未知；帮助作答保留assisted，独立验证需要另一位授权观察者。"],
        custom=custom, node_scope=deepcopy(node["scope"]))
    row = FormalCheck(id=new_id(), owner_id=owner, goal_id=goal.id,
        observer_id=observer.id if observer else None, status="draft" if custom else "offered", data=d, updated_at=now)
    s.add(row)
    return view(row, owner)


def question(s, observer, id, value, settings):
    row = owned(s, observer, id, settings, True, True)
    if row.status != "draft" or row.data["check_version"] != value["base_check_version"]:
        raise ApiFailure("VERSION_CONFLICT", "题目已更新或开始作答", 409)
    goal, _ = node_snapshot(s, row.owner_id, row.goal_id, row.data["node_id"], True)
    check_base(goal, row.data["goal_version"], row.data["graph_version"])
    material = {k: deepcopy(value[k]) for k in ("rubric", "reference_answer", "sources")}
    if any(not text.strip() for text in value["rubric"]) or not value["question"].strip():
        raise ApiFailure("VALIDATION_FAILED", "题目与评分标准不能为空")
    version = "human-" + hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]
    public = {**row.data["public_template"], "question": value["question"], "choices": value["choices"], "rubric_version": version}
    row.data = {**deepcopy(row.data), "public_template": public, "review_materials": material,
        "question_author_id": observer, "check_version": row.data["check_version"] + 1}
    row.status, row.updated_at = "offered", timestamp()
    return view(row, observer)


def append_event(s, row, outcome, supersedes=None, note="范围检查；独立性与评分方式见记录"):
    now = timestamp()
    value = dict(event_id=new_id(), goal_id=row.goal_id, node_id=row.data["node_id"],
        scope=deepcopy(row.data["public_template"]["scope"]), kind="assessment", note=note,
        occurred_at=now, recorded_at=now, supersedes_event_id=supersedes, assessment=deepcopy(outcome))
    validate(value, "LearnerEvent")
    s.add(LearnerEvent(id=value["event_id"], owner_id=row.owner_id, goal_id=row.goal_id, data=value, recorded_at=now))
    return value


def answer(s, owner, id, body, settings):
    row = owned(s, owner, id, settings, True)
    if row.owner_id != owner or row.status != "offered":
        raise ApiFailure("VERSION_CONFLICT", "检查尚未出题或已提交", 409)
    goal, _ = node_snapshot(s, owner, row.goal_id, row.data["node_id"], True)
    check_base(goal, row.data["goal_version"], row.data["graph_version"])
    if not body["answer"].strip():
        raise ApiFailure("VALIDATION_FAILED", "答案不能为空")
    if row.data["custom"]:
        result = dict(check_id=row.id, rubric_version=row.data["public_template"]["rubric_version"],
            result="inconclusive", grading_mode="human_reviewed", independence="assisted" if body["help_used"] in {"tutor", "external"} else "unknown",
            coverage=deepcopy(row.data["public_template"]["scope"]["coverage"]))
    else:
        result = algorithm().grade_business_answer(row.data["public_template"], body)
        result["check_id"] = row.id
    event = append_event(s, row, result)
    row.data = {**deepcopy(row.data), "answer": deepcopy(body), "outcome": result,
        "event_ids": [event["event_id"]], "check_version": row.data["check_version"] + 1}
    row.status, row.updated_at = "answered", timestamp()
    return event


def decline(s, owner, id, settings):
    row = owned(s, owner, id, settings, True)
    if row.owner_id != owner or row.status == "answered":
        raise ApiFailure("VERSION_CONFLICT", "不能拒绝已完成或他人的检查", 409)
    row.status, row.updated_at = "declined", timestamp()
    row.data = {**deepcopy(row.data), "check_version": row.data["check_version"] + 1}
    return view(row, owner)["check"]


def signature(value, settings):
    return hmac.new(settings.human_review_key.encode(), json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode(), hashlib.sha256).hexdigest()


def review(s, reviewer, id, body, settings):
    row = owned(s, reviewer, id, settings, True, True)
    if row.status != "answered" or row.data.get("attestation") or row.data["check_version"] != body["base_check_version"]:
        raise ApiFailure("VERSION_CONFLICT", "检查尚未作答、已审核或版本变化", 409)
    if not body["explanation"].strip():
        raise ApiFailure("VALIDATION_FAILED", "请说明逐项评分和观察依据")
    result = deepcopy(row.data["outcome"])
    if not row.data["custom"] and body["result"] != result["result"]:
        raise ApiFailure("VALIDATION_FAILED", "规则题只允许确认观察，不能覆盖规则评分")
    result["result"] = body["result"]
    if row.data["answer"]["help_used"] in {"tutor", "external"}:
        if body["observed_independently"]:
            raise ApiFailure("VALIDATION_FAILED", "已使用帮助的作答不能改为独立")
        result["independence"] = "assisted"
    elif body["observed_independently"] and row.data["answer"]["help_used"] == "none_reported":
        result["independence"] = "independent"
    else:
        result["independence"] = "unknown"
    event = append_event(s, row, result, row.data["event_ids"][-1], "授权观察者复核：" + body["explanation"])
    binding = dict(event=event, check_id=row.id, answer=row.data["answer"], reviewer_id=reviewer,
        question=row.data["public_template"], review_materials=row.data.get("review_materials"),
        rubric_version=result["rubric_version"], explanation=body["explanation"])
    row.data = {**deepcopy(row.data), "outcome": result, "event_ids": [*row.data["event_ids"], event["event_id"]],
        "attestation": {"binding": binding, "signature": signature(binding, settings)},
        "check_version": row.data["check_version"] + 1}
    row.updated_at = timestamp()
    return view(row, reviewer)


def trusted_ids(s, owner, events, settings):
    by_id = {e["event_id"]: e for e in events}
    superseded = {e.get('supersedes_event_id') for e in events}
    result = set()
    if not settings or not settings.human_review_key:
        return result
    goals={e['goal_id'] for e in events}
    if not goals:return result
    for row in s.scalars(select(FormalCheck).where(FormalCheck.owner_id == owner, FormalCheck.status == "answered", FormalCheck.goal_id.in_(goals))):
        attestation = row.data.get("attestation")
        if not attestation:
            continue
        binding = attestation["binding"]
        try:
            dependencies_for(s, binding["reviewer_id"], settings)
            goal, node = node_snapshot(s, owner, row.goal_id, row.data['node_id'])
            check_base(goal, row.data['goal_version'], row.data['graph_version'])
            event_id = binding['event']['event_id']
            if (binding["reviewer_id"] != row.observer_id or binding["reviewer_id"] == owner
                or event_id in superseded or row.data['node_scope'] != node['scope']
                or row.data['event_ids'][-1] != event_id
                or binding['event']['goal_id'] != goal.id or binding['event']['node_id'] != node['node_id']
                or binding['event']['scope'] != node['scope']
                or binding['event']['assessment'] != row.data['outcome']
                or binding['rubric_version'] != row.data['public_template']['rubric_version']
                or binding["event"] != by_id.get(binding["event"]["event_id"])
                or binding["answer"] != row.data["answer"] or binding["question"] != row.data["public_template"]
                or binding.get("review_materials") != row.data.get("review_materials")):
                continue
            if hmac.compare_digest(attestation["signature"], signature(binding, settings)):
                result.add(binding["event"]["event_id"])
        except (ApiFailure, KeyError, TypeError, IndexError):
            continue
    return result
