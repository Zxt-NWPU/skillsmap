"""Synthetic outage, metadata and owned-map merge checks; no paid requests."""
from copy import deepcopy
from dataclasses import replace
from urllib.error import HTTPError
import io
import unittest
from unittest.mock import patch
import test_agent_conversations as fixtures
from test_ai_integration import Transport
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.integrations.resource_metadata import resource_title
from skillsmap.services.agent_tasks import run_once
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.models.entities import Job, Goal, LearnerEvent
from skillsmap.services.agent_workspace import working_graph


class ServiceResourcesMergeTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.AgentConversationTests('test_account_restore_and_isolation')
        self.f.setUp();self.addCleanup(self.f.tearDown)
        self.client = self.f.client

    def seed(self):
        goal = self.f.goal()
        body = dict(base_goal_version=goal['goal_version'],base_graph_version=0,working_patch_id=None,
            commands=[dict(op='add_node',key='detail',title='曝光',description='认识曝光',kind='topic')],reason='合成测试地图')
        response = self.f.write('/goals/'+goal['goal_id']+'/graph-commands',body)
        self.assertEqual(response.status_code,201,response.text)
        return goal,response.json()['patch_id']

    def merge_body(self, source, target, sp, tp):
        return dict(source_goal_id=source['goal_id'],source_goal_version=source['goal_version'],
            source_graph_version=0,source_working_patch_id=sp,base_goal_version=target['goal_version'],
            base_graph_version=0,working_patch_id=tp)

    def test_merge_preserves_originals_and_does_not_infer_title_equivalence(self):
        source,sp=self.seed();target,tp=self.seed()
        before_source=self.client.get('/api/v1/patches/'+sp).json()
        body=self.merge_body(source,target,sp,tp);path='/goals/'+target['goal_id']+'/merge'
        response=self.f.write(path,body,'merge-once')
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(response.json()['node_count'],4)
        self.assertEqual(response.json()['edge_count'],1)
        self.assertEqual(self.f.write(path,body,'merge-once').json(),response.json())
        with self.f.app.state.db.transaction() as s:
            g=s.get(Goal,target['goal_id']);graph,actual=working_graph(s,g.owner_id,g)
            self.assertEqual(actual,response.json()['patch_id'])
            self.assertEqual(sum(n['title']=='曝光' for n in graph['nodes']),2)
            self.assertEqual(sum(n['kind']=='goal' for n in graph['nodes']),1)
            self.assertTrue(all(n['scope']['capability_id'] is None for n in graph['nodes']))
            self.assertEqual(graph['edges'][0]['requirement'],'optional')
            self.assertEqual(list(s.query(LearnerEvent)),[])
        self.assertEqual(self.client.get('/api/v1/patches/'+sp).json(),before_source)
        self.assertEqual(len(self.client.get('/api/v1/goals').json()),2)
        body['working_patch_id']=actual
        duplicate=self.f.write(path,body)
        self.assertEqual(duplicate.status_code,422,duplicate.text)
        self.assertIn('已合并',duplicate.json()['message'])

    def test_merge_stale_source_self_owner_and_running_job_are_rejected_atomically(self):
        source,sp=self.seed();target,tp=self.seed();path='/goals/'+target['goal_id']+'/merge'
        body=self.merge_body(source,target,sp,tp)
        stale=self.f.write(path,{**body,'source_working_patch_id':'obsolete'})
        self.assertEqual(stale.status_code,409,stale.text)
        same=self.f.write(path,{**body,'source_goal_id':target['goal_id']})
        self.assertEqual(same.status_code,422,same.text)
        with self.f.app.state.db.transaction() as s:
            job=Job(id='blocking',owner_id=s.get(Goal,source['goal_id']).owner_id,goal_id=source['goal_id'],
                status='queued',created_at='2026-10-15T00:00:00Z',lease_until=0,payload={})
            s.add(job)
        busy=self.f.write(path,body)
        self.assertEqual(busy.status_code,429,busy.text)
        with self.f.app.state.db.transaction() as s:
            self.assertEqual(len(list(s.query(Job).filter(Job.goal_id==target['goal_id']))),1)
        self.f.login(self.client)
        self.assertEqual(self.f.write(path,body).status_code,404)

    def test_merge_capacity_failure_rolls_back_and_same_domain_required(self):
        from skillsmap.core.contracts import shared
        source,sp=self.seed();target,tp=self.seed();path='/goals/'+target['goal_id']+'/merge'
        body=self.merge_body(source,target,sp,tp)
        maximum=shared.SCHEMA['$defs']['SkillGraph']['properties']['nodes']['maxItems']
        try:
            shared.SCHEMA['$defs']['SkillGraph']['properties']['nodes']['maxItems']=3
            response=self.f.write(path,body)
            self.assertEqual(response.status_code,422,response.text)
        finally:shared.SCHEMA['$defs']['SkillGraph']['properties']['nodes']['maxItems']=maximum
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,source['goal_id']);goal.spec={**goal.spec,'domain':'另一个领域'}
        response=self.f.write(path,body)
        self.assertEqual(response.status_code,422,response.text)
        self.assertIn('同领域',response.json()['message'])

    def test_merge_rebinds_sources_any_groups_and_refuses_archived_map(self):
        from skillsmap.services.graph_commands import commit
        source,sp=self.seed();target,tp=self.seed()
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,source['goal_id']);graph,_=working_graph(s,goal.owner_id,goal)
            root=next(n for n in graph['nodes'] if n['kind']=='goal');first=next(n for n in graph['nodes'] if n['kind']=='topic')
            another=deepcopy(first);another.update(node_id='another',title='另一种基础')
            first=deepcopy(first);first['evidence_refs']=['shared-source']
            operations=[dict(op='update_node',value=first),dict(op='add_node',value=another)]
            operations += [dict(op='add_edge',value=dict(edge_id='edge-'+n,source_id=n,target_id=root['node_id'],
                relation='prerequisite',requirement='required',prerequisite_group=dict(group_id='shared-group',rule='any'),
                evidence_refs=['shared-source'])) for n in (first['node_id'],'another')]
            result=commit(s,goal.owner_id,goal.id,dict(base_goal_version=source['goal_version'],base_graph_version=0,
                working_patch_id=sp,operations=operations,sources=[dict(source_id='shared-source',title='具体官方教程',
                url='https://example.com/chapter',verification_status='unverified',checked_at=None)],reason='合成来源与any先修'))
            sp=result['patch_id']
        path='/goals/'+target['goal_id']+'/merge';body=self.merge_body(source,target,sp,tp)
        response=self.f.write(path,body)
        self.assertEqual(response.status_code,201,response.text)
        with self.f.app.state.db.transaction() as s:
            g=s.get(Goal,target['goal_id']);graph,_=working_graph(s,g.owner_id,g)
            groups=[e['prerequisite_group'] for e in graph['edges'] if e['relation']=='prerequisite']
            self.assertEqual(len(groups),2);self.assertEqual(groups[0],groups[1])
            self.assertEqual(groups[0]['rule'],'any');self.assertNotEqual(groups[0]['group_id'],'shared-group')
            ids={r['source_id'] for r in graph['sources']}
            self.assertEqual(len(ids),1);self.assertNotIn('shared-source',ids)
            refs=[id for n in graph['nodes'] for id in n['evidence_refs']]
            self.assertTrue(refs);self.assertTrue(set(refs)<=ids)
        source2,sp2=self.seed()
        with self.f.app.state.db.transaction() as s:s.get(Goal,source2['goal_id']).status='archived'
        blocked=self.f.write(path,self.merge_body(source2,target,sp2,response.json()['patch_id']))
        self.assertEqual(blocked.status_code,422,blocked.text)
        self.assertIn('恢复',blocked.json()['message'])

    def test_title_gate_handles_heading_entities_and_drops_table_fragments(self):
        self.assertEqual(resource_title('<h1 align="center"> Learning How to Learn</h1>'),'Learning How to Learn')
        self.assertEqual(resource_title('A &amp; B'),'A & B')
        self.assertEqual(resource_title('C++ <vector> 指南'),'C++ <vector> 指南')
        for text in ('colspan="2">Περιγραφή <td>Τίτλος</td>','&lt;td&gt;内容&lt;/td&gt;',
                     '<script>alert(1)</script>','unknown','<h1></h1>'):
            self.assertIsNone(resource_title(text),text)
        self.assertEqual(resource_title('Python 教程：列表与循环'),'Python 教程：列表与循环')

    def test_upstream_503_is_availability_not_schema_failure_without_retry(self):
        for provider in ('deepseek','workbuddy'):
            with self.subTest(provider=provider):
                settings=replace(self.f.app.state.settings,ai_enabled=True,ai_provider=provider,
                    deepseek_api_key='synthetic',deepseek_allow_calls=True,workbuddy_api_key='synthetic')
                transport=Transport(HTTPError('https://example.com',503,'maintenance',{},io.BytesIO(b'private provider body')))
                runtime=AIRuntime(settings,opener=transport)
                with self.assertRaises(ApiFailure) as caught:
                    runtime._post(runtime.settings.workbuddy_base_url+'/chat/completions' if provider=='workbuddy'
                        else 'https://api.deepseek.com/chat/completions','synthetic',{},label='模型')
                self.assertEqual(caught.exception.reason,'unavailable')
                self.assertEqual(caught.exception.status,503)
                self.assertNotIn('private',caught.exception.message)
                self.assertEqual(len(transport.requests),1)

    def test_structured_stream_outages_are_not_format_repairs(self):
        from skillsmap.integrations.messages_stream import read_messages_stream
        import json
        event={'type':'error','error':{'type':'overloaded_error','message':'private diagnostics'}}
        for reader in (lambda body:read_messages_stream(body),lambda body:AIRuntime._read_chat_stream(body,None,None,30)):
            with self.assertRaises(ApiFailure) as caught:
                reader(io.BytesIO(('data: '+json.dumps(event)+'\n\n').encode()))
            self.assertEqual(caught.exception.reason,'unavailable')
            self.assertNotIn('private',caught.exception.message)

    def test_background_outage_has_public_message_and_no_empty_assistant(self):
        c=self.f.start();response=self.f.send(c,'帮我理解列表',background=True)
        self.assertEqual(response.status_code,202,response.text)
        failure=ApiFailure('JOB_FAILED','Upstream internal private error',503,True,stage='text',reason='unavailable')
        with patch.object(self.f.app.state.agent,'reply',side_effect=failure) as reply:
            self.assertTrue(run_once(self.f.app.state.db,self.f.app.state.agent))
            self.assertEqual(reply.call_count,1)
            self.assertFalse(run_once(self.f.app.state.db,self.f.app.state.agent))
        saved=self.client.get('/api/v1/agent-conversations/'+c['conversation_id']).json()
        self.assertEqual(saved['runs'][-1]['status'],'failed')
        self.assertEqual(saved['runs'][-1]['error'],'AI服务暂不可用，请稍后再试。')
        self.assertEqual([m['role'] for m in saved['messages']],['user'])
