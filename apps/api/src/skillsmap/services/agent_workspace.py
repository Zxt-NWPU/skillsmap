"""Persistent Agent work products; working maps never grant publication or mastery."""
from copy import deepcopy
import json
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.models.entities import AgentConversation, Job, Patch, LearnerEvent
from skillsmap.services.graph_service import current_graph, apply_operations


def generate_learning_plan(runtime, goal, graph, events, *, observations=None, trace=None):
    """Planner then reviewer, both bounded; no search or transport retries."""
    from skillsmap.core.config import ROOT
    schema=json.loads((ROOT/'packages/contracts/schemas/skillsmap.schema.json').read_text(encoding='utf-8'))['$defs']
    def inline(value):
        if isinstance(value,dict):
            if '$ref' in value:return inline(schema[value['$ref'].split('/')[-1]])
            return {k:inline(v) for k,v in value.items()}
        if isinstance(value,list):return [inline(v) for v in value]
        return value
    data=dict(goal=goal,graph={**deepcopy(graph),'nodes':graph['nodes'][:80],'edges':graph['edges'][:120]},
        graph_truncated=len(graph['nodes'])>80 or len(graph['edges'])>120,events=events[:40],memories=deepcopy(observations or []),
        output_schema=inline(schema['AgentLearningPlanProposal']))
    history=[{'role':'system','content':(ROOT/'content/prompts/agent-learning-plan.md').read_text(encoding='utf-8')},
        {'role':'user','content':json.dumps(data,ensure_ascii=False)}]
    text,_=runtime.chat(history,json_mode=True,reasoning=True,max_tokens=16384,reasoning_observer=trace.reasoning if trace else None)
    try:value=json.loads(text)
    except (ValueError,TypeError):raise ApiFailure('JOB_FAILED','学习安排暂未生成，地图已保留',502,stage='text',reason='invalid_output') from None
    validate(value,'AgentLearningPlanProposal')
    issues=validate_artifact_action({'kind':'next_steps','learning_plan':value},{'graph':graph})
    if issues:raise ApiFailure('INVALID_GRAPH','学习安排引用了不存在的节点或资料',422)
    history += [{'role':'assistant','content':text},{'role':'system','content':'切换为教学复查角色。根据实际目标、地图和原始学习记录，核对第一步难度、练习可行性、能力描述及链接引用，返回修正后的完整同格式JSON。未知能力保持未知，不编造掌握。'}]
    if trace:trace.record('planning',2,'running',summary='复查下一步学习安排')
    text,_=runtime.chat(history,json_mode=True,reasoning=True,max_tokens=16384,reasoning_observer=trace.reasoning if trace else None)
    try:value=json.loads(text)
    except (ValueError,TypeError):raise ApiFailure('JOB_FAILED','学习安排暂未完成',502,stage='text',reason='invalid_output') from None
    validate(value,'AgentLearningPlanProposal')
    if validate_artifact_action({'kind':'next_steps','learning_plan':value},{'graph':graph}):raise ApiFailure('INVALID_GRAPH','学习安排引用不匹配',422)
    if trace:trace.record('planning',2,'passed',summary='学习安排已复查')
    return value


def attach_job_plan(s,job,goal,proposal,event_refs,settings=None,*,generation_basis=None):
    """Save into the originating conversation, without a synthetic user message."""
    from skillsmap.models.entities import AgentRun
    run=s.get(AgentRun,job.payload.get('agent_run_id'))
    row=s.scalar(select(AgentConversation).where(AgentConversation.id==run.conversation_id,
        AgentConversation.owner_id==job.owner_id).with_for_update().execution_options(populate_existing=True)) if run else None
    if not row or row.goal_id!=goal.id:return
    data=deepcopy(row.data)
    action=next((a for m in data['messages'] for a in m['actions'] if a['job_id']==job.id),None)
    if not action:return
    _,patch_id=working_graph(s,job.owner_id,goal)
    if patch_id != job.result_patch_id and (not goal.graph_version or s.get(Patch,job.result_patch_id).status!='accepted'):
        return False
    from skillsmap.services.learning_algorithm_context import algorithm_context
    graph, actual_patch_id = working_graph(s,job.owner_id,goal)
    computed=algorithm_context(s,job.owner_id,goal,graph,settings,working_patch_id=actual_patch_id)
    if generation_basis:
        expected=generation_basis.get('components',{})
        current=computed.get('decision_basis_components',{})
        # The map itself is verified by its content fingerprint below. Its assigned
        # version can advance as part of this same job's accepted publication.
        compared=set(expected)|set(current)
        compared.difference_update({'working_draft','target','graph'})
        if any(expected.get(key)!=current.get(key) for key in compared):
            return False
        if generation_basis.get('graph_fingerprint'):
            from skillsmap.services.learning_algorithm_context import _graph_content_fingerprint
            if generation_basis['graph_fingerprint'] != _graph_content_fingerprint(graph):
                return False
    snapshot={'working_patch_id':actual_patch_id,
              'decision_basis_id':computed['decision_basis_id']}
    value,binding=save_plan(s,job.owner_id,goal,snapshot,proposal,[],
        event_refs=event_refs,settings=settings,return_basis=True)
    action['data']={**action['data'],'learning_plan':value}
    action['data']['_learning_plan_basis']=binding
    action['status']='completed';action['patch_id']=job.result_patch_id
    row.data=data;row.version+=1;row.updated_at=timestamp()
    return True


