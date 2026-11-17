"""Full authorized history export, with distinct practice and assessment types."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.core.contracts import validate
from skillsmap.models.entities import AgentConversation, LearnerEvent, FormalCheck, RulePractice
from skillsmap.repositories.database import owned_goal
from skillsmap.services import formal_checks, rule_practice


MAX_RECORDS = 10000


def agent_practices(s, owner, goal):
    """Export all saved tasks, not the recent chat page or current-node window."""
    from skillsmap.services.agent_workspace import working_graph
    from skillsmap.services.practice_evidence import EvidenceScope
    entries, originals, instructions = [], {}, {}
    threads = s.scalars(select(AgentConversation).where(
        AgentConversation.owner_id == owner, AgentConversation.goal_id == goal.id)
        .order_by(AgentConversation.id))
    for thread in threads:
        for message in thread.data.get('messages', []):
            if message.get('role') != 'assistant':
                continue
            for action in message.get('actions', []):
                record = action.get('data', {}).get('practice')
                if (action.get('kind') != 'practice' or action.get('status') != 'completed'
                        or not record or record.get('goal_id') != goal.id):
                    continue
                entries.append((thread.id, message, action))
                if len(entries) > MAX_RECORDS:
                    raise ApiFailure('VALIDATION_FAILED', '记录超过完整导出上限，不能静默截断')
                if record['stage'] == 'question':
                    originals[record['question_id']] = record
                    instructions[record['question_id']] = record.get('instructions') or message.get('content')
    if not entries:
        return []
    graph, patch_id = working_graph(s, owner, goal)
    scope = EvidenceScope(goal, graph, patch_id)
    result = []
    for conversation_id, message, action in entries:
        record = action['data']['practice']
        basis = action['data'].get('_practice_basis') or {}
        value = deepcopy(record)
        # Compute applicability against the unmodified original question first;
        # restoring a legacy task body must not change its stored fingerprint.
        value['validity'] = scope.validity(basis, originals.get(record['question_id']))
        text = record.get('instructions') or instructions.get(record['question_id'])
        if isinstance(text, str) and text.strip():
            value['instructions'] = text
        result.append(dict(conversation_id=conversation_id, message_id=message['message_id'],
            node_id=message.get('node_id'), context_title=message.get('context_title'),
            goal_version=basis.get('goal_version'), graph_version=basis.get('graph_version'),
            working_patch_id=basis.get('working_patch_id'), scope=deepcopy(basis.get('scope')),
            practice=value))
    return sorted(result, key=lambda item: (item['practice']['created_at'],
        item['conversation_id'], item['message_id'], item['practice']['record_id']))


def history(s, owner, goal_id, include_records=True):
    goal=owned_goal(s,owner,goal_id)
    value=dict(goal_id=goal.id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        exported_at=timestamp(),records_included=include_records,learner_events=[],formal_checks=[],rule_practices=[],
        agent_practices=[])
    if include_records:
        for model, key, render in ((LearnerEvent,'learner_events',lambda row:row.data),
            (FormalCheck,'formal_checks',lambda row:formal_checks.view(row,owner)),(RulePractice,'rule_practices',rule_practice.view)):
            rows=s.scalars(select(model).where(model.owner_id==owner,model.goal_id==goal.id)
                .order_by(model.id).limit(MAX_RECORDS+1)).all()
            if len(rows)>MAX_RECORDS:raise ApiFailure('VALIDATION_FAILED','记录超过完整导出上限，不能静默截断')
            value[key]=[render(row) for row in rows]
        value['agent_practices']=agent_practices(s,owner,goal)
    validate(value,'LearningHistory')
    return value
