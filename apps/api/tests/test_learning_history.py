"""Complete owned AI learning export; temporary SQLite and synthetic providers."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import test_practice_content as fixtures
from test_agent_conversations import proposal
from skillsmap.core.contracts import validate
from skillsmap.models.entities import AgentConversation


class LearningHistoryTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.ContentContinuityTests('runTest')
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.client = self.f.client

    def read(self, goal, **params):
        return self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-history', params=params)

    def test_complete_tasks_typed_answers_help_and_source_snapshot_are_exported_readonly(self):
        goal, conversation, node, question = self.f.reviewed_workspace()
        items = [dict(item_id='code', kind='text', prompt='提交代码'),
                 dict(item_id='reason', kind='text', prompt='解释结果')]
        task = '样例数据\n```csv\ncase_id,latency_ms\nA,10\nB,\nC,30\n```\n检查标准：保留原列。'
        output = proposal('practice', practice=dict(stage='question', question='CSV小项目',
            coverage=['列表'], items=items))
        output['plan']['answer'] = task
        result, _ = self.f.request(conversation, node,
            dict(stage='question', question_id=None, help_used=False, activity='project'), output)
        self.assertEqual(result.status_code, 200, result.text)
        conversation = result.json()
        question = conversation['messages'][-1]['actions'][0]['data']['practice']
        responses = [dict(item_id='code', answer='  df = data.copy()\nprint(df)  '),
                     dict(item_id='reason', answer='保留原列，另存填充结果。')]
        answer = json.dumps(responses, ensure_ascii=False, separators=(',', ':'))
        result, _ = self.f.request(conversation, node, dict(stage='feedback', question_id=question['question_id'],
            help_used=True, activity='project', responses=responses), self.f.feedback(question, answer, True), answer)
        self.assertEqual(result.status_code, 200, result.text)
        with self.f.app.state.db.read() as s:
            before = deepcopy(s.get(AgentConversation, conversation['conversation_id']).data)
        before_graph = self.f.graph(goal)
        with patch.object(self.f.app.state.agent, 'reply') as model:
            response = self.read(goal)
        self.assertEqual(response.status_code, 200, response.text)
        model.assert_not_called()
        history = response.json()
        validate(history, 'LearningHistory')
        self.assertEqual(len(history['agent_practices']), 4)
        projects = [entry for entry in history['agent_practices'] if entry['practice'].get('activity') == 'project']
        self.assertEqual(len(projects), 2)
        feedback = next(entry for entry in projects if entry['practice']['stage'] == 'feedback')
        self.assertEqual(feedback['practice']['instructions'], task)
        self.assertEqual(feedback['practice']['answer'], answer)
        self.assertEqual(feedback['practice']['responses'], responses)
        self.assertEqual(feedback['practice']['independence'], 'assisted')
        self.assertEqual(len(feedback['practice']['item_feedback']), 2)
        self.assertEqual(feedback['practice']['validity']['status'], 'current')
        self.assertEqual(feedback['conversation_id'], conversation['conversation_id'])
        self.assertEqual(feedback['node_id'], node)
        self.assertEqual(feedback['goal_version'], goal['goal_version'])
        self.assertEqual(feedback['graph_version'], 0)
        self.assertTrue(feedback['working_patch_id'])
        self.assertTrue(feedback['scope']['coverage'])
        self.assertNotIn('_practice_basis', response.text)
        self.assertNotIn('content_proof', response.text)
        self.assertNotIn('reasoning_text', response.text)
        with self.f.app.state.db.read() as s:
            self.assertEqual(s.get(AgentConversation, conversation['conversation_id']).data, before)
        self.assertEqual(self.f.graph(goal), before_graph)

    def test_legacy_task_body_recovers_from_original_question_not_grading_message(self):
        goal, conversation, _, _ = self.f.reviewed_workspace()
        task = '旧任务完整数据\n```csv\nx,y\n1,\n```\n按原列核对。'
        with self.f.app.state.db.transaction() as s:
            row = s.get(AgentConversation, conversation['conversation_id'])
            data = deepcopy(row.data)
            for message in data['messages']:
                for action in message['actions']:
                    record = action.get('data', {}).get('practice')
                    if not record:
                        continue
                    record.pop('instructions', None)
                    action['data']['_practice_basis'].pop('content_proof', None)
                    message['content'] = task if record['stage'] == 'question' else '批改解释不能替代原任务'
            row.data = data
        response = self.read(goal)
        self.assertEqual(response.status_code, 200, response.text)
        for entry in response.json()['agent_practices']:
            self.assertEqual(entry['practice']['instructions'], task)
            self.assertEqual(entry['practice']['validity']['status'], 'current')
        with self.f.app.state.db.read() as s:
            self.assertNotIn('instructions', json.dumps(s.get(AgentConversation, conversation['conversation_id']).data))

    def test_archived_threads_and_records_beyond_recent_chat_window_are_complete(self):
        from test_learning_footprints import LearningFootprintTests
        source = LearningFootprintTests('runTest')
        source.setUp()
        self.addCleanup(source.doCleanups)
        goal, conversation, _ = source.history(count=70)
        with source.f.app.state.db.transaction() as s:
            row = s.get(AgentConversation, conversation['conversation_id'])
            row.data = {**row.data, 'archived': True, '_context': {'private': 'not-for-export'}}
        response = source.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-history')
        self.assertEqual(response.status_code, 200, response.text)
        records = response.json()['agent_practices']
        self.assertEqual(len(records), 142)
        self.assertEqual(len({entry['practice']['record_id'] for entry in records}), 142)
        self.assertIn('question-000', {entry['practice']['record_id'] for entry in records})
        self.assertIn('feedback-069', {entry['practice']['record_id'] for entry in records})
        self.assertNotIn('not-for-export', response.text)

    def test_stale_and_removed_node_records_keep_original_answers_and_versions(self):
        goal, conversation, node, _ = self.f.reviewed_workspace()
        self.f.edit(goal, [dict(op='update_node', node_id=node, description='修改后的内容')])
        response = self.read(goal)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(all(entry['practice']['validity']['status'] == 'needs_recheck'
            for entry in response.json()['agent_practices']))
        with self.f.app.state.db.transaction() as s:
            row = s.get(AgentConversation, conversation['conversation_id'])
            data = deepcopy(row.data)
            for message in data['messages']:
                for action in message['actions']:
                    if action.get('data', {}).get('practice'):
                        message['node_id'] = 'historical-removed-node'
                        action['data']['_practice_basis']['node_id'] = 'historical-removed-node'
            row.data = data
        records = self.read(goal).json()['agent_practices']
        self.assertEqual(len(records), 2)
        self.assertTrue(all(entry['node_id'] == 'historical-removed-node' for entry in records))
        self.assertTrue(all(entry['practice']['validity']['reason'] == 'node_removed' for entry in records))
        self.assertEqual(next(entry['practice']['answer'] for entry in records if entry['practice']['stage'] == 'feedback'), '3')
        self.assertTrue(all(entry['graph_version'] == 0 for entry in records))

    def test_owner_goal_completed_action_and_privacy_boundaries(self):
        goal, conversation, _, _ = self.f.reviewed_workspace()
        other_goal = self.f.goal()
        with self.f.app.state.db.transaction() as s:
            row = s.get(AgentConversation, conversation['conversation_id'])
            data = deepcopy(row.data)
            original = next(m for m in data['messages'] if any(a.get('data', {}).get('practice') for a in m['actions']))
            for status in ['failed', 'proposed', 'cancelled']:
                message = deepcopy(original)
                message['message_id'] = status
                message['actions'][0]['status'] = status
                data['messages'].append(message)
            foreign = deepcopy(original)
            foreign['actions'][0]['data']['practice']['goal_id'] = other_goal['goal_id']
            data['messages'].append(foreign)
            row.data = data
            s.add(AgentConversation(id='another-goal-history', owner_id=row.owner_id,
                goal_id=other_goal['goal_id'], version=1, data=deepcopy(row.data), updated_at=row.updated_at))
        response = self.read(goal)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()['agent_practices']), 2)
        with patch('skillsmap.services.learning_history.agent_practices') as reader:
            redacted = self.read(goal, include_records='false')
        reader.assert_not_called()
        self.assertEqual(redacted.status_code, 200, redacted.text)
        self.assertFalse(redacted.json()['records_included'])
        for key in ['learner_events', 'formal_checks', 'rule_practices', 'agent_practices']:
            self.assertEqual(redacted.json()[key], [])
        other = TestClient(self.f.app)
        self.addCleanup(other.close)
        self.f.login(other)
        self.assertEqual(other.get('/api/v1/goals/'+goal['goal_id']+'/learning-history').status_code, 404)

    def test_export_limit_is_explicit_instead_of_silent_truncation(self):
        goal, _, _, _ = self.f.reviewed_workspace()
        with patch('skillsmap.services.learning_history.MAX_RECORDS', 1):
            response = self.read(goal)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn('不能静默截断', response.json()['message'])


if __name__ == '__main__':
    unittest.main()
