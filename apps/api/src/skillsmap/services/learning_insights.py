"""Read-only, provenance-bound blind spots and cross-goal bridge candidates."""
from copy import deepcopy
from collections import defaultdict
import base64
import hashlib
import json
import re
import unicodedata
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import Goal, CapabilityTransfer
from skillsmap.repositories.database import owned_goal
from skillsmap.services.learning_footprints import read as footprints
from skillsmap.services.route_sandbox import route, DEFAULT_CONSTRAINTS
from skillsmap.services.learner_position import read as position


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def blind_spots(s,owner,goal_id,settings=None):
    goal,graph,patch,context,summaries,records=footprints(s,owner,goal_id,settings=settings,_internal=True)
    graph=graph or dict(nodes=[],edges=[])
    learner=position(s,owner,goal,graph)
    verified={n['node_id'] for n in summaries if n['status']=='verified'}
    ordered=route(graph,verified,DEFAULT_CONSTRAINTS)['steps']
    required={n['node_id'] for n in ordered if n['required']}
    order={n['node_id']:i for i,n in enumerate(ordered)}
    by_node={n['node_id']:n for n in graph['nodes']}
    records_by_node=defaultdict(list)
    for record in records:
        if record['status']!='replaced':records_by_node[record['node_id']].append(record)
    successors=defaultdict(set)
    for e in graph['edges']:
        if e['requirement']!='required' or e['relation']=='application':continue
        prior,after=(e['target_id'],e['source_id']) if e['relation']=='composition' else (e['source_id'],e['target_id'])
        successors[prior].add(after)
    result=[]
    for summary in summaries:
        id=summary['node_id'];record_rows=records_by_node[id]
        current=[r for r in record_rows if r['status']=='current']
        dimensions=[d for d in learner['dimensions'] if id in d['node_ids']]
        status=summary['status']
        status={'project':'practiced','reported':'reported'}.get(status,status)
        if status not in ('verified','conflicted') and any((r.get('event',{}).get('assessment') or {}).get('result')=='failed' for r in current):
            status='needs_work'
        if status=='unknown' and any(d['status']=='self_reported' for d in dimensions):status='reported'
        current_questions={r['practice']['question_id'] for r in current if r.get('practice')}
        if status=='unknown' and any(d['status']=='practice_observed' and set(d['practice_question_ids'])&current_questions for d in dimensions):status='practiced'
        downstream=set();todo=list(successors[id])
        while todo:
            other=todo.pop()
            if other in downstream or other==id:continue
            downstream.add(other);todo.extend(successors[other])
        weak=[]
        for record in current:
            practice=record.get('practice') or {}
            for item in practice.get('item_feedback',[]):
                if item['outcome']!='looks_correct':
                    weak.append(dict(record_id=record['record_id'],question_id=practice['question_id'],
                        item_id=item['item_id'],feedback=item['feedback'],misconception=item.get('misconception'),next_step=item.get('next_step')))
        reason=('先重新核对这部分依据' if status in ('needs_recheck','conflicted') else
            f'这处基础连接 {len(downstream)} 项后续内容' if downstream else
            '当前目标所需内容' if id in required else '可按兴趣继续')
        result.append(dict(node_id=id,title=by_node[id]['title'],status=status,required=id in required,
            downstream_count=len(downstream),reason=reason,
            record_ids=[r['record_id'] for r in record_rows[:10]],
            dimensions=[dict(label=d['label'],status=d['status'],summary=d['summary'],quotes=d['quotes']) for d in dimensions],
            weak_points=weak[:10],next_action='review' if status=='verified' else 'repair' if status=='needs_work' else 'recheck' if status in ('needs_recheck','conflicted') else 'diagnose'))
    priority={'conflicted':0,'needs_recheck':1,'needs_work':2,'unknown':3,'reported':4,'practiced':5,'verified':6}
    result.sort(key=lambda n:(n['status']=='verified',not n['required'],priority[n['status']],-n['downstream_count'],order.get(n['node_id'],1001),n['node_id']))
    value=dict(goal_id=goal.id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        working_patch_id=patch,snapshot_id=digest(dict(owner=owner,basis=context['decision_basis_id'],records=records,learner=learner)),
        nodes=result,counts={status:sum(n['status']==status for n in result) for status in priority},
        next_node_id=next((n['node_id'] for n in result if n['required'] and n['status']!='verified'),None),
        graph_ready=bool(graph['nodes'] and graph.get('goal_version')==goal.goal_version and goal.status not in ('archived','deleted')))
    validate(value,'BlindSpotMap');return value


