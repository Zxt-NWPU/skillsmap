"""Synthetic official Flash transport; zero real model/search calls."""
from dataclasses import replace
import json
import io
import unittest
from urllib.error import HTTPError
from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime,DEEPSEEK_ENDPOINT,GLMGraphProvider
from skillsmap.services.ai_service import AIService
from test_ai_integration import Transport,completion,REQUEST,PNG,GOOD

class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)

    def settings(self,**changes):
        return Settings('sqlite://',run_worker=False,ai_enabled=True,ai_provider='deepseek',
            deepseek_api_key='synthetic-deepseek',ai_budget_path=self.temp.name+'/budget.sqlite',**changes)

    def test_key_does_not_authorize_any_model_or_search_call(self):
        transport=Transport()
        runtime=AIRuntime(self.settings(tavily_api_key='synthetic-search'),opener=transport)
        status=runtime.status();validate(status,'AIStatus')
        self.assertFalse(status['text_ready']);self.assertFalse(status['vision_ready'])
        self.assertFalse(status['calls_allowed'])
        with self.assertRaises(ApiFailure) as result:AIService(runtime).reply({**REQUEST,'use_search':True},{})
        self.assertEqual(result.exception.status,403)
        self.assertEqual(transport.requests,[])

    def test_explicitly_allowed_text_has_correct_identity_and_no_retry(self):
        transport=Transport(completion('草稿'),completion('**合成回答**'))
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=transport)
        answer=AIService(runtime).reply(REQUEST,{})
        validate(answer,'AIChatResponse')
        self.assertEqual(answer['model'],'deepseek-flash')
        self.assertEqual(answer['usage']['model_calls'],2)
        url,body,_=transport.requests[0]
        self.assertEqual(url,DEEPSEEK_ENDPOINT)
        self.assertEqual(body['thinking'],{'type':'enabled'})
        self.assertTrue(body['stream']);self.assertNotIn('tools',body)
        self.assertNotIn('max_tokens',body)

    def test_one_flash_model_handles_vision_and_text(self):
        transport=Transport(completion('合成图片观察'),completion('讲解草稿'),completion('合成讲解'))
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=transport)
        response=AIService(runtime).reply({**REQUEST,'images':[{'name':'synthetic.png','data_url':PNG}]},{})
        validate(response,'AIChatResponse')
        self.assertEqual(response['vision_model'],'deepseek-flash')
        self.assertEqual(response['usage']['model_calls'],3)
        self.assertEqual([r[1]['model'] for r in transport.requests],['deepseek-flash']*3)

    def test_429_is_not_retried_and_is_safe(self):
        transport=Transport(HTTPError(DEEPSEEK_ENDPOINT,429,'synthetic-secret',{},None))
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=transport)
        with self.assertRaises(ApiFailure) as failure:runtime.chat([])
        self.assertEqual(failure.exception.code,'RATE_LIMITED')
        self.assertNotIn('synthetic-secret',failure.exception.message)
        self.assertEqual(len(transport.requests),1)

    def test_graph_materials_default_does_not_search(self):
        transport=Transport()
        provider=GLMGraphProvider(AIRuntime(self.settings(deepseek_allow_calls=True),opener=transport))
        self.assertEqual(provider.materials({'kind':'initial'}),[])
        self.assertEqual(transport.requests,[])
        self.assertIn('deepseek-flash',provider.method_version)

    def test_invalid_provider_rejected_and_key_not_repr(self):
        with self.assertRaises(ValueError):Settings('sqlite://',ai_provider='unknown')
        self.assertNotIn('synthetic-deepseek',repr(self.settings()))

    def stream(self, chunks, done=True):
        response=io.BytesIO((''.join('data: '+json.dumps(chunk,ensure_ascii=False)+'\n\n' for chunk in chunks)+('data: [DONE]\n\n' if done else '')).encode('utf-8'))
        response.headers={'Content-Type':'text/event-stream; charset=utf-8'}
        response.status=200
        return response

    def test_real_deltas_are_observed_before_final_content_and_usage_preserved(self):
        chunks=[{'choices':[{'index':0,'delta':{'reasoning_content':'先了解基础。'}}]},
                {'choices':[{'index':0,'delta':{'reasoning_content':'再核对目标。'}}]},
                {'choices':[{'index':0,'delta':{'content':'{"ok":true}'},'finish_reason':'stop'}],
                 'usage':{'prompt_tokens':12,'completion_tokens':32}}]
        response=self.stream(chunks);seen=[];requests=[]
        def observer(value):
            seen.append(value)
            if len(seen)==1:self.assertLess(response.tell(),len(response.getvalue()))
        def opener(request,timeout):requests.append(json.loads(request.data));return response
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=opener)
        messages=[{'role':'system','content':'Return JSON.'},{'role':'user','content':'test'}]
        result,usage=runtime.chat(messages,json_mode=True,reasoning=True,reasoning_observer=observer)
        self.assertEqual(json.loads(result),{'ok':True});self.assertEqual(usage,{'input_tokens':12,'output_tokens':32})
        self.assertEqual(seen[-1],'先了解基础。再核对目标。');self.assertGreaterEqual(len(seen),2)
        self.assertIn('使用中文思考',requests[0]['messages'][0]['content'])
        self.assertEqual(messages[0]['content'],'Return JSON.')

    def test_incomplete_stream_never_returns_partial_json_or_retries(self):
        requests=[]
        def opener(request,timeout):
            requests.append(request)
            return self.stream([{'choices':[{'delta':{'content':'{"ok":true}'},'finish_reason':'stop'}]}],done=False)
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=opener)
        with self.assertRaises(ApiFailure) as failure:runtime.chat([],reasoning=True)
        self.assertEqual(failure.exception.reason,'invalid_output');self.assertEqual(len(requests),1)

    def test_stop_during_stream_does_not_deliver_final_answer(self):
        from threading import Event
        from skillsmap.integrations.ai_provider import AIRequestCancelled
        stopped=Event()
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=lambda *a,**k:self.stream([
            {'choices':[{'delta':{'reasoning_content':'检查基础'}}]},
            {'choices':[{'delta':{'content':'不要接收'},'finish_reason':'stop'}]}]))
        with runtime.operation(cancelled=stopped):
            with self.assertRaises(AIRequestCancelled):runtime.chat([],reasoning=True,reasoning_observer=lambda _:stopped.set())

    def test_length_finish_is_failure_even_with_done_marker(self):
        runtime=AIRuntime(self.settings(deepseek_allow_calls=True),opener=lambda *a,**k:self.stream([
            {'choices':[{'delta':{'content':'{"partial"'},'finish_reason':'length'}]}]))
        with self.assertRaises(ApiFailure) as failure:runtime.chat([],reasoning=True)
        self.assertIn('长度限制',failure.exception.message)
