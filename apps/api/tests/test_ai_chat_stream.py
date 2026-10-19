import asyncio
import json
from pathlib import Path
from threading import Event
import sys
from types import SimpleNamespace
import unittest

ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'apps/api/src'))
from skillsmap.services.ai_chat_stream import stream_reply
from skillsmap.integrations.execution_trace import ExecutionTrace
from skillsmap.core.errors import ApiFailure


def response(trace):
    return dict(answer='完整回答',execution=trace.public(2),model='glm-4.5-air',vision_model=None,
        sources=[],warnings=[],usage=dict(input_tokens=None,output_tokens=None,model_calls=2,search_calls=0,search_credits=0),
        search_depth=None,search_provider=None)


class ChatStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_progress_arrives_before_completion_and_final_trace_keeps_every_round(self):
        release=Event();finished=Event()
        class Service:
            def reply(self,payload,context,*,cancelled,progress):
                trace=ExecutionTrace(2);trace.on_step=progress
                trace.record('planning',1,'running');trace.reasoning('先理解八神的训练目标。')
                if not release.wait(3):raise RuntimeError('Test did not release the final response')
                trace.record('planning',1,'passed');trace.record('review',2,'running');trace.reasoning('核对输入练习与取消窗口。')
                trace.record('review',2,'passed');finished.set();return response(trace)
        stream=stream_reply(SimpleNamespace(state=SimpleNamespace(request_id='synthetic')),Service(),{},{}).body_iterator
        try:
            self.assertIn('connected',await anext(stream))
            chunk=await asyncio.wait_for(anext(stream),2)
            self.assertIn('event: execution',chunk)
            while '先理解八神的训练目标。' not in chunk:
                chunk=await asyncio.wait_for(anext(stream),2)
            self.assertFalse(finished.is_set())
            release.set()
            chunks=[chunk]
            async for item in stream:chunks.append(item)
            final=next(s for s in chunks if s.startswith('event: result'))
            value=json.loads(final.split('data: ',1)[1])
            self.assertEqual([s['reasoning_text'] for s in value['execution']['steps']],['先理解八神的训练目标。','核对输入练习与取消窗口。'])
            self.assertEqual(value['usage']['model_calls'],2)
        finally:
            release.set();await stream.aclose()

    async def test_stream_close_cancels_the_owned_inference(self):
        ended=Event()
        class Service:
            def reply(self,payload,context,*,cancelled,progress):
                trace=ExecutionTrace(2);trace.on_step=progress;trace.record('planning',1,'running')
                cancelled.wait(3);ended.set();return response(trace)
        stream=stream_reply(SimpleNamespace(state=SimpleNamespace()),Service(),{},{}).body_iterator
        await anext(stream);await asyncio.wait_for(anext(stream),2);await stream.aclose()
        self.assertTrue(await asyncio.to_thread(ended.wait,2))

    async def test_failures_are_public_events_and_do_not_replay(self):
        calls=[]
        class Service:
            def reply(self,*args,**kwargs):calls.append(1);raise RuntimeError('private-provider-key-raw-body')
        stream=stream_reply(SimpleNamespace(state=SimpleNamespace()),Service(),{},{}).body_iterator
        text=''.join([s async for s in stream])
        self.assertIn('event: error',text)
        self.assertNotIn('private-provider',text)
        self.assertEqual(calls,[1])


if __name__=='__main__':unittest.main()
