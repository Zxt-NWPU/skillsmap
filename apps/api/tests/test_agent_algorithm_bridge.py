"""Real isolated HTTP/SQLite with synthetic graphs; no provider or human claims."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import unittest
import json
from unittest.mock import patch
from sqlalchemy import select, func
from fastapi.testclient import TestClient

from skillsmap.core.contracts import validate
from skillsmap.core.errors import timestamp
from skillsmap.models.entities import Goal, GraphVersion, Patch, FormalCheck, LearnerEvent, User
from skillsmap.services.graph_service import apply_operations
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.api.application import create_app
import test_rule_practice as fixtures
import test_checks_and_transfers as evidence_fixtures


class AgentAlgorithmBridgeTests(unittest.TestCase):
    setUp=fixtures.RulePracticeTests.setUp
    login=fixtures.RulePracticeTests.login
    write=fixtures.RulePracticeTests.write
    seed=fixtures.RulePracticeTests.seed_graph_and_patch
    observer=evidence_fixtures.EvidenceWorkflowTests.observer
    read=evidence_fixtures.EvidenceWorkflowTests.read
    link=evidence_fixtures.EvidenceWorkflowTests.link
    scope=evidence_fixtures.EvidenceWorkflowTests.scope
    check=evidence_fixtures.EvidenceWorkflowTests.check
    respond=evidence_fixtures.EvidenceWorkflowTests.respond
    attest=evidence_fixtures.EvidenceWorkflowTests.attest

    def released(self):
        goal_id,node_id,patch_id=self.seed()
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,goal_id);previous=s.get(Patch,patch_id)
            previous.status='rejected';previous.data={**previous.data,'status':'rejected'}
            old=s.get(GraphVersion,goal_id+':1')
            node=deepcopy(old.data['nodes'][0]);node['kind']='goal'
            data=dict(patch_id='release-'+patch_id,goal_id=goal_id,base_goal_version=1,base_graph_version=0,
                kind='initial',operations=[{'op':'add_node','value':node}],
                sources=[],source_versions=[],node_mappings=[],reason='synthetic release',
                validation={'structural':'passed','semantic':'passed','issues':[]},
                content_status='mock',warnings=[],orphaned_node_ids=[],status='accepted',created_at=timestamp())
            old.data=apply_operations(SimpleNamespace(id=goal_id,goal_version=1,graph_version=0),None,data)
            s.add(Patch(id=data['patch_id'],owner_id=goal.owner_id,goal_id=goal_id,
                status='accepted',accepted_version=1,data=data))
        return goal_id,node_id

    def next(self,g,n):
        value=self.read('/goals/'+g+'/evidence-next-step?node_id='+n)
        validate(value,'EvidenceNextStep')
        return value

    def execute(self,g,n,value,**extra):
        return self.write('/goals/'+g+'/evidence-next-step/start',dict(node_id=n,
            base_goal_version=value['goal_version'],base_graph_version=value['graph_version'],
            proposal_token=value['proposal_token'],**extra))

    def autonomous(self,g):
        r=self.write('/agent-conversations',{'goal_id':g})
        self.assertEqual(r.status_code,201,r.text)
        c=r.json()
        r=self.write('/agent-conversations/'+c['conversation_id']+'/messages',dict(
            base_conversation_version=c['conversation_version'],message='解释当前节点',node_id=None,
            images=[],use_search=False,explanation_preference='例子',autonomous=True))
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def save_agent_learning_plan(self,conversation,plan):
        from test_agent_conversations import proposal as chat_proposal
        current=self.read('/agent-conversations/'+conversation['conversation_id'])
        output=chat_proposal('next_steps',learning_plan=plan);output['model_calls']=1
        body=dict(base_conversation_version=current['conversation_version'],message='安排下一步',node_id=None,
            images=[],use_search=False,explanation_preference='举例',autonomous=True)
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}), \
             patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.write('/agent-conversations/'+conversation['conversation_id']+'/messages',body)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def test_suggestion_is_read_only_and_execution_restores_one_check_then_records_unknown_evidence(self):
        g,n=self.released();self.autonomous(g)
        for _ in range(2):value=self.next(g,n)
        self.assertEqual(value['status'],'proposal_ready')
        self.assertEqual(self.read('/checks'),[])
        created=self.execute(g,n,value);self.assertEqual(created.status_code,201,created.text)
        record=created.json();validate(record,'FormalCheckRecord')
        self.assertEqual(self.execute(g,n,value).json()['check_id'],record['check_id'])
        self.assertEqual(len(self.read('/checks')),1)
        self.assertEqual(self.next(g,n)['status'],'waiting')
        event=self.respond(record)
        self.assertEqual(event['assessment']['independence'],'unknown')
        workspace=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual(workspace['ledger']['current_graph_targets'][0]['evidence_status'],'assessment_unknown_independence')
        self.assertTrue(workspace['plan'])
        self.assertEqual(self.next(g,n)['status'],'needs_review')

    def test_unreviewed_version_is_not_treated_as_published(self):
        g,n,_=self.seed();self.autonomous(g)
        value=self.next(g,n)
        self.assertEqual(value['status'],'needs_review');self.assertIsNone(value['proposal_token'])
        forged={**value,'proposal_token':'a'*64}
        self.assertEqual(self.execute(g,n,forged).status_code,409)
        self.assertEqual(self.read('/checks'),[])

    def test_goal_version_and_catalog_token_changes_prevent_execution(self):
        g,n=self.released();value=self.next(g,n)
        self.assertEqual(self.execute(g,n,{**value,'proposal_token':'0'*64}).status_code,409)
        with self.app.state.db.transaction() as s:s.get(Goal,g).goal_version+=1
        self.assertEqual(self.execute(g,n,value).status_code,409)
        self.assertEqual(self.read('/checks'),[])

    def test_cross_account_and_forged_fields_are_rejected(self):
        g,n=self.released();value=self.next(g,n)
        self.assertEqual(self.execute(g,n,value,trusted_observation=True).status_code,422)
        with TestClient(self.app) as other:
            self.login(other,'bridge_stranger')
            self.assertEqual(other.get('/api/v1/goals/'+g+'/evidence-next-step?node_id='+n).status_code,404)
            r=self.write('/goals/'+g+'/evidence-next-step/start',dict(node_id=n,base_goal_version=1,
                base_graph_version=1,proposal_token=value['proposal_token']),client=other)
            self.assertEqual(r.status_code,404)

    def test_independent_attestation_updates_autonomous_ledger_and_revocation_removes_trust(self):
        other=self.observer();g,n=self.released();self.autonomous(g)
        value=self.next(g,n);r=self.execute(g,n,value,observer_username='synthetic_observer')
        self.assertEqual(r.status_code,201,r.text);record=r.json()
        self.respond(record);self.assertEqual(self.attest(record,other).status_code,200)
        workspace=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual(workspace['ledger']['current_graph_targets'][0]['evidence_status'],'verified_independent')
        self.assertEqual(self.next(g,n)['status'],'already_supported')
        revoked=create_app(replace(self.settings,human_review_users=()));self.addCleanup(revoked.state.db.close)
        with TestClient(revoked) as client:
            client.cookies.update(self.client.cookies)
            value=client.get('/api/v1/goals/'+g+'/learning-workspace?node_id='+n).json()
            self.assertNotEqual(value['ledger']['current_graph_targets'][0]['evidence_status'],'verified_independent')

    def test_revoking_trust_on_an_event_older_than_latest_40_marks_saved_plan_stale(self):
        reviewer=self.observer();g,n=self.released();conversation=self.autonomous(g)
        suggestion=self.next(g,n)
        created=self.execute(g,n,suggestion,observer_username='synthetic_observer')
        self.assertEqual(created.status_code,201,created.text)
        check=created.json();event=self.respond(check)
        reviewed=self.attest(check,reviewer)
        self.assertEqual(reviewed.status_code,200,reviewed.text)
        with self.app.state.db.transaction() as s:
            owner=s.get(Goal,g).owner_id
            base=datetime.fromisoformat(event['recorded_at'].replace('Z','+00:00'))
            for index in range(42):
                recorded=(base+timedelta(microseconds=index+1)).isoformat().replace('+00:00','Z')
                event_id=f'newer-synthetic-{index:02d}'
                data=dict(event_id=event_id,goal_id=g,node_id=None,scope=deepcopy(event['scope']),
                    kind='self_report',note='合成的较新自述',occurred_at=recorded,recorded_at=recorded,
                    supersedes_event_id=None,assessment=None)
                s.add(LearnerEvent(id=event_id,owner_id=owner,goal_id=g,data=data,recorded_at=recorded))
        from test_agent_conversations import proposal as chat_proposal
        plan=dict(summary='按当前基础继续',steps=[dict(node_id=n,title='继续练习',activity='完成一个例子',
            reason='当前目标建议',source_ids=[])],capability_notes=[])
        output=chat_proposal('next_steps',learning_plan=plan);output['model_calls']=1
        current=self.read('/agent-conversations/'+conversation['conversation_id'])
        body=dict(base_conversation_version=current['conversation_version'],message='安排下一步',node_id=None,
            images=[],use_search=False,explanation_preference='举例',autonomous=True)
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}), \
             patch.object(self.app.state.agent,'reply',return_value=output):
            saved=self.write('/agent-conversations/'+conversation['conversation_id']+'/messages',body)
        self.assertEqual(saved.status_code,200,saved.text)
        before=self.read('/goals/'+g+'/learning-workspace')
        old_plan=before['agent_plan']
        self.assertIsNotNone(old_plan);self.assertFalse(before['agent_plan_stale'])
        self.assertNotIn(event['event_id'],old_plan['event_refs'])
        cookie=self.client.cookies
        revoked=create_app(replace(self.settings,human_review_users=()))
        self.addCleanup(revoked.state.db.close)
        with TestClient(revoked) as client:
            client.cookies.update(cookie)
            after_response=client.get('/api/v1/goals/'+g+'/learning-workspace')
        self.assertEqual(after_response.status_code,200,after_response.text)
        after=after_response.json()
        self.assertTrue(after['agent_plan_stale'])
        self.assertIn('正式检查的可信状态已经变化。',after['agent_plan_stale_reasons'])
        self.assertEqual(after['agent_plan']['event_refs'],old_plan['event_refs'])
        self.assertNotEqual(after['decision_basis_id'],before['decision_basis_id'])

    def test_source_goal_change_invalidates_mapping_and_expires_saved_plan(self):
        source_goal,source_node=self.released();target_goal,target_node=self.released()
        self.link(source_goal,source_node,target_goal,target_node)
        conversation=self.autonomous(target_goal)
        from test_agent_conversations import proposal as chat_proposal
        plan=dict(summary='按当前目标继续',steps=[dict(node_id=target_node,title='当前节点',activity='完成一个练习',
            reason='当前建议',source_ids=[])],capability_notes=[])
        output=chat_proposal('next_steps',learning_plan=plan);output['model_calls']=1
        current=self.read('/agent-conversations/'+conversation['conversation_id'])
        body=dict(base_conversation_version=current['conversation_version'],message='安排下一步',node_id=None,
            images=[],use_search=False,explanation_preference='举例',autonomous=True)
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}), \
             patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.write('/agent-conversations/'+conversation['conversation_id']+'/messages',body)
        self.assertEqual(response.status_code,200,response.text)
        before=self.read('/goals/'+target_goal+'/learning-workspace')
        self.assertFalse(before['agent_plan_stale'])
        with self.app.state.db.transaction() as s:
            s.get(Goal,source_goal).goal_version+=1
        after=self.read('/goals/'+target_goal+'/learning-workspace')
        self.assertTrue(after['agent_plan_stale'])
        self.assertIn('跨目标映射或来源目标状态已经变化。',after['agent_plan_stale_reasons'])
        self.assertNotEqual(before['decision_basis_id'],after['decision_basis_id'])

    def test_source_status_change_expires_saved_plan_and_rule_workspace_updates_locally(self):
        g,n=self.released();conversation=self.autonomous(g)
        with self.app.state.db.transaction() as s:
            version=s.get(GraphVersion,g+':1');graph=deepcopy(version.data)
            graph['sources']=[dict(source_id='basis-source',title='合成来源',url='https://example.invalid/source',
                verification_status='unverified',checked_at=None)]
            graph['nodes'][0]['evidence_refs']=['basis-source'];version.data=graph
        plan=dict(summary='按当前来源继续',steps=[dict(node_id=n,title='当前节点',activity='阅读来源',
            reason='地图引用的资料',source_ids=['basis-source'])],capability_notes=[])
        self.save_agent_learning_plan(conversation,plan)
        before=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertFalse(before['agent_plan_stale'])
        with self.app.state.db.transaction() as s:
            version=s.get(GraphVersion,g+':1');graph=deepcopy(version.data)
            graph['sources'][0]['verification_status']='unreachable'
            graph['sources'][0]['checked_at']=timestamp();version.data=graph
        after=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertTrue(after['agent_plan_stale'])
        self.assertIn('地图资料或资料状态已经变化。',after['agent_plan_stale_reasons'])
        self.assertEqual(after['resources'],[])

    def test_resource_ranking_is_used_and_unreachable_sources_are_excluded(self):
        g,n=self.released();self.autonomous(g)
        with self.app.state.db.transaction() as s:
            graph=s.get(GraphVersion,g+':1');d=deepcopy(graph.data)
            d['sources']=[dict(source_id=id,title='向量点积教程',url='https://example.org/'+id,
                verification_status=status,checked_at=timestamp() if status=='unreachable' else None)
                for id,status in [('available','unverified'),('blocked','unreachable')]]
            d['nodes'][0]['evidence_refs']=['available','blocked'];graph.data=d
        workspace=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual([r['resource']['resource_id'] for r in workspace['resources']],['available'])
        self.assertIn('ranking',workspace['resources'][0])

    def test_saved_node_resources_are_ranked_and_change_plan_basis(self):
        from skillsmap.models.entities import AgentConversation
        g,n=self.released();conversation=self.autonomous(g)
        source=dict(source_id='private-link',title='节点教程',url='https://example.org/node-guide',
                    verification_status='unverified',checked_at=None)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,conversation['conversation_id'])
            row.data={**row.data,'_resources':[dict(node_id=n,source=source,
                content_basis='link_metadata',read_at=None)]}
        plan=dict(summary='按节点资料继续',steps=[dict(node_id=n,title='当前节点',activity='练习',
            reason='当前范围',source_ids=[])],capability_notes=[])
        self.save_agent_learning_plan(conversation,plan)
        before=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertFalse(before['agent_plan_stale'])
        self.assertIn('learner_state',before)
        self.assertEqual(before['resources'][0]['resource']['resource_id'],'private-link')
        self.assertEqual(before['resources'][0]['node_id'],n)
        self.assertEqual(len(before['node_resources']),1)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,conversation['conversation_id']);data=deepcopy(row.data)
            data['_resources'][0]['source'].update(verification_status='unreachable',checked_at=timestamp())
            row.data=data
        after=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual(after['resources'],[])
        self.assertTrue(after['agent_plan_stale'])
        self.assertIn('地图资料或资料状态已经变化。',after['agent_plan_stale_reasons'])
        self.assertEqual(after['agent_plan'],before['agent_plan'])

    def test_rule_practice_updates_basis_and_advice_without_writing_mastery(self):
        g,n=self.released();conversation=self.autonomous(g)
        plan=dict(summary='先做练习',steps=[dict(node_id=n,title='当前节点',activity='练习',
            reason='当前范围',source_ids=[])],capability_notes=[])
        self.save_agent_learning_plan(conversation,plan)
        before=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        response=self.write('/rule-practices',dict(template_id='check-math-vector-dot',goal_id=g,node_id=n))
        self.assertEqual(response.status_code,201,response.text)
        practice=response.json();response=self.write('/rule-practices/'+practice['practice_id']+'/answers',
            dict(answer='11',help_used='none_reported'))
        self.assertEqual(response.status_code,200,response.text)
        after=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertNotEqual(after['decision_basis_id'],before['decision_basis_id'])
        self.assertTrue(after['agent_plan_stale'])
        self.assertEqual(after['event_count'],0)
        self.assertEqual(after['ledger']['current_graph_targets'][0]['evidence_status'],'unknown')
        self.assertTrue(any(practice['practice_id'] in a.get('feedback_refs',[]) for a in after['plan']['actions']))

    def test_unaligned_scope_correction_retires_previously_mapped_self_report(self):
        g,n=self.released()
        with self.app.state.db.transaction() as s:
            scope=deepcopy(s.get(GraphVersion,g+':1').data['nodes'][0]['scope'])
        original=self.write('/learner-events',dict(goal_id=g,node_id=n,scope=scope,
            note='之前的完整自述',occurred_at=timestamp(),supersedes_event_id=None))
        self.assertEqual(original.status_code,201,original.text)
        before=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual(before['ledger']['current_graph_targets'][0]['evidence_status'],'self_reported')
        correction=self.write('/learner-events',dict(goal_id=g,node_id=None,
            scope=dict(capability_id=None,coverage=['撤回原先说明'],depth='unspecified',context='不对应原先节点的情境'),
            note='撤回之前的范围说明',occurred_at=timestamp(),supersedes_event_id=original.json()['event_id']))
        self.assertEqual(correction.status_code,201,correction.text)
        after=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual(after['event_count'],2)
        self.assertEqual(after['ledger']['current_graph_targets'][0]['evidence_status'],'unknown')
        self.assertNotEqual(before['decision_basis_id'],after['decision_basis_id'])

    def test_unsupported_node_does_not_create_a_model_generated_check(self):
        g,n=self.released()
        with self.app.state.db.transaction() as s:
            graph=s.get(GraphVersion,g+':1');d=deepcopy(graph.data)
            d['nodes'][0]['scope']['capability_id']='unsupported-custom-domain';graph.data=d
            release=s.scalar(select(Patch).where(Patch.goal_id==g,Patch.status=='accepted'))
            release.data={**release.data,'operations':[{'op':'add_node','value':d['nodes'][0]}]}
        self.assertEqual(self.next(g,n)['status'],'unsupported')
        self.assertEqual(self.read('/checks'),[])

    def test_autonomous_context_excludes_other_goal_events(self):
        g,n=self.released();other,_=self.released();self.autonomous(g)
        with self.app.state.db.transaction() as s:
            owner=s.get(Goal,g).owner_id
            scope=deepcopy(s.get(GraphVersion,other+':1').data['nodes'][0]['scope'])
            value=dict(event_id='other-goal-event',goal_id=other,node_id=None,scope=scope,kind='self_report',
                note='other private progress',occurred_at=timestamp(),recorded_at=timestamp(),supersedes_event_id=None,assessment=None)
            s.add(LearnerEvent(id=value['event_id'],owner_id=owner,goal_id=other,data=value,recorded_at=value['recorded_at']))
        workspace=self.read('/goals/'+g+'/learning-workspace?node_id='+n)
        self.assertEqual(workspace['event_count'],0)
        self.assertNotIn('other private progress',str(workspace))

    def test_decision_basis_matches_workspace_and_advice_but_isolated_per_goal(self):
        first,first_node=self.released();second,_=self.released();self.autonomous(first)
        workspace=self.read('/goals/'+first+'/learning-workspace?node_id='+first_node)
        advice=self.read('/goals/'+first+'/learning-advice')
        other_goal=self.read('/goals/'+second+'/learning-workspace')
        self.assertEqual(workspace['decision_basis_id'],advice['decision_basis_id'])
        self.assertNotEqual(workspace['decision_basis_id'],other_goal['decision_basis_id'])

    def test_main_agent_reads_b_plan_and_formal_suggestion_without_executing_check(self):
        g,n=self.released()
        settings=replace(self.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic-only',deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name)/'bridge-budget.sqlite'),
            ai_lock_path=str(Path(self.temp.name)/'bridge.lock'))
        app=create_app(settings);self.addCleanup(app.state.db.close)
        plan={'answer':'可以使用范围检查开始作答。','action':{'kind':'answer','instruction':'',
            'target_graph_version':None}}
        responses=['{"tool":"learning_context"}','{"tool":"evidence_next_step"}',
                   json.dumps(plan,ensure_ascii=False),json.dumps(plan,ensure_ascii=False)]
        with TestClient(app) as client,patch.object(AIRuntime,'chat',side_effect=[(text,None) for text in responses]) as chat:
            client.cookies.update(self.client.cookies)
            c=self.write('/agent-conversations',{'goal_id':g},client=client).json()
            r=self.write('/agent-conversations/'+c['conversation_id']+'/messages',dict(
                base_conversation_version=c['conversation_version'],message='我想核验当前技能',node_id=n,
                images=[],use_search=False,explanation_preference='举例',autonomous=True),client=client)
            self.assertEqual(r.status_code,200,r.text)
            tool_messages=[m['content'] for call in chat.call_args_list for m in call.args[0]
                if m['role']=='user']
            text='\n'.join(tool_messages)
            self.assertIn('capability_targets',text)
            self.assertIn('planning-transparent-one-step',text)
            self.assertIn('proposal_ready',text)
            self.assertEqual(client.get('/api/v1/checks').json(),[])
            self.assertEqual(client.get('/api/v1/learner-events').json()['items'],[])

    def test_working_seed_reports_review_required_even_without_a_capability_identity(self):
        from skillsmap.services.agent_workspace import seed_working_map
        g,n=self.released()
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,g);goal.graph_version=0
            _,n=seed_working_map(s,goal.owner_id,goal,'synthetic-run')
        value=self.next(g,n)
        self.assertEqual(value['status'],'needs_review');self.assertIn('AI工作草稿',value['message'])
        self.assertIsNone(value['proposal_token'])
        self.assertEqual(self.execute(g,n,{**value,'proposal_token':'a'*64}).status_code,409)

    def test_ai_plan_cannot_skip_b_required_foundation_but_can_start_with_it(self):
        from skillsmap.services.agent_workspace import save_plan
        from skillsmap.core.errors import ApiFailure
        g,n=self.released()
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,g);version=s.get(GraphVersion,g+':1');graph=deepcopy(version.data)
            foundation={**deepcopy(graph['nodes'][0]),'node_id':'foundation','kind':'foundation',
                'title':'基础向量','scope':dict(capability_id='math-foundation',coverage=['vectors'],depth='basic',context='数学基础')}
            graph['nodes'].append(foundation)
            graph['edges']=[dict(edge_id='required',source_id='foundation',target_id=n,relation='prerequisite',
                requirement='required',prerequisite_group={'group_id':'group','rule':'all'},evidence_refs=[])]
            version.data=graph
            value=dict(summary='合成安排',capability_notes=[],steps=[dict(node_id=n,title='直接进阶',
                activity='学习点积',reason='合成案例',source_ids=[])])
            with self.assertRaises(ApiFailure):save_plan(s,goal.owner_id,goal,{'working_patch_id':None},value,[],settings=self.settings)
            value['steps'][0]['node_id']='foundation'
            saved=save_plan(s,goal.owner_id,goal,{'working_patch_id':None},value,[],settings=self.settings)
            self.assertEqual(saved['steps'][0]['node_id'],'foundation')
