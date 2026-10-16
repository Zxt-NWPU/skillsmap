"""Public diagnostics compatibility; synthetic records, no model/network."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from skillsmap.core.contracts import validate
from skillsmap.integrations.execution_trace import ExecutionTrace,public_execution
from skillsmap.services.agent_conversations import run_view
from skillsmap.services.jobs import job_payload
from skillsmap.models.entities import AgentRun,AgentConversation
import test_agent_tasks_context as fixtures


def trace():
    return dict(max_model_calls=6,model_calls=2,steps=[dict(stage='planning',attempt=1,status='failed',
        codes=['practice_feedback','no_changes','learning_scope'],reasoning_text='合成第三方过程',reasoning_truncated=False)])


class ExecutionProjectionTests(unittest.TestCase):
    def test_live_and_legacy_projection_keep_status_text_and_raw_history(self):
        original=trace();before=deepcopy(original);value=public_execution(original)
        validate(value,'ExecutionTrace');self.assertEqual(original,before)
        self.assertEqual(value['steps'][0]['codes'],['learning_scope','schema'])
        self.assertEqual(value['steps'][0]['status'],'failed')
        self.assertEqual(value['steps'][0]['reasoning_text'],original['steps'][0]['reasoning_text'])
        live=ExecutionTrace(6);live.record('planning',1,'failed',['practice_form','practice_feedback','no_changes'])
        validate(live.public(1),'ExecutionTrace')
        self.assertEqual(live.public()['steps'][0]['codes'],['learning_scope','schema'])

    def test_stored_run_job_and_message_read_through_normal_http(self):
        f=fixtures.AgentTaskContextTests('runTest');f.setUp();self.addCleanup(f.tearDown)
        c=f.queue(f.start())
        with f.app.state.db.transaction() as s:
            row=s.get(AgentRun,c['runs'][0]['run_id'])
            row.data={**row.data,'public':{**row.data['public'],'execution':trace()}}
            thread=s.get(AgentConversation,c['conversation_id'])
            thread.data={**thread.data,'messages':[*thread.data['messages'],dict(message_id='legacy-assistant',role='assistant',
                content='合成历史回复',node_id=None,context_title=None,created_at=thread.updated_at,actions=[],execution=trace())]}
        response=f.client.get('/api/v1/agent-conversations/'+c['conversation_id'])
        self.assertEqual(response.status_code,200,response.text)
        value=response.json();validate(value,'AgentConversation')
        self.assertEqual(value['runs'][0]['execution']['steps'][0]['codes'],['learning_scope','schema'])
        self.assertEqual(value['messages'][-1]['execution']['steps'][0]['codes'],['learning_scope','schema'])
        with f.app.state.db.read() as s:
            saved=s.get(AgentRun,c['runs'][0]['run_id']);self.assertEqual(saved.data['public']['execution'],trace())
            thread=s.get(AgentConversation,c['conversation_id']);self.assertEqual(thread.data['messages'][-1]['execution'],trace())
        # Job and terminal message paths use the same read-only projection.
        job=SimpleNamespace(id='j',goal_id='g',status='failed',result_patch_id=None,error=None,
            payload=dict(execution=trace()))
        projected=job_payload(job);validate(projected['execution'],'ExecutionTrace')
        self.assertEqual(job.payload['execution'],trace())

    def test_all_shared_public_codes_stay_unchanged(self):
        from skillsmap.core.contracts import shared
        allowed=shared.SCHEMA['$defs']['ExecutionStep']['properties']['codes']['items']['enum']
        from skillsmap.integrations.execution_trace import public_codes
        for code in allowed:self.assertEqual(public_codes([code]),[code])


if __name__=='__main__':unittest.main()
