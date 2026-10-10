"""Delegate draft organization to Agent, retaining user-only ability statements."""
from copy import deepcopy
import re

from skillsmap.core.contracts import validate
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
from skillsmap.core.errors import ApiFailure

PAUSE = re.compile(r"先别(?:创建|生成)|暂(?:时)?不(?:创建|生成)|不要(?:创建|生成|建图)|只(?:想)?聊|先不建")
ABILITY = re.compile(r"零基础|从未|没学过|不懂|不会|没有.{0,8}基础|我(?:目前)?(?:只)?会|只会|会一点|学过|写过|做过|用过|掌握|初学|新手")


def agent_draft(prepared, action, message):
    """Agent owns meaning; server checks shape and literal personal provenance."""
    draft = deepcopy(prepared['draft'])
    fields = deepcopy(action.get('draft_suggestions', {}))
    clear_level = fields.get('current_level') == ''
    fields.pop('current_level', None)  # Never accept an inferred personal grade.
    states = deepcopy(prepared['field_state'])
    version = prepared['base_version']
    if clear_level:
        draft['current_level'] = ''
        states['spec.current_level'] = dict(status='cleared', base_conversation_version=version)
    for key, value in fields.items():
        updates = [('boundary.' + k, v) for k, v in value.items()] if key == 'boundary' else [(key, value)]
        for path, item in updates:
            if path.startswith('boundary.'):
                draft.setdefault('boundary', {})[path.split('.')[1]] = item
            else:
                draft[path] = item
            states['spec.' + path] = dict(status='suggested', base_conversation_version=version)
    quote = action.get('current_level_quote', '')
    user_turns = [message, *((prepared.get('old') or {}).get('turns', []))]
    user_texts = [t if isinstance(t, str) else t['message'] for t in user_turns]
    if quote:
        if clear_level:
            raise ApiFailure('VALIDATION_FAILED', '基础描述不能同时清空和设置')
        if not any(quote in text for text in user_texts):
            raise ApiFailure('VALIDATION_FAILED', '基础描述没有对应的用户原句')
        draft['current_level'] = quote
        states['spec.current_level'] = dict(status='explicit', base_conversation_version=version)
    validate(draft, 'GoalDraft')
    return draft, states


def complete_agent_input(draft):
    # Structural completeness only; no domain/ability/acceptance keyword parser.
    try:
        validate(draft, 'GoalInput')
    except ApiFailure:
        return False
    required = ('title', 'domain', 'purpose', 'current_level', 'explanation_preference')
    boundary = draft['boundary']
    return all(draft[k].strip() for k in required) and bool(boundary['included_topics']) and boundary['target_depth'] != 'unspecified'


def organize_agent_draft(prepared, action, body):
    draft, states = agent_draft(prepared, action, body['message'])
    # The model explicitly chooses whether it needs another natural answer.
    paused = bool(action.get('pause_creation', False))
    ready = action.get('ready_to_start') is True and not paused and complete_agent_input(draft)
    review = dict(questions=[], suggested_spec=deepcopy(draft) if ready else None,
                  ready_to_confirm=ready, warnings=[])
    return draft, states, review, paused


def current_level_evidence(message, quote=''):
    """Keep a literal ability statement even if the model omitted its quote.

    No inferred grade: a narrow first-person clause is saved verbatim. Questions,
    hypothetical and third-party claims never become the learner's ability.
    """
    if re.search(r'[？?]|如果|假如|假设|他说|她说|朋友|同学', message):
        return ''
    if quote and quote in message and ABILITY.search(quote) and not re.search(r'比如|例如', message):
        return quote
    for clause in re.split(r'[，,。；;！!\n]', message):
        if re.search(r'比如|例如', clause):
            continue
        match = re.search(r'我(?:目前|现在|只|仅|已经|曾经|以前|还|完全|是|刚|基本)*\s*(?:会|不会|没学过|没有.{0,6}基础|不懂|学过|写过|做过|用过|掌握|从未)[^，,。；;？！?\n]{1,300}', clause)
        if match:
            return match.group().strip()
        match = re.fullmatch(r'\s*(?:完全)?零基础\s*', clause)
        if match:
            return match.group().strip()
    return ''


