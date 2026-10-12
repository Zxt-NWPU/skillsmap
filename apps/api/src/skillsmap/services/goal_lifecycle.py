"""Remove a domain from the workspace without erasing personal evidence."""
from copy import deepcopy
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.models.entities import Goal, AgentConversation, AgentRun, Job, UserMemory
from skillsmap.core.contracts import validate
from skillsmap.services.graph_service import goal_payload, revision


def memory_impact(s,owner,id):
    goal=s.scalar(select(Goal).where(Goal.id==id,Goal.owner_id==owner,Goal.status!='deleted'))
    if not goal:raise ApiFailure('NOT_FOUND','找不到领域',404)
    rows=s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active',
        UserMemory.data['goal_id'].as_string()==id).order_by(UserMemory.id))
    items=[dict(memory_id=row.id,memory_version=row.version) for row in rows]
    result=dict(goal_id=id,goal_version=goal.goal_version,count=len(items),memories=items)
    validate(result,'GoalMemoryImpact');return result


def _delete(s,owner,id,body):
    goal=s.scalar(select(Goal).where(Goal.id==id,Goal.owner_id==owner,Goal.status!='deleted').with_for_update(nowait=True))
    if not goal:raise ApiFailure('NOT_FOUND','找不到领域',404)
    if goal.goal_version!=body['base_goal_version']:raise ApiFailure('VERSION_CONFLICT','领域已更新，请刷新后再删除',409)
    handling=body.get('memory_handling')
    if handling:
        memories=list(s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active',
            UserMemory.data['goal_id'].as_string()==id).order_by(UserMemory.id).with_for_update(nowait=True).execution_options(populate_existing=True)))
        actual={row.id:row.version for row in memories}
        expected={m['memory_id']:m['memory_version'] for m in body.get('memory_versions',[])}
        if len(expected)!=len(body.get('memory_versions',[])) or actual!=expected:
            raise ApiFailure('VERSION_CONFLICT','相关记忆已变化，请重新选择处理方式',409)
        for row in memories:
            row.version+=1;row.updated_at=timestamp()
            if handling=='delete':row.status='deleted'
            else:row.data={**deepcopy(row.data),'goal_id':None}
    for job in s.scalars(select(Job).where(Job.owner_id==owner,Job.goal_id==id,Job.status.in_(['queued','running'])).with_for_update(nowait=True)):
        job.status='cancelled';job.lease_until=0;job.lease_token=None
        job.error=None
    threads=list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner,AgentConversation.goal_id==id).with_for_update(nowait=True)))
    ids=[row.id for row in threads]
    if ids:
        for run in s.scalars(select(AgentRun).where(AgentRun.owner_id==owner,AgentRun.conversation_id.in_(ids),AgentRun.status=='running').with_for_update(nowait=True)):
            run.status='cancelled';run.updated_at=timestamp()
            run.data={**deepcopy(run.data),'public':{**run.data['public'],'status':'cancelled','updated_at':run.updated_at,'error':None}}
    for row in threads:
        row.goal_id=None
        row.data={**deepcopy(row.data),'goal_id':None,'archived':True,'_deleted_goal_id':id,'_deleted_archived':bool(row.data.get('archived'))}
        row.version+=1;row.updated_at=timestamp()
    goal.status='deleted';goal.goal_version+=1;revision(s,goal)
    return goal_payload(goal)


def _restore(s,owner,id,body):
    if body.get('memory_handling') or 'memory_versions' in body:
        raise ApiFailure('VALIDATION_FAILED','恢复领域不修改个人记忆',422)
    goal=s.scalar(select(Goal).where(Goal.id==id,Goal.owner_id==owner).with_for_update(nowait=True))
    if not goal:raise ApiFailure('NOT_FOUND','找不到领域',404)
    if goal.status!='deleted' or goal.goal_version!=body['base_goal_version']:
        raise ApiFailure('VERSION_CONFLICT','领域状态已更新',409)
    goal.status='confirmed' if goal.confirmed_at else 'draft';goal.goal_version+=1;revision(s,goal)
    # Graphs/patches keep their old basis version. Do not silently rebase an old
    # draft, a signature or capability transfer against the restored goal.
    for row in s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner).with_for_update(nowait=True)):
        if row.data.get('_deleted_goal_id')!=id:continue
        row.goal_id=id;data=deepcopy(row.data);data.pop('_deleted_goal_id',None);data['archived']=data.pop('_deleted_archived',False);data['goal_id']=id
        row.data=data;row.version+=1;row.updated_at=timestamp()
    return goal_payload(goal)


def _guard(action,s,owner,id,body):
    try:return action(s,owner,id,body)
    except DBAPIError as error:
        # An Agent finishes with thread -> goal locks, while a graph job uses
        # job -> goal. Never wait on the opposite order during domain removal.
        if getattr(error.orig,'sqlstate',getattr(error.orig,'pgcode',None))=='55P03':
            raise ApiFailure('RATE_LIMITED','领域正在更新，请稍后再试',429,True) from None
        raise


def delete(s,owner,id,body):return _guard(_delete,s,owner,id,body)
def restore(s,owner,id,body):return _guard(_restore,s,owner,id,body)
