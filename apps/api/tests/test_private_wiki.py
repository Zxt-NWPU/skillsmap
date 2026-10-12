"""Private Wiki HTTP transactions, source versions and reviewed Agent staging."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json
import unittest
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import timestamp
from skillsmap.models.entities import AgentConversation,WikiDocument,WikiRevision
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.integrations.ai_provider import AIRuntime
from test_ai_integration import Transport,completion
import test_agent_conversations as fixtures
from test_agent_conversations import proposal


class PrivateWikiTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.AgentConversationTests('test_account_restore_and_isolation');self.f.setUp()
        self.addCleanup(self.f.tearDown);self.client=self.f.client;self.goal=self.f.goal()
        self.thread=self.f.start(self.goal['goal_id']);self.path='/goals/'+self.goal['goal_id']+'/wiki'
        self.source=dict(source_id='synthetic-source',url='https://example.org/synthetic/wiki',title='合成曝光说明',
            verification_status='unverified',checked_at=timestamp(),citation_id='S1')
        self.document=dict(source_id=self.source['source_id'],url=self.source['url'],text='曝光由光圈、快门和感光度共同决定。',
            sha256=hashlib.sha256(b'synthetic-source-v1').hexdigest(),retrieved_at=timestamp(),basis='page_excerpt',links=[])
        self.persist_document(self.document)

    def persist_document(self,document):
        with self.f.app.state.db.transaction() as s:
            row=s.get(AgentConversation,self.thread['conversation_id']);data=deepcopy(row.data)
            data['_documents']={self.source['source_id']:deepcopy(document)}
            data['messages']=[dict(message_id='synthetic-source-message',role='assistant',content='合成已读资料',
                node_id=None,context_title=None,created_at=timestamp(),actions=[],result=dict(answer='合成已读资料',
                model='deepseek-flash',vision_model=None,sources=[self.source],warnings=[],usage=dict(input_tokens=None,
                output_tokens=None,model_calls=1,search_calls=0,search_credits=None),search_depth=None,search_provider=None))]
            row.data=data

    def note(self,text='曝光由三个因素决定。',**extra):
        return {**dict(op='note',title='曝光基础',fact_key='photography/exposure',text=text,
            source_quotes=[dict(source_id=self.source['source_id'],quote=self.document['text'])]),**extra}

    def write(self,commands,version=0,key=None):
        return self.f.write(self.path+'/commands',dict(base_goal_version=self.goal['goal_version'],
            base_graph_version=0,base_wiki_version=version,commands=commands),key)

    def read(self):return self.client.get('/api/v1'+self.path).json()

    def test_owned_source_backed_notes_deduplicate_and_restore_versions(self):
        first=self.write([self.note()],key='wiki-first');self.assertEqual(first.status_code,200,first.text)
        value=first.json();validate(value,'PrivateWikiPage');item=value['items'][0]
        self.assertEqual((value['wiki_version'],item['status'],item['knowledge_status']),(1,'working_draft','unverified'))
        self.assertEqual(self.write([self.note()],key='wiki-first').json(),value)
        duplicate=self.write([self.note()],1);self.assertEqual(duplicate.json()['wiki_version'],1)
        withdrawn=self.write([dict(op='withdraw',item_id=item['item_id'],base_item_version=1)],1)
        self.assertEqual(withdrawn.json()['items'][0]['status'],'withdrawn')
        restored=self.write([dict(op='restore',item_id=item['item_id'],base_item_version=2)],2)
        self.assertEqual(restored.json()['items'][0]['status'],'working_draft')
        with self.f.app.state.db.transaction() as s:
            revisions=list(s.scalars(select(WikiRevision).order_by(WikiRevision.version)))
            self.assertEqual([r.version for r in revisions],[1,2,3])
            self.assertEqual(revisions[0].data['items'][0]['version'],1)
        self.assertEqual(self.write([self.note('旧窗口')],1).status_code,409)

    def test_bad_quotes_metadata_only_and_atomic_batch_do_not_write(self):
        for command in (self.note(source_quotes=[dict(source_id='unknown',quote='伪造')]),
                        self.note(source_quotes=[dict(source_id=self.source['source_id'],quote='不在原文里')])):
            response=self.write([self.note(),command]);self.assertEqual(response.status_code,422,response.text)
            self.assertEqual(self.read()['wiki_version'],0)
        document=deepcopy(self.document);document['basis']='link_metadata';self.persist_document(document)
        self.assertEqual(self.write([self.note()]).status_code,422)
        self.assertEqual(self.read()['items'],[])

    def test_source_change_pauses_retrieval_and_blocks_restore_of_old_claim(self):
        value=self.write([self.note()]).json();item=value['items'][0]
        document=deepcopy(self.document);document.update(text='新的曝光内容。',sha256=hashlib.sha256(b'v2').hexdigest())
        self.persist_document(document)
        self.assertEqual(self.read()['items'][0]['status'],'paused')
        response=self.write([dict(op='reconcile')],1);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['wiki_version'],2)
        self.assertEqual(self.write([dict(op='restore',item_id=item['item_id'],base_item_version=2)],2).status_code,409)

    def test_conflict_and_correction_preserve_history(self):
        value=self.write([self.note()]).json();first=value['items'][0]
        correction=self.note('更准确的曝光解释。');correction.update(op='correct',item_id=first['item_id'],base_item_version=1)
        response=self.write([correction],1);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual([i['status'] for i in response.json()['items']],['superseded','working_draft'])
        response=self.write([self.note('互相冲突的说明。')],2);self.assertEqual(response.status_code,200,response.text)
        self.assertEqual([i['status'] for i in response.json()['items']][-2:],['conflict_pending_review','conflict_pending_review'])

    def test_agent_stages_reviews_commits_and_retrieves_without_search(self):
        settings=replace(self.f.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',
            deepseek_allow_calls=True,ai_budget_path=str(self.f.temp.name)+'/wiki-budget.sqlite')
        plan=proposal(apply_wiki_changes=True)['plan'];plan['answer']='已整理曝光知识。'
        transport=Transport(completion(json.dumps(dict(tool='edit_wiki',commands=[self.note()]))),
            completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.f.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.f.app.state.db)
        response=self.f.send(self.thread,'整理曝光资料',autonomous=True)
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(len(transport.requests),3)
        self.assertEqual(self.read()['wiki_version'],1)
        thread=response.json();next_plan=proposal()['plan']
        transport=Transport(completion(json.dumps(next_plan)),completion(json.dumps(next_plan)))
        self.f.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.f.app.state.db)
        response=self.f.send(thread,'曝光是什么',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        sent=json.loads(transport.requests[0][1]['messages'][1]['content'])
        self.assertEqual(sent['wiki_context'][0]['knowledge_status'],'unverified')
        self.assertEqual(sent['wiki_context'][0]['sources'][0]['quote'],self.document['text'])

    def test_discarded_agent_staging_does_not_create_knowledge(self):
        settings=replace(self.f.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',
            deepseek_allow_calls=True,ai_budget_path=str(self.f.temp.name)+'/wiki-discard.sqlite')
        plan=proposal(apply_wiki_changes=False)['plan']
        transport=Transport(completion(json.dumps(dict(tool='edit_wiki',commands=[self.note()]))),
            completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.f.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.f.app.state.db)
        response=self.f.send(self.thread,'整理曝光资料',autonomous=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.read()['wiki_version'],0);self.assertEqual(self.read()['items'],[])

    def test_source_reread_between_staging_and_commit_blocks_old_result(self):
        from skillsmap.services.private_wiki import owned_snapshot,WikiCommands,commit
        from skillsmap.core.errors import ApiFailure
        with self.f.app.state.db.transaction() as s:
            owner=s.get(AgentConversation,self.thread['conversation_id']).owner_id
            _,_,snapshot,catalog=owned_snapshot(s,owner,self.goal['goal_id'])
        buffer=WikiCommands(snapshot,catalog);buffer.apply([self.note()])
        changed=deepcopy(self.document);changed.update(text='合成新版正文',sha256=hashlib.sha256(b'updated').hexdigest())
        self.persist_document(changed)
        with self.assertRaises(ApiFailure) as caught:
            with self.f.app.state.db.transaction() as s:
                commit(s,owner,self.goal['goal_id'],dict(base_goal_version=self.goal['goal_version'],
                    base_graph_version=0,base_wiki_version=0),buffer)
        self.assertEqual(caught.exception.code,'VERSION_CONFLICT');self.assertEqual(self.read()['wiki_version'],0)

    def test_cross_account_reads_and_writes_are_hidden(self):
        from fastapi.testclient import TestClient
        with TestClient(self.f.app) as other:
            self.f.login(other)
            self.assertEqual(other.get('/api/v1'+self.path).status_code,404)
        self.assertEqual(self.client.get('/api/v1'+self.path+'?offset=-1').status_code,422)
