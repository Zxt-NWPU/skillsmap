"""Isolated HTTP/DB and child-process locks. No external provider calls."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Thread
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'apps/api/src'))
from fastapi.testclient import TestClient
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.process_permit import process_permit
from skillsmap.services.jobs import run_once
import test_job_outcomes as fixtures
from test_job_outcomes import complete, GOOD


class RequestReliabilityTests(unittest.TestCase):
    initialize = fixtures.JobOutcomeCases.initialize
    register = fixtures.JobOutcomeCases.register
    write = fixtures.JobOutcomeCases.write
    read = fixtures.JobOutcomeCases.read
    queue = fixtures.JobOutcomeCases.queue

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.initialize('sqlite:///' + (self.directory / 'test.sqlite').as_posix(), directory.name, create_tables=True)

    def cancel(self, job, key=None):
        return self.write('/jobs/' + job['job_id'] + '/cancel', {}, key=key)

    def test_queued_cancel_is_idempotent_and_owner_isolated(self):
        job = self.queue()
        response = self.cancel(job, 'cancel-one')
        self.assertEqual(response.status_code, 200)
        value = response.json(); validate(value, 'Job')
        self.assertEqual(value['status'], 'cancelled')
        self.assertEqual(self.cancel(job, 'cancel-one').json(), value)
        self.assertEqual(self.cancel(job).json(), value)
        self.assertFalse(run_once(self.app.state.db, settings=self.settings))
        self.assertEqual(self.read('/learner-events')['items'], [])
        self.assertEqual(self.read('/goals/' + self.goal['goal_id'])['graph_version'], 0)
        with TestClient(self.app) as other:
            self.register(other)
            csrf = other.get('/api/v1/auth/session').json()['csrf_token']
            response = other.post('/api/v1/jobs/' + job['job_id'] + '/cancel', json={},
                headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':csrf,'Idempotency-Key':'other'})
            self.assertEqual(response.status_code,404)

    def test_cancel_requires_csrf_and_shared_empty_body(self):
        job = self.queue()
        response = self.client.post('/api/v1/jobs/' + job['job_id'] + '/cancel',json={})
        self.assertEqual(response.status_code,403)
        response = self.write('/jobs/' + job['job_id'] + '/cancel',{'force':True})
        self.assertEqual(response.status_code,422)
        self.assertEqual(self.read('/jobs/' + job['job_id'])['status'],'queued')
        self.assertEqual(self.cancel(job).status_code,200)  # Explicit fixture cleanup for reused PG schemas.

    def blocked_run(self, stage):
        job, entered, release = self.queue(), Event(), Event()
        calls, failures = [], []
        def opener(request,timeout):
            calls.append(request.full_url)
            is_search = request.full_url.endswith('/v1/search')
            if (stage == 'search' and is_search) or (stage == 'text' and not is_search):
                entered.set()
                if not release.wait(10): raise TimeoutError()
            response = io.BytesIO(json.dumps(dict(results=[]) if is_search else complete(GOOD)).encode())
            response.status = 200
            return response
        original = AIRuntime.__init__
        def initialize(runtime,settings,**kwargs): original(runtime,settings,opener=opener)
        def execute():
            try: run_once(self.app.state.db,settings=self.settings)
            except Exception as error: failures.append(type(error).__name__)
        with patch.object(AIRuntime,'__init__',initialize):
            thread = Thread(target=execute)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.cancel(job).status_code,200)
            finally:
                release.set(); thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(failures,[])
        self.assertEqual(self.read('/jobs/' + job['job_id'])['status'],'cancelled')
        self.assertEqual(self.read('/goals/' + self.goal['goal_id'] + '/patch-proposals'),[])
        self.assertEqual(self.read('/learner-events')['items'],[])
        return calls

    def test_cancel_search_prevents_text(self):
        self.assertEqual(len(self.blocked_run('search')),1)

    def test_cancel_text_discards_late_candidate(self):
        self.assertEqual(len(self.blocked_run('text')),2)

    def test_completed_candidate_cannot_be_cancelled(self):
        job = self.queue()
        run_once(self.app.state.db,adapter=create_adapter('mock',enable_mock=True),settings=self.settings)
        done = self.read('/jobs/' + job['job_id'])
        self.assertEqual(done['status'],'succeeded')
        self.assertEqual(self.cancel(job).status_code,409)
        self.assertEqual(self.read('/jobs/' + job['job_id']),done)

    def test_diagnostic_retry_after_bounds_and_no_raw_provider_data(self):
        for code,reason,stage,header in [(429,'quota','text','9999'),(401,'auth','vision','private'),(500,'network','search','1')]:
            def opener(request,timeout):
                raise HTTPError('private-endpoint',code,'private-key',{'Retry-After':header},io.BytesIO(b'private-response'))
            runtime=AIRuntime(self.settings,opener=opener)
            endpoint=self.settings.workbuddy_base_url+('/search' if stage=='search' else '/chat/completions')
            with self.assertRaises(ApiFailure) as caught:
                runtime._post(endpoint,'synthetic',{},label='测试',stage=stage)
            public = caught.exception.body('synthetic-request'); validate(public,'ApiError')
            self.assertEqual(public['reason'],reason); self.assertEqual(public['stage'],stage)
            if code == 429: self.assertEqual(public['retry_after_seconds'],300)
            else: self.assertNotIn('retry_after_seconds',public)
            for secret in ['private-endpoint','private-key','private-response']:
                self.assertNotIn(secret,json.dumps(public))

    def test_busy_process_does_not_search_or_count_and_crash_releases_lock(self):
        lock = self.directory / 'shared.lock'
        script = "import sys,time;from skillsmap.integrations.process_permit import process_permit\nwith process_permit(sys.argv[1]):\n print('ready',flush=True);time.sleep(20)"
        env = {**os.environ,'PYTHONPATH':str(ROOT / 'apps/api/src')}
        process = subprocess.Popen([sys.executable,'-c',script,str(lock)],env=env,stdout=subprocess.PIPE,text=True)
        try:
            self.assertEqual(process.stdout.readline().strip(),'ready')
            settings = Settings('sqlite://',ai_enabled=True,workbuddy_api_key='synthetic',
                ai_lock_path=str(lock),ai_budget_path=str(self.directory/'no-budget.sqlite'))
            calls=[]
            with self.assertRaises(ApiFailure) as caught:
                AIRuntime(settings,opener=lambda *a,**k:calls.append(a)).search('合成查询')
            self.assertEqual(caught.exception.reason,'busy')
            self.assertFalse((self.directory/'no-budget.sqlite').exists()); self.assertEqual(calls,[])
        finally:
            process.terminate(); process.wait(timeout=5); process.stdout.close()
        # Windows may signal a terminated process just before its file-lock
        # cleanup completes. Require bounded release, not a zero-ms scheduler
        # coincidence. No production admission/model/search retries are added.
        import time
        deadline=time.monotonic()+0.5
        while True:
            try:
                with process_permit(lock): pass
                break
            except ApiFailure as error:
                if error.reason!='busy' or time.monotonic()>=deadline:raise
                time.sleep(0.01)

    def test_http_retry_after_header(self):
        def opener(request,timeout): raise HTTPError('private',429,'private',{'Retry-After':'2'},None)
        self.app.state.ai.runtime = AIRuntime(self.settings,opener=opener)
        payload=dict(message='合成问题',history=[],images=[],use_search=False,search_query=None,
            explanation_preference='',goal_id=None,node_id=None,context=None)
        response=self.write('/ai/chat',payload)
        self.assertEqual(response.status_code,429); self.assertEqual(response.headers['Retry-After'],'2')
        validate(response.json(),'ApiError')


if __name__ == '__main__': unittest.main()
