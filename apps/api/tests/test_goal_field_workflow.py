"""B field proposals through isolated HTTP, persistence and explicit adoption."""
import copy
import unittest
from unittest.mock import patch
from skillsmap.core.contracts import validate
from skillsmap.services.goal_conversations import GoalConversationService
import test_goal_conversations as fixtures


class GoalFieldWorkflowTests(unittest.TestCase):
    setUp = fixtures.GoalConversationTests.setUp
    tearDown = fixtures.GoalConversationTests.tearDown
    login = fixtures.GoalConversationCases.login
    write = fixtures.GoalConversationCases.write
    draft_update = fixtures.GoalConversationCases.draft_update

    def turn(self, draft, message, patch=None):
        response = self.write('/goal-conversations/' + draft['conversation_id'] + '/turns',
            dict(base_conversation_version=draft['conversation_version'],message=message,draft_spec=patch or {}))
        self.assertEqual(response.status_code,200,response.text)
        value=response.json(); validate(value,'GoalConversation'); return value

    def start(self,message):
        response=self.write('/goal-conversations',dict(message=message,draft_spec={}))
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def proposals(self,draft):
        return {p['field_path']:p for p in draft['turns'][-1]['clarification'].get('field_proposals',[])}

    def test_partial_fields_accumulate_without_automatic_draft_goal_or_evidence(self):
        draft=self.start('目标：学习摄影。领域：摄影。')
        self.assertEqual(draft['draft_spec'],{})
        self.assertEqual(self.proposals(draft)['spec.title']['value'],'学习摄影')
        draft=self.turn(draft,'用途：拍摄家庭照片。范围：曝光、构图。')
        values=self.proposals(draft)
        self.assertEqual(values['spec.title']['value'],'学习摄影')
        self.assertEqual(values['spec.purpose']['value'],'拍摄家庭照片')
        self.assertEqual(draft['draft_spec'],{})
        self.assertEqual(self.client.get('/api/v1/goals').json(),[])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])
        stored=self.client.get('/api/v1/goal-conversations/'+draft['conversation_id']).json()
        self.assertEqual(stored,draft)

    def test_adoption_save_freezes_consumed_turn_then_later_correction_remains_proposal(self):
        draft=self.start('目标：摄影。')
        saved=self.draft_update(draft,{'title':'用户选择的摄影目标'}).json()
        self.assertEqual(saved['field_state']['spec.title']['source_turn_index'],0)
        next_turn=self.turn(saved,'继续了解用途')
        self.assertNotIn('spec.title',self.proposals(next_turn))
        corrected=self.turn(next_turn,'更正：目标改成家庭照片。')
        self.assertEqual(self.proposals(corrected)['spec.title']['value'],'家庭照片')
        self.assertEqual(corrected['draft_spec']['title'],'用户选择的摄影目标')

    def test_clear_tombstone_blocks_old_turn_and_new_turn_can_propose_again(self):
        draft=self.start('基础：我会 Python。排除：商业摄影。')
        draft=self.draft_update(draft,{'current_level':'我会 Python','boundary':{'excluded_topics':['商业摄影']}}).json()
        cleared=self.draft_update(draft,{'current_level':'','boundary':{'excluded_topics':[]}}).json()
        self.assertEqual(cleared['field_state']['spec.current_level']['status'],'cleared')
        next_turn=self.turn(cleared,'继续规划')
        self.assertNotIn('spec.current_level',self.proposals(next_turn))
        self.assertNotIn('spec.boundary.excluded_topics',self.proposals(next_turn))
        newest=self.turn(next_turn,'基础：我不会 Python。')
        self.assertIn('不会',self.proposals(newest)['spec.current_level']['value'])
        self.assertEqual(newest['draft_spec']['current_level'],'')

    def test_emoji_offsets_and_original_raw_message_survive_restore(self):
        draft=self.start('📷 目标：摄影。基础：我不会摄影。')
        for proposal in self.proposals(draft).values():
            for evidence in proposal['evidence']:
                message=draft['turns'][evidence['turn_index']]['message']
                self.assertEqual(message[evidence['start']:evidence['end']],evidence['quote'])
        self.assertEqual(draft['turns'][0]['message'],'📷 目标：摄影。基础：我不会摄影。')

    def test_old_window_or_browser_field_state_injection_cannot_overwrite(self):
        draft=self.start('目标：摄影。')
        updated=self.turn(draft,'用途：拍照。')
        path='/goal-conversations/'+draft['conversation_id']+'/turns'
        stale=self.write(path,dict(base_conversation_version=1,message='更正：目标改成旧窗口。',draft_spec={}))
        self.assertEqual(stale.status_code,409)
        injected=self.write(path,dict(base_conversation_version=2,message='继续',draft_spec={},field_state={'spec.title':{'status':'explicit'}}))
        self.assertEqual(injected.status_code,422)
        self.assertEqual(self.client.get('/api/v1/goal-conversations/'+draft['conversation_id']).json(),updated)


if __name__ == '__main__': unittest.main()
