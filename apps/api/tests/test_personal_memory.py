"""Owned memory and conversation management through real synthetic HTTP/SQL."""
import copy
import json
import unittest
import uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import select
import test_agent_conversations as conversation_fixture
from skillsmap.models.entities import UserMemory, AgentConversation
from skillsmap.services.personal_memory import retrieve, save, delete
from skillsmap.core.errors import ApiFailure
from skillsmap.core.contracts import validate


class PersonalMemoryTests(unittest.TestCase):
    setUp=conversation_fixture.AgentConversationTests.setUp
    tearDown=conversation_fixture.AgentConversationTests.tearDown
    login=conversation_fixture.AgentConversationTests.login
    write=conversation_fixture.AgentConversationTests.write
    start=conversation_fixture.AgentConversationTests.start
    send=conversation_fixture.AgentConversationTests.send
    get=conversation_fixture.AgentConversationTests.get
    goal=conversation_fixture.AgentConversationTests.goal

    def remember(self,c=None,quote='我会Python循环，喜欢代码例子',**changes):
        c=c or self.start()
        memory=dict(content='会写Python循环，偏好代码例子',tags=['Python','代码例子'],kind='ability',quotes=[quote],**changes)
        with patch.object(self.app.state.agent,'reply',return_value=conversation_fixture.proposal(memories=[memory])):
            response=self.send(c,quote,autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        items=self.client.get('/api/v1/memories').json()
        self.assertEqual(len(items),1);validate(items[0],'AgentMemory')
        return response.json(),items[0]

    def mutate(self,path,body,method='DELETE',client=None,key=None):
        client=client or self.client
        return client.request(method,'/api/v1'+path,json=body,headers={'Origin':'http://127.0.0.1:5173','X-CSRF-Token':client.get('/api/v1/auth/session').json()['csrf_token'],'Idempotency-Key':key or uuid.uuid4().hex})

    def test_unbound_summary_tags_and_retrieval_are_persistent_unverified(self):
        c,memory=self.remember()
        self.assertIsNone(memory['goal_id']);self.assertEqual(memory['evidence_status'],'unverified')
        self.assertEqual(self.client.get('/api/v1/memories?q=Python').json(),[memory])
        self.assertEqual(self.client.get('/api/v1/memories?q=摄影').json(),[])
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id'])
            self.assertEqual(retrieve(s,row.owner_id,'Python循环')[0]['memory_id'],memory['memory_id'])
        self.assertEqual(self.client.get('/api/v1/learner-events').json()['items'],[])

    def test_delete_is_idempotent_excluded_from_context_and_keeps_dialogue(self):
        c,memory=self.remember();original=copy.deepcopy(self.get(c)['messages'])
        path='/memories/'+memory['memory_id'];body={'base_memory_version':1}
        response=self.mutate(path,body,key='delete-one');self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['status'],'deleted')
        self.assertEqual(self.mutate(path,body,key='delete-one').json(),response.json())
        self.assertEqual(self.client.get('/api/v1/memories').json(),[])
        self.assertEqual(self.get(c)['messages'],original)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);self.assertEqual(retrieve(s,row.owner_id,'Python'),[])

    def test_other_owner_and_stale_deletion_are_rejected(self):
        c,m=self.remember()
        self.assertEqual(self.mutate('/memories/'+m['memory_id'],{'base_memory_version':8}).status_code,409)
        with TestClient(self.app) as other:
            self.login(other)
            self.assertEqual(other.get('/api/v1/memories').json(),[])
            self.assertEqual(self.mutate('/memories/'+m['memory_id'],{'base_memory_version':1},client=other).status_code,404)
            self.assertEqual(other.get('/api/v1/agent-conversations/catalog').json(),[])

    def test_model_cannot_save_invented_user_quote(self):
        c=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=conversation_fixture.proposal(memories=[dict(content='精通C++',tags=['C++'],kind='ability',quotes=['我精通C++'])])):
            response=self.send(c,'我想学习C++',autonomous=True)
        self.assertEqual(response.status_code,422)
        self.assertEqual(self.client.get('/api/v1/memories').json(),[])

    def test_deleted_memory_cannot_resurrect_from_old_history_or_inflight_response(self):
        c,m=self.remember();raw=m['quotes'][0]
        with self.app.state.db.transaction() as s:
            owner=s.get(AgentConversation,c['conversation_id']).owner_id
            snapshot=dict(conversation_id=c['conversation_id'],body={'message':'继续讲'},history=[{'role':'user','content':raw}],memories=[m])
            delete(s,owner,m['memory_id'],{'base_memory_version':1})
        with self.app.state.db.transaction() as s:
            self.assertEqual(save(s,owner,snapshot,[dict(content='旧能力',tags=['Python'],kind='ability',quotes=[raw],target_memory_id=m['memory_id'],base_memory_version=1)],None),[])
            self.assertEqual(save(s,owner,snapshot,[dict(content='旧能力',tags=['Python'],kind='ability',quotes=[raw])],None),[])

    def test_rename_archive_restore_versions_catalog_and_existing_messages(self):
        c,m=self.remember();path='/agent-conversations/'+c['conversation_id']
        response=self.mutate(path,{'base_conversation_version':c['conversation_version'],'title':'循环复习','archived':True},'PATCH')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['messages'],c['messages'])
        self.assertEqual(self.client.get('/api/v1/agent-conversations?unbound=true').json(),[])
        catalog=self.client.get('/api/v1/agent-conversations/catalog').json()
        self.assertEqual(catalog[0]['title'],'循环复习');self.assertTrue(catalog[0]['archived'])
        validate(catalog[0],'ConversationSummary');self.assertNotIn('messages',catalog[0])
        self.assertEqual(self.mutate(path,{'base_conversation_version':c['conversation_version'],'title':'旧窗口'},'PATCH').status_code,409)
        with TestClient(self.app) as other:
            self.login(other)
            self.assertEqual(self.mutate(path,{'base_conversation_version':response.json()['conversation_version'],'title':'偷改'},'PATCH',client=other).status_code,404)
        restored=self.mutate(path,{'base_conversation_version':response.json()['conversation_version'],'archived':False},'PATCH')
        self.assertEqual(restored.status_code,200)
        self.assertEqual(len(self.client.get('/api/v1/agent-conversations?unbound=true').json()),1)

    def test_model_quote_update_keeps_identity_and_checks_version(self):
        c,m=self.remember()
        updated=dict(content='循环需要帮助',tags=['Python','循环'],kind='ability',quotes=['循环还不太会'],target_memory_id=m['memory_id'],base_memory_version=m['memory_version'])
        with patch.object(self.app.state.agent,'reply',return_value=conversation_fixture.proposal(memories=[updated])):
            response=self.send(c,'循环还不太会',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        items=self.client.get('/api/v1/memories').json();self.assertEqual(len(items),1)
        self.assertEqual(items[0]['memory_id'],m['memory_id']);self.assertEqual(items[0]['memory_version'],2)

    def test_real_provider_reasoning_rounds_are_saved_without_replaying_as_context(self):
        from dataclasses import replace
        from pathlib import Path
        from test_ai_integration import Transport, completion
        from skillsmap.integrations.ai_provider import AIRuntime
        from skillsmap.services.agent_conversations import AgentConversationService
        c=self.start();first=completion(json.dumps(conversation_fixture.proposal()['plan']));second=copy.deepcopy(first)
        first['choices'][0]['message']['reasoning_content']='先理解学习边界。'
        second['choices'][0]['message']['reasoning_content']='复查示例是否准确。'
        transport=Transport(first,second)
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'reasoning.sqlite'))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'讲个例子',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        steps=response.json()['messages'][-1]['execution']['steps']
        self.assertEqual([s['reasoning_text'] for s in steps],['先理解学习边界。','复查示例是否准确。'])
        self.assertNotIn('先理解学习边界。',json.dumps(transport.requests[1][1],ensure_ascii=False))
        self.assertEqual(self.get(c)['messages'][-1]['execution']['steps'],steps)

    def test_same_goal_does_not_admit_unrelated_memories(self):
        goal=self.goal();c=self.start(goal['goal_id'])
        _,m=self.remember(c)
        with self.app.state.db.transaction() as s:
            owner=s.get(AgentConversation,c['conversation_id']).owner_id
            self.assertEqual(retrieve(s,owner,'摄影曝光',goal_id=goal['goal_id']),[])
            self.assertEqual(retrieve(s,owner,'Python循环',goal_id=goal['goal_id'])[0]['memory_id'],m['memory_id'])

    def test_memory_context_budget_preserves_whole_quotes_and_deduplicates(self):
        from skillsmap.services.personal_memory import context_memories
        _,m=self.remember()
        duplicate={**m,'memory_id':'same-content-another-id'}
        self.assertEqual(context_memories([m,duplicate]),[m])
        self.assertEqual(context_memories([m],char_budget=1),[])
        self.assertEqual(context_memories([m])[0]['quotes'],m['quotes'])

    def test_domain_memory_choice_keeps_shared_or_deletes_and_is_owner_scoped(self):
        for handling in ('keep_shared','delete'):
            goal=self.goal();c=self.start(goal['goal_id'])
            # Different exact contents avoid the existing duplicate-content path.
            quote='基础'+handling
            with patch.object(self.app.state.agent,'reply',return_value=conversation_fixture.proposal(memories=[dict(content=quote,tags=['基础'],kind='ability',quotes=[quote])])):
                self.assertEqual(self.send(c,quote,autonomous=True).status_code,200)
            path='/goals/'+goal['goal_id'];impact=self.client.get('/api/v1'+path+'/memory-impact').json()
            self.assertEqual(impact['count'],1);validate(impact,'GoalMemoryImpact')
            with TestClient(self.app) as other:
                self.login(other)
                self.assertEqual(other.get('/api/v1'+path+'/memory-impact').status_code,404)
            response=self.mutate(path,dict(base_goal_version=impact['goal_version'],memory_handling=handling,memory_versions=impact['memories']))
            self.assertEqual(response.status_code,200,response.text)
            with self.app.state.db.transaction() as s:
                row=s.get(UserMemory,impact['memories'][0]['memory_id'])
                self.assertEqual(row.version,2)
                self.assertEqual(row.status,'deleted' if handling=='delete' else 'active')
                if handling=='keep_shared':self.assertIsNone(row.data['goal_id'])
            self.assertEqual(self.client.get('/api/v1/agent-conversations/'+c['conversation_id']).json()['archived'],True)

    def test_changed_domain_memory_set_rejects_deletion_without_partial_write(self):
        goal=self.goal();c=self.start(goal['goal_id']);_,m=self.remember(c)
        path='/goals/'+goal['goal_id'];impact=self.client.get('/api/v1'+path+'/memory-impact').json()
        with self.app.state.db.transaction() as s:
            row=s.get(UserMemory,m['memory_id']);row.version+=1
        response=self.mutate(path,dict(base_goal_version=impact['goal_version'],memory_handling='delete',memory_versions=impact['memories']))
        self.assertEqual(response.status_code,409)
        self.assertEqual(self.client.get('/api/v1'+path).status_code,200)
        self.assertFalse(self.get(c).get('archived',False))
        self.assertEqual(len(self.client.get('/api/v1/memories').json()),1)

    def test_normal_reply_without_memory_proposal_creates_no_memory(self):
        c=self.start()
        with patch.object(self.app.state.agent,'reply',return_value=conversation_fixture.proposal()):
            self.assertEqual(self.send(c,'继续讲解',autonomous=True).status_code,200)
        self.assertEqual(self.client.get('/api/v1/memories').json(),[])

    def test_selected_context_is_bounded_relevant_and_does_not_mutate_checkpoint(self):
        from skillsmap.services.agent_context import selected_summary
        entries=[dict(kind='progress',content=('摄影' if i==0 else '循环')+'x'*900,quotes=[dict(message_id=str(i),text='原句')]) for i in range(12)]
        before=copy.deepcopy(entries);result=selected_summary(entries,'摄影',char_budget=1800)
        self.assertEqual(result[0],entries[0]);self.assertEqual(entries,before)
        self.assertLessEqual(len(json.dumps(result,ensure_ascii=False)),1802)
