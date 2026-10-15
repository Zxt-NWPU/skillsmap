"""Persist owned node links independently of map edits and message pagination."""
from copy import deepcopy
import re
from skillsmap.core.errors import ApiFailure
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import check_base


def save_resources(s,owner,row,snapshot,action,proposal,output):
    if output.get('documents'):
        documents={**row.data.get('_documents',{}),**deepcopy(output['documents'])}
        row.data={**row.data,'_documents':dict(list(documents.items())[-20:])}
    if not row.goal_id or not output.get('sources'):return
    bindings={}
    if action.get('node_id') and proposal['kind'] in ('answer','resources','next_steps','practice','learning_report'):
        citations=set(re.findall(r'\[(S\d+)\]',output['plan']['answer']))
        bindings[action['node_id']]={r['source_id'] for r in output['sources'] if r.get('citation_id') in citations}
    for step in proposal.get('learning_plan',{}).get('steps',[]):
        if step['node_id']:bindings.setdefault(step['node_id'],set()).update(step['source_ids'])
    if not bindings:return
    goal=owned_goal(s,owner,row.goal_id,True)
    if not snapshot.get('goal') or snapshot['goal']['goal_id']!=goal.id:return
    try:check_base(goal,snapshot['goal']['goal_version'],snapshot['goal']['graph_version'])
    except ApiFailure:return
    from skillsmap.services.agent_workspace import working_graph
    graph,patch_id=working_graph(s,owner,goal)
    if patch_id!=snapshot.get('working_patch_id'):return
    nodes={n['node_id'] for n in (graph or {}).get('nodes',[])}
    from skillsmap.services.practice_evidence import EvidenceScope
    scope=EvidenceScope(goal,graph,patch_id)
    existing=deepcopy(row.data.get('_resources',[]))
    for node,refs in bindings.items():
        if node not in nodes:continue
        for source in output['sources']:
            if source['source_id'] not in refs:continue
            document=(output.get('documents',{}).get(source['source_id'])
                      or row.data.get('_documents',{}).get(source['source_id']))
            read_body=bool(document and document.get('url')==source['url'])
            item=dict(node_id=node,source={k:v for k,v in source.items() if k!='citation_id'},
                      content_basis='page_excerpt' if read_body else 'link_metadata',
                      read_at=document.get('retrieved_at') if read_body else None)
            item['_resource_basis']=dict(owner_id=owner,goal_id=goal.id,**scope.fingerprints(node))
            if read_body and document.get('text') and re.fullmatch('[0-9a-f]{64}',document.get('sha256','')):
                item['document']=dict(excerpt=document['text'][:4000],sha256=document['sha256'],
                    truncated=bool(document.get('truncated') or len(document['text'])>4000))
            existing=[r for r in existing if (r['node_id'],r['source']['url'])!=(node,source['url'])]
            existing.append(item)
    row.data={**row.data,'_resources':existing}


def resource_reason(item,scope):
    basis=item.get('_resource_basis')
    if not basis:return 'missing_binding'
    if basis.get('revoked'):return basis['revoked']['reason']
    if basis.get('owner_id')!=scope.goal.owner_id or basis.get('goal_id')!=scope.goal.id:return 'missing_binding'
    if scope.goal.status in ('archived','deleted'):return 'goal_unavailable'
    values=scope.fingerprints(item['node_id'])
    if values is None:return 'node_removed'
    for field,reason in [('content','content_changed'),('requirements','prerequisites_changed'),('boundary','goal_boundary_changed')]:
        if basis.get(field)!=values[field]:return reason
    return None


def revoke_resources(data,scope):
    """Called in the same graph transaction; undo must not revive old readings."""
    touched=False
    for item in data.get('_resources',[]):
        basis=item.get('_resource_basis')
        if not basis or basis.get('revoked'):continue
        reason=resource_reason(item,scope)
        if reason:
            from skillsmap.core.errors import timestamp
            basis['revoked']=dict(reason=reason,at=timestamp());touched=True
    return touched


def node_resources(threads,graph,node_id=None,goal=None):
    from skillsmap.services.practice_evidence import EvidenceScope
    scope=EvidenceScope(goal,graph,None) if goal else None
    nodes={n['node_id'] for n in (graph or {}).get('nodes',[])};items={}
    for row in sorted(threads,key=lambda r:(r.updated_at,r.id)):
        for item in row.data.get('_resources',[]):
            if item['node_id'] in nodes and (not node_id or item['node_id']==node_id):
                from skillsmap.integrations.resource_metadata import display_source
                source = display_source(item['source'])
                if source is None:continue
                value={k:deepcopy(v) for k,v in item.items() if not k.startswith('_')}
                value['source']=source
                reason=resource_reason(item,scope) if scope else 'missing_binding'
                value['validity']=dict(status='unknown' if reason=='missing_binding' else 'needs_update' if reason else 'current',reason=reason)
                key=(item['node_id'],item['source']['url'])
                previous=items.get(key)
                if previous and previous['validity']['status']=='current' and value['validity']['status']!='current':continue
                items[key]=value
    return list(items.values())
