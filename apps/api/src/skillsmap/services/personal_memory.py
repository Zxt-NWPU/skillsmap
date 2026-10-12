"""Owned, tagged, model-written memory. Retrieval and deletion never infer mastery."""
from copy import deepcopy
from collections import Counter
import math
import heapq
import re
import json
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


def context_memories(items,limit=8,char_budget=6000):
    """Bound whole grounded records, never truncate a quote or its identity."""
    selected=[];seen=set();contents=set();used=0
    for item in items:
        identity=item['memory_id']
        normalized=' '.join(item['content'].casefold().split())
        if identity in seen or normalized in contents or item.get('status')!='active':continue
        seen.add(identity)
        cost=len(json.dumps(item,ensure_ascii=False))
        if used+cost>char_budget:continue
        selected.append(item);contents.add(normalized);used+=cost
        if len(selected)>=limit:break
    return selected


def retrieve(s,owner,query='',limit=8,*,preference_fallback=True,goal_id=None,char_budget=6000):
    stmt=select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active').order_by(UserMemory.updated_at.desc(),UserMemory.id)
    limit=max(0,min(limit,20))
    if not limit:return []
    if not query.strip():
        return context_memories([view(row) for row in s.scalars(stmt.limit(limit))],limit,char_budget)
    q=set(terms(query))-{'学习','用户','继续','现在','可以','这个','那个','一下','需要','我想','怎么'}
    frequency=Counter();count=0;total=0;fallback=[]
    for row in s.scalars(stmt.execution_options(yield_per=200)):
        doc=Counter(terms(row.data['content']+' '+' '.join(row.data['tags'])))
        frequency.update(q & doc.keys());count+=1;total+=sum(doc.values())
        if preference_fallback and row.data['kind']=='preference' and not row.data.get('goal_id') and len(fallback)<2:fallback.append(view(row))
    mean=total/max(1,count) or 1;ranked=[]
    for i,row in enumerate(s.scalars(stmt.execution_options(yield_per=200))):
        doc=Counter(terms(row.data['content']+' '+' '.join(row.data['tags'])))
        size=sum(doc.values());score=0
        for term in q & doc.keys():
            weight=math.log(1+(count-frequency[term]+.5)/(frequency[term]+.5))
            score+=weight*doc[term]*2.2/(doc[term]+1.2*(.25+.75*size/mean))
        score+=sum(1.5 for tag in row.data['tags'] if tag.casefold() in query.casefold() and q & set(terms(tag)))
        # Scope is a tie preference, never a reason to retrieve unrelated text.
        if score and goal_id and row.data.get('goal_id')==goal_id:score*=1.15
        if score:
            item=(score,-i,view(row))
            if len(ranked)<limit:heapq.heappush(ranked,item)
            elif item[:2]>ranked[0][:2]:heapq.heapreplace(ranked,item)
    # Preferences remain useful when a new topic has no lexical overlap.
    chosen=[value for _,_,value in sorted(ranked,key=lambda v:(v[0],v[1]),reverse=True)]
    return context_memories([*chosen,*fallback],limit,char_budget)


def list_memories(s,owner,query='',tag=''):
    return memory_page(s,owner,query,tag,limit=100)['items']


def history_basis(s,owner,history,summary):
    """Private provenance index, never sent to the model as extra memories."""
    originals=[m['content'] for m in history if m['role']=='user']
    originals += [q['text'] for e in summary for q in e['quotes']]
    result=[]
    for row in s.scalars(select(UserMemory).where(UserMemory.owner_id==owner,UserMemory.status=='active').execution_options(yield_per=200)):
        quotes=[q for q in row.data['quotes'] if any(q in text or text in q for text in originals)]
        if quotes:result.append(dict(memory_id=row.id,memory_version=row.version,quotes=quotes))
    return result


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
