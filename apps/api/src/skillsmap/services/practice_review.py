"""Owned current-version practice projection; reading never starts inference."""
from skillsmap_algorithms.assessment.review import review_plan


def current_reviews(threads, goal, graph, patch_id, now):
    nodes = {n['node_id']: n for n in (graph or {}).get('nodes', [])}
    feedback = []
    for thread in threads:
        if thread.owner_id != goal.owner_id or thread.goal_id != goal.id:
            continue
        for message in thread.data.get('messages', []):
            node = nodes.get(message.get('node_id'))
            if not node:
                continue
            expected = dict(goal_id=goal.id, node_id=node['node_id'],
                goal_version=goal.goal_version, graph_version=goal.graph_version,
                working_patch_id=patch_id, scope=node['scope'])
            for action in message.get('actions', []):
                data = action.get('data', {})
                record, binding = data.get('practice') or {}, data.get('_practice_basis') or {}
                if (action.get('status') != 'completed' or action.get('kind') != 'practice'
                    or record.get('stage') != 'feedback' or record.get('goal_id') != goal.id
                    or any(binding.get(k) != v for k, v in expected.items())):
                    continue
                base={k: record[k] for k in ('record_id','question_id','created_at','independence')} | dict(node_id=node['node_id'],conversation_id=thread.id)
                parts=record.get('item_feedback')
                if parts:
                    feedback.extend({**base,**{k:f[k] for k in ('item_id','coverage','outcome')}} for f in parts)
                else:feedback.append({**base,'coverage':record['coverage'],'outcome':record['outcome']})
    return review_plan(feedback, now=now)
