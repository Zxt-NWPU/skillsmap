"""Natural question lifecycle and bounded edits with synthetic provider HTTP."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch
import test_agent_conversations as fixtures
from test_ai_integration import Transport,completion
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.services.active_diagnosis import question_tool,validate_final
from skillsmap.models.entities import AgentConversation,Goal,UserMemory
from sqlalchemy import select
from skillsmap.services.learner_position import save as save_position


class ActiveDiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.AgentConversationTests('test_account_restore_and_isolation');self.f.setUp();self.addCleanup(self.f.tearDown)
        self.app=self.f.app;self.client=self.f.client;self.goal=self.f.goal();self.path='/goals/'+self.goal['goal_id']+'/graph-commands'
        first=self.f.write(self.path,dict(base_goal_version=self.goal['goal_version'],base_graph_version=0,working_patch_id=None,reason='合成双分支',commands=[
            dict(op='add_node',key='a',title='曝光基础',description='快门与光圈',kind='foundation'),
            dict(op='add_node',key='b',title='构图基础',description='空间布局',kind='topic')]))
        self.assertEqual(first.status_code,201,first.text);self.patch=first.json()['patch_id']
        data=self.client.get('/api/v1/patches/'+self.patch).json()
        nodes=[o['value'] for o in data['operations'] if o['op']=='add_node']
        self.a=next(n['node_id'] for n in nodes if n['title']=='曝光基础');self.b=next(n['node_id'] for n in nodes if n['title']=='构图基础')
        self.thread=self.f.start(self.goal['goal_id']);self.raw='我拍过照片，但不会控制快门'

    def model(self,values):
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
            ai_budget_path=str(self.f.temp.name)+'/diagnostic-budget.sqlite')
        transport=Transport(*[completion(json.dumps(v,ensure_ascii=False)) for v in values])
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        return transport

    def candidate(self):
        return dict(candidate_id='shutter-question',dimension='独立操作',question='你上次拍照时自己调整过快门吗？',node_ids=[self.a],
            hypotheses=[dict(label='未调整',probability=.5),dict(label='已调整',probability=.5)],
            outcomes=[dict(label='没有',likelihoods=[1,0]),dict(label='有',likelihoods=[0,1])],importance=.9,answer_seconds=30)

    def ask(self):
        q=self.candidate();plan=fixtures.proposal(diagnostic_question_id='actual-question')['plan'];plan['answer']=q['question']
        transport=self.model([dict(tool='plan_diagnosis',candidates=[q]),plan,plan])
        with patch('skillsmap.services.active_diagnosis.new_id',return_value='actual-question'):
            result=self.f.send(self.thread,self.raw,autonomous=True)
        self.assertEqual(result.status_code,200,result.text);self.thread=result.json();return transport

    def test_question_is_recorded_only_after_review_and_resolves_in_natural_chat(self):
        transport=self.ask();self.assertEqual(len(transport.requests),3)
        action=self.thread['messages'][-1]['actions'][0]
        self.assertEqual(action['data']['diagnostic_question']['question_id'],'actual-question')
        raw='没有，我一直用自动模式';plan=fixtures.proposal(diagnostic_resolution=dict(question_id='actual-question',status='answered',quotes=[raw],summary='尚未独立调快门'))['plan']
        next_transport=self.model([plan,plan]);result=self.f.send(self.thread,raw,autonomous=True)
        self.assertEqual(result.status_code,200,result.text);self.thread=result.json()
        data=json.loads(next_transport.requests[0][1]['messages'][1]['content']);self.assertEqual(data['diagnostic_history'][0]['status'],'asked')
        self.assertEqual(self.thread['messages'][-1]['actions'][0]['data']['diagnostic_resolution']['status'],'answered')
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])
        # The same question is excluded even when punctuation changes.
        q=self.candidate();result=question_tool([q],dict(graph=dict(nodes=[dict(node_id=self.a)]),diagnostic_history=[q]))
        self.assertEqual(result['ranked'],[])

    def test_declined_question_is_not_asked_again_and_foreign_resolution_rejected(self):
        self.ask();raw='现在不想回答';plan=fixtures.proposal(diagnostic_resolution=dict(question_id='actual-question',status='deferred',quotes=[raw],summary='用户暂缓'))['plan']
        self.model([plan,plan]);result=self.f.send(self.thread,raw,autonomous=True);self.assertEqual(result.status_code,200,result.text)
        self.thread=result.json();bad=fixtures.proposal(diagnostic_resolution=dict(question_id='foreign-question',status='answered',quotes=[raw],summary='编造'))
        with patch.object(self.app.state.agent,'reply',return_value=bad):result=self.f.send(self.thread,raw,autonomous=True)
        self.assertEqual(result.status_code,422,result.text)

    def test_invalid_reference_quote_and_unasked_selected_question_rejected(self):
        snapshot=dict(body=dict(message=self.raw),graph=dict(nodes=[dict(node_id=self.a)]),diagnostic_history=[])
        cases=[fixtures.proposal(diagnostic_question_id='invented')['plan'],fixtures.proposal(diagnostic_resolution=dict(question_id='invented',status='answered',quotes=['我精通摄影'],summary='编造'))['plan']]
        for plan in cases:self.assertTrue(validate_final(plan,snapshot))
        with self.assertRaises(ValueError):question_tool([dict(self.candidate(),node_ids=['foreign'])],snapshot)
        value=question_tool([self.candidate()],snapshot);id=value['ranked'][0]['question_id']
        self.assertTrue(validate_final(fixtures.proposal(diagnostic_question_id=id)['plan'],snapshot))

    def test_local_replan_updates_one_node_and_preserves_other_branch(self):
        reason=dict(reason='先补快门操作，再继续拍摄练习',quotes=[self.raw],practice_question_ids=[])
        plan=fixtures.proposal('edit_graph',self.raw,local_replan=reason)['plan']
        transport=self.model([dict(tool='inspect_impact',node_ids=[self.a]),dict(tool='edit_graph',commands=[dict(op='update_node',node_id=self.a,description='先练习手动调整快门')]),plan,plan])
        result=self.f.send(self.thread,self.raw,autonomous=True);self.assertEqual(result.status_code,200,result.text)
        action=result.json()['messages'][-1]['actions'][0];self.assertEqual(len(transport.requests),4)
        self.assertEqual(action['data']['local_replan']['scope_kind'],'local');self.assertEqual(action['data']['local_replan']['protected_node_count'],2)
        self.assertEqual([o['value']['node_id'] for o in action['data']['round_operations']],[self.a])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_protected_batch_is_discarded_and_model_can_repair_without_alias_leak(self):
        plan=fixtures.proposal('edit_graph',self.raw,local_replan=dict(reason='补快门',quotes=[self.raw],practice_question_ids=[]))['plan']
        bad=[dict(op='update_node',node_id=self.b,description='不应修改构图')]
        good=[dict(op='update_node',node_id=self.a,description='补快门操作')]
        transport=self.model([dict(tool='inspect_impact',node_ids=[self.a]),dict(tool='edit_graph',commands=bad),dict(tool='edit_graph',commands=good),plan,plan])
        result=self.f.send(self.thread,self.raw,autonomous=True);self.assertEqual(result.status_code,200,result.text)
        self.assertIn('protected_node_changed',transport.requests[2][1]['messages'][-1]['content'])
        action=result.json()['messages'][-1]['actions'][0];self.assertEqual(len(action['data']['round_operations']),1)
        self.assertEqual(action['data']['round_operations'][0]['value']['node_id'],self.a)

    def test_unreviewed_scope_or_invented_feedback_never_commits(self):
        baseline=len(self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json())
        plan=fixtures.proposal('edit_graph',self.raw,local_replan=dict(reason='编造反馈',quotes=[],practice_question_ids=['not-completed']))['plan']
        transport=self.model([dict(tool='inspect_impact',node_ids=[self.a]),
            dict(tool='edit_graph',commands=[dict(op='update_node',node_id=self.a,description='未经有效复查的修改')]),*[plan for _ in range(6)]])
        result=self.f.send(self.thread,self.raw,autonomous=True)
        self.assertEqual(result.status_code,422,result.text)
        self.assertIn('action.local_replan.practice_question_ids',transport.requests[3][1]['messages'][-1]['content'])
        self.assertEqual(len(self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json()),baseline)

    def test_learner_update_during_replanning_rejects_stale_edit(self):
        plan=fixtures.proposal('edit_graph',self.raw,local_replan=dict(reason='先练快门',quotes=[self.raw],practice_question_ids=[]))['plan']
        self.model([dict(tool='inspect_impact',node_ids=[self.a]),dict(tool='edit_graph',commands=[dict(op='update_node',node_id=self.a,description='过时的路线')]),plan,plan])
        original=self.app.state.agent.reply
        def concurrent(snapshot,*args,**kwargs):
            output=original(snapshot,*args,**kwargs)
            state=dict(summary='另一轮已更新基础',position=dict(node_id=self.a,reason='实际经历',basis='self_reported'),
                dimensions=[dict(label='经历',summary='拍过照片',status='self_reported',node_ids=[self.a],quotes=[self.raw],practice_question_ids=[])],next_question=None)
            with self.app.state.db.transaction() as s:
                row=s.get(AgentConversation,self.thread['conversation_id']);goal=s.get(Goal,self.goal['goal_id'])
                row.data={**row.data,'_learner_state':save_position(s,row.owner_id,goal,snapshot,state,{})}
            return output
        before=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json()
        with patch.object(self.app.state.agent,'reply',side_effect=concurrent):result=self.f.send(self.thread,self.raw,autonomous=True)
        self.assertEqual(result.status_code,409,result.text)
        self.assertEqual(self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json(),before)

    def test_stop_after_review_discards_staged_edits(self):
        plan=fixtures.proposal('edit_graph',self.raw,local_replan=dict(reason='先练快门',quotes=[self.raw],practice_question_ids=[]))['plan']
        self.model([dict(tool='inspect_impact',node_ids=[self.a]),dict(tool='edit_graph',commands=[dict(op='update_node',node_id=self.a,description='取消的修改')]),plan,plan])
        original=self.app.state.agent.reply
        def stop(snapshot,*args,**kwargs):
            output=original(snapshot,*args,**kwargs)
            with self.app.state.db.transaction() as s:self.app.state.agent.terminate(s,snapshot['owner'],snapshot['run_id'])
            return output
        before=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json()
        with patch.object(self.app.state.agent,'reply',side_effect=stop):result=self.f.send(self.thread,self.raw,autonomous=True)
        self.assertEqual(result.status_code,200,result.text);self.assertEqual(result.json()['runs'][-1]['status'],'cancelled')
        self.assertEqual(self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json(),before)

    def test_question_history_is_shared_by_same_owned_goal_and_separate_from_other_goal(self):
        self.ask();other=self.f.start(self.goal['goal_id'])
        plan=fixtures.proposal()['plan'];transport=self.model([plan,plan])
        self.assertEqual(self.f.send(other,'继续聊摄影',autonomous=True).status_code,200)
        data=json.loads(transport.requests[0][1]['messages'][1]['content']);self.assertEqual(len(data['diagnostic_history']),1)
        unrelated=self.f.start(self.f.goal()['goal_id']);transport=self.model([plan,plan])
        self.assertEqual(self.f.send(unrelated,'不同学习目标',autonomous=True).status_code,200)
        data=json.loads(transport.requests[0][1]['messages'][1]['content']);self.assertEqual(data['diagnostic_history'],[])

    def test_deleted_quoted_memory_blocks_replan_even_without_derived_position(self):
        output=fixtures.proposal(memories=[dict(content='不会快门',quotes=[self.raw],tags=['快门'],kind='ability')])
        with patch.object(self.app.state.agent,'reply',return_value=output):saved=self.f.send(self.thread,self.raw,autonomous=True)
        self.assertEqual(saved.status_code,200,saved.text);self.thread=saved.json()
        plan=fixtures.proposal('edit_graph','根据之前的情况补基础',local_replan=dict(reason='补快门',quotes=[self.raw],practice_question_ids=[]))['plan']
        self.model([dict(tool='inspect_impact',node_ids=[self.a]),dict(tool='edit_graph',commands=[dict(op='update_node',node_id=self.a,description='依据已经删除的记忆')]),plan,plan])
        original=self.app.state.agent.reply
        def deleting(snapshot,*args,**kwargs):
            output=original(snapshot,*args,**kwargs)
            with self.app.state.db.transaction() as s:
                memory=s.scalar(select(UserMemory).where(UserMemory.status=='active'));memory.status='deleted';memory.version+=1
            return output
        before=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json()
        with patch.object(self.app.state.agent,'reply',side_effect=deleting):result=self.f.send(self.thread,'根据之前的情况补基础',autonomous=True)
        self.assertEqual(result.status_code,409,result.text)
        self.assertEqual(self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json(),before)
