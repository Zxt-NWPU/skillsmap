"""Private source-backed working knowledge; distinct from learner memories."""
from copy import deepcopy
from datetime import datetime
import hashlib
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.models.entities import AgentConversation, WikiDocument, WikiRevision
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import check_base
from skillsmap.integrations.member_b_algorithm import _modules

ACTIVE = {'working_draft'}
MAX_ITEMS = 500


def owned_snapshot(s, owner, goal_id, lock=False):
    goal = owned_goal(s,owner,goal_id,lock)
    query = select(WikiDocument).where(WikiDocument.goal_id==goal_id,WikiDocument.owner_id==owner)
    if lock:query=query.with_for_update().execution_options(populate_existing=True)
    row=s.scalar(query)
    snapshot=deepcopy(row.data) if row else dict(
        wiki_id='wiki-'+hashlib.sha256((owner+'\0'+goal_id).encode()).hexdigest()[:32],
        owner_id=owner,visibility='private',version=0,history_cutoff=timestamp(),items=[],applied_proposal_ids=[])
    catalog=snapshot.pop('_sources',{})
    snapshot['history_cutoff']=timestamp()
    # Refresh only from actual backend-read documents, never user/model URLs.
    threads=list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner,
        AgentConversation.goal_id==goal_id).order_by(AgentConversation.updated_at,AgentConversation.id).limit(1001)))
    if len(threads)>1000:raise ApiFailure('VALIDATION_FAILED','此领域对话过多，不能截断资料更新')
    for thread in threads:
        sources={source['source_id']:source for m in thread.data.get('messages',[])
            for source in (m.get('result') or {}).get('sources',[])}
        for source_id,document in thread.data.get('_documents',{}).items():
            source=sources.get(source_id) or catalog.get(source_id)
            if source:add_document(catalog,source,document)
    return goal,row,snapshot,catalog


def add_document(catalog, source, document):
    if not document or document.get('basis')!='page_excerpt' or document.get('url')!=source['url'] or not document.get('text'):
        return
    previous=catalog.get(source['source_id'])
    if previous and datetime.fromisoformat(previous['retrieved_at'].replace('Z','+00:00')) > datetime.fromisoformat(document['retrieved_at'].replace('Z','+00:00')):
        return  # Old thread reuse cannot replace a later actual source reread.
    if source['source_id'] not in catalog and len(catalog)>=MAX_ITEMS:
        raise ApiFailure('VALIDATION_FAILED','此领域资料库已满，请拆分领域')
    catalog[source['source_id']]=dict(source_id=source['source_id'],url=source['url'],title=source['title'],
        text=document['text'],content_version=document['sha256'],content_basis='page_excerpt',
        is_current=source.get('verification_status')!='unreachable',status='current',
        verification_status=source.get('verification_status','unverified'),retrieved_at=document['retrieved_at'])


def lifecycle(snapshot,catalog):
    _modules()
    from skillsmap_algorithms.wiki_compilation.lifecycle import propose_wiki_invalidation_updates
    # These Wiki entries contain source references, not private learner events.
    return propose_wiki_invalidation_updates(snapshot,events=[],knowledge_sources=list(catalog.values()))['actions']


def display(snapshot,catalog,query='',include_inactive=True):
    affected={a['item_id']:a for a in lifecycle(snapshot,catalog)}
    items=[]
    for item in snapshot['items']:
        status=item['status']
        if status in ACTIVE and item['item_id'] in affected:status=affected[item['item_id']]['status_after_proposal']
        if not include_inactive and status not in ACTIVE:continue
        if query and query.casefold() not in (item['title']+' '+item['claim_text']+' '+item['fact_key']).casefold():continue
        items.append(dict(item_id=item['item_id'],version=item['version'],title=item['title'],
            text=item['claim_text'],fact_key=item['fact_key'],status=status,knowledge_status='unverified',
                sources=[dict(source_id=ref,url=catalog[ref]['url'],title=catalog[ref]['title'][:500],
                quote=item['source_quotes'][ref],content_version=next(b['version'] for b in
                    item['evidence_bindings']['knowledge_sources'] if b['source_id']==ref))
                for ref in item['evidence_refs']['knowledge_source_ids'] if ref in catalog],
            supersedes_item_id=item.get('supersedes_item_id'),updated_at=item['updated_at']))
    return items


