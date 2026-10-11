import copy
import unittest
from skillsmap_algorithms.agent_orchestration import decide_turn


def context(message='生成技能树'):
    return dict(conversation_id='c1',message_id='m1',message=message,
        goal=dict(goal_id='g1',goal_version=2,graph_version=0,status='confirmed'),graph=None)


class AgentSupervisorTests(unittest.TestCase):
    def test_action_is_stable_and_does_not_claim_execution_or_mutate_input(self):
        value=context();snapshot=copy.deepcopy(value)
        first=decide_turn(value);self.assertEqual(first,decide_turn(value));self.assertEqual(value,snapshot)
        self.assertEqual(first['action']['kind'],'generate');self.assertTrue(first['action']['requires_confirmation'])
        self.assertIn('尚未执行',first['reply'])
    def test_pending_work_pauses_without_provider_calls(self):
        class Provider:
            def decide(self,_):raise AssertionError('must not call while waiting')
        for field in ['pending_job','pending_patch','pending_action']:
            self.assertEqual(decide_turn({**context(),field:True},provider=Provider())['status'],'waiting')
    def test_negation_and_advice_do_not_execute_even_with_model_provider(self):
        class Provider:
            def decide(self,_):raise AssertionError('negative intent must not call')
        for message in ['不要生成技能树','怎么细分节点','不用回退','取消生成']:
            self.assertIsNone(decide_turn(context(message),provider=Provider())['action'])
    def test_unknown_and_forged_model_tools_fail_closed(self):
        class Provider:
            def __init__(self,value):self.value=value
            def decide(self,_):return self.value
        for value in [dict(kind='publish'),dict(kind='generate',owner_id='other'),dict(kind='manual',instruction=['bad'])]:
            self.assertEqual(decide_turn(context(),provider=Provider(value))['status'],'blocked')
    def test_unknown_node_asks_and_versions_change_action_identity(self):
        value=context('细分Python');value['goal']['graph_version']=1
        value['graph']={'nodes':[{'node_id':'python','title':'Python'}]}
        self.assertEqual(decide_turn(value)['action']['parameters']['node_id'],'python')
        first=decide_turn(value)['action']['action_id'];value['goal']['goal_version']=3
        self.assertNotEqual(first,decide_turn(value)['action']['action_id'])
        self.assertEqual(decide_turn({**value,'message':'细分未知节点'})['status'],'clarify')
    def test_rollback_requires_real_older_positive_nonbool_version(self):
        value=context('回退到版本1');value['goal']['graph_version']=2
        self.assertEqual(decide_turn(value)['action']['parameters']['target_graph_version'],1)
        for msg in ['回退','回退到版本0','回退到版本2','回退到版本99']:
            self.assertEqual(decide_turn({**value,'message':msg})['status'],'clarify')
    def test_no_goal_and_unavailable_tool_are_explicit(self):
        self.assertEqual(decide_turn({**context(),'goal':None})['action']['kind'],'clarify_goal')
        self.assertEqual(decide_turn({**context(),'available_tools':[]})['status'],'blocked')
