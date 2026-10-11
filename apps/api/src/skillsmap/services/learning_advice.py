"""One authorized history/graph snapshot drives ledger, planning and ranking."""
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.core.contracts import validate
from skillsmap.repositories.database import owned_goal
from skillsmap.models.entities import LearnerEvent
from skillsmap.services.graph_service import current_graph, goal_payload
from skillsmap.integrations.member_b_algorithm import _modules


def advice(s, owner, goal_id, settings=None):
    goal = owned_goal(s, owner, goal_id)
    graph = current_graph(s, goal)
    now = timestamp()
    value = dict(goal_id=goal.id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        history_cutoff=now,summary="尚无正式地图，请先生成并审阅候选。",states=[],actions=[],resources=[],unmapped_event_ids=[],warnings=[])
    if not graph:
        return value
    _modules()
    from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business
    from skillsmap_algorithms.planning.api import plan_next_actions
    from skillsmap_algorithms.resource_ranking.api import rank_resources
    rows = s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==owner, LearnerEvent.goal_id==goal_id)
        .order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)).all()
    if len(rows)>10000:
        raise ApiFailure("VALIDATION_FAILED","记录过多，需使用分批账本服务，不能截断计算")
    # This service has no independently observed assessment events. Browser
    # assertions and practice results must never become trusted IDs.
    import hashlib
    # Anonymous capability IDs get a server-local goal/node namespace only.
    # Never infer global/cross-goal identity from a title or browser assertion.
    local_ids={node['node_id']:'local-'+hashlib.sha256((goal.id+'\0'+node['node_id']).encode()).hexdigest()[:32]
        for node in graph['nodes'] if not node['scope'].get('capability_id')}
    from skillsmap.services.formal_checks import trusted_ids
    from skillsmap.services.capability_transfers import active_inputs, reviewed
    from skillsmap_algorithms.learner_modeling.transfers import project_events
    events = [row.data for row in rows]
    trusted = trusted_ids(s, owner, events, settings)
    origins, transfer_warnings = {}, []
    links, transfer_warnings = active_inputs(s, owner, goal, graph)
    by_goal = {}
    for link in links:
        if link.source_goal_id not in by_goal:
            source_rows=s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==owner,LearnerEvent.goal_id==link.source_goal_id)
                .order_by(LearnerEvent.recorded_at,LearnerEvent.id).limit(10001)).all()
            if len(source_rows)>10000:raise ApiFailure('VALIDATION_FAILED','来源记录过多，不能截断复用')
            by_goal[link.source_goal_id]=[r.data for r in source_rows]
        source_events=by_goal[link.source_goal_id]
        target_id=link.data['target_node_id']
        mapped, checked, refs=project_events(source_events,transfer_id=link.id,source_node_id=link.data['source_node_id'],
            source_scope=link.data['source_scope'],target_node_id=target_id,target_scope=link.data['target_scope'],
            target_identity=link.data['target_scope'].get('capability_id') or local_ids[target_id],
            reviewed=reviewed(link,s,settings),trusted_event_ids=trusted_ids(s,owner,source_events,settings),history_cutoff=now)
        events.extend(mapped);trusted.update(checked);origins.update(refs)
    if len(events)>20000:raise ApiFailure('VALIDATION_FAILED','映射后的记录过多，需要分批账本服务')
    events.sort(key=lambda e:(e['recorded_at'],e['event_id']))
    ledger = build_learner_state_from_business(events, graph, now,server_trusted_event_ids=trusted,
        server_trusted_event_order={e['event_id']:i for i,e in enumerate(events)},server_scope_map={'node_to_capability':local_ids})
    plan = plan_next_actions(dict(goal=goal_payload(goal),graph=graph,capability_state=ledger,
        history_cursor=now,budgets={"max_actions":5}))
    value['states']=[dict(node_id=x['node_id'],status=x['evidence_status'],event_refs=list(dict.fromkeys(origins.get(ref,ref) for ref in x['event_refs']))) for x in ledger['current_graph_targets']]
    value['unmapped_event_ids']=list(dict.fromkeys(origins.get(ref,ref) for ref in ledger['unmapped_event_refs']))
    value['actions']=[dict(action_id=x['action_id'],kind=x['kind'],node_id=x.get('target_node_id'),reason=x.get('reason','')) for x in plan['actions'][:20]]
    sources={x['source_id']:x for x in graph.get('sources',[])}
    for node in graph['nodes']:
        candidates=[dict(resource_id=source_id,title=sources[source_id]['title'],url=sources[source_id]['url'],
            type='other',platform='external',difficulty='unknown',quality_basis=[],
            verification_status=sources[source_id].get('verification_status','unverified'),
            checked_at=sources[source_id].get('checked_at'))
            for source_id in node.get('evidence_refs',[]) if source_id in sources]
        if not candidates:continue
        ranked=rank_resources(dict(target_node=node,graph=graph,capability_state=ledger,available_resources=candidates))
        for item in ranked['items'][:3]:
            resource=item['resource']
            value['resources'].append(dict(node_id=node['node_id'],resource_id=resource['resource_id'],
                title=resource['title'],url=resource['url'],reason='来自节点引用；访问性、正文范围和课程质量尚未独立核验。'))
    if value['actions']:
        node_ids={n['node_id']:n['title'] for n in graph['nodes']}
        first=value['actions'][0]
        value['summary']='下一步建议：'+node_ids.get(first['node_id'],first['kind'])+'。'+first['reason']
    else:
        value['summary']='当前没有可执行建议，请核对目标范围、先修条件和能力证据。'
    value['warnings']=['学习自述与独立验证分开；未映射范围保留未知。','资源排序是匹配建议，不证明课程质量或学习收益。']
    value['warnings'].extend(transfer_warnings[:20])
    if links:value['warnings'].append('跨目标映射保留原始记录；普通映射仅复用自述，检查复用需要授权范围复核与有效独立证据。')
    if local_ids:value['warnings'].append('匿名能力仅按当前目标与稳定节点身份解释，不自动跨目标复用。')
    if graph['goal_version']!=goal.goal_version:
        value['warnings'].append('地图依据旧目标边界；请先修订地图。')
        value['actions']=[]
        value['summary']='目标边界已更新，请先重新审阅地图。'
    validate(value,'LearningAdvice')
    return value
