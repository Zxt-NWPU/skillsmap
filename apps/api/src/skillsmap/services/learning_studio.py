"""Owned route sandbox and persistent sprint over real learning artifacts.

Reads never infer or write. The Agent continues to own teaching, diagnosis,
graph edits and practice review. A sprint records allocation, not certification.
"""
from copy import deepcopy
import hashlib
import json
from datetime import datetime
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.models.entities import LearningSprint
from skillsmap.repositories.database import owned_goal
from skillsmap.services.learning_footprints import read as footprints
from skillsmap.services.route_sandbox import DEFAULT_CONSTRAINTS, route


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()


def _row(s, owner, goal_id):
    return s.scalar(select(LearningSprint).where(LearningSprint.owner_id==owner,
        LearningSprint.goal_id==goal_id))


def read(s, owner, goal_id, settings=None, constraints=None):
    goal, graph, patch_id, context, summaries, records = footprints(s, owner, goal_id,
        settings=settings, _internal=True)
    row = _row(s, owner, goal_id)
    saved = row.data if row else None
    baseline_constraints = saved['constraints'] if saved else DEFAULT_CONSTRAINTS
    actual = constraints or baseline_constraints
    verified = {n['node_id'] for n in summaries if n['status']=='verified'}
    preferred = [x.get('target_node_id') for x in context.get('plan',{}).get('actions',[])]
    baseline = route(graph, verified, baseline_constraints, preferred)
    projected = route(graph, verified, actual, preferred)
    before = {x['node_id']:x for x in baseline['steps']}
    changes = [dict(node_id=x['node_id'], title=x['title'], before=before[x['node_id']]['role'], after=x['role'],
        before_day=before[x['node_id']]['day'],after_day=x['day'])
        for x in projected['steps'] if x['node_id'] in before and
            (before[x['node_id']]['role'],before[x['node_id']]['day'])!=(x['role'],x['day'])]
    current = [r for r in records if r['status']=='current']
    def in_sprint(record):
        return saved and datetime.fromisoformat(record['created_at'].replace('Z','+00:00')) >= datetime.fromisoformat(saved['started_at'].replace('Z','+00:00'))
    since = [r for r in current if in_sprint(r)]
    exercises = [r for r in since if r['kind']=='exercise']
    projects = [r for r in since if r['kind']=='project']
    learner = None
    if graph:
        from skillsmap.services.learner_position import read as position
        learner = position(s, owner, goal, graph)
    diagnosed = bool(learner and any(d.get('status','unknown')!='unknown' for d in learner.get('dimensions',[])))
    if not diagnosed:diagnosed = bool(current)
    snapshot = _digest(dict(owner=owner, goal=goal_id, basis=context['decision_basis_id'],
        sprint=deepcopy(saved), sprint_version=row.version if row else 0, records=records,learner=learner))
    stages = [dict(id='diagnose', title='了解起点', done=diagnosed),
        dict(id='learn', title='沿路线学习', done=bool(exercises or projects)),
        dict(id='exercise', title='小练习', done=bool(exercises)),
        dict(id='project', title='作品反馈', done=bool(projects))]
    next_step = next((x for x in projected['steps'] if x['role']=='scheduled' and x['required']),
        next((x for x in projected['steps'] if x['role']=='scheduled'),None))
    portfolio = [r for r in records if r['kind']=='project' and in_sprint(r)]
    value = dict(goal_id=goal_id, goal_version=goal.goal_version, graph_version=goal.graph_version,
        working_patch_id=patch_id, snapshot_id=snapshot, constraints=deepcopy(actual),
        baseline_constraints=deepcopy(baseline_constraints), baseline=baseline, route=projected,
        changes=changes, sprint=dict(sprint_id=row.id, version=row.version, status=saved['status'],
            started_at=saved['started_at'], updated_at=row.updated_at,
            original_nodes=deepcopy(saved['original_nodes'])) if row else None,
        stages=stages, next_node_id=next_step['node_id'] if next_step else None,
        portfolio=portfolio[:20], portfolio_total=len(portfolio),
        exercise_count=len(exercises), project_count=len(projects),
        graph_ready=bool(graph and graph.get('goal_version')==goal.goal_version and goal.status not in ('archived','deleted')))
    validate(value,'LearningStudio')
    return value


