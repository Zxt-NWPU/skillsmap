"""Owned, tagged, model-written memory. Retrieval and deletion never infer mastery."""
from copy import deepcopy
from collections import Counter
import math
import heapq
import re
from sqlalchemy import select
from skillsmap.models.entities import UserMemory
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.core.contracts import validate


def view(row):
    result={**deepcopy(row.data),'memory_version':row.version,'status':row.status,'updated_at':row.updated_at}
    validate(result,'AgentMemory')
    return result


def terms(text):
    tokens=re.findall(r'[a-z0-9_]+|[\u4e00-\u9fff]+',text.casefold())
    return [piece for token in tokens for piece in ([token] if token.isascii() or len(token)<3 else [token[i:i+2] for i in range(len(token)-1)])]


def retrieve(s,owner,query='',limit=20,*,preference_fallback=True,goal_id=None):
    stmt=select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active').order_by(UserMemory.updated_at.desc(),UserMemory.id)
    if not query.strip():return [view(row) for row in s.scalars(stmt.limit(limit))]
    q=set(terms(query));frequency=Counter();count=0;total=0;fallback=[]
    for row in s.scalars(stmt.execution_options(yield_per=200)):
        doc=Counter(terms(row.data['content']+' '+' '.join(row.data['tags'])))
        frequency.update(q & doc.keys());count+=1;total+=sum(doc.values())
        if preference_fallback and row.data['kind']=='preference' and len(fallback)<5:fallback.append(view(row))
    mean=total/max(1,count) or 1;ranked=[]
    for i,row in enumerate(s.scalars(stmt.execution_options(yield_per=200))):
        doc=Counter(terms(row.data['content']+' '+' '.join(row.data['tags'])))
        size=sum(doc.values());score=0
        for term in q & doc.keys():
            weight=math.log(1+(count-frequency[term]+.5)/(frequency[term]+.5))
            score+=weight*doc[term]*2.2/(doc[term]+1.2*(.25+.75*size/mean))
        score+=sum(1.5 for tag in row.data['tags'] if tag.casefold() in query.casefold())
        if goal_id and row.data.get('goal_id')==goal_id:score+=.8
        if score:
            item=(score,-i,view(row))
            if len(ranked)<limit:heapq.heappush(ranked,item)
            elif item[:2]>ranked[0][:2]:heapq.heapreplace(ranked,item)
    # Preferences remain useful when a new topic has no lexical overlap.
    chosen=[value for _,_,value in sorted(ranked,key=lambda v:(v[0],v[1]),reverse=True)]
    return chosen or fallback


def list_memories(s,owner,query='',tag=''):
    return memory_page(s,owner,query,tag,limit=100)['items']


def memory_page(s,owner,query='',tag='',before=None,limit=50):
    from skillsmap.services.collection_pages import page
    rows=s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active')
        .order_by(UserMemory.updated_at.desc(),UserMemory.id.desc()).execution_options(yield_per=200))
    q=query.strip().casefold()
    return page(rows,view,lambda row:(not q or q in (row.data['content']+' '+' '.join(row.data['tags'])).casefold()) and
                (not tag or tag in row.data['tags']),scope=owner+'\0memory\0'+q+'\0'+tag,before=before,limit=limit,tags=lambda row:row.data['tags'])


def delete(s,owner,id,body):
    row=s.scalar(select(UserMemory).where(UserMemory.id==id,UserMemory.owner_id==owner).with_for_update().execution_options(populate_existing=True))
    if row is None:raise ApiFailure('NOT_FOUND','找不到这条记忆',404)
    if row.version!=body['base_memory_version']:raise ApiFailure('VERSION_CONFLICT','记忆已更新，请刷新后再删除',409)
    row.status='deleted';row.version+=1;row.updated_at=timestamp()
    return view(row)


def save(s,owner,snapshot,proposals,goal_id):
    # Only user provenance or owned prior memory supports a model summary.
    current=snapshot['body']['message']
    origins=[current,*[m['content'] for m in snapshot.get('history',[]) if m['role']=='user']]
    origins += [q['text'] for e in snapshot.get('context_summary',[]) for q in e['quotes']]
    known={m['memory_id']:m for m in snapshot.get('memories',[])}
    origins += [quote for memory in known.values() for quote in memory['quotes']]
    deleted=list(s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='deleted')))
    blocked={q for row in deleted for q in row.data['quotes']}
    saved=[]
    for proposal in proposals:
        if any(not any(q in text for text in origins) for q in proposal['quotes']):
            raise ApiFailure('VALIDATION_FAILED','记忆没有对应的对话依据',422)
        if any((q in old or old in q) and q not in current and old not in current for q in proposal['quotes'] for old in blocked):continue
        target=proposal.get('target_memory_id')
        if target:
            if target not in known:raise ApiFailure('VALIDATION_FAILED','记忆更新不属于当前上下文',422)
            row=s.scalar(select(UserMemory).where(UserMemory.id==target,UserMemory.owner_id==owner).with_for_update().execution_options(populate_existing=True))
            # Concurrent deletion wins over an in-flight model response.
            if not row or row.status=='deleted':continue
            if row.version!=proposal.get('base_memory_version'):continue
            row.version+=1
        else:
            duplicate=next((r for r in s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active')) if r.data['content']==proposal['content']),None)
            if duplicate:
                saved.append(view(duplicate));continue
            row=UserMemory(id=new_id(),owner_id=owner,status='active',version=1,data={},updated_at=timestamp());s.add(row)
        now=timestamp()
        row.data=dict(memory_id=row.id,memory_version=row.version,status='active',content=proposal['content'],tags=proposal['tags'],kind=proposal['kind'],quotes=proposal['quotes'],evidence_status='unverified',conversation_id=snapshot['conversation_id'],goal_id=goal_id,created_at=row.data.get('created_at',now),updated_at=now,origin='agent')
        row.updated_at=now;validate(row.data,'AgentMemory');s.flush();saved.append(view(row))
    return saved
