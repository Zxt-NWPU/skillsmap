"""Public queue outcomes through real HTTP and synthetic external transports."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch as mock_patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'apps/api/src'))
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
from skillsmap.models.entities import Base, Patch, LearnerEvent
from skillsmap.services.jobs import run_once

SPEC = dict(title='合成矩阵目标', domain='数学', purpose='理解矩阵', current_level='入门',
    explanation_preference='举例', boundary=dict(included_topics=['矩阵'], excluded_topics=[], target_depth='basic', notes=''))
GOOD = dict(nodes=[dict(node_id='goal', title=SPEC['title'], description='合成目标', kind='goal',
    scope=dict(capability_id=None, coverage=['矩阵'], depth='basic', context='学习'), evidence_refs=[])],
    edges=[], sources=[], reason='合成模型候选', warnings=[], claim_checks=[], is_test_fixture=False)


def complete(value):
    return dict(choices=[dict(message=dict(content=json.dumps(value)), finish_reason='stop')])


class Transport:
    def __init__(self, *values):
        self.values, self.calls = list(values), []

    def __call__(self, request, timeout):
        self.calls.append(request.full_url)
        value = self.values.pop(0)
        if isinstance(value, Exception): raise value
        response = io.BytesIO(json.dumps(value).encode())
        response.status = 200
        return response


class JobOutcomeCases:
    def test_stop_inflight_graph_keeps_issued_count_and_discards_late_candidate(self):
        from threading import Event,Thread
        entered,release=Event(),Event()
        queued=self.queue();transport=Transport(dict(results=[]),complete(GOOD))
        def blocked(request,timeout):
            if 'chat/completions' in request.full_url:
                entered.set();release.wait(5)
            return transport(request,timeout)
        adapter=create_adapter('member_b_live',enable_mock=False,settings=self.settings)
        adapter.generation_provider.provider.runtime=AIRuntime(self.settings,opener=blocked)
        worker=Thread(target=run_once,args=(self.app.state.db,),kwargs={'adapter':adapter,'settings':self.settings})
        worker.start()
        try:
            self.assertTrue(entered.wait(5))
            self.assertEqual(self.read('/jobs/'+queued['job_id'])['execution']['model_calls'],1)
            response=self.write('/jobs/'+queued['job_id']+'/cancel',{})
            self.assertEqual(response.status_code,200,response.text)
        finally:
            release.set();worker.join(6)
        self.assertFalse(worker.is_alive())
        result=self.read('/jobs/'+queued['job_id'])
        self.assertEqual(result['status'],'cancelled');self.assertIsNone(result['result_patch_id'])
        self.assertEqual(result['execution']['model_calls'],1)
        self.assertEqual(len(transport.calls),2)

    def test_full_goal_check_repairs_then_retains_pending_candidate_and_execution(self):
        from copy import deepcopy
        bad=deepcopy(GOOD);bad["nodes"][0]["title"]="错误目标"
        queued=self.queue()
        result,transport=self.execute(queued,dict(results=[]),complete(bad),complete(GOOD),complete(GOOD))
        self.assertEqual(result["status"],"succeeded")
        self.assertEqual(result["execution"]["model_calls"],3)
        self.assertEqual(next(step for step in result["execution"]["steps"] if step["stage"]=="generation")["codes"],["goal_title"])
        self.assertEqual(result["execution"]["steps"][-1]["status"],"passed")
        patch=self.read('/patches/'+result["result_patch_id"])
        self.assertEqual(patch["validation"]["semantic"],"pending")
        self.assertEqual(self.read('/goals/'+self.goal["goal_id"])["graph_version"],0)

    def test_failed_job_retains_four_attempts_and_safe_checks_without_patch(self):
        from copy import deepcopy
        bad=deepcopy(GOOD);bad["nodes"][0]["title"]="错误目标"
        bad["nodes"][0]["description"]="private-synthetic-draft"
        result,transport=self.execute(self.queue(),dict(results=[]),*[complete(bad)]*4)
        self.assertEqual(result["status"],"failed");self.assertIsNone(result["result_patch_id"])
        self.assertEqual(result["error"]["code"],"INVALID_GRAPH")
        self.assertEqual(result["execution"]["model_calls"],4)
        self.assertEqual(len([step for step in result["execution"]["steps"] if step["stage"]=="generation"]),4)
        self.assertNotIn("private-synthetic",json.dumps(result))
        self.assertEqual(len(transport.calls),5)  # one explicit search, four models
        self.assertEqual(self.read('/goals/'+self.goal["goal_id"])["graph_version"],0)

    def test_provider_switch_does_not_execute_previously_queued_job(self):
        from dataclasses import replace
        queued = self.queue()
        other = replace(self.settings, ai_provider='deepseek', deepseek_api_key='synthetic', deepseek_allow_calls=True)
        adapter = create_adapter('member_b_live', enable_mock=False, settings=other)
        with mock_patch.object(adapter, 'propose', side_effect=AssertionError('No provider call allowed')) as inference:
            self.assertTrue(run_once(self.app.state.db, adapter=adapter, settings=other))
        inference.assert_not_called()
        result = self.read('/jobs/' + queued['job_id'])
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['error']['stage'], 'admission')
        self.assertIsNone(result['result_patch_id'])

    def initialize(self, database_url, directory, *, create_tables=False):
        self.settings = Settings(database_url, run_worker=False, graph_max_attempts=4, agent_max_rounds=4,
            algorithm_adapter='member_b_live', ai_enabled=True, glm_api_key='synthetic-secret',
            tavily_api_key='synthetic-search', graph_search_enabled=True,
            ai_budget_path=str(Path(directory)/'budget.sqlite'))
        self.app = create_app(self.settings)
        self.addCleanup(self.app.state.db.engine.dispose)
        if create_tables:
            Base.metadata.create_all(self.app.state.db.engine)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.register(self.client)
        response = self.write('/goals', SPEC)
        self.assertEqual(response.status_code, 201, response.text)
        self.goal = response.json()
        response = self.write('/goals/' + self.goal['goal_id'], dict(base_goal_version=1, spec=SPEC, confirm=True), method='PATCH')
        self.assertEqual(response.status_code, 200, response.text)
        self.goal = response.json()

    def register(self, client):
        csrf = client.get('/api/v1/auth/session').json()['csrf_token']
        response = client.post('/api/v1/auth/register', json=dict(username='synthetic_' + uuid.uuid4().hex[:14], password='Synthetic-password-2026'),
            headers={'Origin':'http://127.0.0.1:5173', 'X-CSRF-Token':csrf})
        self.assertEqual(response.status_code, 200, response.text)

    def write(self, path, body, *, method='POST', key=None):
        csrf = self.client.get('/api/v1/auth/session').json()['csrf_token']
        return self.client.request(method, '/api/v1' + path, json=body,
            headers={'Origin':'http://127.0.0.1:5173', 'X-CSRF-Token':csrf, 'Idempotency-Key':key or uuid.uuid4().hex})

    def read(self, path):
        response = self.client.get('/api/v1' + path)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def queue(self, *, key=None):
        response = self.write('/goals/' + self.goal['goal_id'] + '/generation-jobs',
            dict(base_goal_version=self.goal['goal_version'], base_graph_version=0), key=key)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def execute(self, queued, *values, adapter=None):
        transport = Transport(*values)
        if adapter is None:
            adapter = create_adapter('member_b_live', enable_mock=False, settings=self.settings)
            adapter.generation_provider.provider.runtime = AIRuntime(self.settings, opener=transport)
        self.assertTrue(run_once(self.app.state.db, adapter=adapter, settings=self.settings))
        result = self.read('/jobs/' + queued['job_id'])
        validate(result, 'Job')
        return result, transport

    def upstream(self, code):
        return HTTPError('private-endpoint', code, 'synthetic-secret', {}, io.BytesIO(b'private-response'))

    def test_rate_limit_skeleton_retains_public_error_and_cannot_publish(self):
        queued = self.queue(key='initial-operation')
        result, transport = self.execute(queued, dict(results=[]), self.upstream(429))
        self.assertEqual(result['status'], 'degraded')
        self.assertEqual(result['error']['code'], 'RATE_LIMITED')
        self.assertTrue(result['error']['retryable'])
        self.assertEqual(len(transport.calls), 2)
        self.assertTrue(result['warnings'])
        patch = self.read('/patches/' + result['result_patch_id'])
        self.assertEqual(patch['validation']['semantic'], 'pending')
        response = self.write('/patches/' + patch['patch_id'] + '/accept',
            dict(base_goal_version=self.goal['goal_version'], base_graph_version=0, acknowledge_warnings=True))
        self.assertNotEqual(response.status_code, 200)
        self.assertEqual(self.read('/goals/' + self.goal['goal_id'])['graph_version'], 0)
        self.assertEqual(self.read('/goals/' + self.goal['goal_id'] + '/jobs')[0], result)
        self.assertEqual(self.queue(key='initial-operation')['job_id'], queued['job_id'])
        self.assertEqual(self.read('/learner-events')['items'], [])
        public = json.dumps(result, ensure_ascii=False)
        for secret in ('synthetic-secret', 'private-endpoint', 'private-response'):
            self.assertNotIn(secret, public)
        retried = self.queue()
        self.assertNotEqual(retried['job_id'], queued['job_id'])
        fresh, _ = self.execute(retried, dict(results=[]), complete(GOOD),complete(GOOD))
        self.assertEqual(fresh['status'], 'succeeded')
        self.assertEqual(self.read('/jobs/' + queued['job_id']), result)
        # Owner checks apply to both degraded jobs and their saved previews.
        with TestClient(self.app) as other:
            self.register(other)
            for path in ('/jobs/' + queued['job_id'], '/patches/' + patch['patch_id']):
                self.assertEqual(other.get('/api/v1' + path).status_code, 404)

    def test_nonretryable_auth_error_is_not_relabelled_retryable(self):
        result, _ = self.execute(self.queue(), dict(results=[]), self.upstream(401))
        self.assertEqual(result['status'], 'degraded')
        self.assertEqual(result['error']['code'], 'JOB_FAILED')
        self.assertFalse(result['error']['retryable'])

    def test_model_timeout_and_search_failure_have_different_outcomes(self):
        result, _ = self.execute(self.queue(), dict(results=[]), TimeoutError('private-endpoint'))
        self.assertEqual(result['status'], 'degraded')
        self.assertEqual(result['error']['code'], 'ALGORITHM_TIMEOUT')
        result, transport = self.execute(self.queue(), self.upstream(429))
        self.assertEqual(result['status'], 'failed')
        self.assertIsNone(result['result_patch_id'])
        self.assertEqual(result['error']['code'], 'RATE_LIMITED')
        self.assertTrue(result['error']['retryable'])
        self.assertEqual(len(transport.calls), 1)

    def test_bad_shape_after_repair_is_failed_not_a_saved_skeleton(self):
        result, transport = self.execute(self.queue(), dict(results=[]), *[complete({'nodes':[], 'edges':[]})]*4)
        self.assertEqual(result['status'], 'failed')
        self.assertIsNone(result['result_patch_id'])
        self.assertEqual(result['error']['code'], 'INVALID_GRAPH')
        self.assertFalse(result['error']['retryable'])
        self.assertEqual(len(transport.calls), 5)
        with self.app.state.db.transaction() as s:
            self.assertEqual(s.scalar(select(func.count()).select_from(Patch).where(Patch.goal_id == self.goal['goal_id'])), 0)

    def test_valid_model_candidate_is_successful_but_still_pending(self):
        result, _ = self.execute(self.queue(), dict(results=[]), complete(GOOD),complete(GOOD))
        self.assertEqual(result['status'], 'succeeded')
        self.assertIsNone(result['error'])
        self.assertEqual(self.read('/patches/' + result['result_patch_id'])['validation']['semantic'], 'pending')

    def test_offline_missing_provider_is_explicit_degraded_preview(self):
        result, transport = self.execute(self.queue(), adapter=create_adapter('member_b_offline', enable_mock=False))
        self.assertEqual(result['status'], 'degraded')
        self.assertEqual(result['error']['code'], 'SOURCE_INSUFFICIENT')
        self.assertFalse(result['error']['retryable'])
        self.assertEqual(transport.calls, [])

    def test_expansion_keeps_upstream_error_and_existing_graph_and_progress(self):
        result, _ = self.execute(self.queue(), adapter=MockAlgorithmAdapter())
        published = self.write('/patches/' + result['result_patch_id'] + '/accept',
            dict(base_goal_version=self.goal['goal_version'], base_graph_version=0, acknowledge_warnings=True))
        self.assertEqual(published.status_code, 200, published.text)
        original = self.read('/goals/' + self.goal['goal_id'] + '/graph')
        node = original['nodes'][0]
        self.assertEqual(self.write('/learner-events', dict(goal_id=self.goal['goal_id'], node_id=node['node_id'], scope=node['scope'], note='合成自述', occurred_at='2026-10-06T00:00:00Z', supersedes_event_id=None)).status_code, 201)
        events = self.read('/learner-events')
        response = self.write('/goals/' + self.goal['goal_id'] + '/patch-proposals', dict(
            base_goal_version=self.goal['goal_version'], base_graph_version=1, kind='expand', node_id=node['node_id'],
            instruction='合成细分', source_goal_id=None, target_graph_version=None))
        self.assertEqual(response.status_code, 202, response.text)
        failure, _ = self.execute(response.json(), dict(results=[]), self.upstream(429))
        self.assertEqual(failure['status'], 'failed')
        self.assertEqual(failure['error']['code'], 'RATE_LIMITED')
        self.assertTrue(failure['error']['retryable'])
        self.assertEqual(self.read('/goals/' + self.goal['goal_id'] + '/graph'), original)
        self.assertEqual(self.read('/learner-events'), events)


class JobOutcomeTests(JobOutcomeCases, unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        legacy=patch('skillsmap.integrations.ai_provider.GLMGraphProvider.incremental_output',False)
        legacy.start();self.addCleanup(legacy.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.initialize('sqlite:///' + str(Path(directory.name)/'jobs.sqlite'), directory.name, create_tables=True)


if __name__ == '__main__': unittest.main()
