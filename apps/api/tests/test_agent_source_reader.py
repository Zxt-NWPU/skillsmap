"""Synthetic source reading, tool feedback and owned persistence; no network."""
import json
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from skillsmap.integrations.source_reader import read_public,extract,discover_links,user_sources
from skillsmap.services.agent_conversations import AgentConversationService
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.models.entities import AgentConversation
from skillsmap.core.contracts import validate
import test_agent_conversations as fixtures
from test_ai_integration import Transport,completion


class SourceReaderTests(unittest.TestCase):
    setUp=fixtures.AgentConversationTests.setUp
    tearDown=fixtures.AgentConversationTests.tearDown
    login=fixtures.AgentConversationTests.login
    write=fixtures.AgentConversationTests.write
    start=fixtures.AgentConversationTests.start
    send=fixtures.AgentConversationTests.send
    get=fixtures.AgentConversationTests.get

    def test_current_message_link_seeding_is_bounded_safe_and_deduplicated(self):
        links=user_sources('读 [这一页](https://example.org/a.html)。 https://example.org/a.html '+
            'http://127.0.0.1/private https://name:password@example.org/secret https://example.org/b.html https://example.org/c.html')
        self.assertEqual([v['url'] for v in links],['https://example.org/a.html','https://example.org/b.html'])
        for link in links:validate(link,'SourceRef');self.assertEqual(link['verification_status'],'unverified');self.assertIsNone(link['checked_at'])

    def test_explicit_user_page_uses_real_reader_without_search_or_invented_source(self):
        c=self.start();url='https://example.org/missing.html';source=user_sources(url)[0]
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'user-link.db'))
        plan=fixtures.proposal()['plan'];plan['answer']='这页实际正文 [S1]'
        transport=Transport(*[completion(json.dumps(v)) for v in [{'tool':'read_source','query':source['source_id']},plan,plan]])
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        doc=dict(source_id=source['source_id'],url=url,text='合成实际正文',truncated=False,retrieved_at='2026-01-01T00:00:00Z',sha256='0'*64,basis='page_excerpt')
        with patch('skillsmap.integrations.source_reader.read_public',return_value=doc) as reader:
            response=self.send(c,'请读 '+url+'，不用搜索',autonomous=True,use_search=True)
        self.assertEqual(response.status_code,200,response.text);reader.assert_called_once()
        result=response.json()['messages'][-1]['result'];self.assertEqual(result['usage']['search_calls'],0)
        self.assertEqual(result['sources'][0]['url'],url)
        with self.app.state.db.read() as s:self.assertEqual(s.get(AgentConversation,c['conversation_id']).data['_documents'][source['source_id']],doc)

    def test_explicit_page_does_not_bypass_network_permission(self):
        c=self.start();url='https://example.org/a.html';source=user_sources(url)[0]
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'no-user-network.db'))
        plan=fixtures.proposal()['plan']
        transport=Transport(*[completion(json.dumps(v)) for v in [{'tool':'read_source','query':source['source_id']},plan,plan]])
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        with patch('skillsmap.integrations.source_reader.read_public',side_effect=AssertionError('must not read')) as reader:
            response=self.send(c,'读 '+url,autonomous=True,use_search=False)
        self.assertEqual(response.status_code,200,response.text);reader.assert_not_called()
        self.assertNotIn('_documents',response.json())

    def test_html_extraction_and_private_dns_or_credentials_rejected(self):
        text,truncated=extract(b'<h1>Lists</h1><script>steal()</script><nav>menu</nav><p>append adds one.</p>','text/html')
        self.assertIn('append adds one.',text);self.assertNotIn('steal',text);self.assertNotIn('menu',text)
        source={'source_id':'s','url':'https://example.org/topic'}
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]),patch('socket.create_connection',side_effect=AssertionError('private must not connect')):
            with self.assertRaises(ValueError):read_public(source)
        with self.assertRaises(ValueError):read_public(dict(source,url='https://name:password@example.org/topic'))

    def test_real_tool_shape_reads_only_known_id_and_persists_excerpt(self):
        c=self.start()
        # Use an existing contract fixture shape rather than invent SourceRef fields.
        result=json.loads(Path('packages/contracts/examples/ai-chat-response.json').read_text(encoding='utf8'));source=result['sources'][0]
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);row.data={**row.data,'messages':[dict(message_id='prior',role='assistant',content='已找到链接',node_id=None,context_title=None,created_at='2026-01-01T00:00:00Z',actions=[],result=result)]}
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'read-source.db'))
        plan=fixtures.proposal()['plan'];plan['answer']='已根据正文整理 [S1]'
        transport=Transport(completion(json.dumps({'tool':'read_source','query':source['source_id']})),completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        doc=dict(source_id=source['source_id'],url=source['url'],text='合成正文 append adds one',truncated=False,retrieved_at='2026-01-01T00:00:00Z',sha256='0'*64,basis='page_excerpt')
        with patch('skillsmap.integrations.source_reader.read_public',return_value=doc) as reader:
            response=self.send(c,'读一下资料',autonomous=True,use_search=True)
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(reader.call_count,1)
        followup=json.loads(transport.requests[1][1]['messages'][-1]['content'])
        self.assertEqual(followup['tool_result']['observation']['document']['text'],doc['text'])
        with self.app.state.db.transaction() as s:self.assertEqual(s.get(AgentConversation,c['conversation_id']).data['_documents'][source['source_id']],doc)
        self.assertNotIn('_documents',response.json())

    def test_only_actual_body_anchors_become_safe_unverified_sources(self):
        html=b'<nav><a href="menu.html">Menu</a></nav><p><a href="fillna.html">fillna</a><a href="fillna.html">Duplicate</a><a href="#here">Here</a><a href="javascript:alert(1)">Bad</a><a href="http://127.0.0.1">Private</a><a href="http://[broken">Broken</a><a href="isna.html">isna</a></p>'
        links=discover_links(html,'text/html','https://example.com/api/dropna.html?ref=old')
        self.assertEqual([s['url'] for s in links],['https://example.com/api/fillna.html','https://example.com/api/isna.html'])
        self.assertEqual([s['title'] for s in links],['fillna','isna'])
        self.assertTrue(all(s['verification_status']=='unverified' for s in links))

    def test_agent_can_follow_observed_link_without_another_search(self):
        c=self.start();prior=json.loads(Path('packages/contracts/examples/ai-chat-response.json').read_text(encoding='utf8'));source=prior['sources'][0]
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id']);row.data={**row.data,'messages':[dict(message_id='prior',role='assistant',content='原章节',node_id=None,context_title=None,created_at='2026-01-01T00:00:00Z',actions=[],result=prior)]}
        link=discover_links(b'<a href="fillna.html">fillna</a>','text/html',source['url'])[0]
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,ai_budget_path=str(Path(self.temp.name)/'follow.db'))
        plan=fixtures.proposal()['plan'];plan['answer']='已读取原章节与填充示例 [S2]'
        values=[{'tool':'read_source','query':source['source_id']},{'tool':'read_source','query':link['source_id']},plan,plan]
        transport=Transport(*[completion(json.dumps(v)) for v in values]);self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        def document(ref):return dict(source_id=ref['source_id'],url=ref['url'],text='合成正文',truncated=False,retrieved_at='2026-01-01T00:00:00Z',sha256='0'*64,basis='page_excerpt',links=[link] if ref['source_id']==source['source_id'] else [])
        with patch('skillsmap.integrations.source_reader.read_public',side_effect=document) as reader:
            response=self.send(c,'阅读章节中真实的填充链接',autonomous=True,use_search=True)
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(reader.call_count,2)
        result=response.json()['messages'][-1]['result'];self.assertEqual(result['usage']['search_calls'],0)
        self.assertEqual(result['sources'][1]['url'],link['url']);self.assertIn('[S2]',result['answer'])
        with self.app.state.db.transaction() as s:self.assertIn(link['source_id'],s.get(AgentConversation,c['conversation_id']).data['_documents'])

    def test_saved_excerpt_reuses_links_without_spending_new_page_reads(self):
        c=self.start()
        prior=json.loads(Path('packages/contracts/examples/ai-chat-response.json').read_text(encoding='utf8'))
        source=prior['sources'][0]
        links=discover_links(b'<a href="fillna.html">fillna</a><a href="isna.html">isna</a>','text/html',source['url'])
        def document(ref):
            return dict(source_id=ref['source_id'],url=ref['url'],text='合成已读正文',truncated=False,
                        retrieved_at='2026-01-01T00:00:00Z',sha256='0'*64,basis='page_excerpt')
        saved=dict(document(source),links=links)
        with self.app.state.db.transaction() as s:
            row=s.get(AgentConversation,c['conversation_id'])
            row.data={**row.data,'_documents':{source['source_id']:saved},'messages':[
                dict(message_id='prior',role='assistant',content='已读章节',node_id=None,context_title=None,
                     created_at='2026-01-01T00:00:00Z',actions=[],result=prior)]}
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',
                         deepseek_allow_calls=True,agent_max_rounds=6,ai_budget_path=str(Path(self.temp.name)/'cached-source.db'))
        plan=fixtures.proposal()['plan'];plan['answer']='复用原正文并读两个章节 [S1] [S2] [S3]'
        values=[{'tool':'read_source','query':r['source_id']} for r in [source,*links]]+[plan,plan]
        transport=Transport(*[completion(json.dumps(v)) for v in values])
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        with patch('skillsmap.integrations.source_reader.read_public',side_effect=document) as reader:
            response=self.send(c,'复用上次正文和里面的两个章节链接',autonomous=True,use_search=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual([r.args[0]['source_id'] for r in reader.call_args_list],[r['source_id'] for r in links])
        observed=json.loads(transport.requests[1][1]['messages'][-1]['content'])['tool_result']['observation']
        self.assertTrue(observed['reused']);self.assertEqual(observed['document']['retrieved_at'],saved['retrieved_at'])
        result=response.json()['messages'][-1]['result']
        self.assertEqual(result['usage']['model_calls'],5);self.assertEqual(result['usage']['search_calls'],0)
        self.assertEqual(len(result['sources']),3)
        with self.app.state.db.transaction() as s:
            documents=s.get(AgentConversation,c['conversation_id']).data['_documents']
            self.assertEqual(documents[source['source_id']],saved)
            self.assertTrue(all(r['source_id'] in documents for r in links))

    def test_agent_revises_search_query_with_stable_citations_and_two_query_limit(self):
        from test_deepseek_search import search_response
        c=self.start()
        settings=replace(self.app.state.settings,ai_enabled=True,ai_provider='deepseek',deepseek_api_key='synthetic',deepseek_allow_calls=True,agent_max_rounds=6,ai_budget_path=str(Path(self.temp.name)/'research.db'))
        plan=fixtures.proposal()['plan'];plan['answer']='第一批 [S1]，新章节 [S2]'
        tool=lambda query:completion(json.dumps({'tool':'web_search','query':query}))
        second=search_response(items=[dict(type='web_search_result',url='https://example.com/chapter',title='新版章节')])
        transport=Transport(tool('旧资料'),search_response(),tool('旧资料'),tool('新版章节'),second,tool('第三次'),completion(json.dumps(plan)),completion(json.dumps(plan)))
        self.app.state.agent=AgentConversationService(settings,AIRuntime(settings,opener=transport),self.app.state.db)
        response=self.send(c,'帮我主动找到合适资料',autonomous=True,use_search=True)
        self.assertEqual(response.status_code,200,response.text)
        message=response.json()['messages'][-1];validate(message['result'],'AIChatResponse')
        self.assertEqual(message['result']['usage']['search_calls'],2)
        self.assertEqual(message['result']['usage']['model_calls'],8)
        self.assertEqual([s['citation_id'] for s in message['result']['sources']],['S1','S2'])
        searches=[r for r in transport.requests if r[0].endswith('/messages')]
        self.assertEqual(len(searches),2)
        repeated=json.loads(transport.requests[3][1]['messages'][-1]['content'])
        self.assertEqual(repeated['tool_result']['observation']['error'],'already_inspected')
        final=json.loads(transport.requests[6][1]['messages'][-1]['content'])
        self.assertEqual(final['tool_result']['observation']['error'],'search_limit')
