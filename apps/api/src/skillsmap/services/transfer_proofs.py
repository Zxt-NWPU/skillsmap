"""Construct trusted B sidecars only from current, owned, signed DB records."""
from copy import deepcopy
import hashlib
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import FormalCheck, LearnerEvent
from skillsmap.services.capability_transfers import active_inputs, node_snapshot, reviewed
from skillsmap.services.formal_checks import trusted_ids


def check_snapshot(row):
    return dict(check_id=row.id, check_version=row.data['check_version'],
        **{k:deepcopy(row.data[k]) for k in
           ('goal_id','node_id','goal_version','graph_version','outcome','event_ids')},
        check={**deepcopy(row.data['public_template']), 'check_id':row.id, 'status':row.status})


def construct(s, owner, goal, graph, ledger, cutoff, settings):
    """No browser assertions, model calls, writes or transitive proof promotion."""
    from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business
    from skillsmap_algorithms.learner_modeling.transfers import project_events
    from skillsmap_algorithms.agent_orchestration.evidence_tools import transfer_mapping_binding_fingerprint
    links, _ = active_inputs(s, owner, goal, graph)
    targets = {t['node_id']: t for t in ledger.get('current_graph_targets', [])}
    proofs, sources = [], {}
    for link in links:
        if not reviewed(link, s, settings):
            continue
        source, node = node_snapshot(s, owner, link.source_goal_id, link.data['source_node_id'])
        if source.id not in sources:
            rows = list(s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==owner,
                LearnerEvent.goal_id==source.id).order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)))
            if len(rows)>10000:
                raise ApiFailure('VALIDATION_FAILED','来源记录过多，不能截断可信证明')
            events = [deepcopy(r.data) for r in rows]
            ids = trusted_ids(s, owner, events, settings)
            from skillsmap.services.graph_service import current_graph
            source_graph = current_graph(s, source)
            local_ids = {n['node_id']: 'local-' + hashlib.sha256((source.id+'\0'+n['node_id']).encode()).hexdigest()[:32]
                for n in source_graph['nodes'] if not n['scope'].get('capability_id')}
            superseded={e.get('supersedes_event_id') for e in events}
            aligned=[e for e in events if e['scope']['coverage'] and e['scope']['context'].strip()
                and e['event_id'] not in superseded]
            state = build_learner_state_from_business(aligned, source_graph, cutoff,
                server_trusted_event_ids=ids,
                server_trusted_event_order={e['event_id']:i for i,e in enumerate(aligned)},
                server_scope_map={'node_to_capability':local_ids})
            sources[source.id] = events, ids, state
        events, ids, state = sources[source.id]
        source_target = next((t for t in state['current_graph_targets'] if t['node_id']==node['node_id']),None)
        target = targets.get(link.data['target_node_id'])
        if (not source_target or not target or source_target['evidence_status']!='verified_independent'
            or source_target['coverage_status']!='matched' or source_target.get('conflicts')):
            continue
        mapped, checked, origins = project_events(events, transfer_id=link.id,
            source_node_id=node['node_id'], source_scope=node['scope'], target_node_id=target['node_id'],
            target_scope=target['scope'], target_identity=target['capability_id'], reviewed=True,
            trusted_event_ids=ids, history_cutoff=cutoff)
        refs = [e['event_id'] for e in mapped if e['event_id'] in target['event_refs']]
        source_refs = set(source_target['event_refs'])
        bound_events = [e for e in events if e['event_id'] in source_refs]
        source_checks = list(s.scalars(select(FormalCheck).where(FormalCheck.owner_id==owner,
            FormalCheck.goal_id==source.id, FormalCheck.status=='answered').limit(10001)))
        if len(source_checks)>10000:raise ApiFailure('VALIDATION_FAILED','来源检查过多，不能截断可信证明')
        checks = [check_snapshot(r) for r in source_checks if r.data['node_id']==node['node_id']
            and r.data['goal_version']==source.goal_version and r.data['graph_version']==source.graph_version
            and set(r.data['event_ids']).intersection(ids)]
        if not checked or not checks:
            continue
        mapping = {k:deepcopy(link.data[k]) for k in
            ('transfer_id','source_goal_id','source_node_id','source_goal_version','source_graph_version',
             'target_goal_id','target_node_id','target_goal_version','target_graph_version','source_scope','target_scope')}
        mapping.update(status=link.status,direction='source_to_target',review=dict(
            verified_by='capability_transfers.reviewed',status='valid',
            reviewer_id=link.data['review_binding']['reviewer_id'],binding_fingerprint=''))
        mapping['review']['binding_fingerprint']=transfer_mapping_binding_fingerprint(mapping)
        proofs.append(dict(protocol_version='trusted-capability-transfer-proof-v1',owner_id=owner,
            history_cutoff=cutoff,mapping=mapping,
            source=dict(owner_id=owner,goal_id=source.id,node_id=node['node_id'],
                goal_version=source.goal_version,graph_version=source.graph_version,scope=deepcopy(node['scope']),
                evidence_status=source_target['evidence_status'],coverage_status=source_target['coverage_status'],
                event_refs=source_target['event_refs'],conflicts=[],trusted_event_ids=sorted(ids & source_refs),
                formal_checks=checks,events=[{**{k:deepcopy(e[k]) for k in
                    ('event_id','node_id','scope','recorded_at','occurred_at','supersedes_event_id')},'status':'current'}
                    for e in bound_events],history_cutoff=cutoff),
            target=dict(owner_id=owner,goal_id=goal.id,node_id=target['node_id'],goal_version=goal.goal_version,
                graph_version=goal.graph_version,scope=deepcopy(target['scope']),event_refs=refs,
                event_origins=[dict(projected_event_id=ref,source_event_id=origins[ref]) for ref in refs],
                history_cutoff=cutoff)))
    return proofs
