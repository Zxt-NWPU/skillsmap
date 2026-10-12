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
            existing=[r for r in existing if (r['node_id'],r['source']['url'])!=(node,source['url'])]
            existing.append(item)
    row.data={**row.data,'_resources':existing}


def node_resources(threads,graph,node_id=None):
    nodes={n['node_id'] for n in (graph or {}).get('nodes',[])};items={}
    for row in sorted(threads,key=lambda r:(r.updated_at,r.id)):
        for item in row.data.get('_resources',[]):
            if item['node_id'] in nodes and (not node_id or item['node_id']==node_id):
                items[(item['node_id'],item['source']['url'])]=deepcopy(item)
    return list(items.values())
