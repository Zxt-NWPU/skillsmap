"""Compatible Messages events: real incremental assembly, cancellation, no network."""
import io
import json
import unittest
from skillsmap.integrations.messages_stream import read_messages_stream
from skillsmap.integrations.ai_provider import AIRequestCancelled
from skillsmap.integrations.deepseek_search import parse_response
from skillsmap.integrations.source_urls import normalize_source_url


def events():
    return [
        dict(type='message_start', message=dict(id='synthetic', content=[], usage={'input_tokens': 8}, stop_reason=None)),
        dict(type='content_block_start', index=0, content_block=dict(type='thinking', thinking='', signature='')),
        dict(type='content_block_delta', index=0, delta=dict(type='thinking_delta', thinking='先找官方章节')),
        dict(type='content_block_delta', index=0, delta=dict(type='signature_delta', signature='synthetic-signature')),
        dict(type='content_block_stop', index=0),
        dict(type='content_block_start', index=1, content_block=dict(type='server_tool_use', id='tool-1', name='web_search', input={})),
        dict(type='content_block_delta', index=1, delta=dict(type='input_json_delta', partial_json='{"query":')),
        dict(type='content_block_delta', index=1, delta=dict(type='input_json_delta', partial_json='"official tutorial"}')),
        dict(type='content_block_stop', index=1),
        dict(type='content_block_start', index=2, content_block=dict(type='web_search_tool_result', tool_use_id='tool-1', content=[dict(type='web_search_result', url='https://example.com/chapter', title='具体章节')])),
        dict(type='content_block_stop', index=2),
        dict(type='content_block_start', index=3, content_block=dict(type='text', text='')),
        dict(type='content_block_delta', index=3, delta=dict(type='text_delta', text='找到章节')),
        dict(type='content_block_delta', index=3, delta=dict(type='citations_delta', citation=dict(url='https://example.com/chapter', cited_text='实际摘录'))),
        dict(type='content_block_stop', index=3),
        dict(type='message_delta', delta=dict(stop_reason='end_turn'), usage=dict(output_tokens=12)),
        dict(type='message_stop'),
    ]


class Response(io.BytesIO):
    status = 200
    headers = {'Content-Type': 'text/event-stream'}
    def __init__(self, values):
        super().__init__(''.join('event: '+e['type']+'\ndata: '+json.dumps(e, ensure_ascii=False)+'\n\n' for e in values).encode('utf-8'))


class MessagesStreamTests(unittest.TestCase):
    def test_incremental_thinking_tools_citations_and_usage_are_assembled(self):
        response=Response(events());observed=[]
        result=read_messages_stream(response,observer=lambda text:observed.append((text,response.tell())))
        self.assertEqual(observed[0][0],'先找官方章节')
        self.assertLess(observed[0][1],len(response.getvalue()))
        self.assertEqual(result['content'][1]['input'],{'query':'official tutorial'})
        self.assertEqual(result['usage'],dict(input_tokens=8,output_tokens=12))
        sources,usage=parse_response(result,normalize_source_url)
        self.assertEqual(sources[0]['text'],'实际摘录');self.assertEqual(usage['native_search_uses'],1)

    def test_missing_stop_or_unfinished_block_never_yields_sources(self):
        for values in (events()[:-1],[e for e in events() if not(e['type']=='content_block_stop' and e['index']==2)]):
            with self.subTest(values=len(values)),self.assertRaises(ValueError):read_messages_stream(Response(values))

    def test_duplicate_block_mismatched_delta_and_error_fail(self):
        bad=events();bad.insert(3,bad[1])
        mismatch=events();mismatch[2]['delta']['type']='text_delta';mismatch[2]['delta']['text']='wrong'
        for values in (bad,mismatch,events()[:3]+[dict(type='error',error={'message':'private-provider-text'})]):
            with self.assertRaises(ValueError):read_messages_stream(Response(values))

    def test_cancelled_stream_does_not_return_late_search_results(self):
        class Budget:
            cancelled=False
            def check(self):
                if self.cancelled:raise AIRequestCancelled()
        budget=Budget()
        with self.assertRaises(AIRequestCancelled):
            read_messages_stream(Response(events()),budget,lambda text:setattr(budget,'cancelled',True))

    def test_storage_budget_rejects_full_oversized_thought_not_partial_result(self):
        values=events();values[2]['delta']['thinking']='大'*670_000
        with self.assertRaises(ValueError):read_messages_stream(Response(values))