def working_candidates(s, owner, goal):
    jobs = list(s.scalars(select(Job).where(Job.owner_id == owner, Job.goal_id == goal.id,
        Job.status == 'succeeded').order_by(Job.created_at.desc(), Job.id.desc())))
    result = []
    for job in jobs:
        if not job.payload.get('agent_automatic') or not job.result_patch_id:
            continue
        patch = s.get(Patch, job.result_patch_id)
        if not patch or patch.owner_id != owner or patch.status != 'proposed':
            continue
        data = patch.data
        if (data['base_goal_version'], data['base_graph_version']) != (goal.goal_version, goal.graph_version):
            continue
        if data['validation']['structural'] != 'passed' or data['validation']['semantic'] == 'failed':
            continue
        result.append(patch)
    return result


def seed_working_map(s, owner, goal, run_id):
    """Show the actual named goal immediately; do not infer a learner level."""
    now=timestamp();node_id=new_id()
    node=dict(node_id=node_id,title=goal.spec['title'],description=goal.spec['purpose'],kind='goal',
        scope=dict(capability_id=None,coverage=[goal.spec['title']],depth='unspecified',context=goal.spec['domain']),evidence_refs=[])
    data=dict(patch_id=new_id(),goal_id=goal.id,base_goal_version=goal.goal_version,base_graph_version=goal.graph_version,
        kind='initial',operations=[dict(op='add_node',value=node)],sources=[],source_versions=[],node_mappings=[],
        reason='对话目标起点',validation=dict(structural='passed',semantic='pending',issues=[]),
        content_status='source_missing',warnings=[],orphaned_node_ids=[],status='proposed',created_at=now)
    validate(data,'GraphPatch');apply_operations(goal,current_graph(s,goal),data)
    patch=Patch(id=data['patch_id'],owner_id=owner,goal_id=goal.id,status='proposed',data=data);s.add(patch)
    job=Job(id=new_id(),owner_id=owner,goal_id=goal.id,status='succeeded',created_at=now,lease_until=0,
        result_patch_id=patch.id,payload={'agent_automatic':True,'agent_run_id':run_id,'goal_seed':True})
    s.add(job);s.flush()
    return patch.id,node_id


def ability_observations(s, owner):
    """Shared personal observations retain literal provenance, never mastery."""
    rows=list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner).order_by(AgentConversation.updated_at.desc()).limit(80)))
    found=[]
    for row in rows:
        for message in row.data['messages']:
            for action in message['actions']:
                found.extend(deepcopy(action['data'].get('ability_observations',[])))
    return sorted(found,key=lambda item:(item['created_at'],item['observation_id']),reverse=True)[:80]


def save_abilities(proposals, snapshot, goal_id):
    result=[]
    for item in proposals:
        if item['quote'] not in snapshot['body']['message']:
            raise ApiFailure('VALIDATION_FAILED','能力记录没有对应的原话',422)
        value=dict(**deepcopy(item),observation_id=new_id(),goal_id=goal_id,created_at=timestamp(),evidence_status='unverified')
        validate(value,'AgentAbilityObservation');result.append(value)
    return result


