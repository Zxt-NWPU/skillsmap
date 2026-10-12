"""Deterministic hypothesis ranking and structural impact invariants."""
from copy import deepcopy
import math
import unittest
from skillsmap_algorithms.active_diagnosis.api import information_gain,rank_questions,inspect_impact,validate_local_change,question_key


def question(id='q',seconds=60,rows=None):
    return dict(candidate_id=id,dimension='实际操作',question=id+'你能完成这个任务吗？',node_ids=[],
        hypotheses=[dict(label='未能完成',probability=.5),dict(label='能够完成',probability=.5)],
        outcomes=[dict(label='未能完成',likelihoods=(rows or [[1,0],[0,1]])[0]),dict(label='能够完成',likelihoods=(rows or [[1,0],[0,1]])[1])],importance=1,answer_seconds=seconds)


def graph():
    return dict(nodes=[dict(node_id=id,title=id) for id in ('root','a','part','dependent','application','outside','other')],edges=[
        dict(edge_id='composition',source_id='a',target_id='part',relation='composition'),
        dict(edge_id='required',source_id='part',target_id='dependent',relation='prerequisite',requirement='required',group_mode='any'),
        dict(edge_id='app',source_id='dependent',target_id='application',relation='application'),
        dict(edge_id='protected',source_id='outside',target_id='other',relation='composition')])


class ActiveDiagnosisTests(unittest.TestCase):
    def test_perfect_zero_and_noisy_information(self):
        self.assertAlmostEqual(information_gain(question()),1)
        self.assertEqual(information_gain(question(rows=[[.5,.5],[.5,.5]])),0)
        self.assertTrue(0<information_gain(question(rows=[[.8,.2],[.2,.8]]))<1)

    def test_burden_and_importance_affect_ranking_without_mutating_inputs(self):
        candidates=[question('long',600),question('short',20)];before=deepcopy(candidates)
        result=rank_questions(candidates);self.assertEqual(result['ranked'][0]['candidate_id'],'short')
        self.assertEqual(candidates,before);self.assertEqual(result['estimate_status'],'uncalibrated')

    def test_repeat_normalization_and_zero_gain_are_excluded(self):
        q=question();repeat=deepcopy(q);repeat.update(candidate_id='repeat',question=' Ｑ你能完成这个任务吗? ')
        self.assertEqual(rank_questions([repeat],asked=[q['question']])['ranked'],[])
        self.assertEqual(rank_questions([question(rows=[[.5,.5],[.5,.5]])])['excluded'][0]['reason'],'no_expected_information')
        self.assertNotEqual(question_key('a-b是什么？'),question_key('ab是什么？'))
        self.assertNotEqual(question_key('a.b是什么？'),question_key('ab是什么？'))

    def test_bad_probabilities_ids_and_costs_are_rejected(self):
        for edit in ('nan','sum','columns','length','cost','bool'):
            q=question()
            if edit=='nan':q['hypotheses'][0]['probability']=math.nan
            elif edit=='sum':q['hypotheses'][0]['probability']=.9
            elif edit=='columns':q['outcomes'][0]['likelihoods']=[.9,0]
            elif edit=='length':q['outcomes'][0]['likelihoods']=[1]
            elif edit=='cost':q['answer_seconds']=0
            else:q['importance']=True
            with self.subTest(edit=edit),self.assertRaises(ValueError):rank_questions([q])
        with self.assertRaises(ValueError):rank_questions([question(),question()])

    def test_impact_closure_does_not_assume_application_or_any_group_mastery(self):
        value=graph();scope=inspect_impact(value,['a'])
        self.assertEqual(scope['allowed_node_ids'],['a','dependent','part'])
        self.assertEqual(scope['possible_dependents'],['dependent']);self.assertEqual(scope['applications_not_selected'],['application'])
        value['edges'].append(dict(edge_id='cycle',source_id='dependent',target_id='a',relation='prerequisite',requirement='required'))
        self.assertEqual(inspect_impact(value,['a'])['allowed_node_ids'],scope['allowed_node_ids'])
        with self.assertRaises(ValueError):inspect_impact(value,['invented'])

    def test_protected_nodes_and_relations_cannot_change(self):
        before=graph();scope=inspect_impact(before,['a']);after=deepcopy(before)
        after['nodes'][-1]['title']='changed';self.assertIn('protected_node_changed',validate_local_change(before,after,scope))
        after=deepcopy(before);after['edges'][-1]['target_id']='root'
        self.assertIn('protected_relation_changed',validate_local_change(before,after,scope))

    def test_new_nodes_must_connect_to_selected_area_and_scope_is_bound(self):
        before=graph();scope=inspect_impact(before,['a']);after=deepcopy(before)
        after['nodes'].append(dict(node_id='new',title='new'))
        self.assertIn('unattached_new_branch',validate_local_change(before,after,scope))
        after['edges'].append(dict(edge_id='newedge',source_id='part',target_id='new',relation='composition'))
        self.assertEqual(validate_local_change(before,after,scope),[])
        changed=deepcopy(before);changed['nodes'][0]['title']='changed'
        self.assertEqual(validate_local_change(changed,after,scope),['stale_impact_scope'])
