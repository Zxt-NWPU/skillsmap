import unittest
import test_graph_generation as fixture
from skillsmap_algorithms.graph_generation.api import generate_candidate


class RootBindingTests(unittest.TestCase):
    def check_case(self,kind,title):
        class Provider(fixture.FixtureProvider):
            def generate(self,request):
                result=super().generate(request)
                result['nodes'][1]['kind']=kind;result['nodes'][1]['title']=title
                return result
        request=fixture.request()
        result=generate_candidate(request,provider=Provider(),materials=fixture.materials())
        nodes=[op['value'] for op in result['operations'] if op['op']=='add_node']
        self.assertTrue(any(n['kind']=='goal' and n['title']==request['goal']['spec']['title'] for n in nodes))
        self.assertNotEqual(result['validation']['semantic'],'failed')

    def test_wrong_goal_title_gets_explicit_requested_root(self):self.check_case('goal','other target')
    def test_topic_with_matching_title_does_not_replace_root(self):self.check_case('topic',fixture.goal_spec()['title'])
