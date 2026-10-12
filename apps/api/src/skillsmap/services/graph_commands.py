"""Backend-owned incremental graph tools, staged until the reviewed turn commits."""
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.contracts import validate, validate_graph, shared
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.models.entities import Job, Patch
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import current_graph, check_base, apply_operations
from skillsmap.services.agent_workspace import working_graph, graph_diff


def seed_graph(goal):
    spec=goal['spec'];boundary=spec['boundary']
    node=dict(node_id=new_id(), title=spec['title'], description=spec['purpose'] or spec['title'],kind='goal',
        scope=dict(capability_id=None,coverage=boundary['included_topics'] or [spec['title']],
                   depth=boundary['target_depth'],context=(spec['purpose'] or spec['title'])[:1000]),evidence_refs=[])
    return dict(goal_id=goal['goal_id'],goal_version=goal['goal_version'],graph_version=goal.get('graph_version',0),
        working_patch_id='staged',nodes=[node],edges=[],sources=[],warnings=[],content_status='source_missing')


class GraphCommands:
    """A bounded tool batch may reference new nodes using local aliases.

    IDs, incident-edge deletion, unchanged data and source metadata are owned by
    the server. Scope changes require replacement: existing evidence is untouched.
    Every batch succeeds atomically, including aliases; failed batches leave no edits.
    """
    def __init__(self, goal, graph):
        self.goal=deepcopy(goal);self.before=deepcopy(graph)
        self.graph=deepcopy(graph) if graph else seed_graph(goal)
        self.aliases={};self.touched=False

    def read(self, query=''):
        graph=self.graph;parts=query.split();offset=0
        if query.startswith('page:'):
            try:offset=max(0,int(query[5:]))
            except ValueError:return {'error':'invalid_cursor'}
            nodes=graph['nodes'][offset:offset+40]
        elif query:
            ids={self.aliases.get(part,part) for part in parts}
            nodes=[n for n in graph['nodes'] if n['node_id'] in ids or query.casefold() in n['title'].casefold()][:40]
        else:nodes=graph['nodes'][:40]
        ids={n['node_id'] for n in nodes}
        return dict(node_count=len(graph['nodes']),edge_count=len(graph['edges']),nodes=deepcopy(nodes),
            capacity={name:shared.SCHEMA['$defs']['SkillGraph']['properties'][name]['maxItems'] for name in ('nodes','edges','sources')},
            edges=deepcopy([e for e in graph['edges'] if e['source_id'] in ids and e['target_id'] in ids][:80]),
            next_cursor=f'page:{offset+40}' if offset+40<len(graph['nodes']) and (not query or query.startswith('page:')) else None,
            truncated=len(graph['nodes'])>len(nodes),aliases=deepcopy(self.aliases))

    def apply(self, commands, sources=()):
        validate(commands,'GraphCommands')
        graph=deepcopy(self.graph);aliases=deepcopy(self.aliases)
        nodes={n['node_id']:n for n in graph['nodes']};edges={e['edge_id']:e for e in graph['edges']}
        catalog={s['source_id']:s for s in [*graph['sources'],*sources]}
        used=set();created=[]
        def ref(value):return aliases.get(value,value)
        for cmd in commands:
            op=cmd['op']
            ids=cmd.get('source_ids',[])
            if any(id not in catalog for id in ids):raise ApiFailure('VALIDATION_FAILED','操作引用了不存在的资料',422)
            used.update(ids)
            if op=='add_node':
                alias=cmd.get('key')
                if alias and (alias in aliases or alias in nodes):raise ApiFailure('VALIDATION_FAILED','新节点别名重复',422)
                id=new_id();scope=cmd.get('scope') or dict(capability_id=None,coverage=[cmd['title']],
                    depth=self.goal['spec']['boundary']['target_depth'],context=(self.goal['spec']['purpose'] or self.goal['spec']['title'])[:1000])
                node=dict(node_id=id,title=cmd['title'],description=cmd['description'],kind=cmd['kind'],scope=deepcopy(scope),evidence_refs=list(ids))
                if node['kind']=='goal':raise ApiFailure('VALIDATION_FAILED','目标节点由系统维护，请新增学习节点',422)
                validate(node,'SkillNode');nodes[id]=node;created.append(id)
                if alias:aliases[alias]=id
            elif op=='update_node':
                id=ref(cmd['node_id']);node=nodes.get(id)
                if not node:raise ApiFailure('NOT_FOUND','找不到待修改节点',404)
                if node['kind']=='goal' and cmd.get('title',node['title'])!=node['title']:
                    raise ApiFailure('VALIDATION_FAILED','目标标题需要通过目标接口修改',422)
                node.update({k:cmd[k] for k in ('title','description') if k in cmd})
                if 'source_ids' in cmd:node['evidence_refs']=list(ids)
                validate(node,'SkillNode')
            elif op=='remove_node':
                id=ref(cmd['node_id']);node=nodes.get(id)
                if not node:raise ApiFailure('NOT_FOUND','找不到待删除节点',404)
                if node['kind']=='goal':raise ApiFailure('VALIDATION_FAILED','不能移除目标节点',422)
                del nodes[id];edges={k:e for k,e in edges.items() if id not in (e['source_id'],e['target_id'])}
                aliases={k:v for k,v in aliases.items() if v!=id}
            elif op=='add_edge':
                source,target=ref(cmd['source_id']),ref(cmd['target_id'])
                if source not in nodes or target not in nodes:raise ApiFailure('INVALID_GRAPH','关系需要引用已有节点或本批次新节点',422)
                if any(e['source_id']==source and e['target_id']==target and e['relation']==cmd['relation'] for e in edges.values()):
                    raise ApiFailure('INVALID_GRAPH','关系已存在',422)
                id=new_id();edge=dict(edge_id=id,source_id=source,target_id=target,relation=cmd['relation'],
                    requirement=cmd.get('requirement','required'),prerequisite_group=cmd.get('prerequisite_group'),evidence_refs=list(ids))
                validate(edge,'SkillEdge');edges[id]=edge
            elif op=='remove_edge':
                id=cmd['edge_id']
                if id not in edges:raise ApiFailure('NOT_FOUND','找不到待删除关系',404)
                del edges[id]
        graph.update(nodes=list(nodes.values()),edges=list(edges.values()),sources=list({s['source_id']:s for s in [*graph['sources'],*[catalog[id] for id in sorted(used)]]}.values()))
        graph['content_status']='sourced' if graph['sources'] else 'source_missing'
        for name,label in (('nodes','节点'),('edges','关系'),('sources','资料')):
            maximum=shared.SCHEMA['$defs']['SkillGraph']['properties'][name]['maxItems']
            if len(graph[name])>maximum:
                raise ApiFailure('INVALID_GRAPH',f'地图已达到容量（{maximum} 个{label}）。请拆分为另一个领域继续扩展，保留现有内容，不要为腾空间删除已有节点。',422)
        validate_graph(graph)
        self.graph=graph;self.aliases=aliases;self.touched=True
        return dict(staged=True,created_node_ids=created,aliases=deepcopy(aliases),node_count=len(nodes),edge_count=len(edges),
            changes=graph_diff(self.before,graph),instruction='操作已暂存。复查本轮变化后以edit_graph行动完成本轮，不要重写完整地图。')

    def delta(self):return graph_diff(self.before,self.graph)


