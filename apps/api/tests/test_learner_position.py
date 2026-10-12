"""Grounded learner navigation with real synthetic HTTP/SQLite and fake models."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
from sqlalchemy import select
import test_agent_conversations as fixtures
from test_ai_integration import Transport, completion
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.integrations.agent_planner import preflight
from skillsmap.models.entities import AgentConversation, Goal, UserMemory
from skillsmap.services.learner_position import validate_proposal


class LearnerPositionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.AgentConversationTests('test_account_restore_and_isolation');self.f.setUp()
        self.addCleanup(self.f.tearDown);self.client=self.f.client;self.app=self.f.app
        self.goal=self.f.goal();self.path='/goals/'+self.goal['goal_id']+'/graph-commands'
        body=dict(base_goal_version=self.goal['goal_version'],base_graph_version=0,working_patch_id=None,reason='合成基础节点',commands=[
            dict(op='add_node',key='exposure',title='曝光基础',description='光圈快门与感光度',kind='foundation')])
        result=self.f.write(self.path,body);self.assertEqual(result.status_code,201,result.text)
        self.patch=result.json()['patch_id'];data=self.client.get('/api/v1/patches/'+self.patch).json()
        self.node=next(op['value']['node_id'] for op in data['operations'] if op['op']=='add_node' and op['value']['kind']=='foundation')
        self.thread=self.f.start(self.goal['goal_id']);self.raw='我用相机拍过照片，但不会控制快门'

    def state(self):
        return dict(summary='有拍摄经历，快门控制尚需了解',position=dict(node_id=self.node,reason='先练习快门控制，再进入复杂曝光',basis='self_reported'),
            dimensions=[dict(label='实际经历',summary='用相机拍过照片',status='self_reported',node_ids=[self.node],quotes=[self.raw],practice_question_ids=[]),
                dict(label='独立操作',summary='还需了解快门的独立操作情况',status='exploring',node_ids=[self.node],quotes=[],practice_question_ids=[]),
                dict(label='时间与条件',summary='尚未了解可用时间和设备',status='unknown',node_ids=[],quotes=[],practice_question_ids=[])],
            next_question='上一次拍照时，你自己调整过快门吗？')

    def send_state(self,state=None,raw=None,memories=None):
        output=fixtures.proposal(learner_state=state or self.state(),**({'memories':memories} if memories else {}))
        with patch.object(self.app.state.agent,'reply',return_value=output):response=self.f.send(self.thread,raw or self.raw,autonomous=True)
        # Failed runs are persisted and still advance the conversation version.
        self.thread=response.json() if response.status_code==200 else self.f.get(self.thread)
        return response

    def workspace(self):
        response=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/learning-workspace')
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_unknown_is_explicit_then_state_restores_without_learning_evidence(self):
        initial=self.workspace()['learner_state'];self.assertIsNone(initial['position']['node_id']);self.assertEqual(initial['position']['basis'],'unknown')
        response=self.send_state();self.assertEqual(response.status_code,200,response.text)
        state=self.workspace()['learner_state'];self.assertEqual(state['position']['node_id'],self.node)
        self.assertEqual(state['dimensions'][1]['status'],'exploring');self.assertEqual(state['dimensions'][2]['status'],'unknown')
        self.assertEqual(state['evidence_status'],'unverified')
        reread=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/learning-workspace?node_id='+self.node).json()
        self.assertEqual(reread['learner_state'],state)
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_deleted_and_corrected_memory_invalidates_derived_position(self):
        memory=dict(content='拍过照片但不会控制快门',tags=['摄影','快门'],kind='ability',quotes=[self.raw])
        response=self.send_state(memories=[memory]);self.assertEqual(response.status_code,200,response.text)
        self.assertFalse(self.workspace()['learner_state']['stale'])
        item=self.client.get('/api/v1/memories').json()[0]
        from skillsmap.services.personal_memory import delete
        with self.app.state.db.transaction() as s:
            owner=s.get(AgentConversation,self.thread['conversation_id']).owner_id
            delete(s,owner,item['memory_id'],dict(base_memory_version=1))
        state=self.workspace()['learner_state'];self.assertTrue(state['stale']);self.assertIsNone(state['position']['node_id'])
        self.assertEqual(state['dimensions'][0]['status'],'unknown')
        # An explicit new user statement can establish a fresh, owned memory.
        new='今天自己调整过快门了';value=self.state();value['dimensions'][0]['quotes']=[new]
        response=self.send_state(value,new,[dict(content='已经自行调整过快门',tags=['快门'],kind='ability',quotes=[new])])
        self.assertEqual(response.status_code,200,response.text);self.assertFalse(self.workspace()['learner_state']['stale'])
        with self.app.state.db.transaction() as s:
            row=s.scalar(select(UserMemory).where(UserMemory.status=='active'));row.version+=1
        self.assertTrue(self.workspace()['learner_state']['stale'])

    def test_invented_quotes_nodes_and_question_only_practice_are_rejected_atomically(self):
        self.assertEqual(self.send_state().status_code,200)
        baseline=self.workspace()['learner_state']
        cases=[]
        value=self.state();value['dimensions'][0]['quotes']=['我精通所有摄影技术'];cases.append(value)
        value=self.state();value['position']['node_id']='another-owner-node';cases.append(value)
        value=self.state();value['dimensions'][0].update(status='practice_observed',practice_question_ids=['unanswered-question']);cases.append(value)
        for value in cases:
            with self.subTest(value=value):
                self.assertEqual(self.send_state(value).status_code,422)
                self.assertEqual(self.workspace()['learner_state'],baseline)

    def test_graph_addition_keeps_position_but_removed_node_clears_it(self):
        self.assertEqual(self.send_state().status_code,200)
        body=dict(base_goal_version=self.goal['goal_version'],base_graph_version=0,working_patch_id=self.patch,reason='合成增量',commands=[
            dict(op='add_node',title='构图基础',description='构图练习',kind='topic')])
        added=self.f.write(self.path,body);self.assertEqual(added.status_code,201,added.text)
        self.assertEqual(self.workspace()['learner_state']['position']['node_id'],self.node)
        body.update(working_patch_id=added.json()['patch_id'],commands=[dict(op='remove_node',node_id=self.node)])
        removed=self.f.write(self.path,body);self.assertEqual(removed.status_code,201,removed.text)
        self.assertIsNone(self.workspace()['learner_state']['position']['node_id'])
        self.assertTrue(self.workspace()['learner_state']['stale'])

    def test_new_client_requires_state_and_model_repairs_then_reviews(self):
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',
            deepseek_allow_calls=True,ai_budget_path=str(self.f.temp.name)+'/learner-budget.sqlite')
        missing=fixtures.proposal()['plan'];good=fixtures.proposal(learner_state=self.state())['plan']
        transport=Transport(*[completion(json.dumps(value)) for value in (missing,good,good)])
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.f.send(self.thread,self.raw,autonomous=True,track_learner=True)
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(len(transport.requests),2)
        feedback=transport.requests[1][1]['messages'][-1]['content'];self.assertIn('action.learner_state',feedback)
        data=json.loads(transport.requests[0][1]['messages'][1]['content'])
        self.assertTrue(data['learner_state_required']);self.assertTrue(data['learner_map_nodes'])
        self.assertEqual(self.workspace()['learner_state']['position']['node_id'],self.node)

    def test_goal_changes_and_other_owner_do_not_keep_old_navigation(self):
        self.assertEqual(self.send_state().status_code,200)
        with self.app.state.db.transaction() as s:s.get(Goal,self.goal['goal_id']).goal_version+=1
        self.assertIsNone(self.workspace()['learner_state']['position']['node_id'])
        self.f.login(self.client)
        self.assertEqual(self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/learning-workspace').status_code,404)

    def test_staged_real_ids_allowed_and_basis_needs_matching_evidence(self):
        value=self.state();newnode=deepcopy(dict(node_id='new-backend-id',scope={},title='新基础'))
        snapshot=dict(goal=self.goal,body={'message':self.raw},history=[],graph={'nodes':[]},staged_graph={'nodes':[newnode]})
        value['position']['node_id']='new-backend-id'
        for item in value['dimensions']:item['node_ids']=['new-backend-id'] if item['node_ids'] else []
        self.assertEqual(validate_proposal(value,snapshot),[])
        value['position']['basis']='practice_observed'
        self.assertTrue(validate_proposal(value,snapshot))

    def test_initial_goal_unknown_state_does_not_wait_for_ability_questionnaire(self):
        self.thread=self.f.start()
        value=self.state();value.update(summary='先建立摄影目标，再了解基础',dimensions=[])
        value['position']=dict(node_id=None,reason='先了解你的拍摄经历',basis='unknown')
        output=fixtures.proposal('goal_draft',draft_suggestions={'title':'学习摄影'},learner_state=value)
        output['model_calls']=1
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.f.send(self.thread,'我想学习摄影',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        new_goal=response.json()['goal_id'];self.assertTrue(new_goal)
        state=self.client.get('/api/v1/goals/'+new_goal+'/learning-workspace').json()['learner_state']
        self.assertIsNone(state['position']['node_id']);self.assertFalse(state['stale'])
        self.assertEqual(state['summary'],value['summary'])

    def test_actual_feedback_supports_navigation_but_never_grants_mastery(self):
        output=fixtures.proposal('practice',practice=dict(stage='question',question='如何让快门更快？',coverage=['快门']))
        with patch.object(self.app.state.agent,'reply',return_value=output):
            question_response=self.f.send(self.thread,'考我一个简单例子',autonomous=True)
        self.assertEqual(question_response.status_code,200,question_response.text)
        self.thread=question_response.json();qid=self.thread['messages'][-1]['actions'][0]['data']['practice']['question_id']
        value=self.state();value['position']['basis']='practice_observed'
        value['dimensions'][0].update(status='practice_observed',quotes=[],practice_question_ids=[qid])
        output=fixtures.proposal('practice',learner_state=value,practice=dict(stage='feedback',question_id=qid,feedback='这个例子回答正确，继续试不同光线',outcome='looks_correct',answer_quote='调到1/500秒',help_used=False))
        with patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.f.send(self.thread,'调到1/500秒',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        state=self.workspace()['learner_state'];self.assertEqual(state['position']['basis'],'practice_observed')
        self.assertEqual(state['evidence_status'],'unverified');self.assertFalse(state['stale'])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_reopening_old_thread_does_not_restore_old_assessment(self):
        self.assertEqual(self.send_state().status_code,200)
        old_id=self.thread['conversation_id'];self.thread=self.f.start(self.goal['goal_id'])
        value=self.state();value['summary']='新的能力概况'
        self.assertEqual(self.send_state(value).status_code,200)
        with self.app.state.db.transaction() as s:
            s.get(AgentConversation,old_id).updated_at='2099-01-01T00:00:00Z'
        self.assertEqual(self.workspace()['learner_state']['summary'],'新的能力概况')

    def test_compaction_keeps_server_validated_findings_without_new_ability_claims(self):
        self.assertEqual(self.send_state().status_code,200)
        with self.app.state.db.transaction() as s:
            from skillsmap.services.agent_workspace import working_graph
            row=s.get(AgentConversation,self.thread['conversation_id']);goal=s.get(Goal,self.goal['goal_id'])
            graph,_=working_graph(s,row.owner_id,goal)
        snapshot=dict(body={'message':'继续吧'},history=[],graph=graph,memories=[],context_summary=[],learner_state=self.workspace()['learner_state'])
        self.assertEqual(validate_proposal(self.state(),snapshot),[])
        value=self.state();value['dimensions'][0]['quotes']=['我能熟练完成所有摄影任务']
        self.assertTrue(validate_proposal(value,snapshot))
