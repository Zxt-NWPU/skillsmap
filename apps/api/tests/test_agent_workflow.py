"""Disposable HTTP workflow; no external models, searches or daily database."""
import copy
import unittest
from unittest.mock import patch
from skillsmap.core.contracts import validate
import test_goal_conversations as fixture
from skillsmap.services.bounded_agent_conversations import AgentService


class AgentWorkflowTests(unittest.TestCase):
    setUp=fixture.GoalConversationTests.setUp
    tearDown=fixture.GoalConversationTests.tearDown
    login=fixture.GoalConversationCases.login
    write=fixture.GoalConversationCases.write
    draft_update=fixture.GoalConversationCases.draft_update

    def start(self, goal_id=None):
        response=self.write('/algorithm-agent-conversations',{'goal_id':goal_id});self.assertEqual(response.status_code,200,response.text)
        value=response.json();validate(value,'AlgorithmAgentConversation');return value

    def turn(self,c,message='生成技能树',key=None):
        response=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/turns',dict(base_conversation_version=c['conversation_version'],message=message),key)
        self.assertEqual(response.status_code,200,response.text);validate(response.json(),'AlgorithmAgentConversation');return response.json()

    def decide(self,c,accept=True,key=None):
        response=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/actions',dict(base_conversation_version=c['conversation_version'],action_id=c['active_action']['action_id'],accept=accept),key)
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def goal(self):
        goal=self.write('/goals',fixture.SPEC).json()
        response=self.client.patch('/api/v1/goals/'+goal['goal_id'],json={'base_goal_version':goal['goal_version'],'spec':fixture.SPEC,'confirm':True},
            headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.client.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':'confirm-new-goal'})
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_new_goal_to_saved_field_review_is_persistent_and_explicit(self):
        c=self.turn(self.start(),'目标：学习摄影。领域：摄影。')
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        c=self.decide(c)
        self.assertIsNotNone(c['goal_conversation_id'])
        draft=self.client.get('/api/v1/goal-conversations/'+c['goal_conversation_id']).json()
        self.assertTrue(draft['turns'][-1]['clarification'].get('field_proposals'))
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        restored=self.client.get('/api/v1/algorithm-agent-conversations/'+c['conversation_id']).json()
        self.assertEqual(restored,c)

    def test_version_conflict_and_idempotent_turn_do_not_repeat_inference(self):
        c=self.start(self.goal()['goal_id']);next=self.turn(c,key='one-intent')
        with patch.object(AgentService,'decide',side_effect=AssertionError('replay must not infer')):
            self.assertEqual(self.turn(c,key='one-intent'),next)
        old=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/turns',dict(base_conversation_version=1,message='另一个要求'))
        self.assertEqual(old.status_code,409)

    def test_cancel_then_queue_replay_does_not_duplicate_job(self):
        c=self.turn(self.start(self.goal()['goal_id']));c=self.decide(c,False)
        self.assertIsNone(c['last_job_id'])
        c=self.turn(c);executed=self.decide(c,key='one-job')
        self.assertIsNotNone(executed['last_job_id'])
        self.assertEqual(self.decide(c,key='one-job'),executed)
        waiting=self.turn(executed,'生成技能树')
        self.assertEqual(waiting['messages'][-1]['decision']['status'],'waiting')

    def test_cross_owner_isolation_and_browser_cannot_choose_kind_or_identity(self):
        c=self.start();from fastapi.testclient import TestClient
        with TestClient(self.app) as other:
            self.login(other)
            self.assertEqual(other.get('/api/v1/algorithm-agent-conversations/'+c['conversation_id']).status_code,404)
        bad=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/turns',dict(base_conversation_version=1,message='生成',kind='publish',owner_id='other'))
        self.assertEqual(bad.status_code,422)

    def test_action_revalidates_current_goal_version(self):
        goal=self.goal();c=self.turn(self.start(goal['goal_id']))
        response=self.client.patch('/api/v1/goals/'+goal['goal_id'],json={'base_goal_version':goal['goal_version'],'spec':fixture.SPEC,'confirm':True},
            headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.client.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':'change-goal'})
        self.assertEqual(response.status_code,200,response.text)
        result=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/actions',dict(base_conversation_version=c['conversation_version'],action_id=c['active_action']['action_id'],accept=True))
        self.assertEqual(result.status_code,409)

    def test_unknown_graph_advice_and_no_reviewer_are_explicit(self):
        goal=self.goal();value=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-advice')
        self.assertEqual(value.status_code,200);validate(value.json(),'LearningAdvice');self.assertEqual(value.json()['actions'],[])

    def test_new_goal_confirmation_attach_and_generation_pause_preserve_events(self):
        c=self.decide(self.turn(self.start(),'目标：学习摄影。领域：摄影。'))
        draft=self.client.get('/api/v1/goal-conversations/'+c['goal_conversation_id']).json()
        draft=self.draft_update(draft,fixture.SPEC).json()
        response=self.write('/goal-conversations/'+draft['conversation_id']+'/confirm',dict(base_conversation_version=draft['conversation_version'],spec=fixture.SPEC))
        self.assertEqual(response.status_code,200,response.text)
        goal=response.json()
        response=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/goal',dict(base_conversation_version=c['conversation_version'],goal_id=goal['goal_id']))
        self.assertEqual(response.status_code,200,response.text);c=response.json()
        c=self.decide(self.turn(c))
        from skillsmap.models.entities import Job
        with self.app.state.db.transaction() as s:self.assertFalse(s.get(Job,c['last_job_id']).payload['allow_search'])
        from skillsmap.services.jobs import run_once
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        run_once(self.app.state.db,settings=self.app.state.settings,adapter=MemberBAlgorithmAdapter())
        refreshed=self.client.get('/api/v1/algorithm-agent-conversations/'+c['conversation_id']).json()
        self.assertEqual(refreshed['job']['status'],'degraded')
        self.assertFalse(refreshed['patch']['review_summary']['authorized_for_publication'])
        waiting=self.turn(refreshed,'细分摄影')
        self.assertEqual(waiting['messages'][-1]['decision']['status'],'waiting')
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_answer_specialist_uses_authorized_history_and_no_search_or_writes(self):
        from skillsmap.core.config import Settings
        from skillsmap.integrations.ai_provider import AIRuntime
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            settings=Settings('sqlite://',algorithm_adapter='member_b_live',enable_mock=False,run_worker=False,
                ai_enabled=True,ai_provider='workbuddy',workbuddy_api_key='synthetic',ai_lock_path=str(Path(folder)/'permit.lock'))
            context=dict(conversation_id='synthetic',message_id='turn',message='解释Python列表',goal=None,graph=None,
                         history=[dict(role='user',content='原始上下文')])
            usage={'input_tokens':1,'output_tokens':1}
            with patch.object(AIRuntime,'chat',side_effect=[('{"kind":"answer"}',usage),('列表是有序序列。',usage),('列表是有序序列。',usage)]) as model, \
                 patch.object(AIRuntime,'search',side_effect=AssertionError('must not search')):
                result=AgentService(settings,None).decide(context)
            self.assertEqual(result['reply'],'列表是有序序列。');self.assertIsNone(result['action'])
            self.assertEqual(result['model_calls'],3);self.assertEqual(model.call_count,3)
            self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_candidate_created_after_proposal_blocks_execution(self):
        goal=self.goal();c=self.turn(self.start(goal['goal_id']))
        from skillsmap.models.entities import Patch,Goal
        with self.app.state.db.transaction() as s:
            owner=s.get(Goal,goal['goal_id']).owner_id
            s.add(Patch(id='race-patch',owner_id=owner,goal_id=goal['goal_id'],status='proposed',data={}))
        response=self.write('/algorithm-agent-conversations/'+c['conversation_id']+'/actions',dict(base_conversation_version=c['conversation_version'],action_id=c['active_action']['action_id'],accept=True))
        self.assertEqual(response.status_code,409,response.text)
