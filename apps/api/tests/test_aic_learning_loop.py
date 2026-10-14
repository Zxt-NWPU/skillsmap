"""Real temporary SQLite transactions; synthetic proposals, no external calls."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from skillsmap.models.entities import AgentConversation, Goal, Patch
from skillsmap.services.agent_workspace import working_graph
from skillsmap.core.contracts import validate
from test_agent_conversations import proposal
import test_practice_content as content_fixtures


class AicLearningLoopTests(unittest.TestCase):
    Fixture=content_fixtures.ContentContinuityTests
    setUp=Fixture.setUp;tearDown=Fixture.tearDown;login=Fixture.login;write=Fixture.write
    start=Fixture.start;send=Fixture.send;get=Fixture.get;goal=Fixture.goal;act=Fixture.act
    map=Fixture.map;graph=Fixture.graph;pending_worker=Fixture.pending_worker
    request=Fixture.request;feedback=Fixture.feedback;workspace=Fixture.workspace;edit=Fixture.edit

    def resources(self):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        source=json.loads(Path('packages/contracts/examples/ai-chat-response.json').read_text(encoding='utf-8'))['sources'][0]
        output=proposal();output.update(model_calls=2,sources=[source],documents={source['source_id']:dict(
            source_id=source['source_id'],url=source['url'],text='合成正文：列表会保留重复项。',truncated=False,
            retrieved_at='2026-10-15T00:00:00Z',sha256='a'*64,basis='page_excerpt')})
        output['plan']['answer']='读这一节 [S1]'
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.send(c,'找具体章节',node_id=node,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        return g,response.json(),node

    def resource(self,g):
        value=self.workspace(g)['node_resources'][0];validate(value,'AgentNodeResource');return value

    def project(self,items=None):
        g,c,_=self.map();node=self.graph(g)['nodes'][0]['node_id']
        output=proposal('practice',practice=dict(stage='question',question='## 小作品\n合并两份名单，保留重复项。\n交付代码和处理说明。',coverage=['列表'],
            items=items or [dict(item_id='code',kind='text',prompt='提交你的代码或处理说明',coverage=['列表'])]))
        result,reply=self.request(c,node,dict(stage='question',question_id=None,help_used=False,activity='project'),output)
        return g,result,node,reply

    def test_resource_excerpt_and_binding_are_readonly_owned_projection(self):
        g,c,node=self.resources();before=self.get(c)
        with patch.object(self.app.state.agent,'reply') as model:
            value=self.resource(g);self.assertEqual(self.get(c),before)
        model.assert_not_called();self.assertEqual(value['validity']['status'],'current')
        self.assertEqual(value['document']['sha256'],'a'*64);self.assertIn('列表',value['document']['excerpt'])
        self.assertNotIn('_resource_basis',str(value))

    def test_same_id_change_then_revert_never_revives_resource(self):
        g,c,node=self.resources();original=next(n for n in self.graph(g)['nodes'] if n['node_id']==node)
        self.edit(g,[dict(op='update_node',node_id=node,description='摄影曝光的不同知识')])
        self.assertEqual(self.resource(g)['validity'],dict(status='needs_update',reason='content_changed'))
        self.edit(g,[dict(op='update_node',node_id=node,description=original['description'])])
        self.assertEqual(self.resource(g)['validity']['status'],'needs_update')
        self.assertIn('合成正文',self.resource(g)['document']['excerpt'])

    def test_unrelated_and_optional_growth_preserves_resource(self):
        g,c,node=self.resources()
        self.edit(g,[dict(op='add_node',key='unrelated',title='可选分支',description='额外内容',kind='topic'),
            dict(op='add_edge',source_id='unrelated',target_id=node,relation='prerequisite',requirement='optional')])
        self.assertEqual(self.resource(g)['validity']['status'],'current')

    def test_required_growth_invalidates_resource(self):
        g,c,node=self.resources()
        self.edit(g,[dict(op='add_node',key='required',title='必要基础',description='新基础',kind='foundation'),
            dict(op='add_edge',source_id='required',target_id=node,relation='prerequisite',requirement='required')])
        self.assertEqual(self.resource(g)['validity']['reason'],'prerequisites_changed')

    def test_archiving_then_restoring_does_not_revive_resource(self):
        g,c,node=self.resources()
        with self.app.state.db.transaction() as s:s.get(Goal,g['goal_id']).status='archived'
        with self.app.state.db.transaction() as s:s.get(Goal,g['goal_id']).status='confirmed'
        self.assertEqual(self.resource(g)['validity']['reason'],'goal_unavailable')

    def test_legacy_links_remain_unknown_and_never_gain_a_proof_on_read(self):
        g,c,node=self.resources()
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=copy.deepcopy(row.data)
            data['_resources'][0].pop('_resource_basis');row.data=data
        self.assertEqual(self.resource(g)['validity']['status'],'unknown')
        with self.app.state.db.read() as s:self.assertNotIn('_resource_basis',s.get(AgentConversation,c['conversation_id']).data['_resources'][0])

    def test_failed_map_transaction_preserves_resource(self):
        g,c,node=self.resources()
        with self.assertRaises(RuntimeError):
            with self.app.state.db.transaction() as s:
                goal=s.get(Goal,g['goal_id']);graph,id=working_graph(s,goal.owner_id,goal)
                row=s.get(Patch,id);data=copy.deepcopy(row.data)
                for op in data['operations']:
                    if op.get('value',{}).get('node_id')==node:op['value']['description']='不应提交'
                row.data=data;s.flush();raise RuntimeError('abort')
        self.assertEqual(self.resource(g)['validity']['status'],'current')

    def test_project_keeps_original_task_submission_and_help_status(self):
        g,result,node,_=self.project();self.assertEqual(result.status_code,200,result.text)
        c=result.json();q=c['messages'][-1]['actions'][0]['data']['practice'];before=self.graph(g)
        self.assertEqual(q['activity'],'project')
        responses=[dict(item_id='code',answer='  result = a + b\n  print(result)  ')];text=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=True,activity='project',responses=responses),self.feedback(q,text,True),text)
        self.assertEqual(result.status_code,200,result.text);r=result.json()['messages'][-1]['actions'][0]['data']['practice']
        self.assertEqual(r['activity'],'project');self.assertEqual(r['answer'],text)
        self.assertEqual(r['question'],q['question']);self.assertEqual(r['responses'],responses)
        shown=result.json()['messages'][-2]['display_content']
        self.assertTrue(shown.startswith('交付1：'));self.assertIn(responses[0]['answer'],shown);self.assertNotIn('item_id',shown)
        self.assertEqual(r['independence'],'assisted');self.assertEqual(r['grading_mode'],'ai_feedback')
        self.assertEqual(self.graph(g),before);self.assertEqual(r['validity']['status'],'current')

    def test_project_cannot_be_submitted_as_an_ordinary_exercise(self):
        g,result,node,_=self.project();self.assertEqual(result.status_code,200,result.text)
        c=result.json();q=c['messages'][-1]['actions'][0]['data']['practice']
        responses=[dict(item_id='code',answer='code')];text=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        result,reply=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False,responses=responses),self.feedback(q,text),text)
        self.assertEqual(result.status_code,422,result.text);reply.assert_not_called()

    def test_project_requires_actual_text_deliverables(self):
        _,result,_,_=self.project([dict(item_id='x',kind='boolean',prompt='完成了吗')])
        self.assertEqual(result.status_code,422,result.text)

    def test_project_changed_scope_rejects_submission_before_inference(self):
        g,result,node,_=self.project();self.assertEqual(result.status_code,200,result.text)
        c=result.json();q=c['messages'][-1]['actions'][0]['data']['practice']
        self.edit(g,[dict(op='update_node',node_id=node,description='任务范围已变')]);c=self.get(c)
        responses=[dict(item_id='code',answer='code')];text=json.dumps(responses,ensure_ascii=False,separators=(',',':'))
        result,reply=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False,activity='project',responses=responses),self.feedback(q,text),text)
        self.assertEqual(result.status_code,409,result.text);reply.assert_not_called()
