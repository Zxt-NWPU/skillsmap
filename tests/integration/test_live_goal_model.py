"""Opt-in real goal clarification; no search, graph publication or user data."""
import os
import unittest
from unittest.mock import patch

from test_business_api import PostgresFixture
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.integrations.member_b_algorithm import _modules


@unittest.skipUnless(os.getenv('SKILLSMAP_LIVE_MODEL_TEST') == '1', 'Live goal model tests require explicit opt-in')
class LiveGoalModelTests(PostgresFixture):
    def settings(self):
        return Settings(self.url, enable_mock=False, run_worker=False, algorithm_adapter='member_b_model')

    def test_real_clarification_budget_and_draft_confirmation_boundary(self):
        _modules()
        from skillsmap_algorithms.graph_generation import provider as p
        factory = p.provider_from_environment
        providers = []
        def observe(*args, **kwargs):
            provider = factory(*args, **kwargs)
            providers.append(provider)
            return provider
        spec = dict(title='学习摄影', domain='摄影', purpose='制作作品集', current_level='零基础',
            explanation_preference='举例说明', boundary=dict(included_topics=['曝光与构图'], excluded_topics=['商业棚拍'],
            target_depth='application', notes='验收为完成三张作品'))
        with patch.object(p, 'provider_from_environment', side_effect=observe):
            response = self.write('/goal-conversations', dict(message='我想学摄影，做三张作品。请核对我填写的学习边界。', draft_spec=spec))
        self.assertEqual(response.status_code, 200, response.text)
        value = response.json()
        validate(value, 'GoalConversation')
        self.assertEqual(len(providers), 1)
        self.assertEqual(providers[0].calls_used, 1)
        self.assertEqual(providers[0].config.call_budget, 1)
        self.assertEqual(providers[0].config.max_retries, 0)
        self.assertLessEqual(providers[0].config.timeout_seconds, 8)
        self.assertEqual(value['draft_spec'], spec)
        self.assertIsNone(value['goal_id'])
        self.assertEqual(self.client.get('/api/v1/goals').json(), [])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'], [])
        warnings = value['turns'][-1]['clarification']['warnings']
        # A bounded real provider failure may preserve a rule result. Record it,
        # never count it as successful natural-language extraction.
        self.live_observation = dict(model=providers[0].config.model, calls_used=providers[0].calls_used,
            timeout_seconds=providers[0].config.timeout_seconds,
            fallback=any('模型澄清不可用' in warning for warning in warnings), warnings=warnings)
        confirmed = self.write('/goal-conversations/' + value['conversation_id'] + '/confirm',
            dict(base_conversation_version=1, spec=spec))
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(confirmed.json()['status'], 'confirmed')
        self.assertEqual(confirmed.json()['graph_version'], 0)
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'], [])
