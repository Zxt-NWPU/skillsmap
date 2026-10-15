"""P1: owned read-only projections, real binding and explicit trust boundaries."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from skillsmap.models.entities import Goal,GraphVersion,AgentConversation,LearnerEvent
from skillsmap.services.agent_workspace import working_graph
import test_practice_content as fixtures
from test_agent_conversations import proposal


class LearningInsightTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ContentContinuityTests('runTest');self.f.setUp();self.addCleanup(self.f.tearDown)
        self.client=self.f.client

    def blind(self,g):return self.client.get('/api/v1/goals/'+g['goal_id']+'/blind-spots')
    def bridges(self,g,source=None,cursor=None):return self.client.get('/api/v1/goals/'+g['goal_id']+'/knowledge-bridges',
        params={**({'source_goal_id':source['goal_id']} if source else {}),**({'cursor':cursor} if cursor else {})})

    def formal(self,g):
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);graph,_=working_graph(s,goal.owner_id,goal)
            graph=deepcopy(graph);graph.pop('working_patch_id',None);graph['graph_version']=1
            s.add(GraphVersion(id=g['goal_id']+':1',goal_id=goal.id,version=1,data=graph,created_at='2026-10-15T00:00:00Z'));goal.graph_version=1
        return graph

    def test_unknowns_no_fake_mastery_and_both_reads_do_not_invoke_model_or_write(self):
        g,c,_=self.f.map();before=self.f.get(c)
        with patch.object(self.f.app.state.agent,'reply') as model:
            blind=self.blind(g);bridge=self.bridges(g)
        self.assertEqual(blind.status_code,200,blind.text);self.assertEqual(bridge.status_code,200,bridge.text)
        model.assert_not_called();self.assertEqual(self.f.get(c),before)
        self.assertTrue(all(n['status']=='unknown' for n in blind.json()['nodes']))
        self.assertEqual(blind.json()['counts']['verified'],0)
        self.assertEqual(bridge.json()['bridges'],[]);self.assertEqual(bridge.json()['goals'],[])

    def test_feedback_weakness_and_required_change_then_revert_stays_expired(self):
        g,c,node,_=self.f.reviewed_workspace()
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=deepcopy(row.data)
            for m in data['messages']:
                for a in m['actions']:
                    r=a.get('data',{}).get('practice')
                    if r and r['stage']=='feedback':r['outcome']='needs_work';r['feedback']='还需要区分索引和长度。'
            row.data=data
        value=self.blind(g).json();n=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(n['status'],'needs_work');self.assertEqual(n['next_action'],'repair');self.assertTrue(n['record_ids'])
        self.assertTrue(any(n['downstream_count'] for n in value['nodes']))
        before=next(n for n in self.f.graph(g)['nodes'] if n['node_id']==node)
        self.f.edit(g,[dict(op='update_node',node_id=node,description='新的含义')])
        self.assertEqual(next(n for n in self.blind(g).json()['nodes'] if n['node_id']==node)['status'],'needs_recheck')
        self.f.edit(g,[dict(op='update_node',node_id=node,description=before['description'])])
        self.assertEqual(next(n for n in self.blind(g).json()['nodes'] if n['node_id']==node)['status'],'needs_recheck')

    def test_bridge_candidates_keep_two_real_scopes_and_never_create_transfer(self):
        target,_,_=self.f.map();source,_,_=self.f.map();response=self.bridges(target,source)
        self.assertEqual(response.status_code,200,response.text);value=response.json();self.assertTrue(value['bridges'])
        b=value['bridges'][0];self.assertEqual(b['source']['goal_id'],source['goal_id'])
        self.assertEqual(b['target']['goal_id'],target['goal_id']);self.assertTrue(b['shared_topics'])
        self.assertEqual(b['status'],'candidate');self.assertIsNone(b['transfer_id'])
        self.assertNotEqual(b['source_status'],'verified')
        self.assertEqual(self.client.get('/api/v1/capability-transfers').json(),[])

    def test_current_failed_check_is_not_presented_as_positive_practice(self):
        g,_,_=self.f.map();graph=self.formal(g);node=graph['nodes'][0];at='2026-10-15T00:00:00Z'
        value=dict(event_id='failed-check',goal_id=g['goal_id'],node_id=node['node_id'],scope=deepcopy(node['scope']),kind='assessment',
            note='合成检查记录',occurred_at=at,recorded_at=at,supersedes_event_id=None,
            assessment=dict(check_id='check',rubric_version='mock-v1',result='failed',grading_mode='mock',independence='unknown',coverage=node['scope']['coverage']))
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);s.add(LearnerEvent(id=value['event_id'],owner_id=goal.owner_id,goal_id=goal.id,data=value,recorded_at=at))
        response=self.blind(g);self.assertEqual(response.status_code,200,response.text)
        n=next(n for n in response.json()['nodes'] if n['node_id']==node['node_id'])
        self.assertEqual(n['status'],'needs_work');self.assertNotEqual(n['status'],'verified')

    def test_same_title_without_shared_scope_is_not_a_bridge(self):
        target,_,_=self.f.map();source,_,_=self.f.map();graph=self.formal(source)
        with self.f.app.state.db.transaction() as s:
            row=s.get(GraphVersion,source['goal_id']+':1');data=deepcopy(row.data)
            for i,n in enumerate(data['nodes']):n['scope']={**n['scope'],'capability_id':None,'coverage':['完全不相干范围'+str(i)]}
            row.data=data
        response=self.bridges(target,source);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['bridges'],[])

    def test_snapshot_paging_and_foreign_source_rejected(self):
        target,_,_=self.f.map();source,_,_=self.f.map();graph=self.formal(source)
        with self.f.app.state.db.transaction() as s:
            row=s.get(GraphVersion,source['goal_id']+':1');data=deepcopy(row.data)
            for i in range(25):data['nodes'].append({**deepcopy(graph['nodes'][0]),'node_id':f'extra-{i}'})
            row.data=data
        first=self.bridges(target,source);self.assertEqual(first.status_code,200,first.text);value=first.json()
        self.assertEqual(len(value['bridges']),20);self.assertTrue(value['next_cursor'])
        second=self.bridges(target,source,value['next_cursor']);self.assertEqual(second.status_code,200,second.text)
        self.assertFalse({b['bridge_id'] for b in value['bridges']}&{b['bridge_id'] for b in second.json()['bridges']})
        self.f.edit(source,[dict(op='update_node',node_id=graph['nodes'][0]['node_id'],description='来源已改动')])
        self.assertEqual(self.bridges(target,source,value['next_cursor']).status_code,409)
        self.f.login(self.client);self.assertEqual(self.bridges(target,source).status_code,404)

    def test_mapping_revocation_is_reflected_without_copying_mastery(self):
        target,_,_=self.f.map();source,_,_=self.f.map();self.formal(target);self.formal(source)
        value=self.bridges(target,source).json();b=next(b for b in value['bridges'] if b['relation']=='same_scope')
        payload={f'{prefix}_{key}':endpoint[key] for prefix,endpoint in [('source',b['source']),('target',b['target'])] for key in ('goal_id','node_id','goal_version','graph_version')}
        response=self.f.write('/capability-transfers',payload)
        self.assertEqual(response.status_code,201,response.text);id=response.json()['transfer_id']
        value=self.bridges(target,source).json();mapped=next(x for x in value['bridges'] if x['bridge_id']==b['bridge_id'])
        self.assertEqual(mapped['status'],'connected');self.assertNotEqual(mapped['source_status'],'verified')
        response=self.f.write('/capability-transfers/'+id+'/revoke',{})
        self.assertEqual(response.status_code,200,response.text)
        value=self.bridges(target,source).json();self.assertEqual(next(x for x in value['bridges'] if x['bridge_id']==b['bridge_id'])['status'],'revoked')

    def test_agent_bridge_context_revalidated_before_model_and_commit(self):
        target,c,_=self.f.map();source,_,_=self.f.map();value=self.bridges(target,source).json();b=value['bridges'][0]
        binding=dict(source_goal_id=source['goal_id'],bridge_id=b['bridge_id'],snapshot_id=value['snapshot_id'])
        with patch.object(self.f.app.state.agent,'reply',return_value=proposal()) as model:
            response=self.f.send(c,'看看如何衔接',autonomous=True,bridge_context=binding)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(model.call_args.args[0]['knowledge_bridge']['source']['node_id'],b['source']['node_id'])
        c=self.f.get(c)
        self.f.edit(source,[dict(op='update_node',node_id=b['source']['node_id'],description='来源改动')])
        with patch.object(self.f.app.state.agent,'reply') as model:
            response=self.f.send(c,'继续比较',autonomous=True,bridge_context=binding)
        self.assertEqual(response.status_code,409,response.text);model.assert_not_called()

    def test_source_change_during_agent_turn_rolls_back_assistant_and_effects(self):
        target,c,_=self.f.map();source,_,_=self.f.map();value=self.bridges(target,source).json();b=value['bridges'][0]
        binding=dict(source_goal_id=source['goal_id'],bridge_id=b['bridge_id'],snapshot_id=value['snapshot_id'])
        def change(snapshot,context=None,**kwargs):
            self.f.edit(source,[dict(op='update_node',node_id=b['source']['node_id'],description='推理中来源变化')])
            return proposal()
        with patch.object(self.f.app.state.agent,'reply',side_effect=change):
            response=self.f.send(c,'比较它们',autonomous=True,bridge_context=binding)
        self.assertEqual(response.status_code,409,response.text)
        current=self.f.get(c)
        self.assertEqual(sum(m['role']=='assistant' for m in current['messages']),sum(m['role']=='assistant' for m in c['messages']))


if __name__=='__main__':unittest.main()
