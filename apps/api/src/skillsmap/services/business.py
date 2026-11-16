from copy import deepcopy
from sqlalchemy import select
from skillsmap.models.entities import Goal, GraphVersion, Patch, LearnerEvent, View, Job
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import (
    goal_payload,
    revision,
    current_graph,
    check_base,
    apply_operations,
)
from skillsmap.services.jobs import job_payload
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.core.contracts import validate


class BusinessService:
    def __init__(self, settings, review_dependencies=None):
        self.settings = settings
        self.review_dependencies = review_dependencies

    def create_goal(self, s, owner, body):
        goal = Goal(
            id=new_id(),
            owner_id=owner,
            goal_version=1,
            graph_version=0,
            spec=deepcopy(body),
            status="draft",
            created_at=timestamp(),
        )
        s.add(goal)
        s.flush()
        revision(s, goal)
        return goal_payload(goal)

    def revise_goal(self, s, owner, id, body):
        goal = owned_goal(s, owner, id, True)
        if goal.goal_version != body["base_goal_version"]:
            check_base(goal, body["base_goal_version"], goal.graph_version)
        goal.goal_version += 1
        goal.spec = deepcopy(body["spec"])
        goal.status = "confirmed" if body["confirm"] else "draft"
        goal.confirmed_at = timestamp() if body["confirm"] else None
        revision(s, goal)
        return goal_payload(goal)

    def queue(self, s, owner, id, body, initial=False, *, working_patch_id=None):
        if self.settings.algorithm_mode == "not_configured":
            raise ApiFailure("JOB_FAILED", "尚未配置算法适配器", 503)
        goal = owned_goal(s, owner, id, True)
        check_base(goal, body["base_goal_version"], body["base_graph_version"])
        if goal.status != "confirmed":
            raise ApiFailure("VALIDATION_FAILED", "请先确认目标边界")
        if not initial and "working_patch_id" in body:
            from skillsmap.services.agent_workspace import working_graph
            _, actual_patch = working_graph(s, owner, goal)
            if actual_patch != body["working_patch_id"]:
                raise ApiFailure('VERSION_CONFLICT', '地图已更新，请刷新后再补充', 409)
            working_patch_id = body["working_patch_id"]
        graph = current_graph(s, goal)
        formal_graph = deepcopy(graph)
        if working_patch_id:
            from skillsmap.services.agent_workspace import working_graph
            graph, actual_patch = working_graph(s, owner, goal)
            if actual_patch != working_patch_id:
                raise ApiFailure('VERSION_CONFLICT', '地图已更新，我会基于当前地图继续', 409)
            if s.scalar(select(Job.id).where(Job.owner_id == owner, Job.goal_id == id, Job.status.in_(['queued','running']))):
                raise ApiFailure('RATE_LIMITED', '地图正在更新，完成后继续', 429, True)
        if initial and graph:
            raise ApiFailure(
                "VERSION_CONFLICT",
                "已有地图，请使用修订流程",
                409,
                False,
                goal.goal_version,
                goal.graph_version,
            )
        kind = "initial" if initial else body["kind"]
        if kind not in ("initial", "expand", "manual", "rollback"):
            raise ApiFailure(
                "VALIDATION_FAILED", "当前阶段支持生成、细分、手动补充与回退"
            )
        node_id = None if initial else body["node_id"]
        if kind in ("expand", "manual") and (
            not graph or node_id not in [n["node_id"] for n in graph["nodes"]]
        ):
            raise ApiFailure("NOT_FOUND", "找不到节点", 404)
        payload = dict(
            goal=goal_payload(goal),
            graph=graph,
            kind=kind,
            node_id=node_id,
            instruction="按已确认目标生成候选" if initial else body["instruction"],
            algorithm_mode=self.settings.algorithm_mode,
        )
        if working_patch_id:
            payload.update(working_base_patch_id=working_patch_id, formal_graph=formal_graph)
        if self.settings.algorithm_mode == "member_b_live":
            from skillsmap.integrations.ai_provider import AIRuntime
            runtime=AIRuntime(self.settings)
            payload["generation_provider"]={"provider_id":runtime.provider_id,"model":runtime.text_model}
            payload["search_allowed"]=self.settings.graph_search_enabled
        if kind == "rollback":
            target = s.scalar(
                select(GraphVersion).where(
                    GraphVersion.goal_id == id,
                    GraphVersion.version == body["target_graph_version"],
                )
            )
            if target is None:
                raise ApiFailure("NOT_FOUND", "找不到历史版本", 404)
            if target.version == goal.graph_version:
                raise ApiFailure("VALIDATION_FAILED", "当前就是该版本")
            payload["target_graph"] = deepcopy(target.data)
        job = Job(
            id=new_id(),
            owner_id=owner,
            goal_id=id,
            status="queued",
            payload=payload,
            lease_until=0,
            created_at=timestamp(),
        )
        s.add(job)
        return job_payload(job)

    def decision(self, s, owner, id, body, accept):
        # Lock the goal first for consistent order across accept and goal revision.
        initial = s.scalar(select(Patch).where(Patch.id == id, Patch.owner_id == owner))
        if initial is None:
            raise ApiFailure("NOT_FOUND", "找不到候选", 404)
        goal = owned_goal(s, owner, initial.goal_id, True)
        patch = s.scalar(
            select(Patch)
            .where(Patch.id == id, Patch.owner_id == owner)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not accept:
            if patch.status == "proposed":
                patch.status = "rejected"
                patch.data = {**patch.data, "status": "rejected"}
            return deepcopy(patch.data)
        if patch.status != "proposed":
            raise ApiFailure("PATCH_NOT_PENDING", "候选已经处理，请刷新地图", 409)
        check_base(goal, body["base_goal_version"], body["base_graph_version"])
        check_base(
            goal, patch.data["base_goal_version"], patch.data["base_graph_version"]
        )
        if goal.status != "confirmed":
            raise ApiFailure("VALIDATION_FAILED", "目标尚未确认")
        if patch.data["validation"]["structural"] != "passed" or patch.data["validation"]["semantic"] == "failed":
            raise ApiFailure("INVALID_GRAPH", "候选尚未通过校验")
        if patch.data["content_status"] != "mock":
            from skillsmap.services.candidate_reviews import ensure_publication
            ensure_publication(s,patch,goal,self.review_dependencies,self.settings)
        elif patch.data["validation"]["semantic"] != "passed":
            raise ApiFailure("INVALID_GRAPH", "模拟候选尚未通过校验")
        if patch.data["content_status"] == "mock" and not self.settings.enable_mock:
            raise ApiFailure("INVALID_GRAPH", "当前环境不允许模拟候选")
        if patch.data["warnings"] and not body["acknowledge_warnings"]:
            raise ApiFailure("SOURCE_INSUFFICIENT", "请先确认候选的来源与模拟提示")
        graph = apply_operations(goal, current_graph(s, goal), patch.data)
        s.add(
            GraphVersion(
                id=f'{goal.id}:{graph["graph_version"]}',
                goal_id=goal.id,
                version=graph["graph_version"],
                data=graph,
                created_at=timestamp(),
            )
        )
        goal.graph_version = graph["graph_version"]
        patch.status = "accepted"
        patch.accepted_version = goal.graph_version
        patch.data = {**patch.data, "status": "accepted"}
        return graph

    def self_report(self, s, owner, body):
        goal = owned_goal(s, owner, body["goal_id"], True)
        coverage = body["scope"]["coverage"]
        if (not body["note"].strip() or any(not part.strip() for part in coverage)
                or len(coverage) != len(set(coverage))):
            raise ApiFailure("VALIDATION_FAILED", "请填写学习说明，范围不能重复或为空")
        if body["node_id"]:
            versions = s.scalars(
                select(GraphVersion).where(GraphVersion.goal_id == goal.id)
                .order_by(GraphVersion.version.desc())
            ).all()
            nodes = [
                    n
                    for version in versions
                    for n in version.data["nodes"]
                    if n["node_id"] == body["node_id"]
            ]
            if not nodes:
                raise ApiFailure("NOT_FOUND", "找不到当前或历史节点", 404)
            if not any(body["scope"]["capability_id"] == node["scope"]["capability_id"] for node in nodes):
                raise ApiFailure("VALIDATION_FAILED", "能力身份须先完成范围对齐")
        elif body["scope"]["capability_id"] is not None:
            raise ApiFailure("VALIDATION_FAILED", "未对齐的自述须使用未知能力身份")
        if body["supersedes_event_id"]:
            old = s.scalar(
                select(LearnerEvent).where(
                    LearnerEvent.id == body["supersedes_event_id"],
                    LearnerEvent.owner_id == owner,
                )
            )
            if old is None or old.data["kind"] != "self_report":
                raise ApiFailure("NOT_FOUND", "找不到可更正的自述", 404)
            if old.goal_id != goal.id:
                raise ApiFailure("VALIDATION_FAILED", "更正须归属同一目标")
            # The goal lock serializes corrections and idempotency replay runs before
            # this service. A different request cannot fork an already retired event.
            if any(event.data.get("supersedes_event_id") == old.id for event in
                   s.scalars(select(LearnerEvent).where(LearnerEvent.goal_id == goal.id,
                                                        LearnerEvent.owner_id == owner))):
                raise ApiFailure("VERSION_CONFLICT", "这条自述已被更正，请刷新后选择最新记录", 409)
        data = {
            **deepcopy(body),
            "event_id": new_id(),
            "kind": "self_report",
            "assessment": None,
            "recorded_at": timestamp(),
        }
        validate(data, "LearnerEvent")
        s.add(
            LearnerEvent(
                id=data["event_id"],
                owner_id=owner,
                goal_id=goal.id,
                data=data,
                recorded_at=data["recorded_at"],
            )
        )
        return data

    def update_view(self, s, owner, id, body):
        goal = owned_goal(s, owner, id, True)
        view = s.get(View, id)
        version = view.version if view else 0
        if (
            version != body["base_view_version"]
            or body["state"]["view_version"] != body["base_view_version"]
        ):
            raise ApiFailure("VERSION_CONFLICT", "视图已更新，请重新读取", 409)
        allowed = {
            n["node_id"]
            for g in s.scalars(
                select(GraphVersion).where(GraphVersion.goal_id == id)
            ).all()
            for n in g.data["nodes"]
        }
        from skillsmap.services.agent_workspace import working_graph
        working, _ = working_graph(s, owner, goal)
        allowed.update(n['node_id'] for n in (working or {}).get('nodes', []))
        groups=[body['state']['positions'],*[v['positions'] for v in body['state'].get('layouts',{}).values()]]
        if any(p["node_id"] not in allowed for group in groups for p in group) or (
            body["state"]["focused_node_id"]
            and body["state"]["focused_node_id"] not in allowed
        ):
            raise ApiFailure("VALIDATION_FAILED", "视图引用了未知节点")
        for positions in groups:
            ids = [p["node_id"] for p in positions]
            if len(ids) != len(set(ids)):
                raise ApiFailure("VALIDATION_FAILED", "节点坐标重复")
        data = {**deepcopy(body["state"]), "view_version": version + 1}
        if view:
            view.version = version + 1
            view.data = data
        else:
            s.add(View(goal_id=id, version=1, data=data))
        return data
