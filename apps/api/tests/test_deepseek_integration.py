"""Synthetic official Flash transport; zero real model/search calls."""
from dataclasses import replace
import json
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
        self.assertFalse(body['stream']);self.assertNotIn('tools',body)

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
