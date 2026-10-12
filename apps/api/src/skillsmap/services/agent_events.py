"""Read-only, reconnectable snapshots of persisted Agent progress."""
import asyncio
import hashlib
import json
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import AgentRun
from skillsmap.services.agent_conversations import run_view


def snapshot(db,owner,id):
    with db.read() as s:
        row=s.scalar(select(AgentRun).where(AgentRun.id==id,AgentRun.owner_id==owner))
        if not row:raise ApiFailure('NOT_FOUND','找不到这次处理',404)
        return run_view(row)


def event(value):
    payload=json.dumps(value,ensure_ascii=False,separators=(',',':'))
    revision=hashlib.sha256(payload.encode()).hexdigest()
    return revision,f'id: {revision}\nevent: progress\ndata: {payload}\n\n'


async def stream(db,owner,id,request,after=''):
    # History of completed rounds is inside execution.steps. Reconnecting reads
    # those persisted steps; it never restarts a model or resubmits an action.
    for _ in range(80):
        if await request.is_disconnected():return
        from starlette.concurrency import run_in_threadpool
        value=await run_in_threadpool(snapshot,db,owner,id)
        revision,frame=event(value)
        if revision!=after:
            yield frame;after=revision
        if value['status']!='running':return
        yield ': heartbeat\n\n'
        await asyncio.sleep(.25)
