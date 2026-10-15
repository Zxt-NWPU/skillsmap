"""Full-history owned evidence projection, synthetic records and no external AI."""
from copy import deepcopy
import json
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch
import test_practice_content as fixtures
from skillsmap.models.entities import AgentConversation, Goal, GraphVersion, LearnerEvent
from skillsmap.services.agent_workspace import working_graph
from skillsmap.services.practice_evidence import EvidenceScope
from skillsmap.core.contracts import validate
from test_agent_conversations import proposal


class LearningFootprintTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ContentContinuityTests('runTest');self.f.setUp();self.addCleanup(self.f.tearDown)
        self.client=self.f.client

    def read(self,g,node=None,cursor=None):
        return self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-footprints',
            params={**({'node_id':node} if node else {}),**({'cursor':cursor} if cursor else {})})

    def test_actual_feedback_readonly_and_does_not_grant_mastery(self):
        g,c,node,_=self.f.reviewed_workspace();before=self.f.get(c)
        with patch.object(self.f.app.state.agent,'reply') as model:
            response=self.read(g,node)
        self.assertEqual(response.status_code,200,response.text);model.assert_not_called()
        result=response.json();validate(result,'LearningFootprintMap')
        summary=next(n for n in result['nodes'] if n['node_id']==node)
        self.assertEqual(summary['active_count'],1);self.assertEqual(summary['counts']['exercise'],1)
        self.assertNotEqual(summary['status'],'verified')
        record=result['records'][0];self.assertEqual(record['status'],'current')
        self.assertEqual(record['practice']['independence'],'unknown')
        self.assertEqual(record['conversation_id'],c['conversation_id'])
        self.assertEqual(self.f.get(c),before);self.assertNotIn('content_proof',str(result))
        summary_only=self.read(g).json();self.assertEqual(summary_only['records'],[])
        self.assertEqual(summary_only['snapshot_id'],result['snapshot_id'])

    def test_related_change_and_revert_keep_stale_record_but_optional_growth_does_not(self):
        g,c,node,_=self.f.reviewed_workspace()
        original=next(n for n in self.f.graph(g)['nodes'] if n['node_id']==node)
        self.f.edit(g,[dict(op='add_node',title='额外内容',description='无关可选分支',kind='topic')])
        self.assertEqual(self.read(g,node).json()['records'][0]['status'],'current')
        self.f.edit(g,[dict(op='update_node',node_id=node,description='不同语义的学习内容')])
        value=self.read(g,node).json();self.assertEqual(value['records'][0]['status'],'needs_recheck')
        summary=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(summary['stale_count'],1);self.assertEqual(summary['active_count'],0)
        self.f.edit(g,[dict(op='update_node',node_id=node,description=original['description'])])
        self.assertEqual(self.read(g,node).json()['records'][0]['status'],'needs_recheck')

    def history(self,count=45):
        g,c,node,_=self.f.reviewed_workspace()
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=deepcopy(row.data)
            question=next((m,a) for m in data['messages'] for a in m['actions'] if a.get('data',{}).get('practice',{}).get('stage')=='question')
            feedback=next((m,a) for m in data['messages'] for a in m['actions'] if a.get('data',{}).get('practice',{}).get('stage')=='feedback')
            goal=s.get(Goal,g['goal_id']);graph,patch_id=working_graph(s,goal.owner_id,goal);scope=EvidenceScope(goal,graph,patch_id)
            for i in range(count):
                q=deepcopy(question[1]['data']['practice']);q.update(record_id=f'question-{i:03}',question_id=f'question-{i:03}')
                q.pop('validity',None)
                for kind,source in [('question',question),('feedback',feedback)]:
                    m,a=deepcopy(source);record=deepcopy(q) if kind=='question' else a['data']['practice']
                    record.update(question_id=q['question_id'],record_id=f'{kind}-{i:03}')
                    record.pop('validity',None)
                    m['message_id']=f'm-{kind}-{i:03}';a['action_id']=f'a-{kind}-{i:03}'
                    basis=deepcopy(a['data']['_practice_basis']);basis.pop('content_proof',None)
                    basis['content_proof']=scope.issue(node,q,basis)
                    a['data']={**a['data'],'practice':record,'_practice_basis':basis}
                    m['actions']=[a];data['messages'].append(m)
            row.data=data
        return g,c,node

    def test_full_history_not_limited_to_recent_40_and_cursor_bound_to_snapshot(self):
        g,c,node=self.history();response=self.read(g,node)
        self.assertEqual(response.status_code,200,response.text);value=response.json()
        summary=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(summary['total_count'],46);self.assertEqual(summary['active_count'],46)
        records=list(value['records']);cursor=value['next_cursor'];self.assertTrue(cursor)
        while cursor:
            value=self.read(g,node,cursor).json();records.extend(value['records']);cursor=value['next_cursor']
        self.assertEqual(len(records),46);self.assertEqual(len({r['record_id'] for r in records}),46)
        self.assertIn('feedback-000',{r['reference_id'] for r in records})
        self.assertTrue(all(r['status']=='current' for r in records))
        first=self.read(g,node).json()
        self.f.edit(g,[dict(op='update_node',node_id=node,description='改变节点语义')])
        stale=self.read(g,node,first['next_cursor']);self.assertEqual(stale.status_code,409,stale.text)

    def test_repeated_feedback_counts_latest_once_and_preserves_older_record(self):
        g,c,node,_=self.f.reviewed_workspace()
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=deepcopy(row.data)
            message,action=next((m,a) for m in data['messages'] for a in m['actions'] if a.get('data',{}).get('practice',{}).get('stage')=='feedback')
            m,a=deepcopy(message),deepcopy(action);r=a['data']['practice']
            at=datetime.fromisoformat(r['created_at'].replace('Z','+00:00'))+timedelta(seconds=1)
            r.update(record_id='newer-feedback',created_at=at.isoformat().replace('+00:00','Z'),outcome='needs_work')
            a['action_id']='newer-action';m['message_id']='newer-message';m['actions']=[a];data['messages'].append(m);row.data=data
        value=self.read(g,node).json();summary=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(summary['active_count'],1);self.assertEqual(summary['replaced_count'],1)
        self.assertEqual(summary['counts']['exercise'],1);self.assertEqual(summary['status'],'needs_work')
        self.assertEqual([r['status'] for r in value['records']],['current','replaced'])

    def test_same_version_record_change_invalidates_cursor_and_foreign_proof_is_stale(self):
        g,c,node=self.history();first=self.read(g,node).json()
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=deepcopy(row.data)
            action=next(a for m in data['messages'] for a in m['actions'] if a.get('data',{}).get('practice',{}).get('stage')=='feedback')
            action['data']['practice']['feedback']='重新解释的反馈，记录数量和图版本均不变'
            row.data=data
        response=self.read(g,node,first['next_cursor']);self.assertEqual(response.status_code,409,response.text)
        self.assertNotEqual(self.read(g).json()['snapshot_id'],first['snapshot_id'])
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=deepcopy(row.data)
            for message in data['messages']:
                for action in message['actions']:
                    proof=action.get('data',{}).get('_practice_basis',{}).get('content_proof')
                    if proof:proof['owner_id']='another-owner'
            row.data=data
        value=self.read(g,node).json();summary=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(summary['active_count'],0);self.assertEqual(summary['stale_count'],46)

    def test_goal_wide_memories_are_not_invented_as_node_records(self):
        g,c,_=self.f.map();node=self.f.graph(g)['nodes'][0]['node_id']
        response=self.f.act(c,'learning_report','我已经练过列表',record_learning=True)
        self.assertEqual(response.status_code,200,response.text)
        value=self.read(g,node).json();self.assertEqual(value['records'],[])
        self.assertTrue(all(n['status']=='unknown' for n in value['nodes']))

    def test_contract_max_unicode_node_identity_has_bounded_working_cursor(self):
        g,_,_=self.f.map();long_id='知'*160
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);graph,_=working_graph(s,goal.owner_id,goal)
            graph=deepcopy(graph);graph.pop('working_patch_id',None);graph['graph_version']=1
            old=graph['nodes'][0]['node_id'];graph['nodes'][0]['node_id']=long_id
            for edge in graph['edges']:
                for field in ('source_id','target_id'):
                    if edge[field]==old:edge[field]=long_id
            s.add(GraphVersion(id=g['goal_id']+':1',goal_id=goal.id,version=1,data=graph,created_at='2026-10-15T00:00:00Z'))
            goal.graph_version=1
            for i in range(21):
                event=dict(event_id=f'unicode-{i}',goal_id=goal.id,node_id=long_id,scope=graph['nodes'][0]['scope'],
                    kind='self_report',note='合成历史自述',occurred_at='2026-10-15T00:00:00Z',
                    recorded_at='2026-10-15T00:00:00Z',supersedes_event_id=None,assessment=None)
                s.add(LearnerEvent(id=event['event_id'],owner_id=goal.owner_id,goal_id=goal.id,
                    recorded_at=event['recorded_at'],data=event))
        first=self.read(g,long_id);self.assertEqual(first.status_code,200,first.text)
        cursor=first.json()['next_cursor'];self.assertTrue(cursor);self.assertLess(len(cursor),1024)
        second=self.read(g,long_id,cursor);self.assertEqual(second.status_code,200,second.text)
        self.assertEqual(len(second.json()['records']),1)

    def test_wrong_node_owner_malformed_cursor_and_unbound_legacy_are_not_evidence(self):
        g,c,node,_=self.f.reviewed_workspace()
        self.assertEqual(self.read(g,'not-a-node').status_code,404)
        self.assertEqual(self.read(g,node,'invalid!').status_code,422)
        self.assertEqual(self.read(g,cursor='anything').status_code,422)
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=deepcopy(row.data)
            for m in data['messages']:
                if any(a.get('data',{}).get('practice') for a in m['actions']):m['node_id']=None
            row.data=data
        value=self.read(g,node).json();self.assertEqual(value['records'],[])
        self.assertEqual(next(n for n in value['nodes'] if n['node_id']==node)['status'],'unknown')
        self.f.login(self.client)
        self.assertEqual(self.read(g,node).status_code,404)

    def test_project_keeps_actual_task_code_and_assisted_state_without_mastery(self):
        g,c,_=self.f.map();node=self.f.graph(g)['nodes'][0]['node_id']
        output=proposal('practice',practice=dict(stage='question',question='## 名单作品\n提交合并代码。',coverage=['列表'],
            items=[dict(item_id='code',kind='text',prompt='代码',coverage=['列表'])]))
        response,_=self.f.request(c,node,dict(stage='question',question_id=None,help_used=False,activity='project'),output)
        self.assertEqual(response.status_code,200,response.text);c=response.json();q=c['messages'][-1]['actions'][0]['data']['practice']
        raw='  result = a + b\n  print("你好", result)  '
        responses=[dict(item_id='code',answer=raw)];message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        response,_=self.f.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=True,activity='project',responses=responses),
            self.f.feedback(q,message,True),message)
        self.assertEqual(response.status_code,200,response.text)
        value=self.read(g,node).json();record=value['records'][0]
        self.assertEqual(record['kind'],'project');self.assertEqual(record['practice']['answer'],message)
        self.assertEqual(record['practice']['responses'][0]['answer'],raw)
        self.assertEqual(record['practice']['independence'],'assisted')
        self.assertEqual(record['practice']['question'],q['question'])
        summary=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(summary['status'],'project');self.assertEqual(summary['counts']['project'],1)

    def test_self_report_and_correction_preserve_quote_and_do_not_double_count(self):
        g,c,_=self.f.map();node=self.f.graph(g)['nodes'][0]['node_id']
        # Node self-reports bind to a persisted graph identity. A goal-wide
        # conversational memory must not silently become this node's evidence.
        with self.f.app.state.db.transaction() as s:
            stored=s.get(Goal,g['goal_id']);graph,_=working_graph(s,stored.owner_id,stored)
            graph=deepcopy(graph);graph.pop('working_patch_id',None);graph['graph_version']=1
            s.add(GraphVersion(id=g['goal_id']+':1',goal_id=g['goal_id'],version=1,data=graph,created_at='2026-10-15T00:00:00Z'))
            stored.graph_version=1
        scope=next(n['scope'] for n in self.f.graph(g)['nodes'] if n['node_id']==node)
        body=dict(goal_id=g['goal_id'],node_id=node,scope=scope,note='我练过列表',occurred_at='2026-10-15T00:00:00Z',supersedes_event_id=None)
        response=self.f.write('/learner-events',body)
        self.assertEqual(response.status_code,201,response.text)
        first=self.read(g,node).json();self.assertEqual(len(first['records']),1)
        self.assertEqual(first['records'][0]['event']['note'],'我练过列表')
        event=first['records'][0]['reference_id']
        response=self.f.write('/learner-events',{**body,'note':'更正一下，其实只是看过示例','supersedes_event_id':event})
        self.assertEqual(response.status_code,201,response.text)
        value=self.read(g,node).json();summary=next(n for n in value['nodes'] if n['node_id']==node)
        self.assertEqual(summary['counts']['self_report'],1);self.assertEqual(summary['replaced_count'],1)
        self.assertEqual({r['status'] for r in value['records']},{'current','replaced'})
        self.assertNotEqual(summary['status'],'verified')
        partial=self.f.write('/learner-events',{**body,'scope':{**body['scope'],'depth':'application' if scope['depth']!='application' else 'basic'},
            'note':'只做过一部分','supersedes_event_id':None})
        self.assertEqual(partial.status_code,201,partial.text)
        value=self.read(g,node).json()
        self.assertIn('partial',{r['status'] for r in value['records']})
