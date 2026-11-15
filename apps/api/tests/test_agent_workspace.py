"""Agent working-copy editing, persistent plans and open-domain practice; no network."""
import copy
import json
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from skillsmap.models.entities import Job, Goal
from skillsmap.services.jobs import run_once
from skillsmap.services.agent_workspace import working_graph
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
from skillsmap.core.contracts import validate
from skillsmap.integrations.ai_provider import AIRuntime
import test_agent_conversations as fixtures
from test_agent_conversations import proposal


class AgentWorkspaceTests(unittest.TestCase):
    setUp=fixtures.AgentConversationTests.setUp
    tearDown=fixtures.AgentConversationTests.tearDown
    login=fixtures.AgentConversationTests.login
    write=fixtures.AgentConversationTests.write
    start=fixtures.AgentConversationTests.start
    send=fixtures.AgentConversationTests.send
    get=fixtures.AgentConversationTests.get
    goal=fixtures.AgentConversationTests.goal

    def act(self,c,kind,message='合成请求',selected_node_id=None,**fields):
        output=proposal(kind,instruction=message,**fields);output['model_calls']=1
        output['plan']['answer']='先做一个小例子，再试着自己改一下。'
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}), patch.object(self.app.state.agent,'reply',return_value=output):
            return self.send(c,message,autonomous=True,node_id=selected_node_id)

    def pending_worker(self,job_id):
        with self.app.state.db.transaction() as s:body=copy.deepcopy(s.get(Job,job_id).payload)
        value=MockAlgorithmAdapter().propose(body)
        value['content_status']='source_missing';value['validation']['semantic']='pending'
        adapter=Mock();adapter.propose.return_value=value
        adapter.materials_resolver=None;adapter.result_is_skeleton=False;adapter.generation_provider=None
        self.assertTrue(run_once(self.app.state.db,adapter=adapter,settings=self.app.state.settings))
        self.assertEqual(self.client.get('/api/v1/jobs/'+job_id).json()['status'],'succeeded')

    def map(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'generate_map','生成地图');self.assertEqual(response.status_code,200,response.text)
        a=response.json()['messages'][-1]['actions'][0];self.pending_worker(a['job_id'])
        c=self.get(c);return g,c,c['messages'][-1]['actions'][0]['patch_id']

    def graph(self,g):
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);return copy.deepcopy(working_graph(s,goal.owner_id,goal)[0])

    def plan(self,node_id=None):
        return dict(summary='先练列表整理，再读写文件。',capability_notes=['已自述理解列表，尚未独立核验。'],
            steps=[dict(node_id=node_id,title='合并名单',activity='写一个保留重复名字的小脚本',reason='贴近你的应用目标',source_ids=[])])

    def test_pending_working_map_expands_twice_without_manual_acceptance(self):
        g,c,first=self.map();original=self.graph(g);node=original['nodes'][0]['node_id']
        response=self.act(c,'expand_node','给基础部分补几个例子',target_node_id=node)
        self.assertEqual(response.status_code,200,response.text)
        job=response.json()['messages'][-1]['actions'][0]['job_id'];self.pending_worker(job)
        second=self.graph(g);self.assertEqual(len(second['nodes']),len(original['nodes'])+3)
        c=self.get(c);new_node=next(n['node_id'] for n in second['nodes'] if n['node_id'] not in {n['node_id'] for n in original['nodes']})
        response=self.act(c,'expand_node','继续细分这里',target_node_id=new_node)
        self.assertEqual(response.status_code,200,response.text)
        job=response.json()['messages'][-1]['actions'][0]['job_id'];self.pending_worker(job)
        final=self.graph(g);self.assertEqual(len(final['nodes']),len(original['nodes'])+6)
        self.assertTrue({n['node_id'] for n in original['nodes']} <= {n['node_id'] for n in final['nodes']})
        action=self.get(c)['messages'][-1]['actions'][0]
        self.assertEqual(len(action['data']['round_operations']),6)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']).json()['graph_version'],0)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/graph').status_code,404)

    def test_draft_node_can_be_selected_and_read_for_teaching(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]
        response=self.act(c,'answer','解释这个节点')
        self.assertEqual(response.status_code,200,response.text)
        with patch.object(self.app.state.agent,'reply',return_value=proposal()):
            response=self.send(response.json(),'给我一个例子',node_id=node['node_id'],autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['messages'][-1]['context_title'],node['title'])

    def test_working_map_view_is_saveable_without_publishing_and_foreign_ids_are_rejected(self):
        g,c,_=self.map();nodes=self.graph(g)['nodes'];node_id=nodes[0]['node_id']
        def put(body,key):
            return self.client.put('/api/v1/goals/'+g['goal_id']+'/view-state',json=body,
                headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.client.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':key})
        state=dict(view_version=0,layout='map',focused_node_id=node_id,
            positions=[dict(node_id=node_id,x=123,y=456)],viewport=dict(x=-20,y=30,zoom=0.5))
        state['layouts']={'map':dict(positions=copy.deepcopy(state['positions']),viewport=copy.deepcopy(state['viewport'])),
            'tree':dict(positions=[dict(node_id=node_id,x=800,y=900)],viewport=dict(x=10,y=20,zoom=.8))}
        response=put(dict(base_view_version=0,state=state),'save-view')
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json();self.assertEqual(saved['view_version'],1)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/view-state').json(),saved)
        bad=copy.deepcopy(saved);bad['layouts']['tree']['positions'][0]['node_id']='foreign-node'
        self.assertEqual(put(dict(base_view_version=1,state=bad),'foreign-layout').status_code,422)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']).json()['graph_version'],0)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/graph').status_code,404)
        stale=put(dict(base_view_version=0,state=state),'stale-view')
        self.assertEqual(stale.status_code,409)
        bad={**saved,'focused_node_id':'foreign-or-unreviewed-node'}
        response=put(dict(base_view_version=1,state=bad),'bad-view')
        self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/view-state').json(),saved)

    def test_node_resource_links_survive_other_turns_and_do_not_become_graph_evidence(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        source=json.loads(Path('packages/contracts/examples/ai-chat-response.json').read_text(encoding='utf8'))['sources'][0]
        output=proposal();output['model_calls']=2;output['sources']=[source];output['plan']['answer']='读这一节 [S1]'
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.send(c,'帮我找资料',node_id=node,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        before=self.graph(g)
        self.act(response.json(),'answer','换个话题')
        result=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace',params={'node_id':node})
        self.assertEqual(result.status_code,200,result.text);validate(result.json(),'LearningWorkspace')
        links=result.json()['node_resources'];self.assertEqual(len(links),1)
        self.assertEqual(links[0]['source']['url'],source['url']);self.assertEqual(links[0]['content_basis'],'link_metadata')
        self.assertEqual(self.graph(g),before)

    def test_reusing_saved_excerpt_preserves_evidence_but_mismatched_url_does_not(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id'];before=self.graph(g)
        source=json.loads(Path('packages/contracts/examples/ai-chat-response.json').read_text(encoding='utf8'))['sources'][0]
        doc=dict(source_id=source['source_id'],url=source['url'],text='合成正文',truncated=False,
                 retrieved_at='2026-01-01T00:00:00Z',sha256='0'*64,basis='page_excerpt')
        output=proposal();output.update(model_calls=2,sources=[source],documents={source['source_id']:doc})
        output['plan']['answer']='已经读过正文 [S1]'
        def send_output(value,message):
            nonlocal c
            with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',return_value=value):
                result=self.send(c,message,node_id=node,autonomous=True)
            self.assertEqual(result.status_code,200,result.text)
            c=result.json()
            return self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace',params={'node_id':node}).json()['node_resources'][0]
        first=send_output(output,'阅读资料')
        output.pop('documents')
        reused=send_output(output,'复用原正文，不重新读取')
        self.assertEqual(reused['content_basis'],'page_excerpt');self.assertEqual(reused['read_at'],first['read_at'])
        output['sources']=[{**source,'url':'https://example.com/changed'}]
        send_output(output,'只有另一个新链接')
        all_links=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace',params={'node_id':node}).json()['node_resources']
        new=next(r for r in all_links if r['source']['url']=='https://example.com/changed')
        self.assertEqual(new['content_basis'],'link_metadata');self.assertIsNone(new['read_at'])
        self.assertEqual(self.graph(g),before)

    def test_ten_sources_can_be_saved_with_plan_and_only_cited_links_bind_to_node(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id'];before=self.graph(g)
        sources=json.loads(Path('packages/contracts/examples/ai-chat-research-response.json').read_text(encoding='utf8'))['sources']
        plan=self.plan(node);plan['steps'][0]['source_ids']=[sources[0]['source_id'],sources[-1]['source_id']]
        output=proposal('resources',learning_plan=plan);output['model_calls']=2;output['sources']=sources
        output['plan']['answer']='第一批与第二批章节 [S1] [S10]'
        def reply(snapshot,*args,**kwargs):
            snapshot['search_source_ids']=[s['source_id'] for s in sources]
            return output
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',side_effect=reply):
            response=self.send(c,'只补资料，不改地图',node_id=node,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        record=response.json()['messages'][-1]['actions'][0]['data']['learning_plan'];validate(record,'AgentLearningPlan')
        self.assertEqual(len(record['sources']),10)
        links=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace',params={'node_id':node}).json()['node_resources']
        self.assertEqual({r['source']['source_id'] for r in links},{sources[0]['source_id'],sources[-1]['source_id']})
        self.assertEqual(self.graph(g),before)

    def test_natural_rollback_restores_working_copy_and_keeps_learning_records(self):
        g,c,first=self.map();original=self.graph(g)
        response=self.act(c,'learning_report','我完成了基础练习',record_learning=True);c=response.json()
        event=self.client.get('/api/v1/learner-events').json()['items'][0]
        response=self.act(c,'expand_node','继续细分',target_node_id=original['nodes'][0]['node_id'])
        self.pending_worker(response.json()['messages'][-1]['actions'][0]['job_id']);c=self.get(c)
        response=self.act(c,'rollback_map','撤销刚才的改动',target_working_patch_id=first,rollback_request_quote='撤销刚才的改动')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.graph(g)['nodes'],original['nodes'])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'][0],event)
        self.assertEqual(response.json()['messages'][-1]['actions'][0]['status'],'completed')
        self.assertEqual(len(response.json()['messages'][-1]['actions'][0]['data']['round_operations']),6)

    def test_stale_working_job_is_rejected_before_calling_provider(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        response=self.act(c,'expand_node','细分',target_node_id=node);job_id=response.json()['messages'][-1]['actions'][0]['job_id']
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);goal.goal_version+=1
        adapter=Mock()
        run_once(self.app.state.db,adapter=adapter,settings=self.app.state.settings)
        adapter.propose.assert_not_called()
        job=self.client.get('/api/v1/jobs/'+job_id).json()
        self.assertEqual(job['status'],'failed');self.assertEqual(job['error']['code'],'VERSION_CONFLICT')

    def test_working_edits_cannot_fork_while_previous_job_is_queued(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        response=self.act(c,'expand_node','细分',target_node_id=node)
        second=self.act(response.json(),'expand_node','再细分',target_node_id=node)
        self.assertEqual(second.status_code,429,second.text)

    def test_background_turn_waits_for_map_and_uses_completed_snapshot(self):
        from skillsmap.services.agent_tasks import run_once as run_agent
        g,c,_=self.map(); node=self.graph(g)['nodes'][0]['node_id']
        queued=self.act(c,'expand_node','细分目标',target_node_id=node)
        job=queued.json()['messages'][-1]['actions'][0]['job_id']
        accepted=self.send(queued.json(),'请安排下一步',background=True,autonomous=True,node_id=node)
        self.assertEqual(accepted.status_code,202,accepted.text)
        output=proposal('next_steps',learning_plan=self.plan(node))
        with patch.object(self.app.state.agent,'reply',return_value=output) as reply:
            self.assertFalse(run_agent(self.app.state.db,self.app.state.agent))
            reply.assert_not_called()
            self.pending_worker(job)
            current=self.graph(g)
            self.assertTrue(run_agent(self.app.state.db,self.app.state.agent))
            snapshot=reply.call_args.args[0]
            self.assertEqual(snapshot['graph'],current)
        result=self.get(accepted.json())
        self.assertEqual(result['runs'][-1]['status'],'completed')
        self.assertEqual(sum(m['content']=='请安排下一步' for m in result['messages']),1)

    def test_waiting_turn_can_be_stopped_without_inference(self):
        from skillsmap.services.agent_tasks import run_once as run_agent
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        queued=self.act(c,'expand_node','细分目标',target_node_id=node)
        job=queued.json()['messages'][-1]['actions'][0]['job_id']
        accepted=self.send(queued.json(),'等待中的问题',background=True,autonomous=True).json()
        run_id=accepted['runs'][-1]['run_id']
        self.assertEqual(self.write('/agent-runs/'+run_id+'/stop',{}).status_code,200)
        self.pending_worker(job)
        with patch.object(self.app.state.agent,'reply',side_effect=AssertionError('stopped turn must not run')):
            self.assertFalse(run_agent(self.app.state.db,self.app.state.agent))
        self.assertEqual(self.get(accepted)['runs'][-1]['status'],'cancelled')

    def test_waiting_map_does_not_block_other_conversations(self):
        from skillsmap.services.agent_tasks import run_once as run_agent
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        queued=self.act(c,'expand_node','细分目标',target_node_id=node)
        waiting=self.send(queued.json(),'等待地图',background=True,autonomous=True).json()
        other=self.start()
        other=self.send(other,'另一领域的问题',background=True,autonomous=True).json()
        with patch.object(self.app.state.agent,'reply',return_value=proposal()) as reply:
            self.assertTrue(run_agent(self.app.state.db,self.app.state.agent))
            self.assertEqual(reply.call_args.args[0]['conversation_id'],other['conversation_id'])
        self.assertEqual(self.get(other)['runs'][-1]['status'],'completed')
        self.assertEqual(self.get(waiting)['runs'][-1]['status'],'running')

    def test_pending_job_with_missing_version_is_reported_without_a_server_error(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        queued=self.act(c,'expand_node','细分目标',target_node_id=node)
        job_id=queued.json()['messages'][-1]['actions'][0]['job_id']
        with self.app.state.db.transaction() as s:
            row=s.get(Job,job_id);payload=copy.deepcopy(row.payload);payload.pop('goal');row.payload=payload
        response=self.send(queued.json(),'继续',background=True,autonomous=True,node_id=node)
        self.assertEqual(response.status_code,422,response.text)
        self.assertIn('地图任务版本不完整',response.json()['message'])

    def test_agent_plan_persists_without_graph_or_rule_ranking_or_reload_inference(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'next_steps','安排一下下一步',learning_plan=self.plan())
        self.assertEqual(response.status_code,200,response.text)
        with patch('skillsmap.services.learning_workspace._rule_learning_context',side_effect=AssertionError('rule ranking forbidden')):
            first=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
            second=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        validate(first,'LearningWorkspace')
        self.assertEqual(first['agent_plan'],second['agent_plan']);self.assertFalse(first['agent_plan_stale'])
        self.assertRegex(first['decision_basis_id'],r'^db-[a-f0-9]{64}$')
        self.assertEqual(first['decision_basis_id'],second['decision_basis_id'])
        self.assertEqual(first['agent_plan_stale_reasons'],[])
        self.assertNotIn('_learning_plan_basis',str(self.get(c)))
        self.assertEqual(first['graph_version'],0);self.assertEqual(first['plan'],{})
        self.assertEqual(self.get(c)['runs'][0]['model_calls'],1)

    def test_repeated_workspace_reads_are_stable_and_never_call_model_or_search(self):
        goal=self.goal()
        with patch.object(AIRuntime,'chat',side_effect=AssertionError('workspace read must be local')) as chat, \
             patch.object(AIRuntime,'search_with_usage',side_effect=AssertionError('workspace read must be local')) as search:
            first=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace')
            second=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace')
        self.assertEqual(first.status_code,200,first.text);self.assertEqual(second.status_code,200,second.text)
        self.assertEqual(first.json()['decision_basis_id'],second.json()['decision_basis_id'])
        chat.assert_not_called();search.assert_not_called()

    def test_plan_rejects_invented_nodes_and_sources_without_saving_artifact(self):
        g=self.goal()
        for fields in [('node', 'not-owned-node'),('source','not-returned-source')]:
            c=self.start(g['goal_id']);value=self.plan()
            if fields[0]=='node':value['steps'][0]['node_id']=fields[1]
            else:value['steps'][0]['source_ids']=[fields[1]]
            response=self.act(c,'next_steps','安排一下',learning_plan=value)
            self.assertEqual(response.status_code,422,response.text)
        result=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        self.assertIsNone(result['agent_plan'])

    def test_plan_becomes_stale_after_new_map_and_preserves_original_plan(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        response=self.act(c,'next_steps','继续学什么',learning_plan=self.plan(node));c=response.json()
        before=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        response=self.act(c,'expand_node','细分',target_node_id=node)
        self.pending_worker(response.json()['messages'][-1]['actions'][0]['job_id'])
        after=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        self.assertTrue(after['agent_plan_stale']);self.assertEqual(before['agent_plan'],after['agent_plan'])
        self.assertIn('技能地图的节点或关系已经变化。',after['agent_plan_stale_reasons'])
        from skillsmap.models.entities import Goal
        current=self.get(c)
        with self.app.state.db.transaction() as s:
            owner=s.get(Goal,g['goal_id']).owner_id
            snapshot,_=self.app.state.agent.begin(s,owner,current['conversation_id'],dict(
                base_conversation_version=current['conversation_version'],message='查看当前学习建议',node_id=None,
                images=[],use_search=False,explanation_preference='例子',autonomous=True),'stale-plan-context')
            self.assertTrue(snapshot['agent_plan_stale'])
            self.assertIsNone(snapshot['learning_plan'])

    def test_agent_question_and_feedback_save_actual_answer_without_mastery(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'practice','给我一道题',practice=dict(stage='question',question='怎么保留两份名单中的重复项？',coverage=['列表合并']))
        self.assertEqual(response.status_code,200,response.text)
        c=response.json();question=c['messages'][-1]['actions'][0]['data']['practice']
        response=self.act(c,'practice','我用a+b，之前看过提示',practice=dict(stage='feedback',question_id=question['question_id'],feedback='合并思路正确，可以再试append和extend。',outcome='looks_correct',answer_quote='我用a+b',help_used=True),learning_plan=self.plan())
        self.assertEqual(response.status_code,200,response.text)
        records=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['agent_practices']
        self.assertEqual(len(records),2);self.assertEqual(records[0]['answer'],'我用a+b，之前看过提示')
        self.assertEqual(records[0]['independence'],'assisted')
        self.assertEqual(records[0]['grading_mode'],'ai_feedback')
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])
        self.assertEqual(self.client.get('/api/v1/rule-practices').json(),[])
        self.assertEqual(self.get(c)['messages'][-1]['actions'][0]['data']['practice'],records[0])

    def test_feedback_cannot_invent_question_or_quote(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'practice','这是一个问题',practice=dict(stage='feedback',question_id='invented',feedback='通过',outcome='looks_correct',answer_quote='旧消息里的答案'))
        self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['agent_practices'],[])

    def test_bound_ai_feedback_updates_rule_plan_and_expires_older_plan(self):
        g,c,_=self.map();graph=self.graph(g);node=graph['nodes'][0];node_id=node['node_id']
        response=self.act(c,'next_steps','安排下一步',learning_plan=self.plan(node_id))
        self.assertEqual(response.status_code,200,response.text);c=response.json()
        before=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        response=self.act(c,'practice','请出一道题',selected_node_id=node_id,
            practice=dict(stage='question',question='合成题目',coverage=node['scope']['coverage']))
        self.assertEqual(response.status_code,200,response.text);c=response.json()
        question=c['messages'][-1]['actions'][0]['data']['practice']
        self.assertNotIn('_practice_basis',str(c))
        response=self.act(c,'practice','我的合成答案',selected_node_id=node_id,
            practice=dict(stage='feedback',question_id=question['question_id'],feedback='先复习这一范围',
                outcome='needs_work',answer_quote='我的合成答案',help_used=True))
        self.assertEqual(response.status_code,200,response.text)
        after=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        feedback=response.json()['messages'][-1]['actions'][0]['data']['practice']
        self.assertNotEqual(before['decision_basis_id'],after['decision_basis_id'])
        self.assertTrue(after['agent_plan_stale'])
        self.assertEqual(after['event_count'],0)
        self.assertTrue(any(feedback['record_id'] in a.get('feedback_refs',[]) for a in after['plan']['actions']))
        self.assertFalse(any(t['evidence_status']=='verified_independent' for t in after['ledger']['current_graph_targets']))
        response=self.act(response.json(),'practice','我的第二次合成答案',selected_node_id=node_id,
            practice=dict(stage='feedback',question_id=question['question_id'],feedback='继续练习',
                outcome='looks_correct',answer_quote='我的第二次合成答案',help_used=False),
            learning_plan=self.plan(node_id))
        self.assertEqual(response.status_code,200,response.text)
        newest=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        self.assertFalse(newest['agent_plan_stale'],'A plan saved with this atomic feedback binds the new feedback')

    def test_learning_report_retains_natural_answer_and_updates_plan_atomically(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'learning_report','我练完了列表合并，下一步呢？',record_learning=True,learning_plan=self.plan())
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn('先做一个小例子',response.json()['messages'][-1]['content'])
        workspace=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        self.assertFalse(workspace['agent_plan_stale']);self.assertEqual(len(workspace['agent_plan']['event_refs']),1)
        self.assertRegex(workspace['decision_basis_id'],r'^db-[a-f0-9]{64}$')

    def test_late_model_plan_is_rejected_after_evidence_changes_during_generation(self):
        from skillsmap.services.business import BusinessService
        from skillsmap.core.errors import ApiFailure, timestamp
        from skillsmap.models.entities import AgentRun
        goal=self.goal();conversation=self.start(goal['goal_id'])
        prior=self.act(conversation,'next_steps','先保存一份旧安排',learning_plan=self.plan())
        self.assertEqual(prior.status_code,200,prior.text);conversation=prior.json()
        with self.app.state.db.transaction() as s: owner=s.get(Goal,goal['goal_id']).owner_id
        snapshot=None
        with self.app.state.db.transaction() as s:
            snapshot,_=self.app.state.agent.begin(s,owner,conversation['conversation_id'],dict(
                base_conversation_version=conversation['conversation_version'],message='安排下一步',node_id=None,
                images=[],use_search=False,explanation_preference='例子',autonomous=True),'late-plan')
        before=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace').json()
        with self.app.state.db.transaction() as s:
            BusinessService(self.app.state.settings).self_report(s,owner,dict(goal_id=goal['goal_id'],node_id=None,
                scope=dict(capability_id=None,coverage=['迟到请求期间的新记录'],depth='unspecified',context='合成并发回归'),
                note='并发期间追加的合成自述',occurred_at=timestamp(),supersedes_event_id=None))
        output=proposal('next_steps',learning_plan=self.plan())
        with self.app.state.db.transaction() as s:
            with self.assertRaises(ApiFailure) as raised:
                self.app.state.agent.finish(s,owner,snapshot,output)
            self.assertEqual(raised.exception.code,'VERSION_CONFLICT')
        with self.app.state.db.transaction() as s:
            self.app.state.agent.terminate(s,owner,snapshot['run_id'],'failed','依据变化')
        restored=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace').json()
        self.assertTrue(restored['agent_plan_stale'])
        self.assertEqual(restored['agent_plan']['plan_id'],before['agent_plan']['plan_id'])
        self.assertIn('学习记录、更正或撤销状态已经变化。',restored['agent_plan_stale_reasons'])
        self.assertNotEqual(before['decision_basis_id'],restored['decision_basis_id'])
        with self.app.state.db.transaction() as s:
            run=s.get(AgentRun,snapshot['run_id'])
            self.assertEqual(run.status,'failed')

    def test_goal_version_change_during_model_call_blocks_plan_save(self):
        from skillsmap.core.errors import ApiFailure
        from skillsmap.models.entities import AgentRun
        goal=self.goal();conversation=self.start(goal['goal_id'])
        with self.app.state.db.transaction() as s: owner=s.get(Goal,goal['goal_id']).owner_id
        with self.app.state.db.transaction() as s:
            snapshot,_=self.app.state.agent.begin(s,owner,conversation['conversation_id'],dict(
                base_conversation_version=conversation['conversation_version'],message='安排下一步',node_id=None,
                images=[],use_search=False,explanation_preference='例子',autonomous=True),'plan-version-conflict')
        with self.app.state.db.transaction() as s:
            s.get(Goal,goal['goal_id']).goal_version+=1
        with self.app.state.db.transaction() as s:
            with self.assertRaises(ApiFailure) as raised:
                self.app.state.agent.finish(s,owner,snapshot,proposal('next_steps',learning_plan=self.plan()))
            self.assertEqual(raised.exception.code,'VERSION_CONFLICT')
        with self.app.state.db.transaction() as s:
            self.app.state.agent.terminate(s,owner,snapshot['run_id'],'failed','目标版本变化')
            self.assertEqual(s.get(AgentRun,snapshot['run_id']).status,'failed')

    def test_cancelled_run_cannot_save_a_late_plan(self):
        from skillsmap.models.entities import AgentRun
        goal=self.goal();conversation=self.start(goal['goal_id'])
        with self.app.state.db.transaction() as s: owner=s.get(Goal,goal['goal_id']).owner_id
        with self.app.state.db.transaction() as s:
            snapshot,_=self.app.state.agent.begin(s,owner,conversation['conversation_id'],dict(
                base_conversation_version=conversation['conversation_version'],message='安排下一步',node_id=None,
                images=[],use_search=False,explanation_preference='例子',autonomous=True),'cancelled-late-plan')
        with self.app.state.db.transaction() as s:
            self.app.state.agent.terminate(s,owner,snapshot['run_id'])
        with self.app.state.db.transaction() as s:
            self.app.state.agent.finish(s,owner,snapshot,proposal('next_steps',learning_plan=self.plan()))
        workspace=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace').json()
        self.assertIsNone(workspace['agent_plan'])
        with self.app.state.db.transaction() as s:
            self.assertEqual(s.get(AgentRun,snapshot['run_id']).status,'cancelled')

    def live_map_job(self, plan_result):
        from skillsmap.services.agent_conversations import AgentConversationService
        from skillsmap.integrations.ai_provider import AIRuntime
        from skillsmap.integrations.algorithm_adapter import create_adapter
        from test_ai_integration import Transport,completion,GOOD
        settings=replace(self.app.state.settings,algorithm_adapter='member_b_live',ai_enabled=True,
            ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,graph_search_enabled=False,
            ai_budget_path=str(Path(self.temp.name)/'automatic-plan-budget.sqlite'))
        self.app.state.agent=AgentConversationService(settings,db=self.app.state.db)
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'generate_map','生成地图');self.assertEqual(response.status_code,200,response.text)
        id=response.json()['messages'][-1]['actions'][0]['job_id']
        self.assertEqual(self.act(response.json(),'answer','循环还不太会，曝光也还不太会',ability_observations=[dict(quote='循环还不太会',coverage=['循环'],status='needs_help'),dict(quote='曝光也还不太会',coverage=['曝光'],status='needs_help')]).status_code,200)
        good=copy.deepcopy(GOOD);good['nodes'][0].update(title=g['spec']['title'],description='曝光与构图')
        good['nodes'][0]['scope']['coverage']=['曝光与构图']
        transport=Transport(completion(json.dumps(good)),completion(json.dumps(good)),plan_result if isinstance(plan_result,Exception) else completion(json.dumps(plan_result)),plan_result if isinstance(plan_result,Exception) else completion(json.dumps(plan_result)))
        adapter=create_adapter('member_b_live',enable_mock=False,settings=settings)
        provider=adapter.generation_provider.provider;provider.incremental_output=False;provider.runtime=AIRuntime(settings,opener=transport)
        adapter.materials_resolver=provider.materials
        self.assertTrue(run_once(self.app.state.db,adapter=adapter,settings=settings))
        return g,c,id,transport

    def test_live_graph_job_automatically_saves_plan_with_actual_call_count(self):
        g,c,id,transport=self.live_map_job(self.plan('goal'))
        job=self.client.get('/api/v1/jobs/'+id).json()
        self.assertEqual(job['status'],'succeeded');self.assertEqual(job['execution']['model_calls'],4)
        self.assertEqual(len(transport.requests),4)
        for _,body,_ in transport.requests[2:]:
            data=json.loads(body['messages'][1]['content'])
            self.assertEqual(data['memories'][0]['quotes'][0],'曝光也还不太会')
            self.assertEqual(len(data['memories']),1,'Unrelated programming memory must stay outside a photography plan')
            self.assertEqual(data['memories'][0]['evidence_status'],'unverified')
        restored=self.get(c);self.assertEqual(next(a for m in restored['messages'] for a in m['actions'] if a['job_id']==id)['status'],'completed')
        workspace=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()
        self.assertIsNotNone(workspace['agent_plan']);self.assertFalse(workspace['agent_plan_stale'])
        self.assertEqual(workspace['agent_plan']['steps'][0]['node_id'],'goal')
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/graph').status_code,404)

    def test_auto_plan_timeout_or_invented_reference_keeps_valid_map_without_retry(self):
        for result in (TimeoutError(),self.plan('invented-node')):
            g,c,id,transport=self.live_map_job(result)
            job=self.client.get('/api/v1/jobs/'+id).json()
            self.assertEqual(job['status'],'succeeded');self.assertEqual(len(transport.requests),3)
            self.assertTrue(self.graph(g)['nodes'])
            self.assertIsNone(self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['agent_plan'])

    def test_natural_learning_correction_preserves_old_event_and_rejects_retired_id(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'learning_report','我已经练过列表',record_learning=True);c=response.json()
        old=self.client.get('/api/v1/learner-events').json()['items'][0]
        basis_before=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['decision_basis_id']
        response=self.act(c,'learning_report','更正一下，其实只是看过示例，还不会独立写',record_learning=True,
            supersedes_event_id=old['event_id'],correction_request_quote='更正一下')
        self.assertEqual(response.status_code,200,response.text)
        events=self.client.get('/api/v1/learner-events').json()['items']
        self.assertEqual(len(events),2);self.assertIn(old,events)
        latest=next(e for e in events if e['supersedes_event_id']==old['event_id'])
        self.assertEqual(latest['note'],'更正一下，其实只是看过示例，还不会独立写')
        self.assertIsNone(latest['assessment'])
        basis_after=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['decision_basis_id']
        self.assertNotEqual(basis_before,basis_after)
        response=self.act(response.json(),'learning_report','再改一下',record_learning=True,
            supersedes_event_id=old['event_id'],correction_request_quote='再改一下')
        self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(len(self.client.get('/api/v1/learner-events').json()['items']),2)

    def test_feedback_or_plan_of_another_account_is_not_visible(self):
        from fastapi.testclient import TestClient
        g=self.goal();c=self.start(g['goal_id'])
        self.assertEqual(self.act(c,'next_steps','继续学',learning_plan=self.plan()).status_code,200)
        other=TestClient(self.app);self.login(other)
        self.assertEqual(other.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').status_code,404)
        other.close()

    def test_named_target_seeds_map_before_ability_is_known(self):
        c=self.start()
        response=self.act(c,'goal_draft','我想学摄影',draft_suggestions={'title':'摄影','domain':'摄影'},ready_to_start=False)
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json();self.assertTrue(saved['goal_id'])
        g=self.client.get('/api/v1/goals/'+saved['goal_id']).json()
        self.assertEqual(g['spec']['current_level'],'尚未了解')
        graph=self.graph(g);self.assertEqual(len(graph['nodes']),1)
        self.assertEqual(graph['nodes'][0]['title'],'摄影')
        action=saved['messages'][-1]['actions'][0]
        with self.app.state.db.transaction() as s:
            job=s.get(Job,action['job_id']);self.assertEqual(job.payload['graph']['nodes'],graph['nodes'])
            self.assertEqual(job.payload['working_base_patch_id'],action['data']['seed_patch_id'])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])
        self.assertEqual(self.get(c)['goal_id'],g['goal_id'])

    def test_agent_records_raw_ability_in_any_reply_and_shares_across_own_goals(self):
        g=self.goal();c=self.start(g['goal_id'])
        raw='我会一点列表，但是循环还不太会'
        response=self.act(c,'answer',raw,ability_observations=[dict(quote='我会一点列表',coverage=['列表'],status='self_reported'),dict(quote='循环还不太会',coverage=['循环'],status='needs_help')])
        self.assertEqual(response.status_code,200,response.text)
        saved=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['agent_abilities']
        self.assertEqual(len(saved),2);self.assertTrue(all(item['evidence_status']=='unverified' for item in saved))
        second=self.goal()
        self.assertEqual(self.client.get('/api/v1/goals/'+second['goal_id']+'/learning-workspace').json()['agent_abilities'],saved)
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_fabricated_ability_quote_is_rejected_without_saved_observation(self):
        g=self.goal();c=self.start(g['goal_id'])
        response=self.act(c,'answer','我想学Python',ability_observations=[dict(quote='已经掌握Python',coverage=['Python'],status='self_reported')])
        self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').json()['agent_abilities'],[])


if __name__=='__main__':unittest.main()
