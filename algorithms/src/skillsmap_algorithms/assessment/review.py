"""Evidence-bound spacing advice, not a mastery estimate or a trained model."""
from datetime import datetime, timedelta, timezone

METHOD_VERSION = 'bound-feedback-spacing-v2'


def _time(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Review timestamps must include a timezone.')
    return parsed.astimezone(timezone.utc)


def review_plan(feedback, *, now):
    """Input is server-authorized current-scope feedback, with no raw answers.

    Regrading a question replaces its previous result. Successful work must occur
    on different UTC days to extend spacing; a failure resets the run. Assistance
    and uncertain grading never extend it. None of these results confer mastery.
    """
    current = _time(now)
    questions = {}
    latest_grades={};valid=[]
    ids = set()
    for item in feedback:
        identity=(item['record_id'],item.get('item_id'))
        if identity in ids:
            raise ValueError('Feedback record IDs must be unique.')
        ids.add(identity)
        at = _time(item['created_at'])
        if at > current:
            continue
        if item['outcome'] not in ('looks_correct', 'needs_work', 'inconclusive') or item['independence'] not in ('unknown', 'assisted'):
            raise ValueError('Unsupported feedback outcome or independence.')
        key=(item['node_id'],item['question_id']);stamp=(at,item['record_id'])
        if key not in latest_grades or stamp>latest_grades[key]:latest_grades[key]=stamp
        valid.append(item)
    for item in valid:
        if (_time(item['created_at']),item['record_id'])==latest_grades[(item['node_id'],item['question_id'])]:
            questions[(item['node_id'],item['question_id'],item.get('item_id'))]=dict(item)
    # Same-question parts with identical coverage form one observation; a good
    # part must not erase a weak/uncertain part of that exact covered concept.
    scoped={};priority={'looks_correct':0,'inconclusive':1,'needs_work':2}
    for item in questions.values():
        key=(item['node_id'],item['question_id'],tuple(sorted(set(item['coverage']))))
        previous=scoped.get(key)
        if previous is None or (priority[item['outcome']],item.get('item_id',''))>(priority[previous['outcome']],previous.get('item_id','')):scoped[key]=dict(item)
        if previous and (previous['independence']=='assisted' or item['independence']=='assisted'):scoped[key]['independence']='assisted'
    groups = {}
    for item in scoped.values():
        key = (item['node_id'], tuple(sorted(set(item['coverage']))))
        groups.setdefault(key, []).append(item)
    items = []
    for (node_id, _), records in groups.items():
        records.sort(key=lambda r: (_time(r['created_at']), r['record_id']))
        days = set()
        for record in records:
            if record['outcome'] != 'looks_correct' or record['independence'] == 'assisted':
                days.clear()
            else:
                days.add(_time(record['created_at']).date())
        latest = records[-1]
        at = _time(latest['created_at'])
        if latest['outcome'] == 'needs_work':
            mode, interval, reason = 'repair', 0, '上次作答仍有遗漏，先练这一处。'
        elif latest['outcome'] == 'inconclusive' or latest['independence'] == 'assisted':
            mode, interval, reason = 'clarify', 1, '换一道短题，再独立核对一次。'
        else:
            mode, interval = 'review', (1, 3, 7)[min(len(days), 3) - 1]
            reason = '隔一段时间再练，看看能否换个场景完成。'
        due = at + timedelta(days=interval)
        items.append(dict(node_id=node_id, record_id=latest['record_id'],
            question_id=latest['question_id'], conversation_id=latest['conversation_id'],
            coverage=list(latest['coverage']), mode=mode, reason=reason,
            due_at=due.isoformat().replace('+00:00', 'Z'), due=due <= current,
            interval_days=interval, successful_days=len(days), evidence_status='unverified',
            **({'item_id':latest['item_id']} if latest.get('item_id') else {})))
    # Due repairs precede due clarifications and routine reviews. Future items
    # remain visible for scheduling, but never displace something due now.
    order = {'repair': 0, 'clarify': 1, 'review': 2}
    items.sort(key=lambda i: (not i['due'], order[i['mode']] if i['due'] else 0,
                             _time(i['due_at']), i['node_id'], i['record_id']))
    # Different covered concepts cannot erase each other's weaknesses. Show the
    # most urgent covered range per node; the full saved feedback remains intact.
    seen = set()
    selected = []
    for item in items:
        if item['node_id'] not in seen:
            selected.append(item)
            seen.add(item['node_id'])
    return dict(method_version=METHOD_VERSION, evaluated_at=now, items=selected)
