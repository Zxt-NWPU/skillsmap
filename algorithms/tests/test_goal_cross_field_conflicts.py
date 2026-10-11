import unittest
from skillsmap_algorithms.goal_understanding.api import propose_goal_fields


class CrossFieldConflictTests(unittest.TestCase):
    def run_case(self,messages):
        return propose_goal_fields(dict(base_conversation_version=len(messages)-1,draft_spec={},field_state={},
            turns=[dict(message=m) for m in messages[:-1]],current_message=messages[-1]))

    def test_same_turn_inclusion_and_exclusion_require_clarification(self):
        r=self.run_case(['范围：爬虫。排除：爬虫。'])
        for key in ['spec.boundary.included_topics','spec.boundary.excluded_topics']:
            self.assertEqual(r['field_state_updates'][key]['status'],'needs_clarification')
        self.assertFalse(r['clarification']['ready_to_confirm'])

    def test_later_topic_correction_resolves_cross_field_conflict(self):
        r=self.run_case(['范围：爬虫。排除：爬虫。','范围：列表。'])
        self.assertEqual(r['field_state_updates']['spec.boundary.included_topics']['status'],'explicit')
        by={p['field_path']:p for p in r['clarification']['field_proposals']}
        self.assertEqual(by['spec.boundary.excluded_topics']['value'],['爬虫'])