def preview(s, owner, goal_id, body, settings=None):
    current=read(s,owner,goal_id,settings)
    _check(current,body)
    return read(s,owner,goal_id,settings,body['constraints'])


def _check(current, body):
    if not current['graph_ready']:
        raise ApiFailure('VERSION_CONFLICT','请先更新学习地图',409)
    if current['snapshot_id']!=body['snapshot_id']:
        raise ApiFailure('VERSION_CONFLICT','学习情况已更新，请重新打开',409)


def save(s, owner, goal_id, body, settings=None):
    goal=owned_goal(s,owner,goal_id,lock=True)
    current=read(s,owner,goal_id,settings)
    _check(current,body)
    row=_row(s,owner,goal_id)
    now=timestamp()
    if body['operation']=='configure':
        old=deepcopy(row.data) if row else None
        data=dict(status='active', constraints=deepcopy(body['constraints']),
            started_at=old['started_at'] if old else now,
            original_nodes=old['original_nodes'] if old else [dict(node_id=x['node_id'],title=x['title']) for x in current['route']['steps']])
    else:
        if not row:raise ApiFailure('NOT_FOUND','还没有开始冲刺',404)
        data=deepcopy(row.data)
        data['status']={'pause':'paused','resume':'active'}[body['operation']]
    if row:
        row.version+=1;row.data=data;row.updated_at=now
    else:
        row=LearningSprint(id=new_id(),owner_id=owner,goal_id=goal_id,version=1,data=data,updated_at=now)
        s.add(row)
    s.flush()
    return read(s,owner,goal_id,settings)


def agent_context(s, owner, goal_id, settings=None):
    if not _row(s,owner,goal_id):return None
    value=read(s,owner,goal_id,settings)
    if value['sprint']['status']!='active' or not value['graph_ready']:return None
    return dict(sprint_id=value['sprint']['sprint_id'],version=value['sprint']['version'],
        constraints=value['constraints'],next_node_id=value['next_node_id'],
        route=value['route']['steps'][:30],total_steps=len(value['route']['steps']),
        deferred_required_count=value['route']['deferred_required_count'],stages=value['stages'],
        instruction='这是用户的专注时间分配，不是完成时长预测。当前用户新要求优先；用户改变时间约束时，用action.sprint_update保存完整constraints和当前原句request_quote，不改用户没要求的设置。必要先修不能因时间不足删除；可分期、缩小本轮成果并自然说明。自述和AI反馈不是独立掌握。按当前冲刺主动诊断、教学和安排小练习/作品，用户无需填写管理表。')


def version(s, owner, goal_id):
    row=_row(s,owner,goal_id)
    return row.version if row else 0


def apply_agent_update(s, owner, snapshot, proposal, settings):
    update=proposal.get('sprint_update')
    if not update:return None
    if (not snapshot.get('goal') or not snapshot.get('autonomous') or snapshot['body'].get('practice_turn')
            or update['request_quote'] not in snapshot['body']['message']):
        raise ApiFailure('VALIDATION_FAILED','学习节奏没有对应的当前要求',422)
    current=read(s,owner,snapshot['goal']['goal_id'],settings)
    result=save(s,owner,current['goal_id'],dict(snapshot_id=current['snapshot_id'],operation='configure',
        constraints=update['constraints']),settings)
    row=_row(s,owner,current['goal_id'])
    row.data={**row.data,'request_quote':update['request_quote']}
    return dict(sprint_id=result['sprint']['sprint_id'],version=result['sprint']['version'],constraints=result['constraints'])
