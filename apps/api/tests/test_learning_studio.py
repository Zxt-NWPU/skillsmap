"""P0: real owned HTTP/state, synthetic model, no network or daily-user data."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from sqlalchemy import select
import test_practice_content as fixtures
from test_agent_conversations import proposal
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import Goal, LearningSprint
from skillsmap.services.learning_studio import agent_context
from skillsmap.services.route_sandbox import route


def node(id,kind='topic'):
    return dict(node_id=id,title=id,kind=kind)


def edge(a,b,relation='prerequisite',requirement='required',group=None):
    return dict(source_id=a,target_id=b,relation=relation,requirement=requirement,prerequisite_group=group)


class RouteSandboxTests(unittest.TestCase):
    def test_required_closure_optional_future_and_time_shortage(self):
        graph=dict(nodes=[node('goal','goal'),node('basic','foundation'),node('lesson'),node('extra','application')],
            edges=[edge('goal','lesson','composition'),edge('basic','lesson'),edge('lesson','extra','application')])
        result=route(graph,set(),dict(daily_minutes=20,days=1,focus_minutes=20))
        steps=result['steps'];self.assertEqual([x['node_id'] for x in steps],['basic','lesson','extra'])
        self.assertEqual([x['role'] for x in steps],['scheduled','deferred','deferred'])
        self.assertEqual(result['deferred_required_count'],1)
        self.assertFalse(steps[-1]['required']);self.assertEqual(steps[1]['prerequisites'],['basic'])

    def test_any_alternative_and_verified_branch_do_not_require_both(self):
        graph=dict(nodes=[node('goal','goal'),node('a'),node('b')],edges=[
            edge('a','goal',group=dict(group_id='g',rule='any')),
            edge('b','goal',group=dict(group_id='g',rule='any'))])
        result=route(graph,{'b'},dict(daily_minutes=5,days=1,focus_minutes=20))
        steps={x['node_id']:x for x in result['steps']}
        self.assertEqual(steps['b']['role'],'reuse');self.assertFalse(steps['a']['required'])
        self.assertEqual(steps['goal']['prerequisites'],['b']);self.assertEqual(steps['goal']['role'],'scheduled')
        self.assertEqual(result['allocated_minutes'],5)

    def test_cycle_dangling_and_long_chain_stay_bounded(self):
        c=dict(daily_minutes=30,days=14,focus_minutes=20)
        graph=dict(nodes=[node('goal','goal'),node('a')],edges=[edge('a','goal'),edge('goal','a')])
        self.assertTrue(all(x['role']=='blocked' for x in route(graph,set(),c)['steps']))
        graph['edges']=[edge('missing','goal')]
        self.assertEqual(next(x for x in route(graph,set(),c)['steps'] if x['node_id']=='goal')['role'],'blocked')
        graph=dict(nodes=[node(str(i),'goal' if i==999 else 'topic') for i in range(1000)],
            edges=[edge(str(i),str(i+1)) for i in range(999)])
        result=route(graph,set(),c)
        self.assertEqual(len(result['steps']),1000);self.assertEqual(result['steps'][0]['node_id'],'0')
        self.assertEqual(result['blocked_count'],0);self.assertEqual(result['deferred_required_count'],986)


class LearningStudioTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ContentContinuityTests('runTest');self.f.setUp();self.addCleanup(self.f.tearDown)
        self.client=self.f.client

    def read(self,g):return self.client.get('/api/v1/goals/'+g['goal_id']+'/learning-studio')
    def save(self,g,value,operation='configure',constraints=None):
        return self.f.write('/goals/'+g['goal_id']+'/learning-sprint',dict(snapshot_id=value['snapshot_id'],
            operation=operation,**(dict(constraints=constraints or dict(daily_minutes=20,days=1,focus_minutes=20)) if operation=='configure' else {})))

    def test_read_preview_no_model_no_write_and_preserves_required(self):
        g,c,_=self.f.map();before=self.f.get(c)
        with patch.object(self.f.app.state.agent,'reply') as model:
            value=self.read(g).json();validate(value,'LearningStudio')
            preview=self.f.write('/goals/'+g['goal_id']+'/route-sandbox',dict(snapshot_id=value['snapshot_id'],
                constraints=dict(daily_minutes=5,days=1,focus_minutes=20)))
        self.assertEqual(preview.status_code,200,preview.text);model.assert_not_called()
        self.assertIsNone(self.read(g).json()['sprint']);self.assertEqual(self.f.get(c),before)
        self.assertEqual(value['snapshot_id'],self.read(g).json()['snapshot_id'])
        self.assertGreater(preview.json()['route']['deferred_required_count'],0)
        self.assertEqual({x['node_id'] for x in value['route']['steps']},{x['node_id'] for x in preview.json()['route']['steps']})

    def test_persistence_pause_resume_and_agent_context(self):
        g,c,_=self.f.map();value=self.read(g).json();saved=self.save(g,value)
        self.assertEqual(saved.status_code,200,saved.text);value=saved.json();validate(value,'LearningStudio')
        self.assertEqual(value['sprint']['status'],'active')
        self.assertEqual(self.read(g).json(),value)
        with self.f.app.state.db.read() as s:
            goal=s.get(Goal,g['goal_id']);context=agent_context(s,goal.owner_id,goal.id,self.f.app.state.settings)
        self.assertEqual(context['constraints']['daily_minutes'],20)
        stale=self.save(g,{**value,'snapshot_id':'f'*64});self.assertEqual(stale.status_code,409)
        paused=self.save(g,value,'pause');self.assertEqual(paused.status_code,200,paused.text)
        self.assertEqual(paused.json()['sprint']['status'],'paused')
        with self.f.app.state.db.read() as s:self.assertIsNone(agent_context(s,goal.owner_id,goal.id,self.f.app.state.settings))
        resumed=self.save(g,paused.json(),'resume');self.assertEqual(resumed.status_code,200,resumed.text)
        self.assertEqual(resumed.json()['sprint']['started_at'],value['sprint']['started_at'])
        self.assertEqual(resumed.json()['sprint']['version'],3)

    def test_same_version_feedback_or_map_changes_reject_old_snapshot(self):
        g,c,node,_=self.f.reviewed_workspace();value=self.read(g).json()
        self.f.edit(g,[dict(op='update_node',node_id=node,description='改变内容')])
        response=self.save(g,value);self.assertEqual(response.status_code,409,response.text)
        self.assertIsNone(self.read(g).json()['sprint'])

    def test_foreign_owner_and_validation(self):
        g,_,_=self.f.map();value=self.read(g).json()
        bad=self.save(g,value,constraints=dict(daily_minutes=0,days=14,focus_minutes=20))
        self.assertEqual(bad.status_code,422,bad.text)
        self.f.login(self.client)
        self.assertEqual(self.read(g).status_code,404)
        self.assertEqual(self.save(g,value).status_code,404)

    def test_real_project_original_answer_stale_and_not_mastery(self):
        g,c,_=self.f.map();node_id=self.f.graph(g)['nodes'][0]['node_id']
        self.assertEqual(self.save(g,self.read(g).json()).status_code,200)
        output=proposal('practice',practice=dict(stage='question',question='写一段整理列表的小作品',coverage=['列表'],
            items=[dict(item_id='code',kind='text',prompt='提交代码',coverage=['列表'])]))
        response,_=self.f.request(c,node_id,dict(stage='question',question_id=None,help_used=False,activity='project'),output)
        self.assertEqual(response.status_code,200,response.text);c=response.json();q=c['messages'][-1]['actions'][0]['data']['practice']
        answer='  values = ["你好", "你好"]\n  print(values)  '
        responses=[dict(item_id='code',answer=answer)];message=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        output=self.f.feedback(q,message)
        response,_=self.f.request(c,node_id,dict(stage='feedback',question_id=q['question_id'],help_used=False,activity='project',responses=responses),output,message)
        self.assertEqual(response.status_code,200,response.text)
        value=self.read(g).json();self.assertEqual(value['project_count'],1)
        self.assertEqual(value['portfolio'][0]['practice']['answer'],message)
        self.assertEqual(value['portfolio'][0]['practice']['responses'][0]['answer'],answer)
        self.assertEqual(value['portfolio'][0]['practice']['independence'],'unknown')
        self.assertEqual(value['route']['reused_count'],0)
        self.f.edit(g,[dict(op='update_node',node_id=node_id,description='改变作品范围')])
        value=self.read(g).json();self.assertEqual(value['project_count'],0)
        self.assertEqual(value['portfolio'][0]['status'],'needs_recheck')
        self.assertFalse(next(x for x in value['stages'] if x['id']=='project')['done'])

    def test_sprint_change_invalidates_inflight_agent_commit(self):
        g,c,_=self.f.map();self.save(g,self.read(g).json())
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);owner=goal.owner_id
        def change(snapshot,context=None,**kw):
            self.assertEqual(snapshot['learning_sprint']['constraints']['days'],1)
            with self.f.app.state.db.transaction() as s:
                row=s.scalar(select(LearningSprint).where(LearningSprint.goal_id==goal.id));row.version+=1
            return proposal()
        with patch.object(self.f.app.state.agent,'reply',side_effect=change):
            response=self.f.send(c,'继续冲刺',autonomous=True)
        self.assertEqual(response.status_code,409,response.text)

    def test_agent_updates_constraints_from_exact_request_and_rejects_wrong_quote(self):
        g,c,_=self.f.map();self.save(g,self.read(g).json())
        update=dict(constraints=dict(daily_minutes=30,days=14,focus_minutes=20),request_quote='每天半小时，两周')
        response=self.f.act(c,'answer','改成每天半小时，两周',sprint_update=update)
        self.assertEqual(response.status_code,200,response.text)
        value=self.read(g).json();self.assertEqual(value['constraints']['days'],14)
        self.assertEqual(value['sprint']['version'],2)
        self.assertIn('learning_sprint',response.json()['messages'][-1]['actions'][0]['data'])
        response=self.f.act(self.f.get(c),'answer','只是问个问题',sprint_update=update)
        self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(self.read(g).json()['sprint']['version'],2)

    def test_save_idempotent_and_archive_readonly(self):
        g,_,_=self.f.map();value=self.read(g).json()
        body=dict(snapshot_id=value['snapshot_id'],operation='configure',constraints=dict(daily_minutes=30,days=14,focus_minutes=20))
        a=self.f.write('/goals/'+g['goal_id']+'/learning-sprint',body,key='same-sprint')
        b=self.f.write('/goals/'+g['goal_id']+'/learning-sprint',body,key='same-sprint')
        self.assertEqual(a.status_code,200,a.text);self.assertEqual(a.json(),b.json())
        with self.f.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);goal.status='archived'
        read=self.read(g);self.assertEqual(read.status_code,200,read.text);self.assertFalse(read.json()['graph_ready'])
        paused=self.save(g,read.json(),'pause');self.assertEqual(paused.status_code,409,paused.text)

    def test_new_constraints_expire_old_plan_and_same_turn_new_plan_is_fresh(self):
        g,c,_=self.f.map();node=self.f.graph(g)['nodes'][0]['node_id']
        plan=dict(summary='从当前基础开始',capability_notes=[],steps=[dict(node_id=node,title='短练习',activity='整理名单',reason='目标所需',source_ids=[])])
        response=self.f.act(c,'next_steps','安排一下',learning_plan=plan)
        self.assertEqual(response.status_code,200,response.text)
        self.assertFalse(self.f.workspace(g)['agent_plan_stale'])
        saved=self.save(g,self.read(g).json());self.assertEqual(saved.status_code,200,saved.text)
        self.assertTrue(self.f.workspace(g)['agent_plan_stale'])
        update=dict(constraints=dict(daily_minutes=30,days=14,focus_minutes=20),request_quote='每天半小时，两周')
        response=self.f.act(self.f.get(c),'next_steps','改成每天半小时，两周，请重新安排',sprint_update=update,learning_plan=plan)
        self.assertEqual(response.status_code,200,response.text)
        workspace=self.f.workspace(g);self.assertFalse(workspace['agent_plan_stale'],workspace['agent_plan_stale_reasons'])


if __name__=='__main__':unittest.main()
