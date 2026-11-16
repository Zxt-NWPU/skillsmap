"""Desktop bug regressions using temporary accounts and synthetic providers only."""
import copy
import json
import unittest
from unittest.mock import Mock, patch

import test_agent_workspace as workspace_fixtures
import test_practice_turn as practice_fixtures
from test_agent_conversations import proposal
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
from skillsmap.models.entities import AgentRun, Goal, Job, Patch
from skillsmap.services.agent_conversations import RunCancellation
from skillsmap.services.jobs import run_once


class DesktopRegressionTests(unittest.TestCase):
    setUp = workspace_fixtures.AgentWorkspaceTests.setUp
    tearDown = workspace_fixtures.AgentWorkspaceTests.tearDown
    login = workspace_fixtures.AgentWorkspaceTests.login
    write = workspace_fixtures.AgentWorkspaceTests.write
    start = workspace_fixtures.AgentWorkspaceTests.start
    send = workspace_fixtures.AgentWorkspaceTests.send
    get = workspace_fixtures.AgentWorkspaceTests.get
    goal = workspace_fixtures.AgentWorkspaceTests.goal
    act = workspace_fixtures.AgentWorkspaceTests.act
    map = workspace_fixtures.AgentWorkspaceTests.map
    graph = workspace_fixtures.AgentWorkspaceTests.graph
    pending_worker = workspace_fixtures.AgentWorkspaceTests.pending_worker
    request = practice_fixtures.PracticeTurnTests.request
    feedback = practice_fixtures.PracticeTurnTests.feedback

    @staticmethod
    def trace():
        return dict(max_model_calls=6, model_calls=1, steps=[dict(
            stage='planning', attempt=1, status='running', codes=[],
            reasoning_text='PRIVATE_ANSWER_KEY: median=30',
            reasoning_truncated=False, summary='PRIVATE_ANSWER_KEY: option C')])

    def manual_body(self, goal, patch_id, node):
        return dict(base_goal_version=goal['goal_version'], base_graph_version=0,
            working_patch_id=patch_id, kind='manual', node_id=node,
            instruction='比较填0与中位数的小练习', source_goal_id=None,
            target_graph_version=None)

    def test_manual_preview_uses_working_map_and_preserves_formal_map(self):
        goal, _, patch_id = self.map()
        before = self.graph(goal)
        response = self.write('/goals/'+goal['goal_id']+'/patch-proposals',
            self.manual_body(goal, patch_id, before['nodes'][0]['node_id']))
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()['job_id']
        with self.app.state.db.transaction() as s:
            payload = copy.deepcopy(s.get(Job, job_id).payload)
        self.assertEqual(payload['working_base_patch_id'], patch_id)
        self.assertEqual(payload['graph']['nodes'], before['nodes'])
        self.assertIsNone(payload['formal_graph'])
        self.pending_worker(job_id)
        result = self.client.get('/api/v1/jobs/'+job_id).json()
        candidate = self.client.get('/api/v1/patches/'+result['result_patch_id']).json()
        self.assertEqual(candidate['kind'], 'manual')
        self.assertEqual(candidate['validation']['structural'], 'passed')
        self.assertEqual(candidate['status'], 'proposed')
        self.assertEqual(self.graph(goal), before, 'Preview does not replace the active map')
        self.assertEqual(self.client.get('/api/v1/goals/'+goal['goal_id']).json()['graph_version'], 0)

    def test_manual_rejects_wrong_or_stale_working_identity_before_queue(self):
        goal, conversation, patch_id = self.map()
        node = self.graph(goal)['nodes'][0]['node_id']
        changed = self.act(conversation, 'expand_node', target_node_id=node)
        self.pending_worker(changed.json()['messages'][-1]['actions'][0]['job_id'])
        before = self.client.get('/api/v1/goals/'+goal['goal_id']+'/jobs').json()
        for supplied in (patch_id, 'foreign-working-patch', None):
            with self.subTest(supplied=supplied):
                response = self.write('/goals/'+goal['goal_id']+'/patch-proposals',
                    self.manual_body(goal, supplied, node))
                self.assertEqual(response.status_code, 409, response.text)
                self.assertEqual(response.json()['code'], 'VERSION_CONFLICT')
        self.assertEqual(self.client.get('/api/v1/goals/'+goal['goal_id']+'/jobs').json(), before)

    def test_member_b_manual_worker_accepts_the_working_snapshot_without_model(self):
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        from skillsmap.services.agent_workspace import seed_working_map
        from skillsmap.services.graph_commands import commit
        goal = self.goal()
        # Use a structurally valid, goal-covering work map rather than the
        # generic mock tree, whose topics intentionally omit the photo goal.
        with self.app.state.db.transaction() as s:
            row = s.get(Goal, goal['goal_id'])
            seed_id, root = seed_working_map(s, row.owner_id, row, 'synthetic-desktop-run')
            created = commit(s, row.owner_id, row.id, dict(base_goal_version=row.goal_version,
                base_graph_version=0, working_patch_id=seed_id, reason='合成完整摄影工作稿', commands=[
                    dict(op='add_node', key='exposure', title='曝光与构图', description='拍摄曝光与构图练习',
                         kind='topic', scope=dict(capability_id=None, coverage=['曝光与构图'],
                             depth='application', context='摄影')),
                    dict(op='add_edge', source_id=root, target_id='exposure', relation='composition', requirement='required')]))
        patch_id = created['patch_id']
        node = next(n['node_id'] for n in self.graph(goal)['nodes'] if n['title']=='曝光与构图')
        body = self.manual_body(goal, patch_id, node)
        body['instruction'] = '曝光补偿小练习'
        response = self.write('/goals/'+goal['goal_id']+'/patch-proposals', body)
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()['job_id']
        with self.app.state.db.transaction() as s:
            payload = copy.deepcopy(s.get(Job, job_id).payload)
        checked = MemberBAlgorithmAdapter().propose(payload)
        self.assertEqual(checked['validation']['structural'], 'passed', checked['validation'])
        self.assertNotEqual(checked['validation']['semantic'], 'failed', checked['validation'])
        self.assertTrue(run_once(self.app.state.db, adapter=MemberBAlgorithmAdapter(), settings=self.app.state.settings))
        result = self.client.get('/api/v1/jobs/'+job_id).json()
        self.assertEqual(result['status'], 'succeeded', result)
        candidate = self.client.get('/api/v1/patches/'+result['result_patch_id']).json()
        self.assertTrue(any(op.get('value', {}).get('title') == body['instruction'] for op in candidate['operations']))
        self.assertEqual(candidate['status'], 'proposed')
        self.assertEqual(self.client.get('/api/v1/goals/'+goal['goal_id']).json()['graph_version'], 0)

    def test_manual_late_result_cannot_restore_a_rejected_working_map(self):
        goal, _, patch_id = self.map()
        before = self.graph(goal)
        response = self.write('/goals/'+goal['goal_id']+'/patch-proposals',
            self.manual_body(goal, patch_id, before['nodes'][0]['node_id']))
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()['job_id']
        with self.app.state.db.transaction() as s:
            payload = copy.deepcopy(s.get(Job, job_id).payload)
            old = s.get(Patch, patch_id)
            old.status = 'rejected'
            old.data = {**old.data, 'status':'rejected'}
        candidate = MockAlgorithmAdapter().propose(payload)
        candidate['content_status'] = 'source_missing'
        candidate['validation']['semantic'] = 'pending'
        adapter = Mock(propose=Mock(return_value=candidate), materials_resolver=None,
            result_is_skeleton=False, generation_provider=None)
        self.assertTrue(run_once(self.app.state.db, adapter=adapter, settings=self.app.state.settings))
        job = self.client.get('/api/v1/jobs/'+job_id).json()
        self.assertIn(job['status'], ('failed','needs_input'))
        self.assertEqual(job['error']['code'], 'VERSION_CONFLICT')
        self.assertIsNone(job['result_patch_id'])
        self.assertIsNone(self.graph(goal))

    def test_practice_progress_filters_stream_poll_and_legacy_public_traces(self):
        goal, conversation, _ = self.map()
        node = self.graph(goal)['nodes'][0]['node_id']
        with patch.object(self.app.state.agent.runtime, 'status', return_value={
                **self.app.state.agent.runtime.status(), 'text_ready':True}):
            response = self.send(conversation, node_id=node, autonomous=True, background=True,
                practice_turn=dict(stage='question', question_id=None, help_used=False))
        self.assertEqual(response.status_code, 202, response.text)
        run_id = response.json()['runs'][-1]['run_id']
        RunCancellation(self.app.state.db, run_id, None).on_step(self.trace())
        with self.app.state.db.transaction() as s:
            row = s.get(AgentRun, run_id)
            self.assertNotIn('PRIVATE_ANSWER_KEY', json.dumps(row.data['public']))
            # Old stored progress receives the same read-time protection.
            row.data = {**row.data, 'public':{**row.data['public'], 'execution':self.trace()}}
            owner = row.owner_id
        from skillsmap.services.agent_events import snapshot
        public = snapshot(self.app.state.db, owner, run_id)
        self.assertNotIn('PRIVATE_ANSWER_KEY', json.dumps(public))
        self.assertEqual(public['execution']['steps'][0]['status'], 'running')
        self.assertNotIn('PRIVATE_ANSWER_KEY', json.dumps(self.get(conversation)))

    def test_complete_task_is_saved_bound_and_carried_into_feedback(self):
        goal, conversation, _ = self.map()
        node = self.graph(goal)['nodes'][0]['node_id']
        instructions = '## 数据\n```csv\ncase_id,latency_ms\nA,10\nB,\nC,30\n```\n## 检查标准\n保留原列并解释两种均值。'
        output = proposal('practice', practice=dict(stage='question', question='清洗CSV。',
            coverage=['列表'], items=[dict(item_id='code', kind='text', prompt='提交代码。')]))
        output['plan']['answer'] = instructions
        output['execution'] = self.trace()
        response, _ = self.request(conversation, node,
            dict(stage='question', question_id=None, help_used=False, activity='project'), output)
        self.assertEqual(response.status_code, 200, response.text)
        conversation = response.json()
        record = conversation['messages'][-1]['actions'][0]['data']['practice']
        self.assertEqual(record['instructions'], instructions)
        self.assertEqual(record['question'], '清洗CSV。')
        self.assertNotIn('PRIVATE_ANSWER_KEY', json.dumps(conversation))
        self.assertEqual(self.get(conversation)['messages'][-1]['actions'][0]['data']['practice']['instructions'], instructions)
        responses = [dict(item_id='code', answer='合成代码和说明')]
        text = json.dumps(responses, ensure_ascii=False, separators=(',',':'))
        result, reply = self.request(conversation, node,
            dict(stage='feedback', question_id=record['question_id'], help_used=True,
                 activity='project', responses=responses), self.feedback(record, text, True), text)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(reply.call_args.args[0]['practice_questions'][0]['instructions'], instructions)
        feedback = result.json()['messages'][-1]['actions'][0]['data']['practice']
        self.assertEqual(feedback['instructions'], instructions)
        self.assertEqual(feedback['independence'], 'assisted')
        self.assertEqual(self.client.get('/api/v1/goals/'+goal['goal_id']).json()['graph_version'], 0)

    def test_normal_chat_progress_still_has_reasoning(self):
        from types import SimpleNamespace
        from skillsmap.services.agent_conversations import run_view
        trace = self.trace()
        value = run_view(SimpleNamespace(data={'body':{}, 'public':{'execution':trace}},
            status='running', updated_at='2026-11-16T00:00:00Z'))
        self.assertEqual(value['execution']['steps'][0]['reasoning_text'], trace['steps'][0]['reasoning_text'])
        self.assertEqual(trace, self.trace(), 'Public projection does not mutate stored trace')