def read(s,owner,goal_id,query='',offset=0,limit=40):
    _,_,snapshot,catalog=owned_snapshot(s,owner,goal_id)
    items=display(snapshot,catalog,query)
    value=dict(goal_id=goal_id,wiki_version=snapshot['version'],items=items[offset:offset+limit],
        total=len(items),next_offset=offset+limit if offset+limit<len(items) else None)
    validate(value,'PrivateWikiPage')
    return value


def retrieve(snapshot,catalog,query):
    terms=set(query.casefold().split())
    entries=display(snapshot,catalog,include_inactive=False)
    def score(item):
        text=(item['title']+' '+item['text']).casefold()
        # Only retrieval relevance; no semantic inference or certification.
        return sum(t in text for t in terms)+sum(query[i:i+2] in text for i in range(max(0,len(query)-1)))
    return sorted((item for item in entries if score(item)>0),key=score,reverse=True)[:8]


class WikiCommands:
    """Stage atomically, then commit the reviewed result under current versions."""
    def __init__(self,snapshot,catalog):
        self.snapshot,self.catalog=deepcopy(snapshot),deepcopy(catalog)
        self.base_version=snapshot['version'];self.touched=False

    def apply(self,commands):
        validate(commands,'PrivateWikiCommands')
        current=deepcopy(self.snapshot)
        _modules()
        from skillsmap_algorithms.wiki_compilation.api import compile_wiki
        from skillsmap_algorithms.wiki_compilation.lifecycle import validate_wiki_proposal_binding,propose_wiki_restore
        changes=[]
        for command in commands:
            op=command['op']
            if op=='reconcile':
                for action in lifecycle(current,self.catalog):
                    item=next(i for i in current['items'] if i['item_id']==action['item_id'])
                    if item['status'] in ACTIVE:
                        item.update(status=action['status_after_proposal'],version=item['version']+1,updated_at=timestamp())
                        changes.append(dict(item_id=item['item_id'],op='pause'))
                continue
            old=next((i for i in current['items'] if i['item_id']==command.get('item_id')),None)
            if op in ('withdraw','restore','correct'):
                if old is None:raise ApiFailure('NOT_FOUND','找不到这条知识条目',404)
                if old['version']!=command['base_item_version']:raise ApiFailure('VERSION_CONFLICT','知识条目已变化，请重新读取',409)
            if op=='withdraw':
                if old['status']=='withdrawn':continue
                old.update(status='withdrawn',version=old['version']+1,updated_at=timestamp())
                changes.append(dict(item_id=old['item_id'],op=op));continue
            if op=='restore':
                if old['status'] not in ('withdrawn','paused'):raise ApiFailure('VERSION_CONFLICT','此条目不需要恢复',409)
                result=propose_wiki_restore(current,item_id=old['item_id'],base_wiki_version=current['version'],
                    events=[],knowledge_sources=list(self.catalog.values()),authorization_context=dict(
                        can_write_private_wiki=True,private_wiki_owner_id=current['owner_id'],authorized_event_owner_id=current['owner_id']))
                if result['status']!='proposal_ready':raise ApiFailure('VERSION_CONFLICT','资料或知识已更新，需要重新整理此条目',409)
                old.update(status='working_draft',version=old['version']+1,updated_at=timestamp())
                changes.append(dict(item_id=old['item_id'],op=op));continue
            if op=='correct' and old['status']=='superseded':raise ApiFailure('VERSION_CONFLICT','此条目已有更正，请读取最新版本',409)
            refs=command['source_quotes']
            if len(set(r['source_id'] for r in refs))!=len(refs):raise ApiFailure('VALIDATION_FAILED','同一条目来源不能重复')
            for ref in refs:
                source=self.catalog.get(ref['source_id'])
                if not source or not source['is_current'] or ref['quote'] not in source['text']:
                    raise ApiFailure('SOURCE_INSUFFICIENT','请先读取具体资料正文，并引用其中的原文',422)
            if op=='correct' and command['fact_key']!=old['fact_key']:
                raise ApiFailure('VALIDATION_FAILED','更正应保留原知识键；新主题请新建条目')
            working=deepcopy(current)
            working['items']=[i for i in working['items'] if i['status'] in ACTIVE and i!=old]
            candidate=dict(candidate_id=new_id(),claim_type='source_fact',visibility='private',owner_id=current['owner_id'],
                claim_text=command['text'],fact_key=command['fact_key'],source_refs=[r['source_id'] for r in refs],
                event_refs=[],source_quotes={r['source_id']:r['quote'] for r in refs})
            compiled=compile_wiki(dict(wiki_snapshot=working,candidates=[candidate],knowledge_sources=list(self.catalog.values()),
                events=[],authorization_context=dict(can_write_private_wiki=True,allow_private_working_sources=True,
                    private_wiki_owner_id=current['owner_id'],authorized_event_owner_id=current['owner_id'])))
            if compiled['rejected']:raise ApiFailure('SOURCE_INSUFFICIENT','资料还不足以整理这条知识',422)
            if not compiled['changes']:continue  # exact fact deduplication
            item=compiled['changes'][0]['item']
            if old:
                item.update(supersedes_item_id=old['item_id'],supersedes_item_version=old['version'])
            binding=validate_wiki_proposal_binding(item,current)
            if binding['status'] not in ('accepted','conflict'):
                raise ApiFailure('VERSION_CONFLICT','知识版本已变化，请重新整理',409)
            if len(current['items'])>=MAX_ITEMS:raise ApiFailure('VALIDATION_FAILED','此领域知识库已满，请拆分领域')
            conflicts=binding.get('conflicting_item_ids',[])
            if conflicts:
                item['status']='conflict_pending_review'
                for previous in current['items']:
                    if previous['item_id'] in conflicts:
                        previous.update(status='conflict_pending_review',version=previous['version']+1,updated_at=timestamp())
            elif old:
                old.update(status='superseded',version=old['version']+1,updated_at=timestamp())
                item['status']='working_draft'
            item.update(item_id=new_id(),version=1,title=command['title'],updated_at=timestamp())
            current['items'].append(item);current['applied_proposal_ids'].append(item['proposal_id'])
            changes.append(dict(item_id=item['item_id'],op=op))
        self.snapshot=current;self.touched=self.touched or bool(changes)
        changed_ids={c['item_id'] for c in changes}
        return dict(changes=changes,items=[i for i in display(current,self.catalog) if i['item_id'] in changed_ids],staged=True)