def organize_draft(prepared, proposed, action, body):
    draft, states = deepcopy(prepared['draft']), deepcopy(prepared['field_state'])
    for path, state in proposed.get('field_state_updates', {}).items():
        if state['status'] in ('needs_clarification', 'cleared'):
            states[path] = deepcopy(state)
    fields = action.get('draft_suggestions', {})
    version = prepared['base_version']
    hypothetical = re.search(r'如果|假如|假设|比如|例如|他说|她说|朋友|同学', body['message'])

    def set_field(path, value, status, turn_index=None):
        if path.startswith('boundary.'):
            draft.setdefault('boundary', {})[path.split('.')[1]] = deepcopy(value)
        else:
            draft[path] = deepcopy(value)
        state = dict(status=status, base_conversation_version=version)
        if turn_index is not None:
            state['source_turn_index'] = turn_index
        states['spec.' + path] = state

    # Planning choices need no separate form. Cleared/conflicting user fields
    # cannot be restored by an unsupported model suggestion.
    for key, value in fields.items():
        values = [('boundary.' + k, v) for k, v in value.items()] if key == 'boundary' else [(key, value)]
        for path, item in values:
            if path == 'current_level' or states.get('spec.' + path, {}).get('status') in ('cleared', 'needs_clarification'):
                continue
            if states.get('spec.' + path, {}).get('status') not in ('explicit', 'user_provided'):
                set_field(path, item, 'suggested')
    # Apply only rule proposals with exact user evidence. B remains a pure
    # proposal algorithm; this authorized business layer owns automatic saves.
    for p in proposed['clarification'].get('field_proposals', []):
        path = p['field_path'].removeprefix('spec.')
        if path == 'current_level' and hypothetical:
            continue
        if p['status'] == 'explicit' and p['operation'] in ('set', 'clear', 'add', 'remove'):
            value = p.get('value')
            if p['operation'] == 'clear':
                value = [] if path.endswith('_topics') else 'unspecified' if path.endswith('target_depth') else ''
            elif p['operation'] in ('add', 'remove'):
                # B's evidence-backed list corrections apply to the saved list,
                # never to a fresh model replacement of the user's boundary.
                saved = prepared['draft'].get('boundary', {}).get(path.split('.')[-1], [])
                items = value if isinstance(value, list) else [value]
                value = list(dict.fromkeys([*saved, *items])) if p['operation'] == 'add' else [v for v in saved if v not in items]
            evidence = p.get('evidence', [])
            turn = max((e['turn_index'] for e in evidence), default=0)
            set_field(path, value, 'cleared' if p['operation'] == 'clear' else 'explicit', turn)
        elif p['status'] == 'needs_clarification':
            states[p['field_path']] = dict(status='needs_clarification', base_conversation_version=version)
    quote = current_level_evidence(body['message'], action.get('current_level_quote', ''))
    if quote and states.get('spec.current_level', {}).get('status') not in ('needs_clarification', 'cleared'):
        set_field('current_level', quote, 'explicit', len((prepared['old'] or {}).get('turns', [])))
    if not draft.get('explanation_preference') and states.get('spec.explanation_preference', {}).get('status') != 'cleared':
        set_field('explanation_preference', body.get('explanation_preference') or '先用简短例子，再按需要深入', 'suggested')
    boundary = draft.setdefault('boundary', {})
    if 'excluded_topics' not in boundary:
        set_field('boundary.excluded_topics', [], 'suggested')
    if 'notes' not in boundary:
        set_field('boundary.notes', '', 'suggested')
    # Defaults are labeled as Agent choices, never as explicit user answers.
    if not boundary.get('excluded_topics') and 'Agent规划默认：无排除项' not in boundary['notes'] and states.get('spec.boundary.excluded_topics', {}).get('status') not in ('user_provided', 'explicit', 'cleared'):
        boundary['notes'] = (boundary['notes'] + '\nAgent规划默认：无排除项，可在对话中调整。').strip()[:2000]
    if draft.get('purpose') and not boundary['notes']:
        boundary['notes'] = 'Agent拟定完成标准：' + draft['purpose'][:1900]
    validate(draft, 'GoalDraft')
    review = MemberBAlgorithmAdapter().clarify(dict(spec=draft, message=prepared['message']))
    # The defaults above need not satisfy B's optional acceptance phrasing;
    # ask for an observable result instead of accepting a model's ready flag.
    conflicts = [p for p, state in states.items() if state['status'] in ('needs_clarification', 'cleared')]
    ready = review['ready_to_confirm'] and not conflicts and bool(draft.get('current_level'))
    if not draft.get('current_level'):
        questions = ['你已经学过哪些相关内容？完全零基础也可以。']
        if not draft.get('purpose'):
            questions.append('你想用它完成什么？')
    else:
        questions = review['questions'][:2]
    if conflicts and not questions:
        questions = ['刚才有一处信息需要说清，请告诉我现在希望的学习范围和起点。']
    review['ready_to_confirm'] = ready
    review['questions'] = questions
    return draft, states, review, bool(PAUSE.search(body['message']))
