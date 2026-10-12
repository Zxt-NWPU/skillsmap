"""Agent-authored learning position; provenance checks never infer mastery."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.models.entities import AgentConversation, UserMemory
from skillsmap.services.agent_workspace import working_graph


def unknown(goal_id):
    return dict(goal_id=goal_id,summary='继续聊聊你的基础和实际经历。',
        position=dict(node_id=None,reason='起点待了解',basis='unknown'),dimensions=[],
        next_question=None,updated_at=None,stale=False,evidence_status='unverified')


def feedback_ids(s,owner,goal_id):
    # Old feedback remains valid beyond the UI's latest-40 practice window.
    return {a['data']['practice']['question_id'] for row in s.scalars(select(AgentConversation).where(
        AgentConversation.owner_id==owner,AgentConversation.goal_id==goal_id)) for m in row.data['messages']
        for a in m['actions'] if a['status']=='completed' and a['data'].get('practice',{}).get('stage')=='feedback'}


def origins(snapshot):
    return [snapshot['body']['message'],*[m['content'] for m in snapshot.get('history',[]) if m['role']=='user'],
        *[q for m in snapshot.get('memories',[]) for q in m['quotes']],
        *[q['text'] for e in snapshot.get('context_summary',[]) for q in e['quotes']],
        # read() already rechecks these server-owned quotes against invalidation.
        # A long conversation's compacted history must not erase known findings.
        *[q for d in (snapshot.get('learner_state') or {}).get('dimensions',[]) for q in d['quotes']]]


def validate_proposal(proposal,snapshot,action=None):
    """Return exact repair feedback using provided user statements and practices."""
    validate(proposal,'AgentLearnerStateProposal')
    feedback=[];graph=snapshot.get('staged_graph') or snapshot.get('graph') or {}
    nodes={n['node_id'] for n in graph.get('nodes',[])};texts=origins(snapshot)
    practices={p['question_id'] for p in snapshot.get('practice_records',[]) if p['stage']=='feedback'}
    practices.update(snapshot.get('learner_feedback_ids',[]))
    practice=(action or {}).get('practice')
    if practice and practice['stage']=='feedback' and any(p['question_id']==practice['question_id'] for p in snapshot.get('practice_questions',[])):
        practices.add(practice['question_id'])
    for index,dimension in enumerate(proposal['dimensions']):
        path=f'action.learner_state.dimensions.{index}'
        if any(id not in nodes for id in dimension['node_ids']):feedback.append((path+'.node_ids','Use actual current or staged graph node IDs; omit unmapped skills.'))
        if any(not any(quote in text for text in texts) for quote in dimension['quotes']):feedback.append((path+'.quotes','Use exact continuous user quotes, never assistant answers, UI defaults or webpage text.'))
        if any(id not in practices for id in dimension['practice_question_ids']):feedback.append((path+'.practice_question_ids','Only actual completed AI feedback or this turn feedback may support observed practice; questions alone do not.'))
        if dimension['status']=='self_reported' and not dimension['quotes']:feedback.append((path+'.quotes','A self-report requires actual user quotes.'))
        if dimension['status']=='practice_observed' and not dimension['practice_question_ids']:feedback.append((path+'.practice_question_ids','Observed practice requires a real feedback record.'))
    position=proposal['position'];id=position['node_id']
    if id and id not in nodes:feedback.append(('action.learner_state.position.node_id','Choose a real current/staged node, or null until the map exists.'))
    if position['basis']!='unknown' and id and not any(id in d['node_ids'] and (d['status']=='practice_observed' if position['basis']=='practice_observed' else d['status'] in ('self_reported','practice_observed')) for d in proposal['dimensions']):
        feedback.append(('action.learner_state.position.basis','Bind this position to a dimension with matching user/actual-practice evidence, or use unknown.'))
    return feedback


def save(s,owner,goal,snapshot,proposal,action):
    graph,_=working_graph(s,owner,goal)
    check={**snapshot,'graph':graph,'staged_graph':None}
    feedback=validate_proposal(proposal,check,action)
    if feedback:raise ApiFailure('VALIDATION_FAILED','学习位置的依据已变化，现有地图保留',422)
    memories=list(s.scalars(select(UserMemory).where(UserMemory.owner_id==owner)))
    now=timestamp();items=[]
    for dimension in proposal['dimensions']:
        item=deepcopy(dimension)
        # Persistent memory deletion/correction wins over old derived judgments.
        if any(row.status=='deleted' and any((q in old or old in q) and q not in snapshot['body']['message']
                for q in item['quotes'] for old in row.data['quotes']) for row in memories):
            item.update(status='unknown',summary='这部分基础需要重新了解。',quotes=[],practice_question_ids=[])
        item['_memory_refs']=[dict(memory_id=row.id,memory_version=row.version) for row in memories if row.status=='active' and
            any(q in old or old in q for q in item['quotes'] for old in row.data['quotes'])]
        item['_scopes']={n['node_id']:deepcopy(n['scope']) for n in (graph or {}).get('nodes',[]) if n['node_id'] in item['node_ids']}
        items.append(item)
    return {**deepcopy(proposal),'dimensions':items,'goal_version':goal.goal_version,'updated_at':now}


def read(s,owner,goal,graph=None):
    if graph is None:graph,_=working_graph(s,owner,goal)
    rows=s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner,AgentConversation.goal_id==goal.id)
        .order_by(AgentConversation.updated_at.desc(),AgentConversation.id.desc()))
    # Reopening or renaming an older thread must not restore an older assessment.
    states=[row.data['_learner_state'] for row in rows if row.data.get('_learner_state')]
    stored=deepcopy(max(states,key=lambda state:state['updated_at'])) if states else None
    if not stored:return unknown(goal.id)
    state={k:v for k,v in stored.items() if not k.startswith('_') and k!='goal_version'}
    state.update(goal_id=goal.id,stale=False,evidence_status='unverified')
    nodes={n['node_id']:n for n in (graph or {}).get('nodes',[])}
    memories={m.id:m for m in s.scalars(select(UserMemory).where(UserMemory.owner_id==owner))}
    practices=feedback_ids(s,owner,goal.id)
    for item in state['dimensions']:
        refs=item.pop('_memory_refs',[]);scopes=item.pop('_scopes',{})
        drift=stored['goal_version']!=goal.goal_version or any(not memories.get(ref['memory_id']) or
            memories[ref['memory_id']].status!='active' or memories[ref['memory_id']].version!=ref['memory_version'] for ref in refs)
        drift=drift or any(row.status=='deleted' and row.updated_at>=stored['updated_at'] and any(q in old or old in q
            for q in item['quotes'] for old in row.data['quotes']) for row in memories.values())
        drift=drift or any(id not in nodes or nodes[id]['scope']!=scope for id,scope in scopes.items())
        drift=drift or any(id not in practices for id in item['practice_question_ids'])
        item['node_ids']=[id for id in item['node_ids'] if id in nodes]
        if drift:
            state['stale']=True
            item.update(status='unknown',summary='这部分基础需要重新了解。',quotes=[],practice_question_ids=[])
    position=state['position'];id=position['node_id']
    if id and (id not in nodes or stored['goal_version']!=goal.goal_version):
        position.update(node_id=None,basis='unknown',reason='地图已调整，继续了解你的起点。');state['stale']=True
    if id and position['basis']!='unknown' and not any(id in d['node_ids'] and
            (d['status']=='practice_observed' if position['basis']=='practice_observed' else d['status'] in ('self_reported','practice_observed')) for d in state['dimensions']):
        position.update(node_id=None,basis='unknown',reason='起点需要重新了解。');state['stale']=True
    if state['stale']:state['summary']='已有依据发生变化，继续聊聊你的当前基础。';state['next_question']=None
    validate(state,'AgentLearnerState')
    return state
