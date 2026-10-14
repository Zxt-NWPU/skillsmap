"""Content continuity on temporary SQLite, synthetic providers only."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from skillsmap.models.entities import AgentConversation, Goal, Patch
from skillsmap.services.agent_workspace import working_graph
from skillsmap.services.practice_evidence import EvidenceScope
import test_practice_turn as fixtures


class ContentContinuityTests(unittest.TestCase):
    Fixture=fixtures.PracticeTurnTests
    setUp=Fixture.setUp;tearDown=Fixture.tearDown;login=Fixture.login;write=Fixture.write
    start=Fixture.start;send=Fixture.send;get=Fixture.get;goal=Fixture.goal;act=Fixture.act
    map=Fixture.map;graph=Fixture.graph;pending_worker=Fixture.pending_worker
    request=Fixture.request;question=Fixture.question;feedback=Fixture.feedback
    reviewed_workspace=Fixture.reviewed_workspace;workspace=Fixture.workspace

    def edit(self,g,commands):
        graph=self.graph(g)
        body=dict(base_goal_version=graph['goal_version'],base_graph_version=graph['graph_version'],
            working_patch_id=graph.get('working_patch_id'),commands=commands,reason='合成内容连续性检查')
        response=self.write('/goals/'+g['goal_id']+'/graph-commands',body)
        self.assertEqual(response.status_code,201,response.text)
        return response.json()

    def check_review(self,g,c,node,present=True,reason=None):
        value=self.workspace(g);items=value['review_plan']['items']
        self.assertEqual(node in {i['node_id'] for i in items},present)
        records=[a['data']['practice'] for m in self.get(c)['messages'] for a in m['actions'] if a['data'].get('practice')]
        self.assertTrue(records)
        self.assertTrue(all(r['validity']['status']==('current' if present else 'needs_recheck') for r in records))
        if reason:self.assertTrue(all(r['validity']['reason']==reason for r in records))
        self.assertNotIn('content_proof',str(self.get(c)))
        return records

    def test_unrelated_growth_keeps_ids_answers_and_agent_feedback_context(self):
        g,c,node,q=self.reviewed_workspace();before=self.check_review(g,c,node)
        other=next(n for n in self.graph(g)['nodes'] if n['node_id']!=node)
        self.edit(g,[dict(op='add_node',key='unrelated',title='独立分支',description='不影响原题',kind='topic'),
            dict(op='add_edge',source_id=other['node_id'],target_id='unrelated',relation='application')])
        after=self.check_review(g,c,node);self.assertEqual([(r['record_id'],r['answer']) for r in before],[(r['record_id'],r['answer']) for r in after])
        with self.app.state.db.read() as s:
            from skillsmap.services.learning_algorithm_context import _practice_feedback
            goal=s.get(Goal,g['goal_id']);row=s.get(AgentConversation,c['conversation_id']);graph,id=working_graph(s,goal.owner_id,goal)
            values=_practice_feedback(s,goal.owner_id,goal,graph,id,[row])
            self.assertEqual(len(values),1);self.assertEqual(values[0]['basis'],'ai_feedback')
            self.assertEqual(values[0]['graph_version'],goal.graph_version)

    def test_unrelated_edit_between_question_and_answer_allows_existing_form(self):
        g,c,node,q=self.question()
        self.edit(g,[dict(op='add_node',title='另一个知识点',description='无关内容',kind='topic')])
        c=self.get(c);result,_=self.request(c,node,dict(stage='feedback',question_id=q['question_id'],help_used=False),self.feedback(q,'3'),'3')
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['messages'][-1]['actions'][0]['data']['practice']['question_id'],q['question_id'])

    def test_valid_feedback_can_plan_in_same_turn_after_unrelated_growth(self):
        g,c,node,q=self.reviewed_workspace()
        self.edit(g,[dict(op='add_node',title='无关分支',description='额外知识',kind='topic')]);c=self.get(c)
        plan=fixtures.workspace_fixtures.AgentWorkspaceTests.plan(self,node)
        response=self.act(c,'practice','我再次回答3',selected_node_id=node,
            practice=dict(stage='feedback',question_id=q['question_id'],feedback='合成重新核对',outcome='looks_correct',answer_quote='3'),learning_plan=plan)
        self.assertEqual(response.status_code,200,response.text)
        value=self.workspace(g);self.assertIsNotNone(value['agent_plan']);self.assertFalse(value['agent_plan_stale'])

    def test_content_change_and_revert_never_revives_feedback(self):
        g,c,node,q=self.reviewed_workspace();original=next(n for n in self.graph(g)['nodes'] if n['node_id']==node)
        self.edit(g,[dict(op='update_node',node_id=node,description='内容已经改变')])
        self.check_review(g,c,node,False,'content_changed')
        self.edit(g,[dict(op='update_node',node_id=node,description=original['description'])])
        records=self.check_review(g,c,node,False,'content_changed');self.assertEqual(records[-1]['answer'],'3')

    def test_required_dependency_change_revoke_while_optional_does_not(self):
        g,c,node,q=self.reviewed_workspace();other=next(n for n in self.graph(g)['nodes'] if n['node_id']!=node)
        self.edit(g,[dict(op='add_node',key='optional',title='可选知识',description='选读',kind='topic'),
            dict(op='add_edge',source_id='optional',target_id=node,relation='prerequisite',requirement='optional')])
        self.check_review(g,c,node)
        self.edit(g,[dict(op='add_node',key='required',title='新必需先修',description='必要基础',kind='foundation'),
            dict(op='add_edge',source_id='required',target_id=node,relation='prerequisite',requirement='required')])
        self.check_review(g,c,node,False,'prerequisites_changed')

    def test_legacy_records_keep_strict_versions_and_never_gain_new_proof(self):
        g,c,node,q=self.reviewed_workspace()
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);data=copy.deepcopy(row.data)
            for m in data['messages']:
                for a in m['actions']:a.get('data',{}).get('_practice_basis',{}).pop('content_proof',None)
            row.data=data
        self.check_review(g,c,node)
        self.edit(g,[dict(op='add_node',title='无关分支',description='额外内容',kind='topic')])
        self.check_review(g,c,node,False,'legacy_version_changed')

    def test_goal_archive_restore_preserves_history_but_not_revoked_advice(self):
        g,c,node,q=self.reviewed_workspace()
        with self.app.state.db.transaction() as s:s.get(Goal,g['goal_id']).status='archived'
        with self.app.state.db.transaction() as s:s.get(Goal,g['goal_id']).status='confirmed'
        self.check_review(g,c,node,False,'goal_unavailable')

    def test_rolled_back_graph_edit_cannot_revoke_feedback(self):
        g,c,node,q=self.reviewed_workspace()
        with self.assertRaises(RuntimeError):
            with self.app.state.db.transaction() as s:
                goal=s.get(Goal,g['goal_id']);graph,id=working_graph(s,goal.owner_id,goal)
                row=s.get(Patch,id);data=copy.deepcopy(row.data)
                for op in data['operations']:
                    if op.get('value',{}).get('node_id')==node:op['value']['description']='没有提交的修改'
                row.data=data;s.flush();raise RuntimeError('abort')
        self.check_review(g,c,node)

    def test_original_question_change_and_foreign_proof_are_rejected(self):
        g,c,node,q=self.question()
        with self.app.state.db.read() as s:
            goal=s.get(Goal,g['goal_id']);row=s.get(AgentConversation,c['conversation_id']);graph,id=working_graph(s,goal.owner_id,goal)
            action=row.data['messages'][-1]['actions'][0];basis=copy.deepcopy(action['data']['_practice_basis'])
            scope=EvidenceScope(goal,graph,id);record=action['data']['practice']
            self.assertIsNone(scope.reason(basis,record))
            changed={**record,'question':'另一道题'};self.assertEqual(scope.reason(basis,changed),'question_changed')
            basis['content_proof']['owner_id']='other';self.assertEqual(scope.reason(basis,record),'missing_binding')

    def test_same_transaction_returned_conversation_has_committed_version(self):
        g,c,node,q=self.reviewed_workspace();old=self.graph(g)
        from test_agent_conversations import proposal
        output=proposal('edit_graph',instruction='修改知识点');output['graph_edits']=[dict(op='update_node',value={**next(n for n in old['nodes'] if n['node_id']==node),'description':'新的学习内容'})]
        output['graph_edit_sources']=old['sources'];output['model_calls']=2
        with patch.object(self.app.state.agent.runtime,'status',return_value={**self.app.state.agent.runtime.status(),'text_ready':True}),patch.object(self.app.state.agent,'reply',return_value=output):
            response=self.send(c,'修改这个知识点',node_id=node,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        saved=self.get(c);self.assertEqual(response.json()['conversation_version'],saved['conversation_version'])
        self.check_review(g,saved,node,False,'content_changed')

    def test_deleted_and_recreated_identical_node_cannot_revive_old_feedback(self):
        g,c,node,q=self.reviewed_workspace()
        old=self.graph(g);original=next(n for n in old['nodes'] if n['node_id']==node)
        self.edit(g,[dict(op='remove_node',node_id=node)])
        self.assertEqual(self.workspace(g)['review_plan']['items'],[])
        from skillsmap.services.graph_commands import commit
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,g['goal_id']);graph,id=working_graph(s,goal.owner_id,goal)
            commit(s,goal.owner_id,goal.id,dict(base_goal_version=goal.goal_version,
                base_graph_version=goal.graph_version,working_patch_id=id,
                operations=[dict(op='add_node',value=original)],sources=graph['sources'],reason='合成恢复同ID节点'))
        self.check_review(g,c,node,False,'node_removed')

    def test_conflicting_revocation_rolls_back_graph_and_retains_original_feedback(self):
        from sqlalchemy.sql.dml import Update
        from skillsmap.core.errors import ApiFailure
        from skillsmap.services.graph_commands import commit
        g,c,node,q=self.reviewed_workspace();before=self.graph(g)
        with self.assertRaises(ApiFailure):
            with self.app.state.db.transaction() as s:
                goal=s.get(Goal,g['goal_id']);graph,id=working_graph(s,goal.owner_id,goal)
                execute=s.execute
                def conflict(statement,*args,**kwargs):
                    if isinstance(statement,Update) and statement.table.name=='agent_conversations':return SimpleNamespace(rowcount=0)
                    return execute(statement,*args,**kwargs)
                with patch.object(s,'execute',side_effect=conflict):
                    commit(s,goal.owner_id,goal.id,dict(base_goal_version=goal.goal_version,
                        base_graph_version=goal.graph_version,working_patch_id=id,operations=[dict(op='update_node',
                            value={**next(n for n in graph['nodes'] if n['node_id']==node),'description':'并发冲突不能保存'})],
                        sources=graph['sources'],reason='合成冲突'))
                    # Invoke the same transaction finalizer while the CAS injection is active.
                    from skillsmap.services.practice_evidence import finalize_changes
                    finalize_changes(s,{goal.id})
        self.assertEqual(self.graph(g),before);self.check_review(g,c,node)


class ScopeFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.goal=SimpleNamespace(id='g',owner_id='owner',status='confirmed',goal_version=1,graph_version=0,
            spec=dict(title='学习目标',domain='测试',purpose='实际应用',boundary={'included_topics':['甲','乙'],'excluded_topics':[]}))
        def node(id):return dict(node_id=id,title=id,description='知识内容',kind='topic',scope=dict(capability_id=None,
            coverage=[id],depth='basic',context='测试'),evidence_refs=[])
        def edge(source,target,relation='prerequisite',requirement='required',group=None):return dict(edge_id=source+'-'+target,
            source_id=source,target_id=target,relation=relation,requirement=requirement,prerequisite_group=group,evidence_refs=[])
        self.graph=dict(nodes=[node(id) for id in ('n','p','ancestor','child','other')],edges=[edge('p','n'),edge('ancestor','p'),edge('n','child','composition')])
        self.q=dict(question_id='q',question='真实题面',coverage=['n'])
        self.basis=dict(goal_id='g',node_id='n',goal_version=1,graph_version=0,working_patch_id='p1',scope=self.graph['nodes'][0]['scope'])
        self.basis['content_proof']=EvidenceScope(self.goal,self.graph,'p1').issue('n',self.q,self.basis)

    def reason(self,graph=None):return EvidenceScope(self.goal,graph or self.graph,'different-patch').reason(self.basis,self.q)

    def test_transitive_prerequisite_and_required_component_content_are_bound(self):
        for id in ('p','ancestor','child'):
            graph=copy.deepcopy(self.graph)
            next(n for n in graph['nodes'] if n['node_id']==id)['description']='改变内容'
            with self.subTest(id=id):self.assertEqual(self.reason(graph),'prerequisites_changed')

    def test_any_rule_change_is_bound_and_cycles_terminate(self):
        graph=copy.deepcopy(self.graph);graph['edges'][0]['prerequisite_group']={'group_id':'choices','rule':'any'}
        self.assertEqual(self.reason(graph),'prerequisites_changed')
        graph['edges'].append({**graph['edges'][0],'edge_id':'cycle','source_id':'n','target_id':'ancestor'})
        self.assertEqual(self.reason(graph),'prerequisites_changed')

    def test_presentation_reordering_optional_and_application_links_keep_evidence(self):
        graph=copy.deepcopy(self.graph);graph['nodes'].reverse();graph['edges'].reverse()
        for node in graph['nodes']:node['evidence_refs']=['new-resource']
        graph['edges'].append(dict(edge_id='extra',source_id='other',target_id='n',relation='prerequisite',
            requirement='optional',prerequisite_group=None,evidence_refs=[]))
        graph['edges'].append({**graph['edges'][-1],'edge_id':'application','relation':'application','requirement':'required'})
        self.assertIsNone(self.reason(graph))

    def test_boundary_semantics_bind_but_topic_order_does_not(self):
        self.goal.spec['boundary']['included_topics'].reverse();self.assertIsNone(self.reason())
        self.goal.spec['boundary']['excluded_topics']=['新限制'];self.assertEqual(self.reason(),'goal_boundary_changed')

    def test_dangling_requirement_fails_closed(self):
        graph=copy.deepcopy(self.graph);graph['nodes']=[n for n in graph['nodes'] if n['node_id']!='ancestor']
        self.assertEqual(self.reason(graph),'prerequisites_changed')
