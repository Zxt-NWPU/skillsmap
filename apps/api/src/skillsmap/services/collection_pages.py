"""Stable owned pagination. Filters run before slicing; cursors bind query scope."""
import base64
import hashlib
import json
from skillsmap.core.errors import ApiFailure


def page(rows, convert, match, *, scope, before=None, limit=50, tags=None):
    if not 1 <= limit <= 100: raise ApiFailure('VALIDATION_FAILED','分页数量须为1到100')
    signature=hashlib.sha256(scope.encode()).hexdigest()[:24]
    boundary=None
    if before:
        try:
            value=json.loads(base64.b64decode(before.encode(),altchars=b'-_',validate=True))
            if not isinstance(value,list) or len(value)!=3 or value[0]!=signature or any(not isinstance(v,str) for v in value): raise ValueError()
            boundary=tuple(value[1:])
        except (ValueError,TypeError,UnicodeError): raise ApiFailure('VALIDATION_FAILED','分页位置已失效，请重新搜索') from None
    selected=[];total=0;all_tags=set()
    for row in rows:
        if tags:all_tags.update(tags(row))
        if not match(row):continue
        total+=1
        if boundary is None or (row.updated_at,row.id)<boundary:
            if len(selected)<=limit:selected.append(row)
    cursor=None
    if len(selected)>limit:
        last=selected[limit-1]
        cursor=base64.urlsafe_b64encode(json.dumps([signature,last.updated_at,last.id]).encode()).decode()
    result=dict(items=[convert(row) for row in selected[:limit]],next_cursor=cursor,total=total)
    if tags:result['tags']=sorted(all_tags)
    return result
