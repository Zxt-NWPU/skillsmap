import unittest
from skillsmap_algorithms.goal_understanding.api import propose_goal_fields


class GoalQuestionConsistencyTests(unittest.TestCase):
    def test_model_cannot_reask_explicit_title_or_domain(self):
        class Provider:
            def propose_fields(self,request):
                return dict(suggestions={},questions=['你想学习什么目标？','这个目标属于什么领域？','你希望用来完成什么？'])
        result=propose_goal_fields(dict(base_conversation_version=0,conversation_version=0,draft_spec={},turns=[],
            current_message='目标：学习摄影。领域：摄影。',field_state={}),provider=Provider())
        self.assertNotIn('你想学习什么目标？',result['clarification']['questions'])
        self.assertNotIn('这个目标属于什么领域？',result['clarification']['questions'])
        self.assertIn('你希望用来完成什么？',result['clarification']['questions'])
