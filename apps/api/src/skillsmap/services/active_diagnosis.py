"""Owned diagnostic history and reviewed local replanning, never mastery."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure,new_id
from skillsmap.models.entities import AgentConversation
from skillsmap.services.learner_position import origins
from skillsmap_algorithms.active_diagnosis.api import rank_questions,inspect_impact,validate_local_change,question_key


def history(s,owner,goal_id,conversation_id=None):
    statement=select(AgentConversation).where(AgentConversation.owner_id==owner)
    statement=statement.where(AgentConversation.goal_id==goal_id) if goal_id else statement.where(AgentConversation.id==conversation_id)
    messages=sorted([m for row in s.scalars(statement) for m in row.data['messages']],key=lambda m:(m['created_at'],m['message_id']))
    questions={}
    for message in messages:
        for action in message['actions']:
            # Delivered questions remain asked even if an attached map job
            # later fails. Only successfully saved assistant messages exist here.
            data=action['data'];question=data.get('diagnostic_question');resolution=data.get('diagnostic_resolution')
            if question:questions[question['question_id']]={**deepcopy(question),'status':'asked','asked_at':message['created_at']}
            if resolution and resolution['question_id'] in questions:
                questions[resolution['question_id']].update(status=resolution['status'],resolution=deepcopy(resolution))
    return list(questions.values())


def question_tool(candidates,snapshot):
    validate(candidates,'DiagnosticQuestionProposals')
    nodes={n['node_id'] for n in (snapshot.get('staged_graph') or snapshot.get('graph') or {}).get('nodes',[])}
    if any(id not in nodes for q in candidates for id in q['node_ids']):raise ValueError('Questions must use actual map node IDs or empty node_ids.')
    result=rank_questions(candidates,[q['question'] for q in snapshot.get('diagnostic_history',[])])
    options=snapshot.setdefault('diagnostic_options',{})
    for candidate in result['ranked']:
        candidate['question_id']=new_id();options[candidate['question_id']]=deepcopy(candidate)
    result['instruction']='根据当前需求选择一个值得询问的问题。最终action.diagnostic_question_id引用真实question_id，并在自然answer中问出原问题。概率/分数为未校准估计，不展示为能力认证；用户在求解时先回答，可本轮不选。'
    return result


def impact_tool(ids,snapshot,edits):
    if not isinstance(ids,list) or not 1<=len(ids)<=12 or any(not isinstance(id,str) for id in ids):raise ValueError('node_ids needs 1..12 actual IDs.')
    if not edits or not snapshot.get('graph'):raise ValueError('先建立地图，再检查受影响区域。')
    if edits.touched:raise ValueError('先检查影响范围，再暂存修改；当前已有暂存操作。')
    scope=inspect_impact(snapshot['graph'],ids)
    snapshot['replan_context']=scope
    allowed=set(scope['allowed_node_ids'])
    return {**deepcopy(scope),'nodes':[deepcopy(n) for n in snapshot['graph']['nodes'] if n['node_id'] in allowed][:60],
        'truncated':len(allowed)>60,'instruction':'这些是结构上可能受影响的节点，不是必然的能力结论。只调整该区域；新节点必须连接到它。保留保护区域，不自动扩大到应用方向。最终edit_graph行动需local_replan说明用户原句/实际反馈依据和原因。'}


def validate_final(plan,snapshot):
    action=plan['action'];issues=[]
    chosen=action.get('diagnostic_question_id')
    if chosen:
        question=snapshot.get('diagnostic_options',{}).get(chosen)
        if not question:issues.append(('action.diagnostic_question_id','Choose a question_id returned by plan_diagnosis.'))
        elif question['question'] not in plan['answer']:
            issues.append(('answer','Ask the selected question verbatim within a natural answer, or omit diagnostic_question_id if not asking this turn.'))
        elif any(id not in {n['node_id'] for n in (snapshot.get('staged_graph') or snapshot.get('graph') or {}).get('nodes',[])} for id in question['node_ids']):
            issues.append(('action.diagnostic_question_id','The selected question refers to a removed node; choose a question about the current map.'))
        elif action.get('learner_state') and action['learner_state']['next_question']!=question['question']:
            issues.append(('action.learner_state.next_question','Keep the displayed next question equal to the actual selected question.'))
    resolution=action.get('diagnostic_resolution')
    if resolution:
        record=next((q for q in snapshot.get('diagnostic_history',[]) if q['question_id']==resolution['question_id']),None)
        if not record or record['status']!='asked':issues.append(('action.diagnostic_resolution.question_id','Resolve an actual pending owned diagnostic question, never a synthetic or previously resolved question.'))
        if any(q not in snapshot['body']['message'] for q in resolution['quotes']):
            issues.append(('action.diagnostic_resolution.quotes','Use exact current user quotes supporting answered/deferred; wishes or assistant text are not learner evidence.'))
    replan=action.get('local_replan');scope=snapshot.get('replan_context')
    if replan:
        if action['kind']!='edit_graph' or not scope:issues.append(('action.local_replan','Inspect actual anchors first, then stage a local edit_graph action.'))
        if not replan['quotes'] and not replan['practice_question_ids']:issues.append(('action.local_replan','Provide actual user quotes or completed practice feedback as the reason for replanning.'))
        if any(not any(q in text for text in origins(snapshot)) for q in replan['quotes']):issues.append(('action.local_replan.quotes','Only actual provided user quotes can justify a changed route.'))
        feedback=set(snapshot.get('learner_feedback_ids',[]))
        practice=action.get('practice') or {}
        if practice.get('stage')=='feedback' and any(q['question_id']==practice['question_id'] for q in snapshot.get('practice_questions',[])):feedback.add(practice['question_id'])
        if any(id not in feedback for id in replan['practice_question_ids']):issues.append(('action.local_replan.practice_question_ids','Use actual completed feedback IDs, never questions alone.'))
    elif scope and action['kind']=='edit_graph':issues.append(('action.local_replan','Explain why the inspected area needs this change with actual learner evidence.'))
    if scope and action['kind']=='edit_graph' and snapshot.get('staged_graph'):
        for issue in validate_local_change(snapshot['graph'],snapshot['staged_graph'],scope):issues.append(('action.local_replan',issue))
    return issues


def save(s,owner,row,snapshot,plan,action):
    issues=validate_final(plan,snapshot)
    if issues:raise ApiFailure('VALIDATION_FAILED','这轮探索还需要调整，已有地图保留。',422)
    proposal=plan['action'];chosen=proposal.get('diagnostic_question_id')
    if row.goal_id and (chosen or proposal.get('diagnostic_resolution')):
        from skillsmap.repositories.database import owned_goal
        owned_goal(s,owner,row.goal_id,True)
    if chosen:
        candidate=snapshot['diagnostic_options'][chosen]
        if any(question_key(q['question'])==question_key(candidate['question']) for q in history(s,owner,row.goal_id,row.id)):
            raise ApiFailure('VERSION_CONFLICT','这项基础已经问过，我会继续使用已有对话。',409)
        # The public display does not need hypothetical probability tables.
        action['data']['diagnostic_question']={k:deepcopy(candidate[k]) for k in
            ('question_id','candidate_id','dimension','question','node_ids','expected_information_gain','selection_score')}
        action['data']['diagnostic_question']['estimate_status']='uncalibrated'
    if proposal.get('diagnostic_resolution'):
        # Another thread can resolve a pending question while this model runs.
        actual=history(s,owner,row.goal_id,row.id)
        if not any(q['question_id']==proposal['diagnostic_resolution']['question_id'] and q['status']=='asked' for q in actual):
            raise ApiFailure('VERSION_CONFLICT','这项基础已经更新，继续使用最新记录。',409)
        action['data']['diagnostic_resolution']=deepcopy(proposal['diagnostic_resolution'])
    if proposal.get('local_replan'):
        scope=snapshot['replan_context']
        action['data']['local_replan']={**deepcopy(proposal['local_replan']),
            'anchor_node_ids':scope['anchor_node_ids'],'protected_node_count':scope['protected_node_count'],
            'scope_kind':scope['scope_kind'],'protected_signature':scope['protected_signature']}


def check_current(s,owner,row,snapshot,proposal):
    """A route selected against superseded learner evidence cannot overwrite it."""
    from skillsmap.repositories.database import owned_goal
    from skillsmap.services.learner_position import read
    goal=owned_goal(s,owner,row.goal_id,True)
    if read(s,owner,goal)!=snapshot.get('learner_state'):
        raise ApiFailure('VERSION_CONFLICT','你的基础记录已更新，我会根据最新情况继续安排。',409)
    # A quoted memory can guide replanning before any position was recorded.
    # Check its version independently of the derived learner-state references.
    from skillsmap.models.entities import UserMemory
    quotes=proposal.get('local_replan',{}).get('quotes',[])
    relevant=[q for q in quotes if q not in snapshot['body']['message']]
    # Tombstones protect old dialogue even when retrieval did not select the
    # original memory. A new explicit current statement remains permissible.
    for deleted in s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='deleted')):
        if any(q in old or old in q for q in relevant for old in deleted.data['quotes']):
            raise ApiFailure('VERSION_CONFLICT','相关记忆已删除，现有地图保留。',409)
    known={m['memory_id']:m for m in [*snapshot.get('memory_basis',[]),*snapshot.get('memories',[])]}
    for memory in sorted(known.values(),key=lambda m:m['memory_id']):
        if not any(q not in snapshot['body']['message'] and any(q in old or old in q for old in memory['quotes']) for q in quotes):continue
        current=s.scalar(select(UserMemory).where(UserMemory.id==memory['memory_id'],UserMemory.owner_id==owner)
            .with_for_update().execution_options(populate_existing=True))
        if not current or current.status!='active' or current.version!=memory['memory_version']:
            raise ApiFailure('VERSION_CONFLICT','相关记忆已更新，现有地图保留。',409)
