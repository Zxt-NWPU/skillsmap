"""Read-only B algorithms over an owned graph and authenticated evidence sidecars."""
from copy import deepcopy
import hashlib
from sqlalchemy import select

from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.models.entities import LearnerEvent
from skillsmap.services.graph_service import goal_payload
from skillsmap.integrations.member_b_algorithm import _modules


def algorithm_context(s, owner, goal, graph, settings=None, *, working_patch_id=None,
                      node_id=None, saved_plan=None):
    """Compute locally; reads never call a provider, mutate records or certify drafts."""
    rows = list(s.scalars(select(LearnerEvent).where(
        LearnerEvent.owner_id == owner, LearnerEvent.goal_id == goal.id,
    ).order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)))
    if len(rows) > 10000:
        raise ApiFailure("VALIDATION_FAILED", "学习记录过多，不能截断计算能力账本")
    now = timestamp()
    result = dict(history_cutoff=now, event_count=len(rows), ledger={}, plan={},
                  resources=[], unmapped_events=[deepcopy(r.data) for r in rows],
                  origins={}, ranking=dict(items=[], rejected=[], warnings=[]), warnings=[])
    if not graph:
        return result
    node = next((n for n in graph['nodes'] if n['node_id'] == node_id), None)
    if node_id and node is None:
        raise ApiFailure('NOT_FOUND', '找不到当前节点', 404)
    _modules()
    from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business
    from skillsmap_algorithms.learner_modeling.transfers import project_events
    from skillsmap_algorithms.planning.api import plan_next_actions
    from skillsmap_algorithms.resource_ranking.api import rank_resources
    from skillsmap.services.formal_checks import trusted_ids
    from skillsmap.services.capability_transfers import active_inputs, reviewed

    local_ids = {n['node_id']: 'local-' + hashlib.sha256(
        (goal.id + '\0' + n['node_id']).encode()).hexdigest()[:32]
        for n in graph['nodes'] if not n['scope'].get('capability_id')}
    originals = [deepcopy(r.data) for r in rows]
    events = [e for e in originals if e['scope']['coverage'] and e['scope']['context'].strip()]
    aligned_ids={e['event_id'] for e in events}
    unmapped = {e['event_id'] for e in originals if e['event_id'] not in aligned_ids}
    formal = not working_patch_id and graph.get('graph_version', 0) > 0
    trusted = trusted_ids(s, owner, originals, settings) if formal else set()
    superseded={e.get('supersedes_event_id') for e in originals}
    events=[e for e in events if e['event_id'] not in superseded]
    origins, warnings = {}, []
    if formal:
        links, transfer_warnings = active_inputs(s, owner, goal, graph)
        warnings.extend(transfer_warnings)
        by_goal = {}
        for link in links:
            if link.source_goal_id not in by_goal:
                source_rows = list(s.scalars(select(LearnerEvent).where(
                    LearnerEvent.owner_id == owner, LearnerEvent.goal_id == link.source_goal_id,
                ).order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)))
                if len(source_rows) > 10000:
                    raise ApiFailure('VALIDATION_FAILED', '来源记录过多，不能截断复用')
                # Corrections with an empty/new scope must still retire old evidence.
                by_goal[link.source_goal_id] = [deepcopy(r.data) for r in source_rows]
            source_events = by_goal[link.source_goal_id]
            target_id = link.data['target_node_id']
            mapped, checked, refs = project_events(source_events, transfer_id=link.id,
                source_node_id=link.data['source_node_id'], source_scope=link.data['source_scope'],
                target_node_id=target_id, target_scope=link.data['target_scope'],
                target_identity=link.data['target_scope'].get('capability_id') or local_ids[target_id],
                reviewed=reviewed(link, s, settings),
                trusted_event_ids=trusted_ids(s, owner, source_events, settings), history_cutoff=now)
            events.extend(mapped); trusted.update(checked); origins.update(refs)
    else:
        warnings.append('当前是AI工作草稿，能力记录仅供学习参考，不授予正式掌握。')
    if len(events) > 20000:
        raise ApiFailure('VALIDATION_FAILED', '映射后的记录过多，不能截断计算')
    events.sort(key=lambda e: (e['recorded_at'], e['event_id']))
    ledger = build_learner_state_from_business(events, graph, now,
        server_trusted_event_ids=trusted,
        server_trusted_event_order={e['event_id']: i for i, e in enumerate(events)},
        server_scope_map={'node_to_capability': local_ids})
    from skillsmap.services.transfer_proofs import construct
    result['server_transfer_proofs'] = construct(s,owner,goal,graph,ledger,now,settings) if formal else []
    unmapped.update(ledger.get('unmapped_event_refs', []))
    plan = plan_next_actions(dict(goal=goal_payload(goal), graph=graph, capability_state=ledger,
                                 history_cursor=now, budgets={'max_actions': 5}))
    if graph['goal_version'] != goal.goal_version:
        plan = {**plan, 'status': 'needs_input', 'actions': [], 'selected_action': None}
        warnings.append('地图依据旧目标边界，请先更新地图；当前不推荐执行动作。')
    references = set(node.get('evidence_refs', [])) if node else set()
    sources = list(graph.get('sources', []))
    if saved_plan and node:
        for step in saved_plan.get('steps', []):
            if step.get('node_id') == node_id:
                references.update(step.get('source_ids', []))
        sources.extend(saved_plan.get('sources', []))
    candidates = []
    seen = set()
    for source in sources:
        source_id = source['source_id']
        if not node or source_id not in references or source_id in seen:
            continue
        seen.add(source_id)
        candidates.append(dict(resource=dict(resource_id=source_id, url=source['url'],
            type='other', platform='外部来源', title=source['title'], difficulty='unknown',
            quality_basis=[], verification_status=source['verification_status'],
            checked_at=source['checked_at']), match_context={'node_ids': [node_id]}))
    ranking = rank_resources(dict(target_node_id=node_id, target_node=node or {}, graph=graph,
        available_resources=candidates, capability_state=ledger)) if node else result['ranking']
    warnings.extend(ranking.get('warnings', []))
    if ranking.get('rejected'):
        warnings.append('部分资料未通过推荐准入，已保留拒绝原因，未回退推荐。')
    result.update(ledger=ledger, plan=plan, resources=ranking['items'], ranking=ranking,
        unmapped_events=[e for e in originals if e['event_id'] in unmapped], origins=origins,
        warnings=warnings + ['学习自述与独立验证分开；资料匹配不证明内容质量。'])
    return result
