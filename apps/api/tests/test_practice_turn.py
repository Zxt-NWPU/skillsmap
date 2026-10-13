"""Structured practice boundaries with synthetic providers and temporary databases."""
import copy
import json
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from skillsmap.core.contracts import validate
from skillsmap.integrations.agent_planner import preflight
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.models.entities import AgentConversation, Goal
from test_agent_conversations import proposal
import test_agent_workspace as workspace_fixtures


class PracticeTurnTests(unittest.TestCase):
    setUp=workspace_fixtures.AgentWorkspaceTests.setUp
    tearDown=workspace_fixtures.AgentWorkspaceTests.tearDown
    login=workspace_fixtures.AgentWorkspaceTests.login
    write=workspace_fixtures.AgentWorkspaceTests.write
    start=workspace_fixtures.AgentWorkspaceTests.start
    send=workspace_fixtures.AgentWorkspaceTests.send
    get=workspace_fixtures.AgentWorkspaceTests.get
    goal=workspace_fixtures.AgentWorkspaceTests.goal
    act=workspace_fixtures.AgentWorkspaceTests.act
    map=workspace_fixtures.AgentWorkspaceTests.map
    graph=workspace_fixtures.AgentWorkspaceTests.graph
    pending_worker=workspace_fixtures.AgentWorkspaceTests.pending_worker

    def request(self, c, node, turn, output, text='给我一道题', live=True):
        output={**output,'model_calls':2 if live else 0}
        with patch.object(self.app.state.agent.runtime,'status',return_value={
                **self.app.state.agent.runtime.status(),'text_ready':live}), \
                patch.object(self.app.state.agent,'reply',return_value=output) as reply:
            result=self.send(c,text,node_id=node,autonomous=True,practice_turn=turn)
        return result, reply

    def question(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        action=proposal('practice',practice=dict(stage='question',question='输出 len([1, 2, 3]) 并解释。',coverage=['列表']))
        response,_=self.request(c,node,dict(stage='question',question_id=None,help_used=False),action)
        self.assertEqual(response.status_code,200,response.text)
        c=response.json();q=c['messages'][-1]['actions'][0]['data']['practice']
        return g,c,node,q

    def typed_question(self,items):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        coverage=list(dict.fromkeys(v for item in items for v in item.get('coverage',[]))) or ['列表']
        output=proposal('practice',practice=dict(stage='question',question='做一道短练习。',coverage=coverage,items=items))
        result,_=self.request(c,node,dict(stage='question',question_id=None,help_used=False),output)
        self.assertEqual(result.status_code,200,result.text)
        c=result.json();return g,c,node,c['messages'][-1]['actions'][0]['data']['practice']

    def test_four_typed_forms_roundtrip_preserves_selected_and_written_answers(self):
        for kind,value in [('single_choice','a'),('multiple_choice',['a','b']),('boolean',False),('text','  x = "你好"\n  print(x)  ')]:
            item=dict(item_id='part1',kind=kind,prompt='合成题面')
            if 'choice' in kind:item['options']=[dict(option_id='a',text='第一项'),dict(option_id='b',text='第二项')]
            with self.subTest(kind=kind):
                g,c,node,q=self.typed_question([item]);responses=[dict(item_id='part1',answer=value)]
                message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
                result,reply=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False,responses=responses),self.feedback(q,message),message)
                self.assertEqual(result.status_code,200,result.text)
                record=result.json()['messages'][-1]['actions'][0]['data']['practice']
                self.assertEqual(record['responses'],responses);self.assertEqual(record['items'],[item])
                self.assertEqual(record['answer'],message);self.assertEqual(record['independence'],'unknown')
                submitted=result.json()['messages'][-2]
                self.assertEqual(submitted['content'],message)
                self.assertTrue(submitted['display_content'].startswith('第1题：'))
                self.assertNotIn('item_id',submitted['display_content'])
                self.assertEqual(self.get(result.json())['messages'][-2]['display_content'],submitted['display_content'])
                self.assertEqual(reply.call_args.args[0]['practice_questions'][0]['items'],[item])

    def test_typed_answers_reject_missing_foreign_duplicate_or_wrong_kind_before_model(self):
        item=dict(item_id='p',kind='single_choice',prompt='选择一项',options=[dict(option_id='a',text='甲'),dict(option_id='b',text='乙')])
        _,c,node,q=self.typed_question([item])
        for responses in [None,[dict(item_id='other',answer='a')],[dict(item_id='p',answer=True)],
                          [dict(item_id='p',answer='unknown')],[dict(item_id='p',answer='a')]*2]:
            turn=dict(stage='feedback',question_id=q['question_id'],help_used=False)
            if responses is not None:turn['responses']=responses
            message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
            result,reply=self.request(c,node,turn,self.feedback(q,message),message)
            with self.subTest(responses=responses):
                self.assertEqual(result.status_code,422,result.text);reply.assert_not_called()

    def test_typed_message_must_exactly_match_selected_answers(self):
        item=dict(item_id='p',kind='boolean',prompt='这是一个判断题。')
        _,c,node,q=self.typed_question([item]);responses=[dict(item_id='p',answer=False)]
        message='这是我选择的答案：正确'
        result,reply=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False,responses=responses),self.feedback(q,message),message)
        self.assertEqual(result.status_code,422,result.text);reply.assert_not_called()

    def test_item_feedback_binds_original_coverage_and_exposes_only_weak_review(self):
        items=[dict(item_id='a',kind='boolean',prompt='甲',coverage=['长度']),dict(item_id='b',kind='text',prompt='乙',coverage=['索引'])]
        g,c,node,q=self.typed_question(items);before=self.graph(g)
        responses=[dict(item_id='a',answer=False),dict(item_id='b',answer='解释')]
        message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        output=self.feedback(q,message);p=output['plan']['action']['practice'];p['outcome']='needs_work'
        p['item_feedback'][0].update(outcome='needs_work',misconception='区分长度和最后索引。',next_step='换个列表核对。')
        result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False,responses=responses),output,message)
        self.assertEqual(result.status_code,200,result.text)
        record=result.json()['messages'][-1]['actions'][0]['data']['practice']
        self.assertEqual([f['coverage'] for f in record['item_feedback']],[['长度'],['索引']])
        self.assertTrue(all(f['evidence_status']=='unverified' for f in record['item_feedback']))
        review=self.workspace(g)['review_plan']['items'][0]
        self.assertEqual(review['item_id'],'a');self.assertEqual(review['coverage'],['长度']);self.assertEqual(review['mode'],'repair')
        self.assertNotIn('answer',review);self.assertEqual(self.graph(g),before)

    def test_missing_duplicate_unknown_or_contradictory_item_grades_do_not_persist(self):
        items=[dict(item_id='a',kind='boolean',prompt='甲'),dict(item_id='b',kind='boolean',prompt='乙')]
        _,c,node,q=self.typed_question(items);responses=[dict(item_id='a',answer=False),dict(item_id='b',answer=True)]
        message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        base=self.feedback(q,message)['plan']['action']['practice']
        cases=[[],[base['item_feedback'][0]]*2,[dict(item_id='foreign',feedback='反馈',outcome='looks_correct')]]
        cases.append([dict(item_id='a',feedback='有错误',outcome='needs_work'),base['item_feedback'][1]])
        for parts in cases:
            output=self.feedback(q,message)
            if parts:output['plan']['action']['practice']['item_feedback']=parts
            else:output['plan']['action']['practice'].pop('item_feedback')
            result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False,responses=responses),output,message)
            self.assertEqual(result.status_code,422,result.text);c=self.get(c)
        self.assertFalse(any(a.get('data',{}).get('practice',{}).get('stage')=='feedback' for m in c['messages'] for a in m['actions']))

    def test_item_coverage_outside_question_never_persists(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        output=proposal('practice',practice=dict(stage='question',question='短题',coverage=['列表'],items=[dict(item_id='a',kind='boolean',prompt='判断',coverage=['其他'])]))
        result,_=self.request(c,node,dict(stage='question',question_id=None,help_used=False),output)
        self.assertEqual(result.status_code,422,result.text)

    def test_legacy_typed_question_gets_original_whole_coverage_for_item_feedback(self):
        _,c,node,q=self.typed_question([dict(item_id='a',kind='boolean',prompt='判断')]);responses=[dict(item_id='a',answer=False)]
        message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=True,responses=responses),self.feedback(q,message,True),message)
        self.assertEqual(result.status_code,200,result.text)
        record=result.json()['messages'][-1]['actions'][0]['data']['practice']
        self.assertEqual(record['item_feedback'][0]['coverage'],q['coverage']);self.assertEqual(record['independence'],'assisted')

    def test_duplicate_item_or_option_ids_never_persist(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        item=dict(item_id='p',kind='single_choice',prompt='选一项',options=[dict(option_id='a',text='甲'),dict(option_id='b',text='乙')])
        duplicate=copy.deepcopy(item);duplicate['options'][1]['option_id']='a'
        for items in [[item,item],[duplicate]]:
            output=proposal('practice',practice=dict(stage='question',question='题目',coverage=['列表'],items=items))
            result,_=self.request(c,node,dict(stage='question',question_id=None,help_used=False),output)
            self.assertEqual(result.status_code,422,result.text)
            c=self.get(c)
        self.assertFalse(any(a.get('data',{}).get('practice') for m in self.get(c)['messages'] for a in m['actions']))

    def test_question_options_changed_during_inference_reject_late_grade(self):
        item=dict(item_id='p',kind='single_choice',prompt='选择一项',options=[dict(option_id='a',text='甲'),dict(option_id='b',text='乙')])
        _,c,node,q=self.typed_question([item]);responses=[dict(item_id='p',answer='a')]
        message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        output=self.feedback(q,message);output['model_calls']=2
        def reply(snapshot,*args,**kwargs):
            with self.app.state.db.transaction() as s:
                row=s.get(AgentConversation,c['conversation_id']);data=copy.deepcopy(row.data)
                for m in data['messages']:
                    for a in m['actions']:
                        record=a.get('data',{}).get('practice',{})
                        if record.get('stage')=='question' and record.get('question_id')==q['question_id']:
                            record['items'][0]['options'][0]['text']='替换选项'
                row.data=data
            return output
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',side_effect=reply):
            result=self.send(c,message,node_id=node,autonomous=True,practice_turn=dict(stage='feedback',question_id=q['question_id'],help_used=False,responses=responses))
        self.assertEqual(result.status_code,409,result.text)
        self.assertFalse(any(a.get('data',{}).get('practice',{}).get('stage')=='feedback' for m in self.get(c)['messages'] for a in m['actions']))

    def feedback(self, q, text, help_used=False):
        return proposal('practice',practice=dict(stage='feedback',question_id=q['question_id'],
            feedback='有三个元素。',outcome='looks_correct',answer_quote=text,help_used=help_used,
            **({'item_feedback':[dict(item_id=i['item_id'],feedback='合成反馈',outcome='looks_correct') for i in q['items']]} if q.get('items') else {})))

    def test_roundtrip_preserves_exact_answer_and_explicit_help(self):
        g,c,node,q=self.question();before=self.graph(g);text='  三个\n\nlen([1,2,3]) == 3  '
        result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=True),self.feedback(q,text,True),text)
        self.assertEqual(result.status_code,200,result.text)
        record=result.json()['messages'][-1]['actions'][0]['data']['practice']
        self.assertEqual(record['answer'],text);self.assertEqual(record['independence'],'assisted')
        self.assertEqual(record['question'],q['question']);self.assertEqual(self.graph(g),before)

    def reviewed_workspace(self):
        g,c,node,q=self.question()
        output=self.feedback(q,'3');output['plan']['action']['practice']['outcome']='needs_work'
        result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False),output,'3')
        self.assertEqual(result.status_code,200,result.text)
        return g,result.json(),node,q

    def workspace(self,g):
        response=self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace')
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def test_review_read_is_owned_current_scope_and_does_not_call_model(self):
        g,c,node,q=self.reviewed_workspace()
        with patch.object(self.app.state.agent,'reply') as reply:
            value=self.workspace(g)
        reply.assert_not_called();item=value['review_plan']['items'][0]
        self.assertEqual(item['node_id'],node);self.assertEqual(item['mode'],'repair')
        self.assertTrue(item['due']);self.assertEqual(item['question_id'],q['question_id'])
        self.assertEqual(item['conversation_id'],c['conversation_id'])
        self.assertEqual(item['evidence_status'],'unverified');self.assertNotIn('answer',item)
        self.client.cookies.clear()
        self.assertEqual(self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-workspace').status_code,401)

    def test_review_invalidated_by_goal_graph_patch_or_scope_change(self):
        from skillsmap.services.practice_review import current_reviews
        from skillsmap.services.agent_workspace import working_graph
        g,c,node,q=self.reviewed_workspace()
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);thread=s.get(AgentConversation,c['conversation_id'])
            graph,patch_id=working_graph(s,goal.owner_id,goal)
            from types import SimpleNamespace
            for owner,goal_id in [('someone-else',thread.goal_id),(thread.owner_id,'another-goal')]:
                foreign=SimpleNamespace(id=thread.id,owner_id=owner,goal_id=goal_id,data=thread.data)
                self.assertEqual(current_reviews([foreign],goal,graph,patch_id,'2099-01-01T00:00:00Z')['items'],[])
            for key in ('goal_version','graph_version','working_patch_id','scope'):
                data=copy.deepcopy(thread.data)
                action=data['messages'][-1]['actions'][0];basis=action['data']['_practice_basis']
                basis[key]=None if key=='scope' else 'stale'
                stale=SimpleNamespace(id=thread.id,owner_id=thread.owner_id,goal_id=thread.goal_id,data=data)
                with self.subTest(key=key):
                    self.assertEqual(current_reviews([stale],goal,graph,patch_id,'2099-01-01T00:00:00Z')['items'],[])

    def test_review_does_not_truncate_at_recent_40_records(self):
        g,c,node,q=self.reviewed_workspace()
        other=next(n for n in self.graph(g)['nodes'] if n['node_id']!=node)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=copy.deepcopy(row.data)
            for i in range(45):
                message=copy.deepcopy(data['messages'][-1]);message['message_id']='recent-'+str(i);message['node_id']=other['node_id']
                action=message['actions'][0];action['data']['_practice_basis'].update(node_id=other['node_id'],scope=other['scope'])
                action['data']['practice'].update(record_id='feedback-'+str(i),question_id='question-'+str(i))
                data['messages'].append(message)
            row.data=data
        value=self.workspace(g)
        self.assertEqual(len(value['agent_practices']),40)
        self.assertIn(node,[i['node_id'] for i in value['review_plan']['items']])

    def test_review_enters_selected_node_agent_context_without_raw_answers(self):
        g,c,node,q=self.reviewed_workspace()
        output=proposal('practice',practice=dict(stage='question',question='换个场景练习。',coverage=['列表']))
        response,reply=self.request(c,node,dict(stage='question',question_id=None,help_used=False),output)
        self.assertEqual(response.status_code,200,response.text)
        review=reply.call_args.args[0]['algorithm_learning_context']['review_plan']
        self.assertEqual([i['node_id'] for i in review['items']],[node])
        self.assertNotIn('answer',review['items'][0])

    def test_wrong_question_node_or_thread_rejected_before_inference(self):
        g,c,node,q=self.question();text='3';output=self.feedback(q,text)
        for thread,selected,qid in [(c,node,'not-owned'),(c,self.graph(g)['nodes'][1]['node_id'],q['question_id']),
                                    (self.start(g['goal_id']),node,q['question_id'])]:
            with self.subTest(thread=thread['conversation_id'],selected=selected,qid=qid):
                response,reply=self.request(thread,selected,dict(stage='feedback',question_id=qid,help_used=False),output,text)
                self.assertEqual(response.status_code,404,response.text);reply.assert_not_called()

    def test_old_question_outside_recent_window_is_loaded_by_id(self):
        _,c,node,q=self.question()
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);messages=copy.deepcopy(row.data['messages'])
            for index in range(45):
                fake=copy.deepcopy(messages[-1]);fake['message_id']='new-message-'+str(index)
                record=fake['actions'][0]['data']['practice'];record['question_id']='new-question-'+str(index)
                record['record_id']='new-record-'+str(index);record['created_at']='2099-01-01T00:00:00Z'
                messages.append(fake)
            row.data={**row.data,'messages':messages}
        response,reply=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False),self.feedback(q,'3'),'3')
        self.assertEqual(response.status_code,200,response.text)
        snapshot=reply.call_args.args[0]
        self.assertEqual([v['question_id'] for v in snapshot['practice_questions']],[q['question_id']])

    def test_stale_working_map_rejected_before_inference(self):
        _,c,node,q=self.question()
        changed=self.act(c,'expand_node','补充一个例子',target_node_id=node)
        self.assertEqual(changed.status_code,200,changed.text)
        self.pending_worker(changed.json()['messages'][-1]['actions'][0]['job_id'])
        response,reply=self.request(self.get(c),node,dict(stage='feedback',question_id=q['question_id'],help_used=False),self.feedback(q,'3'),'3')
        self.assertEqual(response.status_code,409,response.text);reply.assert_not_called()

    def test_offline_practice_rejected_without_rule_guess(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        response,reply=self.request(c,node,dict(stage='question',question_id=None,help_used=False),proposal(),live=False)
        self.assertEqual(response.status_code,422,response.text);reply.assert_not_called()

    def test_commit_rejects_cross_purpose_mutation_without_writing_graph(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id'];before=self.graph(g)
        response,_=self.request(c,node,dict(stage='question',question_id=None,help_used=False),proposal('goal_draft'))
        self.assertEqual(response.status_code,422,response.text);self.assertEqual(self.graph(g),before)
        self.assertFalse(any(m['role']=='assistant' and any(a['kind']=='practice' for a in m['actions']) for m in self.get(c)['messages']))

    def test_goal_change_during_inference_rejects_late_feedback(self):
        g,c,node,q=self.question();text='3';output=self.feedback(q,text);output['model_calls']=2
        def reply(snapshot,*args,**kwargs):
            with self.app.state.db.transaction() as s:
                goal=s.get(Goal,g['goal_id']);goal.goal_version+=1
            return output
        with patch.object(self.app.state.agent.runtime,'status',return_value={
                **self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',side_effect=reply):
            result=self.send(c,text,node_id=node,autonomous=True,
                practice_turn=dict(stage='feedback',question_id=q['question_id'],help_used=False))
        self.assertEqual(result.status_code,409,result.text)
        self.assertFalse(any(a['data'].get('practice',{}).get('stage')=='feedback'
            for m in self.get(c)['messages'] for a in m['actions']))

    def test_preflight_denies_extra_writes_wrong_binding_or_truncated_answer(self):
        turn=dict(stage='feedback',question_id='q',help_used=True)
        snapshot=dict(goal={'goal_id':'g'},graph=None,body={'message':'完整原答案','practice_turn':turn},
            available_graph_versions=[],practice_questions=[{'question_id':'q'}])
        base=self.feedback({'question_id':'q'},'完整原答案',True)['plan']
        self.assertEqual(preflight(base,snapshot),[])
        for field,value in [('memories',[{'content':'x','quotes':['完整原答案'],'tags':[],'kind':'ability'}]),
                            ('learning_plan',{'summary':'x','capability_notes':[],'steps':[]})]:
            candidate=copy.deepcopy(base);candidate['action'][field]=value
            self.assertIn('practice_scope',preflight(candidate,snapshot))
        for field,value in [('question_id','other'),('answer_quote','原答案'),('help_used',False)]:
            candidate=copy.deepcopy(base);candidate['action']['practice'][field]=value
            self.assertIn('practice_binding',preflight(candidate,snapshot))

    def test_synthetic_provider_write_tools_blocked_and_two_pass_review_kept(self):
        from test_ai_integration import Transport, completion
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id'];before=self.graph(g)
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',
            deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'practice-budget.sqlite'))
        items=[dict(item_id='p',kind='single_choice',prompt='列表长度是多少？',options=[dict(option_id='a',text='3'),dict(option_id='b',text='2')])]
        plan=proposal('practice',practice=dict(stage='question',question='写出三个元素列表的长度。',coverage=['列表'],items=items))['plan']
        transport=Transport(*[completion(json.dumps(v)) for v in [
            {'tool':'edit_graph','commands':{'commands':[]}},
            {'tool':'edit_wiki','commands':{'commands':[]}},plan,plan]])
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'给我一道题',node_id=node,autonomous=True,track_learner=True,
            practice_turn=dict(stage='question',question_id=None,help_used=False))
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(len(transport.requests),4);self.assertEqual(self.graph(g),before)
        self.assertEqual(response.json()['messages'][-1]['actions'][0]['data']['practice']['items'],items)
        payload=json.loads(transport.requests[0][1]['messages'][1]['content'])
        self.assertFalse(payload['learner_state_required']);self.assertEqual(payload['practice_turn']['stage'],'question')
        self.assertEqual(payload['output_schema']['properties']['action']['properties']['kind'],{'const':'practice'})
        self.assertNotIn('graph_tools',payload);self.assertNotIn('wiki_command_schema',payload)
        for index in (1,2):
            observation=json.loads(transport.requests[index][1]['messages'][-1]['content'])['tool_result']['observation']
            self.assertEqual(observation['error'],'practice_scope')

    def test_contract_requires_feedback_id_and_disallows_question_help(self):
        from skillsmap.core.errors import ApiFailure
        for turn in [dict(stage='feedback',question_id=None,help_used=False),dict(stage='question',question_id='q',help_used=False),
                     dict(stage='question',question_id=None,help_used=True)]:
            with self.assertRaises(ApiFailure):validate(turn,'AgentPracticeTurn')
