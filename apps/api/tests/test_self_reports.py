"""Append-only self-report workflow through HTTP; all inputs are synthetic."""
import tempfile
import unittest
import uuid
from copy import deepcopy
from pathlib import Path
from fastapi.testclient import TestClient
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
from skillsmap.models.entities import Base, Goal, GraphVersion
from skillsmap.core.errors import timestamp
from skillsmap.services.jobs import run_once

SPEC = dict(title="合成学习目标", domain="测试", purpose="验收记录", current_level="入门",
    explanation_preference="举例", boundary=dict(included_topics=["测试"], excluded_topics=[], target_depth="basic", notes=""))

class TwoPartAdapter(MockAlgorithmAdapter):
    def propose(self, payload):
        patch = super().propose(payload)
        patch['operations'][0]['value']['scope']['coverage'] = ['概念', '练习']
        return patch

class SelfReportCases:
    def initialize(self, url, create_tables=False):
        self.settings = Settings(url, run_worker=False, enable_mock=True, algorithm_adapter='mock')
        self.app = create_app(self.settings)
        self.addCleanup(self.app.state.db.engine.dispose)
        if create_tables: Base.metadata.create_all(self.app.state.db.engine)
        self.client = TestClient(self.app, client=(uuid.uuid4().hex, 50000))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        csrf = self.client.get('/api/v1/auth/session').json()['csrf_token']
        response = self.client.post('/api/v1/auth/register', json=dict(username='report_'+uuid.uuid4().hex[:16], password='Synthetic-password-2026'),
            headers={'Origin': 'http://127.0.0.1:5173', 'X-CSRF-Token': csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()['csrf_token']
        g = self.write('/goals', SPEC).json()
        g = self.write('/goals/'+g['goal_id'], dict(base_goal_version=1, spec=SPEC, confirm=True), 'PATCH').json()
        response = self.write('/goals/'+g['goal_id']+'/generation-jobs', dict(base_goal_version=g['goal_version'],base_graph_version=0))
        self.assertEqual(response.status_code,202,response.text)
        job = response.json()
        self.assertTrue(run_once(self.app.state.db, adapter=TwoPartAdapter(), settings=self.settings))
        job = self.client.get('/api/v1/jobs/'+job['job_id']).json()
        response = self.write('/patches/'+job['result_patch_id']+'/accept', dict(base_goal_version=g['goal_version'],base_graph_version=0,acknowledge_warnings=True))
        self.assertEqual(response.status_code, 200, response.text)
        self.graph = response.json()
        node = self.graph['nodes'][0]
        self.body = dict(goal_id=g['goal_id'], node_id=node['node_id'], scope=node['scope'], note='合成学习说明',
            occurred_at='2026-10-06T00:00:00Z',supersedes_event_id=None)

    def write(self, path, body, method='POST', key=None):
        return self.client.request(method,'/api/v1'+path,json=body,headers={'Origin':'http://127.0.0.1:5173',
            'X-CSRF-Token':self.csrf,'Idempotency-Key':key or uuid.uuid4().hex})

    def report(self, body=None, key=None):
        response = self.write('/learner-events', body or self.body, key=key)
        self.assertEqual(response.status_code,201,response.text)
        return response.json()

    def records(self): return self.client.get('/api/v1/learner-events').json()['items']

    def test_partial_correction_chain_and_idempotent_replay_preserve_original(self):
        old = self.report()
        narrow = {**deepcopy(self.body), 'scope':{**self.body['scope'],'coverage':['概念']}, 'note':'合成更正：只学习概念','supersedes_event_id':old['event_id']}
        current = self.report(narrow,'same-operation')
        self.assertEqual(self.report(narrow,'same-operation'),current)
        stale = self.write('/learner-events',narrow)
        self.assertEqual(stale.status_code,409,stale.text)
        self.assertEqual(stale.json()['code'],'VERSION_CONFLICT')
        restored = self.report({**self.body,'supersedes_event_id':current['event_id']})
        self.assertEqual(len(self.records()),3)
        self.assertIn(old,self.records())
        self.assertEqual(restored['assessment'],None)
        self.assertEqual(self.client.get('/api/v1/goals/'+self.body['goal_id']+'/graph').json(),self.graph)

    def test_unaligned_report_and_correction_never_get_assessment(self):
        body = {**deepcopy(self.body), 'node_id':None,'scope':dict(capability_id=None,coverage=['Python读取CSV'],depth='unspecified',context='学习自述')}
        old = self.report(body)
        new = self.report({**body,'note':'完成一次合成练习','supersedes_event_id':old['event_id']})
        self.assertIsNone(new['node_id'])
        self.assertIsNone(new['scope']['capability_id'])
        self.assertIsNone(new['assessment'])
        self.assertEqual(len(self.records()),2)

    def test_old_scope_can_be_corrected_after_graph_identity_changes(self):
        old = self.report()
        newer = deepcopy(self.graph)
        newer['graph_version'] = 2
        newer['nodes'][0]['scope']['capability_id'] = 'synthetic-new-identity'
        with self.app.state.db.transaction() as session:
            goal = session.get(Goal,self.body['goal_id'])
            goal.graph_version = 2
            session.add(GraphVersion(id=f'{goal.id}:2',goal_id=goal.id,version=2,data=newer,created_at=timestamp()))
        corrected = self.report({**self.body,'supersedes_event_id':old['event_id'],'note':'合成历史范围更正'})
        self.assertEqual(corrected['scope'],old['scope'])
        self.assertEqual(corrected['assessment'],None)
        self.assertEqual(self.client.get('/api/v1/goals/'+self.body['goal_id']+'/graph').json(),newer)

    def test_blank_duplicate_forged_fields_and_capability_rejected_without_writes(self):
        for invalid in (
            {**self.body,'note':'   '},
            {**self.body,'scope':{**self.body['scope'],'coverage':['概念','概念']}},
            {**self.body,'scope':{**self.body['scope'],'coverage':[' ']}},
            {**self.body,'assessment':{'result':'passed'}},
            {**self.body,'scope':{**self.body['scope'],'capability_id':'forged'}},
            {**self.body,'node_id':None,'scope':{**self.body['scope'],'capability_id':'forged'}},
        ):
            response = self.write('/learner-events',invalid)
            self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(self.records(),[])

    def test_foreign_or_different_goal_correction_is_rejected(self):
        old = self.report()
        self.assertEqual(self.write('/learner-events',{**self.body,'supersedes_event_id':'unknown'}).status_code,404)
        other = self.write('/goals',SPEC).json()
        response = self.write('/learner-events',{**self.body,'goal_id':other['goal_id'],'node_id':None,'supersedes_event_id':old['event_id']})
        self.assertEqual(response.status_code,422,response.text)
        # A separate account cannot even address this goal/event.
        with TestClient(self.app,client=(uuid.uuid4().hex,50000)) as stranger:
            csrf = stranger.get('/api/v1/auth/session').json()['csrf_token']
            stranger.post('/api/v1/auth/register',json=dict(username='other_'+uuid.uuid4().hex[:16],password='Synthetic-password-2026'),headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':csrf})
            csrf = stranger.get('/api/v1/auth/session').json()['csrf_token']
            r = stranger.post('/api/v1/learner-events',json={**self.body,'supersedes_event_id':old['event_id']},headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':csrf,'Idempotency-Key':uuid.uuid4().hex})
            self.assertEqual(r.status_code,404,r.text)
        self.assertEqual(self.records(),[old])

class SelfReportTests(SelfReportCases,unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.initialize('sqlite:///'+str(Path(directory.name)/'reports.sqlite'),True)
