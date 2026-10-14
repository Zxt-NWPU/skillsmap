"""Validate answer identity and form shape; correctness belongs to the Agent."""
import json
from skillsmap.core.errors import ApiFailure


def form_issues(practice):
    items=practice.get('items',[])
    if len({item['item_id'] for item in items})!=len(items):return ['practice_form']
    for item in items:
        if item.get('coverage') and not set(item['coverage']).issubset(practice.get('coverage',[])):return ['practice_form']
        options=item.get('options',[])
        if len({option['option_id'] for option in options})!=len(options):return ['practice_form']
    return []


def feedback_issues(practice,question):
    items=question.get('items',[]);feedback=practice.get('item_feedback',[])
    if not items:return ['practice_feedback'] if feedback else []
    ids=[f['item_id'] for f in feedback]
    if len(ids)!=len(set(ids)) or set(ids)!={i['item_id'] for i in items}:return ['practice_feedback']
    # Consistency of model judgments, not grading user answers in code.
    outcomes={f['outcome'] for f in feedback}
    overall='needs_work' if 'needs_work' in outcomes else 'inconclusive' if 'inconclusive' in outcomes else 'looks_correct'
    return [] if practice.get('outcome')==overall else ['practice_feedback']


def bind_responses(question,turn,message):
    items=question.get('items');responses=turn.get('responses')
    if not items:
        if responses:raise ApiFailure('VALIDATION_FAILED','这道题请直接填写答案',422)
        return
    bad=lambda:ApiFailure('VALIDATION_FAILED','请完成当前题目的作答；你的答案已保留',422)
    if not responses or form_issues(question):raise bad()
    by_id={r['item_id']:r['answer'] for r in responses}
    if len(by_id)!=len(responses) or set(by_id)!={i['item_id'] for i in items}:raise bad()
    canonical=[]
    for item in items:
        value=by_id[item['item_id']];kind=item['kind'];ids=[o['option_id'] for o in item.get('options',[])]
        if kind=='boolean':valid=isinstance(value,bool)
        elif kind=='text':valid=isinstance(value,str) and bool(value.strip())
        elif kind=='single_choice':valid=isinstance(value,str) and value in ids
        else:
            valid=isinstance(value,list) and bool(value) and len(set(value))==len(value) and all(v in ids for v in value)
            if valid:value=[id for id in ids if id in value]
        if not valid:raise bad()
        canonical.append(dict(item_id=item['item_id'],answer=value))
    if responses!=canonical or message!=json.dumps(canonical,ensure_ascii=False,separators=(',',':')):raise bad()


def display_answer(question, responses):
    """Render only an explicitly bound form; never reinterpret arbitrary user JSON."""
    values={r['item_id']:r['answer'] for r in responses}
    lines=[]
    for index,item in enumerate(question['items'],1):
        value=values[item['item_id']]
        options={o['option_id']:o['text'] for o in item.get('options',[])}
        if item['kind']=='boolean':text='正确' if value else '错误'
        elif item['kind']=='single_choice':text=options[value]
        elif item['kind']=='multiple_choice':text='；'.join(options[id] for id in value)
        else:text=value
        lines.append(f'交付{index}：{text}' if question.get('activity')=='project' else f'第{index}题：{text}')
    return '\n\n'.join(lines)