def commit(s,owner,goal_id,body,buffer=None):
    goal,row,snapshot,catalog=owned_snapshot(s,owner,goal_id,True)
    check_base(goal,body['base_goal_version'],body['base_graph_version'])
    if snapshot['version']!=body['base_wiki_version']:raise ApiFailure('VERSION_CONFLICT','知识库已更新，请重新读取',409)
    buffer=buffer or WikiCommands(snapshot,catalog)
    if body.get('commands'):buffer.apply(body['commands'])
    if buffer.base_version!=snapshot['version'] or buffer.snapshot['owner_id']!=owner:
        raise ApiFailure('VERSION_CONFLICT','知识库归属或版本已变化',409)
    if not buffer.touched:return read(s,owner,goal_id)
    # Any source reread during inference supersedes an old content snapshot.
    for ref,source in catalog.items():
        if ref in buffer.catalog and source['content_version']!=buffer.catalog[ref]['content_version']:
            raise ApiFailure('VERSION_CONFLICT','资料内容已经更新，请重新整理',409)
    now=timestamp();value=deepcopy(buffer.snapshot);value['version']=snapshot['version']+1
    value['history_cutoff']=now;value['_sources']=deepcopy(buffer.catalog)
    if row is None:
        row=WikiDocument(id=value['wiki_id'],owner_id=owner,goal_id=goal_id,version=value['version'],data=value,updated_at=now)
        s.add(row);s.flush()
    else:row.version,row.data,row.updated_at=value['version'],value,now
    s.add(WikiRevision(id=new_id(),document_id=row.id,version=value['version'],data=deepcopy(value),created_at=now))
    s.flush()
    return read(s,owner,goal_id)