def working_graph(s, owner, goal):
    formal = current_graph(s, goal)
    patches = working_candidates(s, owner, goal)
    if not patches:
        return formal, None
    graph = apply_operations(goal, formal, patches[0].data)
    # The algorithm's base version remains the actual formal version. A patch ID
    # separately identifies the editable draft; it is never a GraphVersion.
    graph['graph_version'] = goal.graph_version
    graph['working_patch_id'] = patches[0].id
    return graph, patches[0].id


def graph_diff(before, after):
    nodes = {n['node_id']: n for n in (before or {}).get('nodes', [])}
    edges = {e['edge_id']: e for e in (before or {}).get('edges', [])}
    new_nodes = {n['node_id']: n for n in after['nodes']}
    new_edges = {e['edge_id']: e for e in after['edges']}
    operations = [dict(op='remove_edge', edge_id=id) for id, value in edges.items()
                  if new_edges.get(id) != value]
    operations += [dict(op='remove_node', node_id=id) for id in nodes if id not in new_nodes]
    operations += [dict(op='update_node' if id in nodes else 'add_node', value=deepcopy(value))
                   for id, value in new_nodes.items() if nodes.get(id) != value]
    operations += [dict(op='add_edge', value=deepcopy(value)) for id, value in new_edges.items()
                   if edges.get(id) != value]
    return operations


def rebase_working_candidate(goal, formal, working, candidate):
    after = apply_operations(goal, working, candidate)
    # Every displayed patch is independently applicable to the formal base.
    result = {**deepcopy(candidate), 'operations': graph_diff(formal, after),
              'sources': after['sources'], 'node_mappings': [],
              'validation': {**candidate['validation'], 'semantic': 'pending'}}
    validate(result, 'PatchCandidate')
    apply_operations(goal, formal, result)
    return result


def saved_artifacts(s, owner, goal_id):
    from skillsmap.repositories.database import owned_goal
    from skillsmap.services.practice_evidence import EvidenceScope, project_records, question_index
    goal=owned_goal(s,owner,goal_id);graph,patch_id=working_graph(s,owner,goal)
    scope=EvidenceScope(goal,graph,patch_id)
    rows = list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id == owner,
        AgentConversation.goal_id == goal_id).order_by(AgentConversation.updated_at.desc(), AgentConversation.id)))
    plans, practices, practice_bindings = [], [], {}
    originals=question_index(rows)
    for row in rows:
        projected=deepcopy(row.data);project_records(projected,scope,originals)
        for message in projected['messages']:
            for action in message['actions']:
                if action['status'] != 'completed':
                    continue
                if action['data'].get('learning_plan'):
                    plans.append((action['data']['learning_plan'],
                                  deepcopy(action['data'].get('_learning_plan_basis'))))
                if action['data'].get('practice'):
                    practices.append(action['data']['practice'])
                    record=action['data']['practice']
                    if record['stage']=='question' and action['data'].get('_practice_basis'):
                        practice_bindings[record['question_id']]=deepcopy(action['data']['_practice_basis'])
    plans.sort(key=lambda item: (item[0]['created_at'], item[0]['plan_id']), reverse=True)
    practices.sort(key=lambda item: (item['created_at'], item['record_id']), reverse=True)
    return dict(learning_plan=deepcopy(plans[0][0]) if plans else None,
                learning_plan_basis=deepcopy(plans[0][1]) if plans else None,
                practices=deepcopy(practices[:40]), practice_bindings=practice_bindings)


_BASIS_CHANGE_REASONS = {
    'target': '学习目标内容或版本已经变化。',
    'graph': '技能地图的节点或关系已经变化。',
    'working_draft': 'AI 工作草稿身份已经变化。',
    'evidence': '学习记录、更正或撤销状态已经变化。',
    'trust': '正式检查的可信状态已经变化。',
    'mappings': '跨目标映射或来源目标状态已经变化。',
    'sources': '地图资料或资料状态已经变化。',
    'preferences': '服务器保存的明确学习偏好已经变化。',
    'methods': '规划、账本或资源排序方法版本已经变化。',
}


