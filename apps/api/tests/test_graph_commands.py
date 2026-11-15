"""Incremental graph tools: atomicity, large bases, ownership and deletion."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from skillsmap.core.errors import ApiFailure
from skillsmap.services.graph_commands import GraphCommands
import test_agent_conversations as fixtures
from test_agent_conversations import proposal
from test_ai_integration import Transport, completion
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.integrations.model_runtime import ContractJSONProvider


class GraphCommandTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.AgentConversationTests('test_account_restore_and_isolation');self.f.setUp()
        self.addCleanup(self.f.tearDown);self.client=self.f.client
        self.goal=self.f.goal();self.path='/goals/'+self.goal['goal_id']+'/graph-commands'

    def body(self, commands, patch=None):
        return dict(base_goal_version=self.goal['goal_version'],base_graph_version=0,working_patch_id=patch,
                    commands=commands,reason='合成增量编辑')

    def add(self, title='曝光'):
        return dict(op='add_node',key='new',title=title,description=title+'的基础知识',kind='topic')

    def test_backend_ids_atomic_batch_and_idempotency(self):
        first=self.f.write(self.path,self.body([self.add()]),'incremental-first')
        self.assertEqual(first.status_code,201,first.text)
        self.assertEqual(first.json()['node_count'],2)
        self.assertEqual(self.f.write(self.path,self.body([self.add()]),'incremental-first').json(),first.json())
        patch=self.client.get('/api/v1/patches/'+first.json()['patch_id']).json()
        nodes=[op['value'] for op in patch['operations'] if op['op']=='add_node']
        self.assertEqual(len(set(n['node_id'] for n in nodes)),2)
        root=next(n for n in nodes if n['kind']=='goal');child=next(n for n in nodes if n['kind']=='topic')
        second=self.f.write(self.path,self.body([dict(op='add_edge',source_id=root['node_id'],target_id=child['node_id'],relation='composition')],first.json()['patch_id']))
        self.assertEqual(second.status_code,201,second.text)
        self.assertEqual(second.json()['edge_count'],1)
        bad=self.f.write(self.path,self.body([self.add('快门'),dict(op='add_edge',source_id='new',target_id='missing',relation='composition')],second.json()['patch_id']))
        self.assertEqual(bad.status_code,422,bad.text)
        history=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/jobs').json()
        self.assertEqual(len(history),2)

    def test_stale_patch_and_owner_cannot_mutate(self):
        first=self.f.write(self.path,self.body([self.add()])).json()
        stale=self.f.write(self.path,self.body([self.add('另一个节点')]))
        self.assertEqual(stale.status_code,409)
        self.f.login(self.client)
        self.assertEqual(self.f.write(self.path,self.body([self.add()],first['patch_id'])).status_code,404)

    def test_large_graph_emits_only_delta_and_keeps_untouched_nodes(self):
        buffer=GraphCommands(self.goal,None)
        buffer.apply([self.add()]);root=buffer.graph['nodes'][0]['node_id']
        node=buffer.graph['nodes'][1]
        graph=deepcopy(buffer.graph)
        graph['nodes'] += [dict(deepcopy(node),node_id=f'large-{i}',title=f'合成节点{i}') for i in range(450)]
        before=deepcopy(graph);buffer=GraphCommands(self.goal,graph)
        result=buffer.apply([dict(op='update_node',node_id='large-42',description='仅修改这一条说明')])
        self.assertEqual(len(buffer.delta()),1)
        self.assertEqual(len(buffer.graph['nodes']),452)
        self.assertLess(len(json.dumps(result,ensure_ascii=False)),1800)
        self.assertEqual(buffer.graph['nodes'][0],before['nodes'][0])
        page=buffer.read('page:440');self.assertFalse(page['next_cursor'])
        with self.assertRaises(ApiFailure):buffer.apply([dict(op='remove_node',node_id=root)])
        self.assertEqual(len(buffer.delta()),1)
        maximum=deepcopy(buffer.graph)
        maximum['nodes'] += [dict(deepcopy(node),node_id=f'capacity-{i}',title=f'容量节点{i}') for i in range(548)]
        full=GraphCommands(self.goal,maximum)
        with self.assertRaises(ApiFailure) as caught:full.apply([self.add('额外节点')])
        self.assertIn('容量',caught.exception.message)
        self.assertLess(len(caught.exception.message),160)
        self.assertEqual(full.graph,maximum)

    def test_agent_stages_self_reviews_then_commits_actual_changes(self):
        first=self.f.write(self.path,self.body([self.add()])).json()
        c=self.f.start(self.goal['goal_id'])
        initial=self.client.get('/api/v1/patches/'+first['patch_id']).json()
        target=next(o['value']['node_id'] for o in initial['operations'] if o['op']=='add_node' and o['value']['kind']=='topic')
        from pathlib import Path
        settings=replace(self.f.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
                         ai_budget_path=str(Path(self.f.temp.name)/'graph-command-budget.sqlite'))
        plan=proposal('edit_graph','增加快门知识点',target_node_id=target)['plan']
        transport=Transport(completion(json.dumps({'tool':'edit_graph','commands':[self.add('快门')]})),completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.f.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.f.app.state.db)
        response=self.f.send(c,'增加快门知识点',autonomous=True,node_id=target)
        self.assertEqual(response.status_code,200,response.text)
        action=response.json()['messages'][-1]['actions'][0]
        self.assertEqual(action['kind'],'edit_graph');self.assertEqual(action['status'],'completed')
        self.assertTrue(action['patch_id']);self.assertEqual(len(transport.requests),3)
        self.assertEqual([o['op'] for o in action['data']['round_operations']],['add_node'])
        changes=self.client.get('/api/v1/patches/'+action['patch_id']).json()['operations']
        self.assertEqual(len([o for o in changes if o['op']=='add_node']),3)
        self.assertNotEqual(action['patch_id'],first['patch_id'])

    def test_domain_delete_hides_goal_archives_conversation_preserves_history(self):
        self.f.write(self.path,self.body([self.add()]))
        c=self.f.start(self.goal['goal_id'])
        from unittest.mock import patch
        with patch.object(self.f.app.state.agent,'reply',return_value=proposal()):
            self.assertEqual(self.f.send(c,'保留这条原始对话').status_code,200)
        body=dict(base_goal_version=self.goal['goal_version'])
        response=self.client.request('DELETE','/api/v1/goals/'+self.goal['goal_id'],json=body,headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':self.client.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':'delete-domain'})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        thread=self.client.get('/api/v1/agent-conversations/'+c['conversation_id']).json()
        self.assertTrue(thread['archived']);self.assertIsNone(thread['goal_id'])
        self.assertEqual(thread['messages'][0]['content'],'保留这条原始对话')
        self.assertEqual(self.client.get('/api/v1/goals/'+self.goal['goal_id']).status_code,404)
        deleted=response.json()
        restored=self.f.write('/goals/'+self.goal['goal_id']+'/restore',dict(base_goal_version=deleted['goal_version']))
        self.assertEqual(restored.status_code,200,restored.text)
        self.assertEqual(restored.json()['goal_version'],deleted['goal_version']+1)
        reopened=self.client.get('/api/v1/agent-conversations/'+c['conversation_id']).json()
        self.assertEqual(reopened['goal_id'],self.goal['goal_id']);self.assertFalse(reopened['archived'])
        self.assertEqual(reopened['messages'][0]['content'],'保留这条原始对话')
        # Restoring a domain cannot silently rebase/re-sign old graph proposals.
        proposals=self.client.get('/api/v1/goals/'+self.goal['goal_id']+'/patch-proposals').json()
        self.assertTrue(all(p['base_goal_version']==self.goal['goal_version'] for p in proposals))

    def test_cycle_and_unknown_source_leave_batch_unchanged(self):
        buffer=GraphCommands(self.goal,None);root=buffer.graph['nodes'][0]['node_id']
        buffer.apply([self.add(),dict(op='add_edge',source_id=root,target_id='new',relation='composition')])
        before=deepcopy(buffer.graph)
        for commands in ([dict(op='add_edge',source_id='new',target_id=root,relation='composition')],
                         [dict(self.add('不可信来源'),source_ids=['invented'])]):
            with self.assertRaises(ApiFailure):buffer.apply(commands)
            self.assertEqual(buffer.graph,before)

    def test_cloud_generation_uses_commands_with_b_projected_goal(self):
        goal={k:v for k,v in self.goal.items() if k!='graph_version'}
        topic=self.goal['spec']['boundary']['included_topics'][0]
        requests=[]
        class Provider:
            incremental_output=True
            method_version='synthetic-incremental-v1'
            def generate(inner,request):
                requests.append(deepcopy(request));root=request['current_graph']['nodes'][0]['node_id']
                if len(requests)==1:
                    return dict(commands=[dict(op='add_node',title=topic,description='合成超大批次',kind='topic') for _ in range(101)],reason='触发容量反馈')
                return dict(commands=[dict(op='add_node',key='chapter',title=topic,description='合成章节',kind='topic'),
                    dict(op='add_edge',source_id=root,target_id='chapter',relation='composition')],reason='建立章节')
        wrapped=ContractJSONProvider(Provider(),max_attempts=4)
        result=wrapped.generate(dict(goal=goal,current_graph=None,materials=[]))
        self.assertEqual(len(requests),3)
        self.assertEqual(len(result['nodes']),2);self.assertEqual(len(result['edges']),1)
        self.assertLess(len(str(requests[1]['correction_required'])),200)
        self.assertIn('maxItems',str(requests[1]['correction_required']))
        self.assertTrue(requests[2]['self_review'])
        self.assertIn('commands',requests[0]['output_schema']['properties'])
        self.assertNotIn('nodes',requests[0]['output_schema']['properties'])
        self.assertEqual(wrapped.successful_drafts,1)

    def test_final_valid_generation_gets_one_bounded_mandatory_review(self):
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        goal={k:v for k,v in self.goal.items() if k!='graph_version'}
        topic=self.goal['spec']['boundary']['included_topics'][0]
        for mode in ('valid_review','invalid_review','all_invalid'):
            requests=[]
            class Provider:
                incremental_output=True
                method_version='synthetic-incremental-v1'
                max_attempts=2
                def generate(inner,request):
                    requests.append(deepcopy(request))
                    if len(requests)==1 or mode=='all_invalid' or (len(requests)==3 and mode=='invalid_review'):
                        return {'commands':[], 'reason':''}
                    root=request['current_graph']['nodes'][0]['node_id']
                    return dict(commands=[dict(op='add_node',key='chapter',title=topic,description='合成章节',kind='topic'),
                        dict(op='add_edge',source_id=root,target_id='chapter',relation='composition')],reason='建立章节')
            wrapped=ContractJSONProvider(Provider(),max_attempts=2)
            if mode=='valid_review':
                self.assertEqual(len(wrapped.generate(dict(goal=goal,current_graph=None,materials=[]))['nodes']),2)
                self.assertTrue(requests[2]['self_review'])
                self.assertEqual(wrapped.trace.limit,3)
            else:
                with self.assertRaises(ModelOutputError):wrapped.generate(dict(goal=goal,current_graph=None,materials=[]))
            self.assertEqual(len(requests),2 if mode=='all_invalid' else 3)

    def test_cloud_revision_changes_one_node_without_full_graph_output(self):
        base=GraphCommands(self.goal,None);base.apply([self.add()]);graph=base.graph
        graph['working_patch_id']='synthetic-working-patch'
        id=graph['nodes'][1]['node_id'];requests=[]
        class Provider:
            incremental_output=True
            method_version='synthetic-incremental-v1'
            def propose(inner,request):
                requests.append(deepcopy(request))
                return dict(commands=[dict(op='update_node',node_id=id,description='更新后的具体说明')],reason='补充说明')
        wrapped=ContractJSONProvider(Provider(),max_attempts=4)
        result=wrapped.propose(dict(goal=self.goal,current_graph=graph,materials=[],kind='expand',node_id=id,
            base_goal_version=self.goal['goal_version'],base_graph_version=0,source_versions=[]))
        self.assertEqual(len(requests),2)
        self.assertEqual([op['op'] for op in result['operations']],['update_node'])
        self.assertEqual(result['operations'][0]['value']['node_id'],id)