def commit(s, owner, goal_id, body, *, run_id=None):
    """Version check, source check, full structure check and append in one transaction."""
    goal=owned_goal(s,owner,goal_id,True)
    check_base(goal,body['base_goal_version'],body['base_graph_version'])
    graph,actual=working_graph(s,owner,goal)
    if actual!=body['working_patch_id']:raise ApiFailure('VERSION_CONFLICT','地图已更新，请基于最新版本继续',409)
    if s.scalar(select(Job.id).where(Job.goal_id==goal_id,Job.status.in_(['queued','running']))):
        raise ApiFailure('RATE_LIMITED','地图正在更新，请稍后继续',429,True)
    operations=body.get('operations')
    if operations is None:
        buffer=GraphCommands(dict(goal_id=goal.id,goal_version=goal.goal_version,graph_version=goal.graph_version,spec=goal.spec),graph)
        buffer.apply(body['commands'],(graph or {}).get('sources',[]));operations=buffer.delta()
    if not operations:raise ApiFailure('VALIDATION_FAILED','本轮没有地图变化',422)
    source_refs=deepcopy(body.get('sources',(graph or {}).get('sources',[])))
    candidate=dict(goal_id=goal.id,base_goal_version=goal.goal_version,base_graph_version=goal.graph_version,
        kind='expand' if graph else 'initial',operations=operations,sources=source_refs,source_versions=[],node_mappings=[],
        reason=body['reason'],validation=dict(structural='passed',semantic='pending',issues=[]),
        content_status='sourced' if source_refs else 'source_missing',warnings=[],orphaned_node_ids=[])
    after=apply_operations(goal,graph,candidate)
    # Historical learning events stay in their original identity and scope.
    candidate['orphaned_node_ids']=[n['node_id'] for n in (graph or {}).get('nodes',[]) if not any(x['node_id']==n['node_id'] for x in after['nodes'])]
    candidate['operations']=graph_diff(current_graph(s,goal),after)
    candidate.update(patch_id=new_id(),created_at=timestamp(),status='proposed')
    validate(candidate,'GraphPatch');apply_operations(goal,current_graph(s,goal),candidate)
    patch=Patch(id=candidate['patch_id'],owner_id=owner,goal_id=goal.id,status='proposed',data=candidate);s.add(patch)
    job=Job(id=new_id(),owner_id=owner,goal_id=goal.id,status='succeeded',created_at=candidate['created_at'],lease_until=0,
        result_patch_id=patch.id,payload=dict(agent_automatic=True,automatic_publication='pending',working_base_patch_id=actual,
            working_round_operations=operations,agent_run_id=run_id,incremental_tools=True))
    s.add(job);s.flush()
    return dict(patch_id=patch.id,job_id=job.id,node_count=len(after['nodes']),edge_count=len(after['edges']))
