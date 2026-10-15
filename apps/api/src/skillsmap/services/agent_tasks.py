"""Durable parent Agent runs; uncertain external calls are never blindly replayed."""
from copy import deepcopy
from threading import Event, Thread
from datetime import datetime,timedelta,timezone
import time
from sqlalchemy import select
from skillsmap.models.entities import AgentRun
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.integrations.ai_provider import AIRequestCancelled


def renew(db, id, token, stop):
    while not stop.wait(10):
        with db.transaction() as s:
            row = s.scalar(select(AgentRun).where(AgentRun.id == id).with_for_update())
            task = row.data.get('_task', {}) if row else {}
            if not row or row.status != 'running' or task.get('token') != token: return
            row.data = {**row.data, '_task':{**task, 'lease_until':time.time() + 40}}


def run_once(db, service, stop=None):
    stop = stop or Event()
    token = new_id()
    uncertain=False
    with db.transaction() as s:
        row = s.scalar(select(AgentRun).where(AgentRun.status == 'running',
                       AgentRun.data['_task']['lease_until'].as_float() <= time.time())
                       .order_by(AgentRun.updated_at,AgentRun.id).limit(1).with_for_update(skip_locked=True))
        if not row:
            # Old synchronous runs have no lease; only expire clearly stale work.
            cutoff=(datetime.now(timezone.utc)-timedelta(minutes=30)).isoformat().replace('+00:00','Z')
            legacy=s.scalar(select(AgentRun).where(AgentRun.status=='running',AgentRun.updated_at<cutoff,
                AgentRun.data['_task'].as_string().is_(None)).order_by(AgentRun.updated_at).limit(1))
            if not legacy:return False
            legacy_id,legacy_owner=legacy.id,legacy.owner_id
        else:legacy_id=None
        if legacy_id:
            snapshot=None
        else:
            snapshot=row
    if legacy_id:
        with db.transaction() as s:service.terminate(s,legacy_owner,legacy_id,'failed','上次处理已中断，已有内容已保留。你可以继续发送消息。')
        return True
    # Claim again under the transactional lock; another worker may have won.
    with db.transaction() as s:
        row=s.scalar(select(AgentRun).where(AgentRun.id==snapshot.id,AgentRun.status=='running',
            AgentRun.data['_task']['lease_until'].as_float()<=time.time()).with_for_update(skip_locked=True))
        if not row:return False
        task = row.data['_task']
        # A crash after dispatch is an unknown response, not permission to pay again.
        uncertain=not task.get('output') and bool(row.data['public']['model_calls'] or row.data['public']['search_calls'])
        row.data = {**row.data, '_task':{**task,'token':token,'lease_until':time.time()+40}}
        snapshot = {k:deepcopy(v) for k,v in row.data.items() if k not in ('public','_task')}
        snapshot['_claim'] = token
        output = deepcopy(task.get('output'))
        id, owner = row.id, row.owner_id
        status=service.runtime.status()
        changed=task.get('provider',service.settings.ai_provider)!=service.settings.ai_provider or task.get('text_model',status['text_model'])!=status['text_model'] or task.get('vision_model',status['vision_model'])!=status['vision_model']
        uncertain=uncertain or changed
    if uncertain:
        # Match finish/stop lock order: conversation first, then run.
        with db.transaction() as s:
            service.terminate(s,owner,id,'failed','上次处理已中断，已有内容已保留。你可以继续发送消息。')
            row=s.get(AgentRun,id)
            row.data={**row.data,'body':{**row.data['body'],'images':[]}}
        return True
    renewal_stop = Event()
    renewal = Thread(target=renew,args=(db,id,token,renewal_stop),daemon=True)
    renewal.start()
    deferred=False
    try:
        if stop.is_set(): return True
        if output is None:
            output = service.reply(snapshot, {}, cancelled=stop)
            with db.transaction() as s:
                row = s.scalar(select(AgentRun).where(AgentRun.id==id).with_for_update())
                if row.status!='running' or row.data['_task'].get('token')!=token: return True
                row.data = {**row.data,'_task':{**row.data['_task'],'output':deepcopy(output)},
                            'body':{**row.data['body'],'images':[]}}
        if stop.is_set(): return True
        snapshot['context_summary']=deepcopy(output.get('context_checkpoint',{}).get('entries',[]))
        prepared = service.prepare_goal(db,snapshot,output)
        with db.transaction() as s:
            service.finish(s,owner,snapshot,output,prepared)
    except AIRequestCancelled:
        pass
    except Exception as error:
        failure=error if isinstance(error,ApiFailure) else ApiFailure('JOB_FAILED','这次处理未完成，已有内容已保留。请稍后再试。',503,True)
        with db.transaction() as s:
            from skillsmap.services.agent_conversations import owned
            owned(s,owner,snapshot['conversation_id'],True)
            row=s.scalar(select(AgentRun).where(AgentRun.id==id).with_for_update())
            if row and row.status=='running' and row.data['_task'].get('token')==token:
                if failure.code=='RATE_LIMITED' and failure.stage=='admission' and failure.reason=='busy' and not (row.data['public']['model_calls'] or row.data['public']['search_calls']):
                    deferred=True
                    row.data={**row.data,'_task':{**row.data['_task'],'lease_until':time.time()+2}}
                else:
                    message = ('AI服务暂不可用，请稍后再试。' if failure.reason in
                        ('unavailable','network','auth','not_configured','model_permission','model_name')
                        else failure.message[:500])
                    service.terminate(s,owner,id,'failed',message)
    finally:
        renewal_stop.set(); renewal.join(2)
        with db.transaction() as s:
            row=s.scalar(select(AgentRun).where(AgentRun.id==id).with_for_update())
            if row and row.data.get('_task',{}).get('token')==token:
                row.data={**row.data,'_task':{**row.data['_task'],'lease_until':row.data['_task']['lease_until'] if deferred else 0,'output':row.data['_task'].get('output') if row.status=='running' else None},
                          'body':{**row.data['body'],'images':row.data['body']['images'] if row.status=='running' else []}}
    return True
