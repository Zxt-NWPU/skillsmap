"""Authorized event ledger, shared next-step plan and supplied-source ranking."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.models.entities import LearnerEvent
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import current_graph
from skillsmap.core.errors import ApiFailure
from skillsmap.core.contracts import validate

def _rule_learning_context(s,owner,goal_id,node_id=None,settings=None):
    goal=owned_goal(s,owner,goal_id)
    graph=current_graph(s,goal)
    if not graph:raise ApiFailure("NOT_FOUND","目标还没有正式地图",404)
    node=next((n for n in graph["nodes"] if n["node_id"]==node_id),None) if node_id else None
    if node_id and node is None:raise ApiFailure("NOT_FOUND","找不到节点",404)
    from skillsmap.services.learning_algorithm_context import algorithm_context
    context=algorithm_context(s,owner,goal,graph,settings,node_id=node_id)
    result=dict(goal_id=goal_id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        **{k:context[k] for k in ('history_cutoff','event_count','ledger','plan','resources','unmapped_events')},
        node_titles={n["node_id"]:n["title"] for n in graph["nodes"]},warnings=context['warnings'])
    from skillsmap.services.learner_position import read
    result['learner_state']=read(s,owner,goal,graph)
    validate(result,"LearningWorkspace")
    return result


def learning_context(s,owner,goal_id,node_id=None,settings=None):
    """Restore Agent plans and feedback without paying on a page/tab read."""
    from skillsmap.models.entities import AgentConversation
    from skillsmap.services.agent_workspace import working_graph,saved_artifacts,ability_observations
    goal=owned_goal(s,owner,goal_id)
    threads=list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner,AgentConversation.goal_id==goal_id)))
    if goal.graph_version and not any(row.data.get('autonomous') for row in threads):
        return _rule_learning_context(s,owner,goal_id,node_id,settings)
    graph,patch_id=working_graph(s,owner,goal)
    if node_id and not any(n['node_id']==node_id for n in (graph or {}).get('nodes',[])):
        raise ApiFailure('NOT_FOUND','找不到节点',404)
    artifacts=saved_artifacts(s,owner,goal_id)
    rows=list(s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==owner,LearnerEvent.goal_id==goal_id).order_by(LearnerEvent.recorded_at.desc(),LearnerEvent.id).limit(41)))
    plan=artifacts['learning_plan']
    from skillsmap.services.agent_resources import node_resources
    links=node_resources(threads,graph,node_id)
    stale=bool(plan and (plan['goal_version']!=goal.goal_version or plan['graph_version']!=goal.graph_version or
        plan['working_patch_id']!=patch_id or plan['event_refs']!=[row.id for row in rows[:40]]))
    from skillsmap.services.learning_algorithm_context import algorithm_context
    context=algorithm_context(s,owner,goal,graph,settings,working_patch_id=patch_id,
                              node_id=node_id,saved_plan=plan if not stale else None)
    result=dict(goal_id=goal_id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        working_patch_id=patch_id,**{k:context[k] for k in ('history_cutoff','event_count','ledger','plan','resources','unmapped_events','warnings')},
        node_resources=links,node_titles={n['node_id']:n['title'] for n in (graph or {}).get('nodes',[])},
        agent_plan=plan,agent_plan_stale=stale,agent_practices=artifacts['practices'],agent_abilities=ability_observations(s,owner))
    from skillsmap.services.learner_position import read
    result['learner_state']=read(s,owner,goal,graph)
    validate(result,'LearningWorkspace')
    return result
