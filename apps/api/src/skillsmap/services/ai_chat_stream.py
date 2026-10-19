"""Optional live progress for stateless chat; the same authenticated POST, once."""
import asyncio
from contextlib import suppress
import json
from threading import Event
from time import monotonic

import anyio
from starlette.responses import StreamingResponse
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id
from skillsmap.integrations.ai_provider import AIRequestCancelled


def stream_reply(request, service, payload, context):
    async def events():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue(maxsize=1)
        cancelled = Event()
        last_update = 0.0
        last_stage = None

        def deliver(kind, value):
            if cancelled.is_set():
                return
            if queue.full():
                queue.get_nowait()
            queue.put_nowait((kind, value))

        def notify(kind, value):
            if not cancelled.is_set():
                with suppress(RuntimeError):
                    loop.call_soon_threadsafe(deliver, kind, value)

        def progress(value):
            nonlocal last_update, last_stage
            step = value['steps'][-1] if value.get('steps') else {}
            stage = (step.get('stage'), step.get('attempt'), step.get('status'), bool(step.get('reasoning_text')))
            now = monotonic()
            if stage != last_stage or now-last_update >= .08:
                last_update, last_stage = now, stage
                notify('execution', value)

        def work():
            try:
                value = service.reply(payload, context, cancelled=cancelled, progress=progress)
                validate(value, 'AIChatResponse')
                notify('result', value)
            except AIRequestCancelled:
                notify('error', ApiFailure('JOB_FAILED', '已停止本轮回复。', 499).body(new_id()))
            except ApiFailure as error:
                notify('error', error.body(getattr(request.state, 'request_id', new_id())))
            except Exception:
                notify('error', ApiFailure('JOB_FAILED', '服务暂时不可用，请稍后重试。', 503, True).body(new_id()))

        task = asyncio.create_task(anyio.to_thread.run_sync(work, abandon_on_cancel=True))
        try:
            yield ': connected\n\n'
            while True:
                try:
                    kind, value = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ': keep-alive\n\n'
                    continue
                yield 'event: '+kind+'\ndata: '+json.dumps(value, ensure_ascii=False, separators=(',', ':'))+'\n\n'
                if kind in ('result', 'error'):
                    break
        finally:
            cancelled.set()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(events(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache, no-transform', 'X-Accel-Buffering': 'no'})
