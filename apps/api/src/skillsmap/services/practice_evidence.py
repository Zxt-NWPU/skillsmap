"""Server-owned applicability of ordinary AI practice, never mastery evidence."""
from copy import deepcopy
import hashlib
import json
from sqlalchemy import select, update
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.models.entities import AgentConversation, Goal

METHOD = 'node-content-v1'


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()


def question_digest(value):
    return digest({k:v for k,v in value.items() if k!='validity'})


def questions(data):
    return {r['question_id']:r for m in data.get('messages',[]) for a in m.get('actions',[])
        if a.get('kind')=='practice' and a.get('status')=='completed'
        for r in [a.get('data',{}).get('practice') or {}] if r.get('stage')=='question'}


def question_index(rows):
    return {id:q for row in rows for id,q in questions(row.data).items()}


class EvidenceScope:
    def __init__(self, goal, graph, patch_id):
        self.goal,self.graph,self.patch_id=goal,graph or {},patch_id
        self.nodes={n['node_id']:n for n in self.graph.get('nodes',[])}
        self.edges=self.graph.get('edges',[])
        self.cache={}
        self.dependencies={}
        # Preserve exactly the same proof payload; index traversal, not semantics.
        for edge in self.edges:
            if edge['requirement']!='required':continue
            if edge['relation']=='prerequisite':key,other=edge['target_id'],edge['source_id']
            elif edge['relation']=='composition':key,other=edge['source_id'],edge['target_id']
            else:continue
            value={k:edge[k] for k in ('source_id','target_id','relation','requirement','prerequisite_group')}
            self.dependencies.setdefault(key,[]).append((other,digest(value),value))
        self.contents={id:self.content(node) for id,node in self.nodes.items()}
        boundary=deepcopy(goal.spec.get('boundary',{}))
        for key in ('included_topics','excluded_topics'):
            if key in boundary:boundary[key]=sorted(set(boundary[key]))
        self.boundary=digest({**{k:goal.spec.get(k) for k in ('title','domain','purpose')},'boundary':boundary})

    @staticmethod
    def content(node):
        # Resource pointers/layout are presentation, not a new mastery claim.
        result={k:deepcopy(node[k]) for k in ('node_id','title','description','kind','scope')}
        result['scope']['coverage']=sorted(set(result['scope']['coverage']))
        return result

    def fingerprints(self,node_id):
        if node_id in self.cache:return self.cache[node_id]
        if node_id not in self.nodes:return None
        seen=set();pending=[node_id];edges={}
        while pending:
            id=pending.pop()
            if id in seen:continue
            seen.add(id)
            if id not in self.nodes:return None
            for other,key,value in self.dependencies.get(id,[]):
                # any groups retain their alternatives; this does not require all.
                edges[key]=value;pending.append(other)
        value=dict(content=digest(self.contents[node_id]),
            requirements=digest(dict(nodes=[self.contents[id] for id in sorted(seen-{node_id})],
                edges=[edges[k] for k in sorted(edges)])),boundary=self.boundary)
        self.cache[node_id]=value
        return value

    def issue(self,node_id,question,basis):
        values=self.fingerprints(node_id)
        if values is None or self.goal.status in ('archived','deleted'):
            raise ApiFailure('VERSION_CONFLICT','知识点已更新，请重新练习',409)
        return dict(method=METHOD,owner_id=self.goal.owner_id,goal_id=self.goal.id,node_id=node_id,
            **values,question=question_digest(question),binding=digest(basis))

    def reason(self,basis,question=None):
        if not basis:return 'missing_binding'
        if self.goal.status in ('deleted','archived'):return 'goal_unavailable'
        id=basis.get('node_id');node=self.nodes.get(id)
        if basis.get('goal_id')!=self.goal.id:return 'missing_binding'
        if not node:return 'node_removed'
        proof=basis.get('content_proof')
        if not proof:
            expected=dict(goal_version=self.goal.goal_version,graph_version=self.goal.graph_version,
                working_patch_id=self.patch_id,scope=node['scope'])
            return 'legacy_version_changed' if any(basis.get(k)!=v for k,v in expected.items()) else None
        if (proof.get('method')!=METHOD or proof.get('owner_id')!=self.goal.owner_id
                or proof.get('goal_id')!=self.goal.id or proof.get('node_id')!=id):return 'missing_binding'
        if proof.get('binding')!=digest({k:v for k,v in basis.items() if k!='content_proof'}):return 'missing_binding'
        if proof.get('revoked'):return proof['revoked']['reason']
        if question is None or proof.get('question')!=question_digest(question):return 'question_changed'
        values=self.fingerprints(id)
        if values is None:return 'prerequisites_changed'
        for field,reason in [('content','content_changed'),('requirements','prerequisites_changed'),('boundary','goal_boundary_changed')]:
            if proof.get(field)!=values[field]:return reason
        return None

    def validity(self,basis,question=None):
        reason=self.reason(basis,question)
        return dict(status='needs_recheck' if reason else 'current',reason=reason,
            method=METHOD if (basis or {}).get('content_proof') else 'legacy-version-v1')


def project_records(data,scope,original=None):
    if original is None:original=questions(data)
    for message in data.get('messages',[]):
        for action in message.get('actions',[]):
            record=action.get('data',{}).get('practice')
            if action.get('kind')=='practice' and record:
                if not action['data'].get('_practice_basis') and not message.get('node_id'):
                    continue  # Legacy goal-wide practice is not node evidence.
                record['validity']=scope.validity(action['data'].get('_practice_basis'),original.get(record['question_id']))


def finalize_changes(s,goal_ids):
    """Revoke changed bases atomically with map/goal edits; reads never write.

    JSON history needs no database migration. CAS prevents a concurrent chat from
    overwriting revocations; conflict rolls back the graph transaction as well.
    """
    changed=set()
    for id in sorted(goal_ids):
        goal=s.scalar(select(Goal).where(Goal.id==id).with_for_update())
        if not goal:continue
        from skillsmap.services.agent_workspace import working_graph
        graph,patch_id=working_graph(s,goal.owner_id,goal)
        scope=EvidenceScope(goal,graph,patch_id)
        rows=list(s.scalars(select(AgentConversation).where(AgentConversation.goal_id==id,
            AgentConversation.owner_id==goal.owner_id).order_by(AgentConversation.id)))
        originals=question_index(rows)
        for row in rows:
            data=deepcopy(row.data);touched=False
            from skillsmap.services.agent_resources import revoke_resources
            touched=revoke_resources(data,scope)
            for m in data.get('messages',[]):
                for action in m.get('actions',[]):
                    basis=action.get('data',{}).get('_practice_basis') or {}
                    proof=basis.get('content_proof');record=action.get('data',{}).get('practice') or {}
                    if not proof or proof.get('revoked'):continue
                    reason=scope.reason(basis,originals.get(record.get('question_id')))
                    if reason:
                        proof['revoked']=dict(reason=reason,at=timestamp());touched=True
            if not touched:continue
            result=s.execute(update(AgentConversation).where(AgentConversation.id==row.id,
                AgentConversation.version==row.version).values(data=data,version=row.version+1,updated_at=timestamp()))
            if result.rowcount!=1:raise ApiFailure('VERSION_CONFLICT','学习依据正在更新，请稍后继续',409)
            s.refresh(row);changed.add(row.id)
    # Views returned inside a transaction are dicts, serialized after commit.
    # Refresh them before returning so the next message has the committed version.
    from skillsmap.services.agent_conversations import view
    for row,result,before,limit in s.info.get('_practice_views',[]):
        if row.id in changed:
            value=view(s,row,before,limit,register=False)
            result.clear();result.update(value)
