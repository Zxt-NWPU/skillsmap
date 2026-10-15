"""Combine owned maps as independent branches, without transferring mastery."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, new_id
from skillsmap.models.entities import AgentRun, AgentConversation, Job
from skillsmap.repositories.database import owned_goal
from skillsmap.services.agent_workspace import working_graph, graph_diff
from skillsmap.services.graph_commands import commit
from skillsmap.services.graph_service import check_base


def merge(s, owner, target_id, body):
    source_id = body['source_goal_id']
    if source_id == target_id:
        raise ApiFailure('VALIDATION_FAILED', '请选择另一张地图', 422)
    # Stable lock order for opposite-direction requests. All source snapshots and
    # the destination append are inspected inside the same write transaction.
    goals = {id: owned_goal(s, owner, id, True) for id in sorted((target_id, source_id))}
    target, source = goals[target_id], goals[source_id]
    if source.status == 'archived' or target.status == 'archived':
        raise ApiFailure('VALIDATION_FAILED', '请先恢复地图再合并', 422)
    if target.spec['domain'].strip().casefold() != source.spec['domain'].strip().casefold():
        raise ApiFailure('VALIDATION_FAILED', '请选择同领域的地图', 422)
    check_base(source, body['source_goal_version'], body['source_graph_version'])
    check_base(target, body['base_goal_version'], body['base_graph_version'])
    before, target_patch = working_graph(s, owner, target)
    incoming, source_patch = working_graph(s, owner, source)
    if target_patch != body['working_patch_id'] or source_patch != body['source_working_patch_id']:
        raise ApiFailure('VERSION_CONFLICT', '地图已更新，请重新选择后合并', 409)
    ids = (target_id, source_id)
    if (s.scalar(select(Job.id).where(Job.goal_id.in_(ids), Job.status.in_(['queued', 'running']))) or
        s.scalar(select(AgentRun.id).join(AgentConversation, AgentRun.conversation_id == AgentConversation.id).where(
                                        AgentRun.owner_id == owner, AgentConversation.goal_id.in_(ids),
                                        AgentRun.status.in_(['queued', 'running'])))):
        raise ApiFailure('RATE_LIMITED', '地图正在更新，请稍后再合并', 429, True)
    if not before or not incoming:
        raise ApiFailure('VALIDATION_FAILED', '两张地图都准备好后即可合并', 422)
    existing_ids = {n['node_id'] for n in before['nodes']}
    for job in s.scalars(select(Job).where(Job.owner_id == owner, Job.goal_id == target_id,
                                          Job.status == 'succeeded')):
        provenance = job.payload.get('map_merge', {})
        if provenance.get('source_goal_id') == source_id and provenance.get('imported_root_id') in existing_ids:
            raise ApiFailure('VALIDATION_FAILED', '这张地图已合并到当前领域', 422)
    roots = [n for n in before['nodes'] if n['kind'] == 'goal']
    source_roots = [n for n in incoming['nodes'] if n['kind'] == 'goal']
    if len(roots) != 1 or len(source_roots) != 1:
        raise ApiFailure('INVALID_GRAPH', '地图结构暂时无法合并，请稍后重试', 422)
    # Never identify concepts by title or copy evidence identity. Every imported
    # node has a fresh ID and local scope; original events/threads stay untouched.
    node_ids = {n['node_id']: new_id() for n in incoming['nodes']}
    source_ids = {r['source_id']: new_id() for r in incoming['sources']}
    group_ids = {}
    after = deepcopy(before)
    for original in incoming['nodes']:
        node = deepcopy(original)
        node['node_id'] = node_ids[original['node_id']]
        node['scope']['capability_id'] = None
        node['evidence_refs'] = [source_ids[id] for id in node['evidence_refs']]
        if node['kind'] == 'goal':node['kind'] = 'topic'
        after['nodes'].append(node)
    for original in incoming['edges']:
        edge = deepcopy(original)
        edge.update(edge_id=new_id(), source_id=node_ids[original['source_id']],
                    target_id=node_ids[original['target_id']],
                    evidence_refs=[source_ids[id] for id in original['evidence_refs']])
        group = edge.get('prerequisite_group')
        if group:
            group['group_id'] = group_ids.setdefault(group['group_id'], new_id())
        after['edges'].append(edge)
    after['edges'].append(dict(edge_id=new_id(), source_id=roots[0]['node_id'],
        target_id=node_ids[source_roots[0]['node_id']], relation='composition',
        requirement='optional', prerequisite_group=None, evidence_refs=[]))
    sources = deepcopy(before['sources']) + [dict(deepcopy(r), source_id=source_ids[r['source_id']])
                                           for r in incoming['sources']]
    result = commit(s, owner, target_id, dict(base_goal_version=body['base_goal_version'],
        base_graph_version=body['base_graph_version'], working_patch_id=target_patch,
        operations=graph_diff(before, after), sources=sources,
        reason='合并地图「'+source.spec['title']+'」；原领域和学习记录保留，同名节点分别保留。'))
    job = s.get(Job, result['job_id'])
    job.payload = {**job.payload, 'map_merge': dict(source_goal_id=source_id,
        source_goal_version=source.goal_version, source_graph_version=source.graph_version,
        source_working_patch_id=source_patch, imported_root_id=node_ids[source_roots[0]['node_id']])}
    return result