def normalized(value):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',value).casefold()).strip()


def _topics(scope):
    return {normalized(x):x for x in scope['coverage'] if len(normalized(x))>=2}


def bridges(s,owner,goal_id,settings=None,source_goal_id=None,cursor=None,*,_context=None):
    target=owned_goal(s,owner,goal_id)
    available=list(s.scalars(select(Goal).where(Goal.owner_id==owner,Goal.id!=goal_id,
        Goal.status.notin_(('deleted','archived'))).order_by(Goal.created_at.desc(),Goal.id).limit(1001)))
    if len(available)>1000:raise ApiFailure('VALIDATION_FAILED','目标过多，请先整理历史领域',422)
    source=next((g for g in available if g.id==source_goal_id),None) if source_goal_id else next(iter(available),None)
    if source_goal_id and not source:raise ApiFailure('NOT_FOUND','找不到可用的来源目标',404)
    goals=[dict(goal_id=g.id,title=g.spec['title'],domain=g.spec['domain']) for g in available]
    tg,tgraph,tpatch,tc,ts,tr=footprints(s,owner,goal_id,settings=settings,_internal=True)
    tgraph=tgraph or dict(nodes=[],edges=[])
    candidates=[];source_snapshot=None
    if source:
        sg,sgraph,spatch,sc,ss,sr=footprints(s,owner,source.id,settings=settings,_internal=True)
        sgraph=sgraph or dict(nodes=[],edges=[])
        source_snapshot=dict(goal=sg.spec,version=sg.goal_version,patch=spatch,basis=sc['decision_basis_id'],records=sr)
        source_summaries={n['node_id']:n for n in ss}
        active=set()
        if not tpatch and not spatch and tgraph.get('goal_version')==target.goal_version and sgraph.get('goal_version')==source.goal_version:
            from skillsmap.services.capability_transfers import active_inputs
            links,_=active_inputs(s,owner,target,tgraph)
            active={row.id for row in links}
        mappings=list(s.scalars(select(CapabilityTransfer).where(CapabilityTransfer.owner_id==owner,
            CapabilityTransfer.source_goal_id==source.id,CapabilityTransfer.target_goal_id==target.id).order_by(CapabilityTransfer.updated_at.desc(),CapabilityTransfer.id)))
        by_pair={}
        for m in mappings:by_pair.setdefault((m.data['source_node_id'],m.data['target_node_id']),m)
        topic_index=defaultdict(set);identity_index=defaultdict(set)
        source_nodes={n['node_id']:n for n in sgraph['nodes']}
        for n in source_nodes.values():
            for term in _topics(n['scope']):topic_index[term].add(n['node_id'])
            if n['scope'].get('capability_id'):identity_index[n['scope']['capability_id']].add(n['node_id'])
        for tn in tgraph['nodes']:
            tt=_topics(tn['scope']);matches=set()
            for term in tt:matches.update(topic_index[term])
            if tn['scope'].get('capability_id'):matches.update(identity_index[tn['scope']['capability_id']])
            for id in sorted(matches):
                sn=source_nodes[id];st=_topics(sn['scope']);shared=sorted(set(tt)&set(st))
                same=(set(st)==set(tt) and sn['scope']['depth']==tn['scope']['depth'] and
                    sn['scope']['context']==tn['scope']['context'] and bool(shared))
                differences=[]
                if set(st)!=set(tt):differences.append('涉及的知识范围不同')
                if sn['scope']['depth']!=tn['scope']['depth']:differences.append('学习深度不同')
                if sn['scope']['context']!=tn['scope']['context']:differences.append('应用情境不同')
                m=by_pair.get((id,tn['node_id']))
                status='connected' if m and m.id in active else 'revoked' if m and m.status=='revoked' else 'needs_recheck' if m else 'candidate'
                state=source_summaries[id]
                def endpoint(g,n,patch):return dict(goal_id=g.id,goal_title=g.spec['title'],node_id=n['node_id'],title=n['title'],
                    scope=deepcopy(n['scope']),goal_version=g.goal_version,graph_version=g.graph_version,working_patch_id=patch)
                candidates.append(dict(bridge_id=digest([owner,source.id,id,target.id,tn['node_id']]),
                    source=endpoint(source,sn,spatch),target=endpoint(target,tn,tpatch),
                    relation='same_scope' if same else 'overlap',shared_topics=[tt[x] for x in shared],
                    differences=differences,status=status,transfer_id=m.id if m else None,
                    available=bool(tgraph.get('goal_version')==target.goal_version and sgraph.get('goal_version')==source.goal_version and target.status not in ('archived','deleted')),
                    match_basis='coverage' if shared else 'capability_id',
                    source_status=state['status'],source_record_count=state['total_count']))
                if len(candidates)>10000:raise ApiFailure('VALIDATION_FAILED','相近节点过多，请先细分这两个领域的知识范围',422)
    candidates.sort(key=lambda b:(b['status']!='connected',b['relation']!='same_scope',-len(b['shared_topics']),b['bridge_id']))
    snapshot=digest(dict(owner=owner,target=tc['decision_basis_id'],records=tr,source=source_snapshot,candidates=candidates))
    if _context:
        if _context['snapshot_id']!=snapshot:raise ApiFailure('VERSION_CONFLICT','知识桥已更新，请重新打开',409)
        candidate=next((b for b in candidates if b['bridge_id']==_context['bridge_id']),None)
        if not candidate:raise ApiFailure('NOT_FOUND','找不到这处知识桥',404)
        if not candidate['available']:raise ApiFailure('VERSION_CONFLICT','请先更新这两个目标的学习地图',409)
        return {**candidate,'instruction':'这是由实际知识范围或能力标识找到的候选衔接，不是等价认证或掌握证明。解释两端的共同点、深度和情境差异，可建议一两道短练习；不得复制另一目标的掌握状态。'}
    offset=0
    if cursor:
        try:
            if len(cursor)>512 or not re.fullmatch('[A-Za-z0-9_-]+',cursor):raise ValueError()
            data=json.loads(base64.urlsafe_b64decode(cursor+'='*((-len(cursor))%4)))
            if set(data)!={'snapshot','offset'} or type(data['offset']) is not int or data['offset']<0 or data['offset']%20:raise ValueError()
            if data['snapshot']!=snapshot:raise ApiFailure('VERSION_CONFLICT','知识桥已更新，请重新读取',409)
            offset=data['offset']
            if offset>len(candidates):raise ValueError()
        except (ValueError,TypeError,UnicodeError):raise ApiFailure('VALIDATION_FAILED','暂时无法读取这页知识桥',422) from None
    next_cursor=base64.urlsafe_b64encode(json.dumps(dict(snapshot=snapshot,offset=offset+20)).encode()).decode().rstrip('=') if offset+20<len(candidates) else None
    value=dict(goal_id=target.id,goal_version=target.goal_version,graph_version=target.graph_version,working_patch_id=tpatch,
        snapshot_id=snapshot,source_goal_id=source.id if source else None,goals=goals,bridges=candidates[offset:offset+20],
        total_count=len(candidates),next_cursor=next_cursor)
    validate(value,'KnowledgeBridgeMap');return value
