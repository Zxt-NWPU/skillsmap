"""Synthetic account Agent runs, persistence, tools and paid-call denial."""
import copy
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'apps/api/src'))
from dataclasses import replace
from unittest.mock import patch
import unittest
from fastapi.testclient import TestClient
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.services.jobs import run_once
from skillsmap.services.agent_conversations import AgentConversationService,view,owned
from skillsmap.integrations.ai_provider import AIRuntime
import test_goal_conversations as fixtures

def proposal(kind='answer',instruction='合成请求',**changes):
    return dict(plan=dict(answer='合成方案',action=dict(kind=kind,instruction=instruction,target_graph_version=None,**changes)),
        model_calls=0,search_calls=0,sources=[],warnings=[])

class AgentConversationTests(unittest.TestCase):
    def test_live_agent_search_permission_does_not_force_search(self):
        from test_ai_integration import Transport, completion
        from dataclasses import replace
        settings=replace(self.app.state.settings, ai_enabled=True, ai_provider='deepseek',
            deepseek_api_key='synthetic', deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name)/'agent-search.sqlite'))
        c=self.start()
        plan=proposal()['plan'];plan['answer']='先聊聊你希望学什么。'
        transport=Transport(*[completion(__import__('json').dumps(plan))]*2)
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'你好',use_search=True,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(len(transport.requests),2)
        self.assertEqual(response.json()['runs'][0]['search_calls'],0)

    def test_followup_reuses_owned_retrieved_links_without_another_search(self):
        from test_ai_integration import Transport, completion
        from test_deepseek_search import search_response
        import json
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',
            deepseek_api_key='synthetic',deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name)/'reuse-search.sqlite'))
        c=self.start();plan=proposal()['plan'];plan['answer']='官方列表教程 [S1]'
        transport=Transport(completion(json.dumps({'tool':'web_search','query':'Python official lists'})),
            search_response(),completion(json.dumps(plan)),completion(json.dumps(plan)),
            completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        first=self.send(c,'找官方列表教程',use_search=True,autonomous=True)
        self.assertEqual(first.status_code,200,first.text)
        saved=first.json();original=saved['messages'][-1]['result']['sources']
        second=self.send(saved,'复用刚才的链接，只换个例子',use_search=True,autonomous=True)
        self.assertEqual(second.status_code,200,second.text)
        final=second.json()
        self.assertEqual(final['messages'][-1]['result']['sources'],original)
        self.assertEqual(final['runs'][-1]['search_calls'],0)
        self.assertEqual(final['runs'][-1]['model_calls'],2)
        data=json.loads(transport.requests[4][1]['messages'][1]['content'])
        self.assertEqual(data['known_sources'],original)
        self.assertEqual(data['materials'][0]['source_ref']['url'],original[0]['url'])
        self.assertIn('未重新获取网页正文',data['materials'][0]['text'])
        self.assertIn('[S1]',final['messages'][-1]['content'])

    def test_live_agent_search_query_and_sources_are_actual_tool_observations(self):
        from test_ai_integration import Transport, completion
        from test_deepseek_search import search_response
        from dataclasses import replace
        import json
        settings=replace(self.app.state.settings, ai_enabled=True, ai_provider='deepseek',
            deepseek_api_key='synthetic', deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name)/'agent-search.sqlite'))
        c=self.start();plan=proposal()['plan'];plan['answer']='列表说明 [S1]'
        query='Python official list append extend'
        transport=Transport(completion(json.dumps({'tool':'web_search','query':query})),
            search_response(),completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'帮我查Python官方文档',use_search=True,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json();self.assertEqual(saved['runs'][0]['search_calls'],1)
        self.assertEqual(saved['runs'][0]['model_calls'],4)
        self.assertTrue(saved['messages'][-1]['result']['sources'])
        self.assertIn(query,json.dumps(transport.requests[1][1]))
        followup=json.loads(transport.requests[2][1]['messages'][-1]['content'])
        self.assertTrue(followup['tool_result']['observation']['sources'])

    def live_send(self, conversation, message, action):
        output = proposal('goal_draft', **action)
        output['model_calls'] = 1
        output['plan']['answer'] = '可以，照这个方向继续。'
        with patch.object(self.app.state.agent.runtime, 'status', return_value={**self.app.state.agent.runtime.status(), 'text_ready':True}), patch.object(self.app.state.agent, 'reply', return_value=output):
            return self.send(conversation, message, autonomous=True)

    def test_live_agent_understands_without_rule_field_or_acceptance_parser(self):
        c = self.start()
        spec = copy.deepcopy(fixtures.SPEC)
        spec.update(current_level='虚构专家', purpose='整理生活照片')
        spec['boundary']['notes'] = '周末学习，先用三个例子'
        with patch('skillsmap.integrations.member_b_algorithm.MemberBAlgorithmAdapter.clarify', side_effect=AssertionError('must not parse live semantics')):
            response = self.live_send(c, '我已经了解一点点曝光', dict(draft_suggestions=spec, current_level_quote='我已经了解一点点曝光', ready_to_start=True))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['goal_id'])
        goal = self.client.get('/api/v1/goals').json()[0]
        self.assertEqual(goal['spec']['current_level'], '我已经了解一点点曝光')
        self.assertEqual(goal['spec']['boundary']['notes'], '周末学习，先用三个例子')

    def test_live_agent_decides_to_ask_even_when_shape_is_complete(self):
        c = self.start()
        response = self.live_send(c, '了解一点摄影', dict(draft_suggestions=copy.deepcopy(fixtures.SPEC), current_level_quote='了解一点摄影', ready_to_start=False))
        self.assertEqual(response.status_code,200,response.text)
        self.assertTrue(response.json()['goal_id'])
        self.assertEqual(response.json()['messages'][-1]['content'], '可以，照这个方向继续。')

    def test_live_agent_pause_is_semantic_flag_and_old_user_quote_is_valid(self):
        c=self.start()
        first=self.live_send(c,'略知曝光',dict(draft_suggestions=copy.deepcopy(fixtures.SPEC),current_level_quote='略知曝光',ready_to_start=True,pause_creation=True)).json()
        self.assertIsNone(first['goal_id'])
        response=self.live_send(first,'现在开始吧',dict(current_level_quote='略知曝光',ready_to_start=True))
        self.assertEqual(response.status_code,200,response.text)
        self.assertTrue(response.json()['goal_id'])

    def test_live_agent_cannot_invent_ability_or_force_incomplete_goal(self):
        for fields, quote in [({'title':'摄影'},'略知曝光'),(copy.deepcopy(fixtures.SPEC),'')]:
            c=self.start()
            response=self.live_send(c,'略知曝光',dict(draft_suggestions=fields,current_level_quote=quote,ready_to_start=True))
            self.assertEqual(response.status_code,200,response.text)
            self.assertTrue(response.json()['goal_id'])
            self.assertNotEqual(self.client.get('/api/v1/goals/'+response.json()['goal_id']).json()['spec']['current_level'],'虚构专家')
        c=self.start()
        response=self.live_send(c,'略知曝光',dict(draft_suggestions=copy.deepcopy(fixtures.SPEC),current_level_quote='熟练专家',ready_to_start=True))
        self.assertEqual(response.status_code,422,response.text)

    def test_live_learning_statement_followed_by_question_is_recorded_once(self):
        g=self.goal();c=self.start(g['goal_id'])
        raw='今天搞懂了Python列表，接下来练什么？'
        output=proposal('learning_report',instruction=raw,record_learning=True)
        output['model_calls']=1
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}), patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.send(c,raw,autonomous=True,key='mixed-statement-question')
            repeat=self.send(c,raw,autonomous=True,key='mixed-statement-question')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json(),repeat.json())
        events=self.client.get('/api/v1/learner-events').json()['items']
        self.assertEqual(len(events),1);self.assertEqual(events[0]['note'],raw)
        self.assertIsNone(events[0]['assessment'])

    def test_autonomous_literal_ability_survives_missing_model_quote(self):
        c = self.start()
        output = proposal('goal_draft', draft_suggestions={
            'title': 'Python列表', 'domain': '编程', 'purpose': '能独立写一个列表整理脚本',
            'boundary': {'included_topics': ['列表索引', '遍历', 'append', 'extend'],
                         'target_depth': 'application', 'notes': '每周三小时'}})
        with patch.object(self.app.state.agent, 'reply', return_value=output):
            response = self.send(c, '我会变量和if，每周能学三小时，只学列表索引、遍历、append和extend，希望能独立写一个列表整理脚本。', autonomous=True)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['goal_id'])
        self.assertEqual(self.client.get('/api/v1/goals').json()[0]['spec']['current_level'], '我会变量和if')

    def test_literal_ability_ignores_examples_and_questions(self):
        from skillsmap.services.agent_goal_flow import current_level_evidence
        self.assertEqual(current_level_evidence('我会Python，比如写一个脚本'), '我会Python')
        for message in ('比如我会Python', '如果我会Python就学摄影', '朋友说他零基础', '我学过Python吗？'):
            self.assertEqual(current_level_evidence(message), '')

    def test_autonomous_clarification_preserves_natural_reply(self):
        c=self.start()
        response_text='以前拍过照吗？'
        output=proposal('goal_draft',draft_suggestions={'title':'摄影','domain':'摄影'})
        output['plan']['answer']=response_text
        with patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.send(c,'我想学摄影',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['messages'][-1]['content'],response_text)
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])

    def test_autonomous_clarification_replaces_form_instructions(self):
        c=self.start()
        output=proposal('goal_draft',draft_suggestions={'title':'摄影','domain':'摄影'})
        output['plan']['answer']='请逐项审查以下字段，然后填写表单确认并提交。'
        with patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.send(c,'我想学摄影',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        content=response.json()['messages'][-1]['content']
        self.assertNotIn('审查',content);self.assertNotIn('表单',content)
        self.assertIn('零基础',content)

    def test_autonomous_multiturn_creates_goal_and_queues_map_without_form(self):
        c=self.start()
        first_plan=proposal('goal_draft',draft_suggestions={'title':'摄影','domain':'摄影','purpose':'完成三张照片'})
        with patch.object(self.app.state.agent,'reply',return_value=first_plan):
            first=self.send(c,'我想学摄影',autonomous=True).json()
        self.assertEqual(first['messages'][-1]['actions'][0]['status'],'completed')
        self.assertTrue(first['messages'][-1]['actions'][0]['data']['needs_input'])
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        final_plan=proposal('goal_draft',draft_suggestions={'current_level':'虚构大师',
            'boundary':{'included_topics':['曝光与构图'],'target_depth':'application','notes':'完成标准：完成三张照片'}}, current_level_quote='完全零基础')
        with patch.object(self.app.state.agent,'reply',return_value=final_plan) as model:
            response=self.send(first,'完全零基础，先学曝光与构图，能自己拍出三张照片就好',autonomous=True,key='auto-final')
            repeat=self.send(first,'完全零基础，先学曝光与构图，能自己拍出三张照片就好',autonomous=True,key='auto-final')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json(),repeat.json());self.assertEqual(model.call_count,1)
        saved=response.json();goals=self.client.get('/api/v1/goals').json()
        self.assertEqual(len(goals),1);self.assertEqual(goals[0]['status'],'confirmed')
        self.assertEqual(goals[0]['spec']['current_level'],'完全零基础')
        self.assertEqual(saved['goal_id'],goals[0]['goal_id'])
        self.assertEqual(len(saved['messages']),4)
        action=saved['messages'][-1]['actions'][0]
        self.assertEqual(action['status'],'queued')
        job=self.client.get('/api/v1/jobs/'+action['job_id']).json();self.assertTrue(job['automatic'])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])
        self.assertEqual(self.get(c),saved)

    def test_autonomous_unknown_or_invented_ability_stays_in_conversation(self):
        for message,quote in [('我想学摄影','我已经熟练掌握'),('我想学摄影','我想学摄影'),('如果我会Python就学摄影','我会Python'),('朋友说他零基础','零基础')]:
            c=self.start();fields=copy.deepcopy(fixtures.SPEC)
            with patch.object(self.app.state.agent,'reply',return_value=proposal('goal_draft',draft_suggestions=fields,current_level_quote=quote)):
                response=self.send(c,message,autonomous=True)
            self.assertEqual(response.status_code,200,response.text)
            saved=response.json()
            self.assertIsNone(saved['goal_id'])
            self.assertIn('零基础',saved['messages'][-1]['content'])
            self.assertEqual(self.client.get('/api/v1/goals').json(),[])

    def test_autonomous_pause_preserves_draft_and_does_not_create_or_queue(self):
        c=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal('goal_draft',draft_suggestions=copy.deepcopy(fixtures.SPEC),current_level_quote='零基础')):
            response=self.send(c,'我是零基础，先别创建',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        self.assertIsNotNone(response.json()['goal_conversation_id'])
        self.assertIn('准备好',response.json()['messages'][-1]['content'])

    def test_autonomous_snapshot_reads_saved_draft_without_inference(self):
        c=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal('goal_draft',draft_suggestions={'title':'摄影','domain':'摄影'})):
            saved=self.send(c,'想学摄影',autonomous=True).json()
        owner=self.client.get('/api/v1/auth/session').json()['user']['user_id']
        body=dict(base_conversation_version=saved['conversation_version'],message='完全零基础',node_id=None,images=[],use_search=False,explanation_preference='直觉',autonomous=True)
        with self.app.state.db.transaction() as s:
            snapshot,_=self.app.state.agent.begin(s,owner,c['conversation_id'],body,'draft-context')
            self.assertEqual(snapshot['goal_draft']['draft_spec']['title'],'摄影')
            self.assertEqual(snapshot['goal_draft']['turns'][0]['message'],'想学摄影')
        with self.app.state.db.transaction() as s:self.app.state.agent.terminate(s,owner,snapshot['run_id'])

    def test_autonomous_self_report_is_atomic_unverified_and_idempotent(self):
        g=self.goal();c=self.start(g['goal_id'])
        saved=self.send(c,'我学了Python列表',autonomous=True,key='automatic-report')
        repeated=self.send(c,'我学了Python列表',autonomous=True,key='automatic-report')
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(saved.json(),repeated.json())
        action=saved.json()['messages'][-1]['actions'][0]
        self.assertEqual(action['status'],'completed');self.assertTrue(action['data']['automatic'])
        events=self.client.get('/api/v1/learner-events').json()['items']
        self.assertEqual(len(events),1);self.assertIsNone(events[0]['assessment']);self.assertIsNone(events[0]['node_id'])
        self.assertEqual(events[0]['note'],'我学了Python列表')

    def test_autonomous_questions_hypotheticals_and_optout_never_record_progress(self):
        g=self.goal()
        for message in ['如果我学了Python列表','我学了Python列表吗？','我学了Python列表，不要记录']:
            c=self.start(g['goal_id'])
            with patch.object(self.app.state.agent,'reply',return_value=proposal('learning_report',instruction=message)):
                response=self.send(c,message,autonomous=True)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['messages'][-1]['actions'],[])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_automatic_mock_map_publishes_without_user_review(self):
        g=self.goal();c=self.start(g['goal_id'])
        with patch.object(self.app.state.agent,'reply',return_value=proposal('generate_map')):
            saved=self.send(c,'生成地图',autonomous=True).json()
        run_once(self.app.state.db,settings=self.app.state.settings)
        action=self.get(c)['messages'][-1]['actions'][0]
        self.assertEqual(action['status'],'completed')
        job=self.client.get('/api/v1/jobs/'+action['job_id']).json()
        self.assertEqual(job['automatic_publication'],'published')
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/graph').status_code,200)

    def test_automatic_live_pending_map_never_bypasses_independent_review(self):
        from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
        from skillsmap.models.entities import Job
        from unittest.mock import Mock
        g=self.goal();c=self.start(g['goal_id'])
        with patch.object(self.app.state.agent,'reply',return_value=proposal('generate_map')):
            saved=self.send(c,'生成地图',autonomous=True).json()
        job_id=saved['messages'][-1]['actions'][0]['job_id']
        # Reuse the realistic pending candidate fixture; no cloud transport.
        with self.app.state.db.transaction() as s:payload=copy.deepcopy(s.get(Job,job_id).payload)
        candidate=MockAlgorithmAdapter().propose(payload)
        candidate['content_status']='source_missing';candidate['validation']['semantic']='pending'
        adapter=Mock();adapter.propose.return_value=candidate
        adapter.materials_resolver=None;adapter.result_is_skeleton=False
        adapter.generation_provider=None
        run_once(self.app.state.db,adapter=adapter,settings=self.app.state.settings)
        restored=self.get(c);action=restored['messages'][-1]['actions'][0]
        self.assertTrue(action['data']['verification_pending'])
        self.assertEqual(action['status'],'completed')
        self.assertEqual(self.client.get('/api/v1/jobs/'+job_id).json()['automatic_publication'],'pending')
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/graph').status_code,404)

    def test_unsafe_source_is_discarded_and_dialogue_continues_without_fake_sources(self):
        import json
        from test_ai_integration import Transport, completion
        from test_deepseek_search import search_response
        c=self.start()
        transport=Transport(search_response([dict(type='web_search_result',url='https://example.com/a\nb')]),
            completion(json.dumps(proposal()['plan'])),completion(json.dumps(proposal()['plan'])))
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'unsafe.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'搜索教程',use_search=True)
        self.assertEqual(response.status_code,200,response.text)
        saved=self.get(c);self.assertEqual(saved['messages'][0]['content'],'搜索教程')
        self.assertEqual(saved['runs'][0]['status'],'completed')
        self.assertEqual((saved['runs'][0]['model_calls'],saved['runs'][0]['search_calls']),(3,1))
        self.assertEqual(saved['messages'][-1]['result']['sources'],[])
        self.assertEqual(len(transport.requests),3)
        self.assertTrue(any(step['stage']=='search' and step['status']=='failed' for step in saved['runs'][0]['execution']['steps']))
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])

    def test_native_unicode_source_reply_persists_and_reloads_without_paid_retry(self):
        import json
        from test_ai_integration import Transport, completion
        from test_deepseek_search import search_response
        raw = "https://例子.com/中文 教程?q=学习"
        c = self.start()
        transport = Transport(search_response([dict(type='web_search_result', url=raw, title='中文教程')]),
                              completion(json.dumps(proposal()['plan'])),completion(json.dumps(proposal()['plan'])))
        settings = replace(self.app.state.settings, ai_enabled=True, ai_provider='deepseek',
            deepseek_api_key='synthetic', deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name)/'unicode-budget.sqlite'))
        self.app.state.agent = AgentConversationService(settings, AIRuntime(settings, opener=transport), self.app.state.db)
        response = self.send(c, '搜索中文教程', use_search=True)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json()
        validate(saved, 'AgentConversation')
        self.assertEqual(saved['runs'][0]['status'], 'completed')
        url = saved['messages'][1]['result']['sources'][0]['url']
        self.assertTrue(url.startswith('https://xn--fsqu00a.com/'))
        self.assertIn('%E4%B8%AD%E6%96%87%20', url)
        self.assertEqual(self.get(c), saved)
        self.assertEqual(len(transport.requests), 3)
        self.assertEqual(self.client.get('/api/v1/goals').json(), [])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'], [])

    def test_native_search_is_counted_persisted_and_never_needs_tavily(self):
        import json
        from test_ai_integration import Transport, completion
        from test_deepseek_search import search_response
        c = self.start()
        transport = Transport(search_response(), completion(json.dumps(proposal()['plan'])),completion(json.dumps(proposal()['plan'])))
        settings = replace(self.app.state.settings, ai_enabled=True, ai_provider='deepseek',
            deepseek_api_key='synthetic', deepseek_allow_calls=True, tavily_api_key='',
            ai_budget_path=str(Path(self.temp.name)/'native-budget.sqlite'))
        self.app.state.agent = AgentConversationService(settings, AIRuntime(settings, opener=transport), self.app.state.db)
        response = self.send(c, '解释Python列表', use_search=True)
        self.assertEqual(response.status_code, 200, response.text)
        saved = response.json(); run = saved['runs'][0]
        self.assertEqual((run['model_calls'],run['search_calls']), (3,1))
        self.assertEqual(run['execution']['model_calls'], 3)
        self.assertEqual(run['execution']['max_model_calls'], 7)
        self.assertTrue(any(step['stage']=='search' and step['status']=='passed' for step in run['execution']['steps']))
        result = saved['messages'][-1]['result']
        self.assertEqual(result['search_provider'], 'deepseek')
        self.assertEqual(result['search_depth'], 'native')
        self.assertEqual(result['sources'][0]['verification_status'], 'unverified')
        self.assertEqual(self.get(c), saved)
        self.assertEqual(self.client.get('/api/v1/goals').json(), [])

    def test_native_search_failure_retains_cost_and_allows_planning(self):
        import json
        from test_ai_integration import Transport, completion
        c=self.start();transport=Transport(completion('not an actual search'),completion(json.dumps(proposal()['plan'])),completion(json.dumps(proposal()['plan'])))
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'native.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'找资料',use_search=True)
        self.assertEqual(response.status_code,200,response.text)
        saved=self.get(c);run=saved['runs'][0]
        self.assertEqual(run['status'],'completed')
        self.assertEqual((run['model_calls'],run['search_calls']),(3,1))
        self.assertEqual(len(saved['messages']),2)
        self.assertEqual(saved['messages'][-1]['result']['sources'],[])
        self.assertEqual(len(transport.requests),3)

    def test_native_search_image_and_finish_rounds_stay_within_call_contract(self):
        from test_ai_integration import Transport, completion, PNG
        from test_deepseek_search import search_response
        c=self.start()
        transport=Transport(completion('图片观察'),search_response(),*[completion('{"tool":"run_shell"}') for _ in range(8)])
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',
            deepseek_api_key='synthetic',deepseek_allow_calls=True,agent_max_rounds=6,
            ai_budget_path=str(Path(self.temp.name)/'native-budget.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'找图片资料',use_search=True,images=[dict(name='test.png',data_url=PNG)])
        self.assertEqual(response.status_code,422,response.text)
        run=self.get(c)['runs'][0]
        self.assertEqual((run['model_calls'],run['search_calls']), (10,1))
        self.assertEqual(run['execution']['max_model_calls'],10)
        self.assertEqual(len(transport.requests),10)

    def test_goal_tool_distinguishes_rejected_candidate_from_unpublished_map_and_isolates_goal(self):
        from skillsmap.models.entities import Goal
        goal=self.goal()
        queued=self.write('/goals/'+goal['goal_id']+'/generation-jobs',dict(base_goal_version=goal['goal_version'],base_graph_version=0)).json()
        run_once(self.app.state.db,settings=self.app.state.settings)
        job=self.client.get('/api/v1/jobs/'+queued['job_id']).json()
        rejected=self.write('/patches/'+job['result_patch_id']+'/reject',dict(base_goal_version=goal['goal_version'],base_graph_version=0,acknowledge_warnings=True))
        self.assertEqual(rejected.status_code,200,rejected.text)
        with self.app.state.db.transaction() as s:owner=s.get(Goal,goal['goal_id']).owner_id
        state=self.app.state.agent.read_goal_state(dict(owner=owner,goal=goal,available_graph_versions=[]))
        self.assertEqual(state['goal']['graph_version'],0)
        self.assertEqual(state['jobs'][0]['status'],'succeeded')
        self.assertEqual(state['candidates'][0]['status'],'rejected')
        self.assertEqual(state['candidates'][0]['node_count'],12)
        self.assertNotIn('operations',state['candidates'][0])
        other=self.goal()
        isolated=self.app.state.agent.read_goal_state(dict(owner=owner,goal=other,available_graph_versions=[]))
        self.assertEqual(isolated['jobs'],[]);self.assertEqual(isolated['candidates'],[])

    def test_model_selected_node_is_dispatched_from_same_goal_and_shown_as_context(self):
        goal=self.goal()
        queued=self.write('/goals/'+goal['goal_id']+'/generation-jobs',dict(base_goal_version=goal['goal_version'],base_graph_version=0)).json()
        run_once(self.app.state.db,settings=self.app.state.settings)
        job=self.client.get('/api/v1/jobs/'+queued['job_id']).json()
        response=self.write('/patches/'+job['result_patch_id']+'/accept',dict(base_goal_version=goal['goal_version'],base_graph_version=0,acknowledge_warnings=True))
        self.assertEqual(response.status_code,200,response.text)
        graph=self.client.get('/api/v1/goals/'+goal['goal_id']+'/graph').json()
        node=graph['nodes'][0];c=self.start(goal['goal_id'])
        with patch.object(self.app.state.agent,'reply',return_value=proposal('expand_node',target_node_id=node['node_id'])):
            response=self.send(c,'细分目标')
        self.assertEqual(response.status_code,200,response.text)
        message=response.json()['messages'][-1];action=message['actions'][0]
        self.assertEqual(action['node_id'],node['node_id'])
        self.assertEqual(message['context_title'],node['title'])
        from skillsmap.models.entities import Job
        with self.app.state.db.transaction() as s:
            self.assertEqual(s.get(Job,action['job_id']).payload['node_id'],node['node_id'])

    def test_live_tool_plan_review_is_persisted_and_never_confirms_goal(self):
        import json
        from test_ai_integration import Transport,completion
        c=self.start();answer=proposal('goal_draft',instruction='我想学摄影')['plan']
        transport=Transport(completion(json.dumps({'tool':'read_goal'})),completion(json.dumps(answer)),completion(json.dumps(answer)))
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
                         ai_budget_path=str(Path(self.temp.name)/'budget.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'我想学摄影');self.assertEqual(response.status_code,200,response.text)
        saved=response.json();run=saved['runs'][0]
        self.assertEqual(run['model_calls'],3)
        self.assertEqual(run['execution']['model_calls'],3)
        self.assertEqual(run['execution'],saved['messages'][-1]['execution'])
        self.assertTrue(any(step['stage']=='inspection' for step in run['execution']['steps']))
        self.assertEqual(self.get(c),saved)
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])

    def test_invalid_tools_fail_with_persisted_count_and_no_business_action(self):
        import json
        from test_ai_integration import Transport,completion
        c=self.start();transport=Transport(*[completion(json.dumps({'tool':'run_shell'}))]*6)
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
                         ai_budget_path=str(Path(self.temp.name)/'budget.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c);self.assertEqual(response.status_code,422,response.text)
        restored=self.get(c);run=restored['runs'][0]
        self.assertEqual(run['status'],'failed');self.assertEqual(run['model_calls'],6)
        self.assertEqual(run['execution']['model_calls'],6)
        self.assertEqual(len(restored['messages']),1)
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])

    setUp=fixtures.GoalConversationTests.setUp
    tearDown=fixtures.GoalConversationTests.tearDown
    login=fixtures.GoalConversationCases.login
    write=fixtures.GoalConversationCases.write

    def start(self,goal=None):
        response=self.write('/agent-conversations',{'goal_id':goal})
        self.assertEqual(response.status_code,201,response.text)
        result=response.json();validate(result,'AgentConversation');return result

    def send(self,conversation,message='解释学习方法',key=None,**changes):
        body=dict(base_conversation_version=conversation['conversation_version'],message=message,
            node_id=None,images=[],use_search=False,explanation_preference='直觉')
        body.update(changes)
        return self.write('/agent-conversations/'+conversation['conversation_id']+'/messages',body,key)

    def get(self,conversation):return self.client.get('/api/v1/agent-conversations/'+conversation['conversation_id']).json()

    def goal(self):
        goal=self.write('/goals',copy.deepcopy(fixtures.SPEC)).json()
        response=self.client.patch('/api/v1/goals/'+goal['goal_id'],json=dict(base_goal_version=1,spec=fixtures.SPEC,confirm=True),
            headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.client.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':'confirm-'+goal['goal_id']})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def test_account_restore_and_isolation(self):
        conversation=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal()):
            response=self.send(conversation)
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json();validate(saved,'AgentConversation')
        self.assertEqual(len(saved['messages']),2)
        self.assertEqual(saved,self.get(conversation))
        other=TestClient(self.app);self.login(other)
        self.assertEqual(other.get('/api/v1/agent-conversations').json(),[])
        self.assertEqual(other.get('/api/v1/agent-conversations/'+conversation['conversation_id']).status_code,404)
        other.close()

    def test_completed_or_failed_key_never_repeats_inference(self):
        conversation=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal()) as model:
            first=self.send(conversation,key='same')
            repeat=self.send(conversation,key='same')
        self.assertEqual(first.json(),repeat.json());self.assertEqual(model.call_count,1)
        self.assertEqual(self.send(conversation,key='same',message='不同内容').status_code,409)

    def test_goal_draft_and_model_suggestions_never_create_goal_or_mastery(self):
        conversation=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal('goal_draft',draft_suggestions={'title':'摄影','purpose':'作品集'})):
            response=self.send(conversation,'我想学摄影')
        self.assertEqual(response.status_code,200,response.text)
        action=response.json()['messages'][-1]['actions'][0]
        self.assertEqual(action['status'],'awaiting_review')
        draft=self.client.get('/api/v1/goal-conversations/'+action['goal_conversation_id']).json()
        self.assertEqual(draft['draft_spec'],{})
        suggestions=draft['turns'][-1]['clarification']['field_proposals']
        self.assertTrue(any(p['status']=='suggested' for p in suggestions))
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_same_draft_continues_and_preserves_raw_turns(self):
        c=self.start()
        first=self.send(c,'目标：摄影。').json()
        self.assertIn('goal_conversation_id',first)
        second=self.send(first,'用途：家庭照片。').json()
        draft=self.client.get('/api/v1/goal-conversations/'+second['goal_conversation_id']).json()
        self.assertEqual([t['message'] for t in draft['turns']],['目标：摄影。','用途：家庭照片。'])

    def test_reviewed_goal_confirmation_binds_existing_thread_without_new_inference(self):
        c = self.start()
        with patch.object(self.app.state.agent, 'reply', return_value=proposal('goal_draft')):
            saved = self.send(c, '目标：摄影。').json()
        draft_id = saved['goal_conversation_id']
        draft = self.client.get('/api/v1/goal-conversations/' + draft_id).json()
        response = fixtures.GoalConversationCases.draft_update(self, draft, fixtures.SPEC)
        self.assertEqual(response.status_code, 200, response.text)
        reviewed = response.json()
        body = dict(base_conversation_version=reviewed['conversation_version'], spec=fixtures.SPEC)
        with patch.object(self.app.state.agent, 'reply', side_effect=AssertionError('No inference')):
            confirmed = self.write('/goal-conversations/' + draft_id + '/confirm', body, 'same-confirm')
            self.assertEqual(confirmed.status_code, 200, confirmed.text)
            repeat = self.write('/goal-conversations/' + draft_id + '/confirm', body, 'same-confirm')
        self.assertEqual(confirmed.json(), repeat.json())
        restored = self.get(c)
        self.assertEqual(restored['goal_id'], confirmed.json()['goal_id'])
        projected=copy.deepcopy(saved['messages'])
        projected[-1]['actions'][0]['status']='completed'
        self.assertEqual(restored['messages'], projected)
        self.assertEqual(restored['runs'], saved['runs'])
        self.assertEqual(restored['conversation_version'], saved['conversation_version'] + 1)
        self.assertEqual(self.send(saved).status_code, 409)

    def test_confirmation_while_agent_running_is_atomic_and_can_retry_after_stop(self):
        c=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal('goal_draft')):
            saved=self.send(c,'目标：摄影。').json()
        draft=self.client.get('/api/v1/goal-conversations/'+saved['goal_conversation_id']).json()
        reviewed=fixtures.GoalConversationCases.draft_update(self,draft,fixtures.SPEC).json()
        body=dict(base_conversation_version=saved['conversation_version'],message='再考虑一下',node_id=None,
            images=[],use_search=False,explanation_preference='')
        owner=self.client.get('/api/v1/auth/session').json()['user']['user_id']
        with self.app.state.db.transaction() as s:
            snapshot,_=self.app.state.agent.begin(s,owner,c['conversation_id'],body,'running-confirm')
        confirm=dict(base_conversation_version=reviewed['conversation_version'],spec=fixtures.SPEC)
        path='/goal-conversations/'+reviewed['conversation_id']+'/confirm'
        blocked=self.write(path,confirm,'confirm-running')
        self.assertEqual(blocked.status_code,409,blocked.text)
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        self.assertEqual(self.client.get('/api/v1/goal-conversations/'+reviewed['conversation_id']).json(),reviewed)
        self.assertEqual(self.write('/agent-runs/'+snapshot['run_id']+'/stop',{}).status_code,200)
        self.assertEqual(self.write(path,confirm,'confirm-running').status_code,200)

    def test_graph_tool_queues_candidate_then_exposes_authoritative_patch(self):
        goal=self.goal();c=self.start(goal['goal_id'])
        with patch.object(self.app.state.agent,'reply',return_value=proposal('generate_map')):
            response=self.send(c,'生成技能树')
        self.assertEqual(response.status_code,200,response.text)
        action=response.json()['messages'][-1]['actions'][0]
        self.assertIsNotNone(action['job_id'])
        run_once(self.app.state.db,settings=self.app.state.settings)
        restored=self.get(c)
        action=restored['messages'][-1]['actions'][0]
        self.assertEqual(action['status'],'awaiting_review')
        self.assertIsNotNone(action['patch_id'])
        goal_now=self.client.get('/api/v1/goals/'+goal['goal_id']).json()
        self.assertEqual(goal_now['graph_version'],0)

    def test_learning_report_is_only_a_review_proposal(self):
        c=self.start(self.goal()['goal_id'])
        with patch.object(self.app.state.agent,'reply',return_value=proposal('learning_report')):
            response=self.send(c,'我学了Python循环')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['messages'][-1]['actions'][0]['status'],'awaiting_review')
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_blocked_deepseek_denies_before_model_or_search(self):
        c=self.start()
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic-key')
        runtime=AIRuntime(settings,opener=lambda *args,**kwargs: self.fail('network forbidden'))
        self.app.state.agent=AgentConversationService(settings,runtime)
        response=self.send(c,use_search=True)
        self.assertEqual(response.status_code,403,response.text)
        self.assertEqual(self.get(c)['messages'],[])

    def test_cancelled_run_rejects_late_tool_and_replay_does_not_restart(self):
        c=self.start();body=dict(base_conversation_version=1,message='目标：摄影。',node_id=None,images=[],use_search=False,explanation_preference='')
        service=self.app.state.agent
        with self.app.state.db.transaction() as s:
            from skillsmap.models.entities import AgentConversation
            owner=s.get(AgentConversation,c['conversation_id']).owner_id
            snapshot,_=service.begin(s,owner,c['conversation_id'],body,'cancel')
        with self.app.state.db.transaction() as s:service.terminate(s,owner,snapshot['run_id'])
        output=proposal('generate_map')
        with self.app.state.db.transaction() as s:restored=service.finish(s,owner,snapshot,output)
        self.assertEqual(restored['runs'][0]['status'],'cancelled')
        self.assertEqual(len(restored['messages']),1)
        self.assertEqual(self.send(c,message='目标：摄影。',key='cancel',explanation_preference='').status_code,200)

    def test_stale_version_and_owner_injection_rejected(self):
        c=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=proposal()):self.send(c)
        self.assertEqual(self.send(c).status_code,409)
        self.assertEqual(self.send(self.get(c),owner_id='another').status_code,422)

    def test_live_plan_uses_inline_schema_counts_and_sanitizes_invented_links(self):
        import io,json
        c=self.start();calls=[]
        def opener(request,timeout):
            calls.append(json.loads(request.data))
            answer=proposal()['plan'];answer['answer']='[编造资料](https://invented.test/) [S99]'
            response=io.BytesIO(json.dumps({'choices':[{'message':{'content':json.dumps(answer)},'finish_reason':'stop'}]}).encode())
            response.status=200;return response
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
                         ai_budget_path=str(Path(self.temp.name)/'budget.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=opener),self.app.state.db)
        response=self.send(c)
        self.assertEqual(response.status_code,200,response.text)
        saved=response.json();self.assertEqual(saved['runs'][0]['model_calls'],2)
        self.assertNotIn('invented.test',saved['messages'][-1]['content'])
        self.assertEqual(saved['messages'][-1]['result']['model'],'deepseek-flash')
        self.assertTrue(saved['messages'][-1]['result']['warnings'])
        prompt=json.loads(calls[0]['messages'][-1]['content'])
        self.assertNotIn('$ref',json.dumps(prompt['output_schema']))

    def test_explicit_stop_prevents_second_external_stage_and_counts_issued_attempt(self):
        import io,json
        from threading import Thread,Event
        from skillsmap.integrations.ai_provider import AIRequestCancelled
        c=self.start();entered,release=Event(),Event();calls=[];errors=[]
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
                         tavily_api_key='synthetic',ai_budget_path=str(Path(self.temp.name)/'budget.sqlite'))
        def opener(request,timeout):
            calls.append(request.full_url);entered.set();release.wait(5)
            response=io.BytesIO(json.dumps({'choices':[{'message':{'content':'合成图片'},'finish_reason':'stop'}]}).encode())
            response.status=200;return response
        service=AgentConversationService(settings,AIRuntime(settings,opener=opener),self.app.state.db)
        self.app.state.agent=service
        body=dict(base_conversation_version=1,message='解释图片',node_id=None,images=[dict(name='test.png',data_url='data:image/png;base64,iVBORw0KGgo=')],use_search=True,explanation_preference='')
        with self.app.state.db.transaction() as s:
            owner=owned(s,self.client.get('/api/v1/auth/session').json()['user']['user_id'],c['conversation_id']).owner_id
            snapshot,_=service.begin(s,owner,c['conversation_id'],body,'stop-stages')
        def run():
            try:service.reply(snapshot)
            except Exception as e:errors.append(type(e))
        thread=Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(5))
            stopped=self.write('/agent-runs/'+snapshot['run_id']+'/stop',{})
            self.assertEqual(stopped.status_code,200,stopped.text)
        finally:release.set();thread.join(8)
        self.assertFalse(thread.is_alive());self.assertEqual(errors,[AIRequestCancelled])
        self.assertEqual(len(calls),1)
        restored=self.get(c);self.assertEqual(restored['runs'][0]['status'],'cancelled')
        self.assertEqual(restored['runs'][0]['model_calls'],1);self.assertEqual(restored['runs'][0]['search_calls'],0)

    def test_learning_workspace_is_shared_owned_and_keeps_unaligned_self_report(self):
        goal=self.goal();c=self.start(goal['goal_id'])
        with patch.object(self.app.state.agent,'reply',return_value=proposal('generate_map')):created=self.send(c).json()
        run_once(self.app.state.db,settings=self.app.state.settings)
        action=self.get(created)['messages'][-1]['actions'][0]
        accepted=self.write('/patches/'+action['patch_id']+'/accept',dict(base_goal_version=goal['goal_version'],base_graph_version=0,acknowledge_warnings=True))
        self.assertEqual(accepted.status_code,200,accepted.text)
        record=self.write('/learner-events',dict(goal_id=goal['goal_id'],node_id=None,
            scope={'capability_id':None,'coverage':['某项技能'],'depth':'unspecified','context':'用户自述'},
            note='我学了某项技能',occurred_at='2026-10-08T00:00:00Z',supersedes_event_id=None))
        self.assertEqual(record.status_code,201,record.text)
        response=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace')
        self.assertEqual(response.status_code,200,response.text)
        value=response.json();validate(value,'LearningWorkspace')
        self.assertEqual(value['event_count'],1);self.assertEqual(value['unmapped_events'],[record.json()])
        self.assertFalse(any(t['evidence_status']=='verified_independent' for t in value['ledger']['current_graph_targets']))
        node=accepted.json()['nodes'][0]
        selected=self.client.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace?node_id='+node['node_id'])
        self.assertEqual(selected.status_code,200,selected.text);validate(selected.json(),'LearningWorkspace')
        other=TestClient(self.app);self.login(other)
        self.assertEqual(other.get('/api/v1/goals/'+goal['goal_id']+'/learning-workspace').status_code,404);other.close()

    def report_body(self,goal_id):
        return dict(goal_id=goal_id,node_id=None,scope=dict(capability_id=None,coverage=['列表长度'],depth='basic',context='用户自述'),
            note='完成一个列表练习',occurred_at='2026-10-09T00:00:00Z',supersedes_event_id=None)

    def test_agent_learning_confirmation_is_atomic_and_idempotent(self):
        goal=self.goal();c=self.start(goal['goal_id'])
        saved=self.send(c,'我学了Python列表').json()
        action=saved['messages'][-1]['actions'][0]
        path=f"/agent-conversations/{c['conversation_id']}/actions/{action['action_id']}/record-learning"
        body=self.report_body(goal['goal_id'])
        first=self.write(path,body,'confirm-report')
        self.assertEqual(first.status_code,200,first.text)
        repeat=self.write(path,body,'confirm-report')
        self.assertEqual(first.json(),repeat.json())
        records=self.client.get('/api/v1/learner-events').json()['items']
        self.assertEqual(len(records),1);self.assertIsNone(records[0]['assessment'])
        completed=first.json()['messages'][-1]['actions'][0]
        self.assertEqual(completed['status'],'completed');self.assertEqual(completed['data']['event_id'],records[0]['event_id'])
        self.assertEqual(self.write(path,body,'another-report').status_code,409)

    def test_agent_learning_invalid_goal_or_scope_never_changes_action_or_events(self):
        goal=self.goal();other_goal=self.goal();c=self.start(goal['goal_id'])
        saved=self.send(c,'我学了Python列表').json();action=saved['messages'][-1]['actions'][0]
        path=f"/agent-conversations/{c['conversation_id']}/actions/{action['action_id']}/record-learning"
        self.assertEqual(self.write(path,self.report_body(other_goal['goal_id'])).status_code,422)
        bad=self.report_body(goal['goal_id']);bad['scope']['capability_id']='invented'
        self.assertEqual(self.write(path,bad).status_code,422)
        self.assertEqual(self.get(c),saved)
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])
        other=TestClient(self.app);self.login(other)
        response=other.post('/api/v1'+path,json=self.report_body(goal['goal_id']),headers={
            'Origin':'http://127.0.0.1:5173','X-CSRF-Token':other.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':'other-report'})
        self.assertEqual(response.status_code,404);other.close()

    def test_dismiss_learning_proposal_writes_no_learning_event(self):
        goal=self.goal();c=self.start(goal['goal_id'])
        saved=self.send(c,'我学了Python列表').json();action=saved['messages'][-1]['actions'][0]
        path=f"/agent-conversations/{c['conversation_id']}/actions/{action['action_id']}/dismiss"
        response=self.write(path,{},'dismiss-report');self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['messages'][-1]['actions'][0]['status'],'rejected')
        self.assertEqual(self.write(path,{},'dismiss-report').json(),response.json())
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_offline_rollback_uses_explicit_version_and_preserves_learning(self):
        goal=self.goal();c=self.start(goal['goal_id'])
        saved=self.send(c,'生成地图').json();run_once(self.app.state.db,settings=self.app.state.settings)
        action=self.get(c)['messages'][-1]['actions'][0]
        first=self.write('/patches/'+action['patch_id']+'/accept',dict(base_goal_version=goal['goal_version'],base_graph_version=0,acknowledge_warnings=True)).json()
        node=first['nodes'][0]['node_id']
        expanded=self.send(self.get(c),'细分',node_id=node).json();run_once(self.app.state.db,settings=self.app.state.settings)
        action=self.get(c)['messages'][-1]['actions'][0]
        self.assertEqual(self.write('/patches/'+action['patch_id']+'/accept',dict(base_goal_version=goal['goal_version'],base_graph_version=1,acknowledge_warnings=True)).status_code,200)
        record=self.write('/learner-events',self.report_body(goal['goal_id'])).json()
        rollback=self.send(self.get(c),'回退到v1').json();self.assertEqual(rollback['runs'][-1]['model_calls'],0)
        run_once(self.app.state.db,settings=self.app.state.settings);action=self.get(c)['messages'][-1]['actions'][0]
        final=self.write('/patches/'+action['patch_id']+'/accept',dict(base_goal_version=goal['goal_version'],base_graph_version=2,acknowledge_warnings=True))
        self.assertEqual(final.status_code,200,final.text);self.assertEqual(final.json()['nodes'],first['nodes'])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[record])
