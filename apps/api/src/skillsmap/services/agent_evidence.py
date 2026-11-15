"""Owned, read-only B proposals and explicit, version-checked formal-check execution."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace
from sqlalchemy import select

from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import CandidateReviewRecord, FormalCheck, GraphVersion, Job, Patch
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import apply_operations, check_base, current_graph
from skillsmap.services import formal_checks


def _release(s, owner, goal, graph, settings, working_patch_id):
    release = dict(goal_id=goal.id, goal_version=goal.goal_version,
        graph_version=goal.graph_version, release_status='unpublished', review_status='pending')
    if not graph or working_patch_id or not goal.graph_version:
        return release
    # A stored version alone is insufficient: require the actual accepted patch
    # and reproduce its output against its immutable formal base.
    patches = list(s.scalars(select(Patch).where(Patch.owner_id == owner,
        Patch.goal_id == goal.id, Patch.status == 'accepted',
        Patch.accepted_version == goal.graph_version).limit(2)))
    if len(patches) != 1:
        return release
    patch = patches[0]
    data = patch.data
    if data.get('status') != 'accepted' or data.get('base_goal_version') != goal.goal_version:
        return release
    version = data.get('base_graph_version')
    base = s.scalar(select(GraphVersion).where(GraphVersion.goal_id == goal.id,
        GraphVersion.version == version)) if version else None
    if version and base is None:
        return release
    original = SimpleNamespace(id=goal.id, goal_version=goal.goal_version, graph_version=version)
    try:
        reproduced = apply_operations(original, base.data if base else None, data)
    except (ApiFailure, KeyError, TypeError, ValueError):
        return release
    if reproduced != graph or data.get('validation', {}).get('structural') != 'passed':
        return release
    if data.get('content_status') == 'mock':
        passed = bool(settings and settings.enable_mock and data['validation'].get('semantic') == 'passed')
    else:
        record = s.get(CandidateReviewRecord, patch.id)
        passed = False
        if record and record.owner_id == owner and settings:
            from skillsmap.services.candidate_reviews import candidate_from_patch, modules
            _, check = modules()
            report = record.data.get('report', {})
            # Revalidate historical signed content, without invoking any model.
            # Formal graph publication and independently observed learner ability
            # remain separate decisions.
            for key in (settings.review_attestation_key, settings.human_review_key):
                if not key:
                    continue
                try:
                    checked = check(report, candidate_from_patch(patch, record),
                        goal=record.data['goal'], base_graph=base.data if base else None,
                        materials=record.data['materials'], trusted_reviewer=report.get('reviewer'),
                        generation_identity=record.data['generation_identity'], attestation_key=key)
                except (KeyError, TypeError, ValueError):
                    continue
                if checked.get('authorized_for_publication'):
                    passed = True
                    break
    if passed:
        release.update(release_status='published', review_status='passed')
    return release


def proposal(s, owner, goal_id, node_id, settings):
    from skillsmap.services.agent_workspace import working_graph
    from skillsmap.services.learning_algorithm_context import algorithm_context
    from skillsmap.integrations.member_b_algorithm import _modules
    _modules()
    from skillsmap_algorithms.agent_orchestration.evidence_tools import propose_evidence_next_step
    goal = owned_goal(s, owner, goal_id)
    graph, patch_id = working_graph(s, owner, goal)
    context = algorithm_context(s, owner, goal, graph, settings,
        node_id=node_id, working_patch_id=patch_id)
    ledger = context['ledger']
    rows = list(s.scalars(select(FormalCheck).where(FormalCheck.owner_id == owner,
        FormalCheck.goal_id == goal_id, FormalCheck.data['node_id'].as_string() == node_id)
        .order_by(FormalCheck.updated_at, FormalCheck.id).limit(1001)))
    if len(rows) > 1000:
        raise ApiFailure('VALIDATION_FAILED', '此节点检查记录过多，不能截断判断')
    checks = [dict(check_id=row.id, check_version=row.data['check_version'],
        **{k:deepcopy(row.data[k]) for k in ('goal_id','node_id','goal_version','graph_version','outcome','event_ids')},
        check={**deepcopy(row.data['public_template']), 'check_id':row.id, 'status':row.status}) for row in rows]
    jobs = list(s.scalars(select(Job).where(Job.owner_id == owner, Job.goal_id == goal_id,
        Job.status.in_(['queued', 'running'])).limit(1001)))
    if len(jobs) > 1000:
        raise ApiFailure('VALIDATION_FAILED', '待处理任务过多，不能截断判断')
    pending = []
    for job in jobs:
        # Queue payloads preserve the actual goal snapshot; older payloads may
        # instead carry the two base fields directly.
        captured = job.payload.get('goal') or {}
        if not isinstance(captured,dict):
            raise ApiFailure('VALIDATION_FAILED', '地图任务版本不完整，请恢复任务后继续')
        goal_version = captured.get('goal_version', job.payload.get('base_goal_version'))
        graph_version = captured.get('graph_version', job.payload.get('base_graph_version'))
        if type(goal_version) is not int or type(graph_version) is not int:
            raise ApiFailure('VALIDATION_FAILED', '地图任务版本不完整，请恢复任务后继续')
        pending.append(dict(goal_id=goal_id,node_id=job.payload.get('node_id'),
            goal_version=goal_version,graph_version=graph_version,kind='graph_job',status=job.status))
    targets = [{k:deepcopy(t.get(k)) for k in ('goal_id','node_id','scope','capability_id',
        'matched_scope','evidence_status','event_refs','conflicts','coverage_status')}
        for t in ledger.get('current_graph_targets', [])]
    raw = propose_evidence_next_step(dict(
        goal=dict(goal_id=goal.id, goal_version=goal.goal_version, status=goal.status),
        graph=dict(goal_id=goal.id, goal_version=(graph or {}).get('goal_version',goal.goal_version),
            graph_version=goal.graph_version, working_patch_id=patch_id,
            nodes=[dict(node_id=n['node_id'], scope=deepcopy(n['scope'])) for n in (graph or {}).get('nodes',[])]),
        graph_release=_release(s,owner,goal,graph,settings,patch_id), target_node_id=node_id,
        capability_state=dict(goal_id=goal.id,goal_version=goal.goal_version,
            graph_version=goal.graph_version,state_version=ledger.get('state_version','evidence-ledger-rules-v1'),
            history_cutoff=context['history_cutoff'],current_graph_targets=targets),
        formal_checks=checks,pending_work=pending,
        execution_conditions={'can_start_formal_check':goal.status=='confirmed'}),
        server_transfer_proofs=context.get('server_transfer_proofs') or None)
    return raw, rows


def _token(owner, raw):
    binding = {k:raw[k] for k in ('goal_id','node_id','goal_version','graph_version','scope','selection','method_version')}
    return hashlib.sha256(json.dumps([owner,binding],ensure_ascii=False,sort_keys=True,
        separators=(',',':')).encode()).hexdigest()


MESSAGES = dict(proposal_ready='有一道匹配当前范围的检查，可以开始作答。',
    waiting='已有检查或地图任务正在处理，请先恢复已有记录。',
    already_supported='当前范围已有有效独立证据，无需重复检查。',
    unsupported='当前范围没有已编写的规则题，可以继续学习或申请人工出题。',
    needs_input='请先选择有效节点，或处理已有检查后再继续。',
    needs_review='当前地图或证据尚不满足正式检查条件，请先完成对应审核。',
    blocked='当前暂不能创建正式检查。')


def suggestion(s, owner, goal_id, node_id, settings):
    raw, rows = proposal(s,owner,goal_id,node_id,settings)
    existing = next((r.id for r in reversed(rows) if r.status in ('draft','offered','answered')
        and r.data['goal_version']==raw['goal_version'] and r.data['graph_version']==raw['graph_version']), None)
    value = dict(status=raw['status'], message=MESSAGES.get(raw['status'],'暂无法判断下一步。'),
        goal_id=goal_id,node_id=node_id,goal_version=raw['goal_version'],graph_version=raw['graph_version'],
        proposal_token=_token(owner,raw) if raw['status']=='proposal_ready' else None,
        existing_check_id=existing, evidence_status=raw['evidence_status'],
        warnings=['范围检查结果不等于独立掌握；独立性需要实际授权观察。'],
        proposal_only=True)
    if raw['graph_version']==0:
        value.update(status='needs_review',message='当前是AI工作草稿，尚不能开始正式检查；可以继续简单自查。',proposal_token=None)
    if raw.get('selection',{} ) and raw['selection'].get('scope_coverage_is_partial'):
        value['warnings'].append('这道题只覆盖节点的一部分，不能据此判定整个节点已掌握。')
    validate(value,'EvidenceNextStep')
    return value


def start(s, owner, goal_id, body, settings):
    goal = owned_goal(s, owner, goal_id, True)
    check_base(goal,body['base_goal_version'],body['base_graph_version'])
    raw, rows = proposal(s,owner,goal_id,body['node_id'],settings)
    graph=current_graph(s,goal)
    node=next((n for n in (graph or {}).get('nodes',[]) if n['node_id']==body['node_id']),None)
    # A retry with another request key can restore the same still-valid check.
    for row in rows:
        if (row.data.get('evidence_proposal_token')==body['proposal_token']
            and row.data['goal_version']==goal.goal_version and row.data['graph_version']==goal.graph_version
            and node and row.data['node_scope']==node['scope']):
            if row.data.get('evidence_observer_username')!=(body.get('observer_username') or '').casefold():
                raise ApiFailure('VERSION_CONFLICT','已有检查的观察者选择不同，请恢复原检查',409)
            return formal_checks.view(row,owner)
    if raw['status']!='proposal_ready':
        raise ApiFailure('VERSION_CONFLICT',MESSAGES.get(raw['status'],'检查条件已变化，请刷新后继续。'),409)
    if body['proposal_token'] != _token(owner,raw):
        raise ApiFailure('VERSION_CONFLICT','建议、题目或范围已变化，请刷新后重新开始',409)
    request = deepcopy(raw['execution_params'])
    if body.get('observer_username'):
        request['observer_username']=body['observer_username']
    validate(request,'CheckRequest')
    record = formal_checks.start(s,owner,request,settings)
    row = s.get(FormalCheck,record['check_id'])
    row.data={**deepcopy(row.data),'evidence_proposal_token':body['proposal_token'],
              'evidence_observer_username':(body.get('observer_username') or '').casefold()}
    return formal_checks.view(row,owner)
