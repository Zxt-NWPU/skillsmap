"""Durable background, cancellation, compaction and full-data pagination; no network."""
import copy
import json
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from dataclasses import replace
from pathlib import Path
import unittest
import os
import subprocess
import sys
import time
import test_agent_conversations as fixtures
from skillsmap.models.entities import AgentRun,AgentConversation,UserMemory
from skillsmap.services.agent_tasks import run_once
from skillsmap.services.agent_context import validate_summary
from skillsmap.services.personal_memory import retrieve
from skillsmap.core.errors import ApiFailure
from skillsmap.core.contracts import validate


class AgentTaskContextTests(unittest.TestCase):
    setUp=fixtures.AgentConversationTests.setUp
    tearDown=fixtures.AgentConversationTests.tearDown
    login=fixtures.AgentConversationTests.login
    write=fixtures.AgentConversationTests.write
    start=fixtures.AgentConversationTests.start
    send=fixtures.AgentConversationTests.send
    get=fixtures.AgentConversationTests.get
    def seed_history(self,c,count):
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id'])
            row.data={**row.data,'messages':[dict(message_id=f'message-{i}',role='user' if i%2==0 else 'assistant',
                content='零基础，不要机器学习' if i==0 else f'合成第{i}轮',node_id=None,context_title=None,
                created_at='2026-01-01T00:00:00Z',actions=[]) for i in range(count)]}

    def queue(self,c,**changes):
        response=self.send(c,'合成后台请求',background=True,**changes)
        self.assertEqual(response.status_code,202,response.text)
        return response.json()

    def test_background_ack_restore_and_idempotency_without_http_bound_execution(self):
        c=self.start();next=self.queue(c)
        self.assertEqual(next['runs'][0]['status'],'running')
        with patch.object(self.app.state.agent,'reply',return_value=fixtures.proposal()) as model:
            self.assertEqual(model.call_count,0)
            self.assertEqual(self.get(c)['runs'][0]['status'],'running')
            self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
            self.assertFalse(run_once(self.app.state.db,self.app.state.agent))
            self.assertEqual(model.call_count,1)
        final=self.get(c)
        self.assertEqual(final['runs'][0]['status'],'completed');self.assertEqual(len(final['messages']),2)
        validate(final,'AgentConversation')

    def test_only_one_worker_claim_and_stop_rejects_late_result(self):
        c=self.queue(self.start());entered=Event();release=Event()
        def slow(*args,**kwargs):entered.set();release.wait(5);return fixtures.proposal()
        with patch.object(self.app.state.agent,'reply',side_effect=slow):
            with ThreadPoolExecutor(2) as pool:
                running=pool.submit(run_once,self.app.state.db,self.app.state.agent)
                self.assertTrue(entered.wait(2))
                self.assertFalse(run_once(self.app.state.db,self.app.state.agent))
                response=self.write('/agent-runs/'+c['runs'][0]['run_id']+'/stop',{})
                self.assertEqual(response.status_code,200);release.set();self.assertTrue(running.result(4))
        final=self.get(c);self.assertEqual(final['runs'][0]['status'],'cancelled');self.assertEqual(len(final['messages']),1)

    def test_uncertain_call_is_failed_without_retry_and_checkpoint_resumes_without_model(self):
        c=self.queue(self.start())
        with self.app.state.db.transaction() as s:
            row=s.get(AgentRun,c['runs'][0]['run_id']);row.data={**row.data,'public':{**row.data['public'],'model_calls':1}}
        with patch.object(self.app.state.agent,'reply',side_effect=AssertionError('must not repeat unknown call')):
            self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
        final=self.get(c);self.assertEqual(final['runs'][0]['status'],'failed')
        fresh=self.queue(final)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentRun,fresh['runs'][-1]['run_id']);row.data={**row.data,'_task':{**row.data['_task'],'output':fixtures.proposal()},'public':{**row.data['public'],'model_calls':1}}
        with patch.object(self.app.state.agent,'reply',side_effect=AssertionError('saved output must be reused')):
            self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
        self.assertEqual(self.get(c)['runs'][-1]['status'],'completed')

    def test_long_conversation_compacts_and_original_history_is_pageable(self):
        c=self.start();self.seed_history(c,202)
        result=self.send(c,'继续原目标')
        self.assertEqual(result.status_code,200,result.text);data=result.json()
        self.assertEqual(data['message_count'],204);self.assertEqual(len(data['messages']),120)
        self.assertEqual(data['context_compaction']['basis'],'extractive')
        response=self.client.get('/api/v1/agent-conversations/'+c['conversation_id']+'/messages',params={'before':data['history_before'],'limit':120})
        self.assertEqual(response.status_code,200,response.text);page=response.json();validate(page,'AgentMessagePage')
        self.assertEqual(page['items'][0]['content'],'零基础，不要机器学习');self.assertEqual(page['total'],204)
        self.assertIsNone(page['next_cursor'])

    def test_model_compaction_uses_review_and_quote_validation_without_replaying_reasoning(self):
        from test_ai_integration import Transport,completion
        from skillsmap.integrations.ai_provider import AIRuntime
        from skillsmap.services.agent_conversations import AgentConversationService
        c=self.start();self.seed_history(c,24)
        summary={'entries':[dict(kind='boundary',content='零基础，排除机器学习',quotes=[dict(message_id='message-0',text='零基础，不要机器学习')])]}
        transport=Transport(completion(json.dumps(summary)),completion(json.dumps(summary)),completion(json.dumps(fixtures.proposal()['plan'])),completion(json.dumps(fixtures.proposal()['plan'])))
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,
                         ai_budget_path=str(Path(self.temp.name)/'compact-budget.db'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'继续',autonomous=True)
        self.assertEqual(response.status_code,200,response.text);result=response.json()
        self.assertEqual(result['context_compaction']['basis'],'model');self.assertEqual(result['runs'][0]['model_calls'],4)
        self.assertEqual([step['stage'] for step in result['runs'][0]['execution']['steps']][:2],['compression','compression'])
        data=json.loads(transport.requests[2][1]['messages'][1]['content'])
        self.assertEqual(data['context_summary'],summary['entries'])
        with self.assertRaises(ApiFailure):validate_summary({'entries':[dict(summary['entries'][0],quotes=[dict(message_id='invented',text='精通Python')])]},dict(previous={},messages=[],deleted_quotes=[]))

    def test_memory_and_conversation_queries_find_old_entries_and_page_without_duplicates(self):
        c=self.start();stamp=datetime(2026,1,1,tzinfo=timezone.utc)
        with self.app.state.db.transaction() as s:
            source=s.get(AgentConversation,c['conversation_id']);owner=source.owner_id
            for i in range(1001):
                id=f'memory-{i}';at=(stamp+timedelta(seconds=i)).isoformat().replace('+00:00','Z')
                content='黎曼曲率张量' if i==0 else f'合成记忆{i}';tags=['旧标签'] if i==350 else ['通用']
                data=dict(memory_id=id,memory_version=1,status='active',content=content,tags=tags,kind='ability',quotes=[content],evidence_status='unverified',conversation_id=source.id,goal_id=None,created_at=at,updated_at=at,origin='agent')
                s.add(UserMemory(id=id,owner_id=owner,status='active',version=1,data=data,updated_at=at))
            for i in range(201):
                s.add(AgentConversation(id=f'thread-{i}',owner_id=owner,goal_id=None,version=1,data={**copy.deepcopy(source.data),'title':'旧测试课程' if i==0 else f'新会话{i}'},updated_at=(stamp+timedelta(seconds=i)).isoformat()))
        with self.app.state.db.transaction() as s:
            self.assertEqual(retrieve(s,owner,'黎曼曲率张量')[0]['memory_id'],'memory-0')
        response=self.client.get('/api/v1/memories',params={'paged':True,'tag':'旧标签'});self.assertEqual(response.status_code,200);self.assertEqual(response.json()['total'],1)
        first=self.client.get('/api/v1/memories?paged=true&limit=50').json();validate(first,'MemoryPage')
        second=self.client.get('/api/v1/memories',params={'paged':True,'limit':50,'before':first['next_cursor']}).json()
        self.assertEqual(first['total'],1001);self.assertFalse({m['memory_id'] for m in first['items']} & {m['memory_id'] for m in second['items']})
        self.assertEqual(self.client.get('/api/v1/memories',params={'paged':True,'q':'new','before':first['next_cursor']}).status_code,422)
        threads=self.client.get('/api/v1/agent-conversations/catalog',params={'paged':True,'q':'旧测试课程'}).json();self.assertEqual(threads['total'],1)
        validate(threads,'ConversationPage')

    def test_sse_terminal_replay_is_owned_and_does_not_run_inference(self):
        c=self.queue(self.start());run=c['runs'][0]['run_id']
        self.write('/agent-runs/'+run+'/stop',{})
        with patch.object(self.app.state.agent,'reply',side_effect=AssertionError('read must not infer')):
            response=self.client.get('/api/v1/agent-runs/'+run+'/events')
        self.assertEqual(response.status_code,200);self.assertIn('event: progress',response.text)
        self.assertIn('"status":"cancelled"',response.text)
        revision=next(line[4:] for line in response.text.splitlines() if line.startswith('id: '))
        self.assertEqual(self.client.get('/api/v1/agent-runs/'+run+'/events',headers={'Last-Event-ID':revision}).text,'')
        from fastapi.testclient import TestClient
        other=TestClient(self.app);self.login(other)
        self.assertEqual(other.get('/api/v1/agent-runs/'+run+'/events').status_code,404)

    def test_context_bad_model_summaries_fall_back_and_long_messages_trigger_compaction(self):
        from skillsmap.services.agent_context import compact,context_input
        from test_ai_integration import Transport,completion
        from skillsmap.integrations.ai_provider import AIRuntime
        c=self.start();self.seed_history(c,6)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);messages=copy.deepcopy(row.data['messages'])
            for m in messages:m['content']='合成长消息'*3000
            source=context_input(s,row.owner_id,messages)
            self.assertTrue(source['messages']);self.assertLessEqual(sum(len(m['content']) for m in source['history']),24000)
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'bad-summary.db'))
        runtime=AIRuntime(settings,opener=Transport(completion('{}'),completion('{}')))
        with runtime.operation(model_calls=2,search_calls=0):checkpoint,calls=compact(runtime,source)
        self.assertEqual(calls,2);self.assertEqual(checkpoint['basis'],'extractive')

    def test_queue_rejects_provider_identity_changes_before_dispatch(self):
        c=self.queue(self.start())
        with self.app.state.db.transaction() as s:
            row=s.get(AgentRun,c['runs'][0]['run_id']);row.data={**row.data,'_task':{**row.data['_task'],'provider':'other-provider'}}
        with patch.object(self.app.state.agent,'reply',side_effect=AssertionError('changed identity must not dispatch')):
            self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
        self.assertEqual(self.get(c)['runs'][0]['status'],'failed')

    def test_legacy_stale_run_expires_without_replaying_old_http_work(self):
        c=self.queue(self.start())
        with self.app.state.db.transaction() as s:
            row=s.get(AgentRun,c['runs'][0]['run_id']);data=copy.deepcopy(row.data);data.pop('_task');row.data=data;row.updated_at='2000-01-01T00:00:00Z'
        with patch.object(self.app.state.agent,'reply',side_effect=AssertionError('legacy must not replay')):
            self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
        self.assertEqual(self.get(c)['runs'][0]['status'],'failed')

    def test_busy_admission_before_any_external_call_defers_without_failed_message(self):
        c=self.queue(self.start())
        with patch.object(self.app.state.agent,'reply',side_effect=ApiFailure('RATE_LIMITED','busy',429,True,stage='admission',reason='busy')):
            self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
        self.assertEqual(self.get(c)['runs'][0]['status'],'running');self.assertFalse(run_once(self.app.state.db,self.app.state.agent))
        with self.app.state.db.transaction() as s:
            row=s.get(AgentRun,c['runs'][0]['run_id']);row.data={**row.data,'_task':{**row.data['_task'],'lease_until':0}}
        with patch.object(self.app.state.agent,'reply',return_value=fixtures.proposal()):self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
        self.assertEqual(self.get(c)['runs'][0]['status'],'completed')

    def test_deleted_quote_cannot_return_inside_a_longer_summary_quote(self):
        source=dict(previous={},messages=[dict(message_id='old-user',role='user',content='我会Python，喜欢代码例子')],deleted_quotes=['我会Python'])
        value={'entries':[dict(kind='progress',content='会Python',quotes=[dict(message_id='old-user',text='我会Python，喜欢代码例子')])]}
        with self.assertRaises(ApiFailure):validate_summary(value,source)

    def test_worker_process_loss_and_expired_lease_can_resume_without_http(self):
        c=self.queue(self.start());marker=Path(self.temp.name)/'claimed.txt'
        program='''import sys,time
from pathlib import Path
from skillsmap.core.config import Settings
from skillsmap.repositories.database import Database
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.services.agent_tasks import run_once
db=Database(sys.argv[1]);service=AgentConversationService(Settings(database_url=sys.argv[1],ai_enabled=False,run_worker=False),db=db)
def waiting(*args,**kwargs):
 Path(sys.argv[2]).write_text('claimed');time.sleep(60)
service.reply=waiting
run_once(db,service)
'''
        env={**os.environ,'PYTHONPATH':os.pathsep.join(str(Path.cwd()/p) for p in ('apps/api/src','apps/api/tests','algorithms/src','.'))}
        error_log=Path(self.temp.name)/'synthetic-worker-error.txt'
        errors=error_log.open('w',encoding='utf8')
        process=subprocess.Popen([sys.executable,'-c',program,self.app.state.settings.database_url,str(marker)],env=env,stdout=subprocess.DEVNULL,stderr=errors)
        try:
            deadline=time.monotonic()+10
            while not marker.exists() and process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
            errors.flush();self.assertTrue(marker.exists(),'Synthetic worker did not claim the run: '+error_log.read_text(encoding='utf8'))
            process.kill();process.wait(5)
            with self.app.state.db.transaction() as s:
                row=s.get(AgentRun,c['runs'][0]['run_id']);self.assertTrue(row.data['_task']['token'])
                # Advance the lease expiry explicitly; no 40-second test sleep.
                row.data={**row.data,'_task':{**row.data['_task'],'lease_until':0}}
            with patch.object(self.app.state.agent,'reply',return_value=fixtures.proposal()):self.assertTrue(run_once(self.app.state.db,self.app.state.agent))
            self.assertEqual(self.get(c)['runs'][0]['status'],'completed');self.assertEqual(len(self.get(c)['messages']),2)
        finally:
            if process.poll() is None:process.kill();process.wait(5)
            errors.close()