def plan_staleness_reasons(plan, binding, current_context, goal, working_patch_id):
    """Compare a saved AI plan with current state; legacy plans are never presumed fresh."""
    if not plan:
        return []
    reasons = []
    if plan.get('goal_version') != goal.goal_version:
        reasons.append('目标版本已变化。')
    if plan.get('graph_version') != goal.graph_version:
        reasons.append('正式地图版本已变化。')
    if plan.get('working_patch_id') != working_patch_id:
        reasons.append('工作地图版本已变化。')
    if not binding or not binding.get('decision_basis_id'):
        reasons.append('这份历史安排没有完整决策依据指纹，不能视为当前建议。')
    else:
        from skillsmap.services.learning_algorithm_context import _fingerprint
        if binding.get('plan_fingerprint') != _fingerprint(plan):
            reasons.append('已保存的安排内容与生成时绑定内容不一致。')
        old = binding.get('components') or {}
        new = current_context.get('decision_basis_components') or {}
        changed = [key for key in _BASIS_CHANGE_REASONS
                   if old.get(key) != new.get(key)]
        reasons.extend(_BASIS_CHANGE_REASONS[key] for key in changed)
        if binding.get('decision_basis_id') != current_context.get('decision_basis_id') and not changed:
            reasons.append('决策依据版本已经变化。')
    # De-duplicate while retaining deterministic reason order.
    return list(dict.fromkeys(reasons))


def validate_artifact_action(proposal, snapshot):
    issues = []
    plan = proposal.get('learning_plan')
    if plan:
        known = {n['node_id'] for n in (snapshot.get('graph') or {}).get('nodes', [])}
        source_ids = {source['source_id'] for source in (snapshot.get('graph') or {}).get('sources', [])}
        source_ids.update(snapshot.get('search_source_ids', []))
        if any(step['node_id'] and step['node_id'] not in known for step in plan['steps']):
            issues.append('reference')
        if any(id not in source_ids for step in plan['steps'] for id in step['source_ids']):
            issues.append('reference')
        algorithm_plan=(snapshot.get('algorithm_learning_context') or {}).get('plan',{})
        blocked={row.get('target_node_id') for row in algorithm_plan.get('blocked_candidates',[])}
        first=next((step['node_id'] for step in plan['steps'] if step.get('node_id')),None)
        if first and first in blocked:
            issues.append('learning_scope')
    practice = proposal.get('practice')
    if proposal['kind'] == 'practice' and not practice:
        issues.append('schema')
    if practice and practice['stage'] == 'feedback':
        questions = snapshot.get('practice_questions', [])
        match = next((q for q in questions if q['question_id'] == practice.get('question_id')), None)
        if not match or not practice.get('feedback') or not practice.get('answer_quote') or practice['answer_quote'] not in snapshot['body']['message']:
            issues.append('learning_scope')
        if match and (match.get('validity') or {}).get('status')=='needs_recheck':issues.append('learning_scope')
        if match:
            from skillsmap.services.practice_forms import feedback_issues
            issues.extend(feedback_issues(practice,match))
    return issues


def save_plan(s, owner, goal, snapshot, proposal, sources, *, event_refs=None, settings=None,
              return_basis=False):
    # Serialize against goal-owned event and graph writers. The request snapshot is
    # checked again after the model call, immediately before this persisted artifact.
    from skillsmap.repositories.database import owned_goal
    goal = owned_goal(s, owner, goal.id, True)
    graph, patch_id = working_graph(s, owner, goal)
    if patch_id != snapshot.get('working_patch_id'):
        raise ApiFailure('VERSION_CONFLICT', '地图刚刚有变化，我会基于新地图继续安排', 409)
    from skillsmap.services.learning_algorithm_context import algorithm_context
    computed=algorithm_context(s,owner,goal,graph,settings,working_patch_id=patch_id,
                               rank_all_resources=False,
                               additional_feedback=snapshot.get('_practice_feedback_proposal',[]))
    expected_basis = snapshot.get('decision_basis_id')
    if expected_basis and expected_basis != computed['decision_basis_id']:
        raise ApiFailure('VERSION_CONFLICT', '学习记录、信任状态或地图依据已变化；已忽略迟到的学习安排', 409)
    if validate_artifact_action({'kind':'next_steps','learning_plan':proposal}, {'graph':graph,
        'algorithm_learning_context':computed,'search_source_ids':[item['source_id'] for item in sources]}):
        raise ApiFailure('INVALID_GRAPH','学习安排引用的节点或资料已经变化',422)
    events = list(s.scalars(select(LearnerEvent).where(LearnerEvent.owner_id == owner, LearnerEvent.goal_id == goal.id).order_by(LearnerEvent.recorded_at.desc(), LearnerEvent.id).limit(41)))
    value = dict(**deepcopy(proposal), plan_id=new_id(), goal_id=goal.id,
        goal_version=goal.goal_version, graph_version=goal.graph_version, working_patch_id=patch_id,
        event_refs=event_refs if event_refs is not None else [e.id for e in events[:40]], created_at=timestamp(), sources=deepcopy(sources),
        basis='agent', evidence_status='unverified')
    validate(value, 'AgentLearningPlan')
    from skillsmap.services.learning_algorithm_context import _fingerprint
    binding = {"decision_basis_id": computed["decision_basis_id"],
               "components": deepcopy(computed["decision_basis_components"]),
               "plan_fingerprint": _fingerprint(value)}
    return (value, binding) if return_basis else value


