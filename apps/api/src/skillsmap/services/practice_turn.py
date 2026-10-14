"""Dedicated practice scope, enforced before inference and before persistence."""
from copy import deepcopy
from skillsmap.core.errors import ApiFailure

READ_TOOLS = frozenset(('read_goal', 'read_graph', 'learning_context', 'read_memories',
    'read_wiki', 'web_search', 'read_source', 'search_memories', 'search_history'))


def issues(action, snapshot):
    from skillsmap.services.practice_forms import form_issues
    practice = action.get('practice') or {}
    errors = form_issues(practice)
    turn = snapshot.get('body', {}).get('practice_turn')
    if not turn:
        return errors
    if action.get('kind') != 'practice' or practice.get('stage') != turn['stage']:
        errors.append('practice_scope')
    # Empty legacy optional fields are inert; never allow an additional mutation.
    if any(value for key, value in action.items()
           if key not in ('kind', 'instruction', 'target_graph_version', 'practice')):
        errors.append('practice_scope')
    if action.get('target_graph_version') is not None:
        errors.append('practice_scope')
    if turn.get('activity')=='project' and turn['stage']=='question':
        if not practice.get('items') or any(i.get('kind')!='text' for i in practice['items']):
            errors.append('project_deliverables')
    if turn['stage'] == 'feedback' and (
            practice.get('question_id') != turn['question_id'] or
            practice.get('answer_quote') != snapshot['body']['message'] or
            bool(practice.get('help_used')) != turn['help_used']):
        errors.append('practice_binding')
    if turn['stage']=='feedback':
        from skillsmap.services.practice_forms import feedback_issues
        question=next((q for q in snapshot.get('practice_questions',[]) if q['question_id']==turn['question_id']),{})
        errors.extend(feedback_issues(practice,question))
    return list(dict.fromkeys(errors))


def bind(snapshot, thread):
    """Resolve the exact owned question, independent of recent-list/context limits."""
    turn = snapshot['body'].get('practice_turn')
    if not turn:
        return
    if not snapshot.get('goal') or not snapshot.get('node') or not snapshot.get('autonomous'):
        raise ApiFailure('VALIDATION_FAILED', '请先选择需要练习的知识点', 422)
    if snapshot['goal']['status'] in ('archived','deleted'):
        raise ApiFailure('VERSION_CONFLICT','请先恢复这个领域，再继续练习',409)
    if snapshot['mode'] != 'live' or snapshot['body'].get('images'):
        raise ApiFailure('VALIDATION_FAILED', '练习服务暂不可用，请稍后再试', 422)
    snapshot['learner_state_required'] = False
    if turn['stage'] == 'question':
        return
    match = None
    for message in thread.data['messages']:
        if message.get('node_id') != snapshot['node']['node_id']:
            continue
        for action in message.get('actions', []):
            record = action.get('data', {}).get('practice') or {}
            if (action.get('status') == 'completed' and action.get('kind') == 'practice'
                    and record.get('stage') == 'question'
                    and record.get('question_id') == turn['question_id']):
                match = (record, action['data'].get('_practice_basis'))
    if not match or match[0]['goal_id'] != snapshot['goal']['goal_id']:
        raise ApiFailure('NOT_FOUND', '找不到这道练习，请重新打开题目', 404)
    record, basis = match
    if record.get('activity','exercise')!=turn.get('activity','exercise'):
        raise ApiFailure('VALIDATION_FAILED','请从原任务继续提交，作品与练习不能混用',422)
    from types import SimpleNamespace
    from skillsmap.services.practice_evidence import EvidenceScope
    goal=SimpleNamespace(id=snapshot['goal']['goal_id'],owner_id=thread.owner_id,
        spec=snapshot['goal']['spec'],status=snapshot['goal']['status'],
        goal_version=snapshot['goal']['goal_version'],graph_version=snapshot['goal']['graph_version'])
    if (not basis or basis.get('node_id')!=snapshot['node']['node_id']
            or EvidenceScope(goal,snapshot['graph'],snapshot.get('working_patch_id')).reason(basis,record)):
        raise ApiFailure('VERSION_CONFLICT', '知识点已经更新，请换一道题；你的作答仍可保留', 409)
    if snapshot.get('_bound_practice') and snapshot['_bound_practice'] != record:
        raise ApiFailure('VERSION_CONFLICT', '题目已经变化，请重新打开题目', 409)
    from skillsmap.services.practice_forms import bind_responses
    bind_responses(record,turn,snapshot['body']['message'])
    snapshot['_bound_practice'] = deepcopy(record)
    snapshot['practice_questions'] = [deepcopy(record)]
    snapshot['practice_bindings'] = {record['question_id']: deepcopy(basis)}


def check_commit(s, owner, snapshot, thread, action):
    if not snapshot['body'].get('practice_turn'):
        return
    if issues(action, snapshot):
        raise ApiFailure('VALIDATION_FAILED', '这次练习没有完成，请稍后再试；你的作答已保留', 422)
    from skillsmap.repositories.database import owned_goal
    from skillsmap.services.graph_service import check_base
    from skillsmap.services.agent_workspace import working_graph
    goal = owned_goal(s, owner, snapshot['goal']['goal_id'], True)
    check_base(goal, snapshot['goal']['goal_version'], snapshot['goal']['graph_version'])
    graph, patch_id = working_graph(s, owner, goal)
    node = next((n for n in (graph or {}).get('nodes', [])
                 if n['node_id'] == snapshot['node']['node_id']), None)
    if thread.goal_id != goal.id or patch_id != snapshot.get('working_patch_id') or node != snapshot['node']:
        raise ApiFailure('VERSION_CONFLICT', '知识点已经更新，请稍后再练；你的作答已保留', 409)
    bind(snapshot, thread)
