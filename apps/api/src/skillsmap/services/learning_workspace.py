"""Authorized event ledger, shared next-step plan and supplied-source ranking."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.models.entities import LearnerEvent
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import goal_payload,current_graph
from skillsmap.core.errors import ApiFailure,timestamp
from skillsmap.core.contracts import validate
from skillsmap.integrations.member_b_algorithm import _modules

def _rule_learning_context(s,owner,goal_id,node_id=None):
    goal=owned_goal(s,owner,goal_id)
    graph=current_graph(s,goal)
    if not graph:raise ApiFailure("NOT_FOUND","目标还没有正式地图",404)
    node=next((n for n in graph["nodes"] if n["node_id"]==node_id),None) if node_id else None
    if node_id and node is None:raise ApiFailure("NOT_FOUND","找不到节点",404)
    rows=list(s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==owner).order_by(LearnerEvent.recorded_at,LearnerEvent.id).limit(10001)))
    if len(rows)>10000:raise ApiFailure("VALIDATION_FAILED","学习记录数量超过当前规划范围")
    _modules()
    from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business
    from skillsmap_algorithms.planning.api import plan_next_actions
    from skillsmap_algorithms.resource_ranking.api import rank_resources
    cutoff=timestamp()
    # An unaligned self-report may have an empty scope in the public contract.
    # Keep it in history, but do not fabricate scope to fit B's strict adapter.
    aligned=[deepcopy(r.data) for r in rows if r.data["scope"]["coverage"] and r.data["scope"]["context"]]
    unmapped=[deepcopy(r.data) for r in rows if not r.data["scope"]["coverage"] or not r.data["scope"]["context"]]
    ledger=build_learner_state_from_business(aligned,graph,cutoff)
    unmapped_ids=set(ledger.get("unmapped_event_refs",[])) | {event["event_id"] for event in unmapped}
    unmapped=[deepcopy(r.data) for r in rows if r.id in unmapped_ids]
    plan=plan_next_actions(dict(goal=goal_payload(goal),graph=graph,capability_state=ledger))
    references=set(node.get("evidence_refs",[])) if node else set()
    resources=[dict(resource_id=source["source_id"],url=source["url"],type="other",platform="外部来源",
        title=source["title"],difficulty="unknown",quality_basis=[],
        verification_status=source["verification_status"],checked_at=source["checked_at"])
        for source in graph.get("sources",[]) if not node or source["source_id"] in references]
    ranking=rank_resources(dict(target_node_id=node_id,target_node=node or {},graph=graph,
        available_resources=[{"resource":r,"match_context":{"node_ids":[node_id]}} for r in resources],capability_state=ledger)) if node else {"items":[],"warnings":[]}
    ranked=ranking["items"]
    result=dict(goal_id=goal_id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        history_cutoff=cutoff,event_count=len(rows),ledger=ledger,plan=plan,resources=ranked,
        node_titles={n["node_id"]:n["title"] for n in graph["nodes"]},unmapped_events=unmapped,
        warnings=["仅使用服务端已有资料；来源可访问不代表内容已审核。","自述与无可信观测的作答不作为独立掌握。"])
    validate(result,"LearningWorkspace")
    return result


def learning_context(s,owner,goal_id,node_id=None):
    """Restore Agent plans and feedback without paying on a page/tab read."""
    from skillsmap.models.entities import AgentConversation
    from skillsmap.services.agent_workspace import working_graph,saved_artifacts,ability_observations
    goal=owned_goal(s,owner,goal_id)
    threads=list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner,AgentConversation.goal_id==goal_id)))
    if goal.graph_version and not any(row.data.get('autonomous') for row in threads):
        return _rule_learning_context(s,owner,goal_id,node_id)
    graph,patch_id=working_graph(s,owner,goal)
    if node_id and not any(n['node_id']==node_id for n in (graph or {}).get('nodes',[])):
        raise ApiFailure('NOT_FOUND','找不到节点',404)
    artifacts=saved_artifacts(s,owner,goal_id)
    rows=list(s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==owner).order_by(LearnerEvent.recorded_at.desc(),LearnerEvent.id).limit(41)))
    events=[deepcopy(row.data) for row in rows[:40]]
    plan=artifacts['learning_plan']
    stale=bool(plan and (plan['goal_version']!=goal.goal_version or plan['graph_version']!=goal.graph_version or
        plan['working_patch_id']!=patch_id or plan['event_refs']!=[row.id for row in rows[:40]]))
    result=dict(goal_id=goal_id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        working_patch_id=patch_id,history_cutoff=timestamp(),event_count=len(rows[:40]),
        ledger={},plan={},resources=[],node_titles={n['node_id']:n['title'] for n in (graph or {}).get('nodes',[])},
        unmapped_events=events,warnings=['当前建议是AI学习安排，不是掌握证据。']+(['仅展示最近40条记录。'] if len(rows)>40 else []),
        agent_plan=plan,agent_plan_stale=stale,agent_practices=artifacts['practices'],agent_abilities=ability_observations(s,owner))
    validate(result,'LearningWorkspace')
    return result
