"""Read-only map of actual learning records; no inferred mastery or recent window."""
import base64
from copy import deepcopy
import hashlib
import json
import re
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import AgentConversation, LearnerEvent
from skillsmap.repositories.database import owned_goal
from skillsmap.services.agent_workspace import working_graph
from skillsmap.services.practice_evidence import EvidenceScope, question_index


def _scope(scope):
    return {**scope, 'coverage': sorted(set(scope.get('coverage', [])))}


def read(s, owner, goal_id, *, node_id=None, cursor=None, settings=None, _internal=False):
    goal = owned_goal(s, owner, goal_id)
    graph, patch = working_graph(s, owner, goal)
    nodes = {n['node_id']: n for n in (graph or {}).get('nodes', [])}
    if node_id and node_id not in nodes:
        raise ApiFailure('NOT_FOUND', '找不到这个知识点', 404)
    if cursor and not node_id:
        raise ApiFailure('VALIDATION_FAILED', '请先选择知识点', 422)
    from skillsmap.services.learning_algorithm_context import algorithm_context
    context = algorithm_context(s, owner, goal, graph, settings, working_patch_id=patch)
    targets = {t['node_id']: t for t in context['ledger'].get('current_graph_targets', [])}
    rows = list(s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id == owner,
        LearnerEvent.goal_id == goal_id).order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)))
    if len(rows) > 10000:
        raise ApiFailure('VALIDATION_FAILED', '足迹暂时无法读取，请稍后再试', 422)
    records = {}
    def add(kind, reference, node, at, status, **payload):
        id = hashlib.sha256((kind+'\0'+reference).encode()).hexdigest()
        records[id] = dict(record_id=id, reference_id=reference, node_id=node, kind=kind,
                           created_at=at, status=status, **payload)
    superseded = {r.data.get('supersedes_event_id') for r in rows}
    for row in rows:
        event = row.data
        node = nodes.get(event.get('node_id'))
        if not node:continue
        target = targets.get(node['node_id'], {})
        current = (goal.status not in ('archived','deleted') and
            _scope(event['scope']) == _scope(node['scope']) and
            target.get('coverage_status') == 'matched' and event['event_id'] in target.get('event_refs', []))
        partial = (event['kind']=='self_report' and goal.status not in ('archived','deleted') and
            event['scope']['capability_id']==node['scope']['capability_id'] and
            event['scope']['context']==node['scope']['context'] and bool(event['scope']['coverage']) and
            set(event['scope']['coverage'])<=set(node['scope']['coverage']))
        status = 'replaced' if row.id in superseded else 'current' if current else 'partial' if partial else 'needs_recheck'
        add('self_report' if event['kind'] == 'self_report' else 'assessment', row.id,
            node['node_id'], event['recorded_at'], status, event=deepcopy(event))
    threads = list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id == owner,
        AgentConversation.goal_id == goal_id).order_by(AgentConversation.id)))
    scope = EvidenceScope(goal, graph, patch)
    originals = question_index(threads)
    latest = {}
    for thread in threads:
        for message in thread.data.get('messages', []):
            for action in message.get('actions', []):
                record = action.get('data', {}).get('practice')
                binding = action.get('data', {}).get('_practice_basis')
                node = message.get('node_id')
                if (action.get('status') != 'completed' or action.get('kind') != 'practice' or
                    not record or record.get('stage') != 'feedback' or record.get('goal_id') != goal_id or
                    node not in nodes or (binding and binding.get('node_id') != node)):
                    continue
                value = deepcopy(record)
                value['validity'] = scope.validity(binding, originals.get(record['question_id']))
                status = 'current' if value['validity']['status'] == 'current' else 'needs_recheck'
                kind = 'project' if record.get('activity') == 'project' else 'exercise'
                add(kind, record['record_id'], node, record['created_at'], status,
                    conversation_id=thread.id, practice=value)
                key = (node, record['question_id'])
                latest[key] = max(latest.get(key, ('','')), (record['created_at'], record['record_id']))
                if len(records) > 20000:
                    raise ApiFailure('VALIDATION_FAILED', '足迹暂时无法读取，请稍后再试', 422)
    values = sorted(records.values(), key=lambda r:(r['created_at'], r['record_id']), reverse=True)
    for record in values:
        practice = record.get('practice')
        if practice and (record['created_at'], record['reference_id']) != latest[(record['node_id'],practice['question_id'])]:
            record['status'] = 'replaced'
    by_node = {id: [] for id in nodes}
    for record in values:by_node[record['node_id']].append(record)
    summaries = []
    for id, items in by_node.items():
        active = [r for r in items if r['status'] in ('current','partial')]
        relevant = [r for r in items if r['status'] != 'replaced']
        counts = {kind:sum(r['kind'] == kind for r in relevant)
                  for kind in ('self_report','exercise','project','assessment')}
        target = targets.get(id, {})
        verified = (target.get('evidence_status') == 'verified_independent' and
            target.get('coverage_status') == 'matched' and target.get('event_refs') and not target.get('conflicts'))
        status = ('conflicted' if target.get('conflicts') or target.get('evidence_status') == 'conflicted' else
            'verified' if verified else
            'needs_work' if any(r.get('practice', {}).get('outcome') == 'needs_work' for r in active) else
            'project' if any(r['kind'] == 'project' for r in active) else
            'practiced' if any(r['kind'] in ('exercise','assessment') for r in active) else
            'reported' if any(r['kind'] == 'self_report' for r in active) else
            'needs_recheck' if relevant else 'unknown')
        summaries.append(dict(node_id=id, status=status, counts=counts, total_count=len(items),
            active_count=len(active), stale_count=sum(r['status']=='needs_recheck' for r in relevant),
            replaced_count=len(items)-len(relevant), latest_at=items[0]['created_at'] if items else None))
    # The learning studio needs the same full, validity-checked history. This
    # internal result is never serialized by the public footprint route.
    if _internal:
        return goal, graph, patch, context, summaries, values
    binding = dict(owner=owner, goal=goal_id, goal_version=goal.goal_version,
        graph_version=goal.graph_version, working_patch_id=patch, records=values, nodes=summaries)
    snapshot = hashlib.sha256(json.dumps(binding, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode()).hexdigest()
    selected = by_node.get(node_id, [])
    node_key = hashlib.sha256((node_id or '').encode()).hexdigest()
    offset = 0
    if cursor:
        try:
            if len(cursor)>1024 or not re.fullmatch('[A-Za-z0-9_-]+',cursor):raise ValueError()
            value=json.loads(base64.urlsafe_b64decode(cursor+'='*((-len(cursor))%4)))
            if not isinstance(value,dict) or set(value) != {'s','n','o'}:raise ValueError()
            if value['s'] != snapshot or value['n'] != node_key:
                raise ApiFailure('VERSION_CONFLICT','足迹已更新，请重新打开',409)
            offset=value['o']
            if type(offset) is not int or offset<0 or offset%20 or offset>len(selected):raise ValueError()
        except (ValueError, TypeError, UnicodeError):
            raise ApiFailure('VALIDATION_FAILED','暂时无法读取这页足迹',422) from None
    next_cursor = None
    if offset+20 < len(selected):
        next_cursor = base64.urlsafe_b64encode(json.dumps(dict(s=snapshot,n=node_key,o=offset+20),
            separators=(',',':')).encode()).decode().rstrip('=')
    result = dict(goal_id=goal_id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        working_patch_id=patch,snapshot_id=snapshot,nodes=summaries,node_id=node_id,
        records=selected[offset:offset+20],next_cursor=next_cursor)
    validate(result,'LearningFootprintMap')
    return result