def save_practice(proposal, snapshot, *, instructions=None):
    now = timestamp()
    if proposal['stage'] == 'question':
        return dict(record_id=new_id(), question_id=new_id(), stage='question',
            question=proposal['question'], coverage=deepcopy(proposal['coverage']), created_at=now,
            goal_id=snapshot['goal']['goal_id'], feedback=None, outcome=None,
            answer=None, independence='unknown', grading_mode='ai_feedback',
            **({'instructions':instructions} if isinstance(instructions,str) and instructions.strip() else {}),
            **({'activity':'project'} if (snapshot['body'].get('practice_turn') or {}).get('activity')=='project' else {}),
            **({'items':deepcopy(proposal['items'])} if proposal.get('items') else {}))
    question = next(q for q in snapshot['practice_questions'] if q['question_id'] == proposal['question_id'])
    return dict(record_id=new_id(), question_id=question['question_id'], stage='feedback',
        question=question['question'], coverage=deepcopy(question['coverage']), created_at=now,
        goal_id=snapshot['goal']['goal_id'], feedback=proposal['feedback'], outcome=proposal.get('outcome', 'inconclusive'),
        **({'activity':'project'} if question.get('activity')=='project' else {}),
        answer=snapshot['body']['message'], independence='assisted' if proposal.get('help_used') else 'unknown', grading_mode='ai_feedback',
        **({'instructions':question['instructions']} if question.get('instructions') else {}),
        **({'items':deepcopy(question['items'])} if question.get('items') else {}),
        **({'item_feedback':[{**deepcopy(f),'coverage':deepcopy(next(i for i in question['items'] if i['item_id']==f['item_id']).get('coverage') or question['coverage']),
             'evidence_status':'unverified'} for f in proposal['item_feedback']]}
           if proposal.get('item_feedback') else {}),
        **({'responses':deepcopy(snapshot['body']['practice_turn']['responses'])}
           if (snapshot['body'].get('practice_turn') or {}).get('responses') else {}))


def rollback_working(s, owner, goal, snapshot, target_id):
    current, actual = working_graph(s, owner, goal)
    if actual != snapshot.get('working_patch_id'):
        raise ApiFailure('VERSION_CONFLICT', '地图已变化，保留当前工作版本', 409)
    if s.scalar(select(Job.id).where(Job.owner_id == owner, Job.goal_id == goal.id, Job.status.in_(['queued','running']))):
        raise ApiFailure('RATE_LIMITED', '地图正在更新，完成后继续', 429, True)
    target = next((p for p in working_candidates(s, owner, goal) if p.id == target_id), None)
    if not target or target.id == actual:
        raise ApiFailure('VERSION_CONFLICT', '没有可恢复的同目标工作版本', 409)
    after = apply_operations(goal, current_graph(s, goal), target.data)
    data = {**deepcopy(target.data), 'patch_id':new_id(), 'created_at':timestamp(),
            'status':'proposed', 'reason':'Agent按当前对话恢复工作地图',
            'validation':{**target.data['validation'], 'semantic':'pending'}}
    validate(data, 'GraphPatch')
    patch = Patch(id=data['patch_id'], owner_id=owner, goal_id=goal.id, status='proposed', data=data)
    s.add(patch)
    job = Job(id=new_id(), owner_id=owner, goal_id=goal.id, status='succeeded', created_at=data['created_at'],
        lease_until=0, result_patch_id=patch.id, payload={'agent_automatic':True,
        'automatic_publication':'pending','working_base_patch_id':actual,'working_restore_patch_id':target.id,
        'working_round_operations':graph_diff(current, after),'agent_run_id':snapshot['run_id']})
    s.add(job); s.flush()
    return job
