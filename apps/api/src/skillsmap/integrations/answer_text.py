"""Unwrap response envelopes only at the assistant prose boundary, never tools."""
import json
import re

ENVELOPE_KEYS = frozenset(('answer', 'action', 'model', 'vision_model', 'sources',
                           'warnings', 'usage', 'search_depth', 'search_provider', 'execution'))
PROSE_POLICY = ('直接围绕本轮用户问题作答。当前选中节点、旧目标标题和历史只是背景，'
                '不能把不同的问题强行改讲成该标题，也不必解释标题不一致。'
                '需要的游戏、领域或术语按用户本轮原话理解；不确定时自然询问。'
                '回答正文使用自然中文和Markdown，不再套answer/action等JSON外壳。'
                '不将内部来源状态或协议字段写成开场说明；仅对具体无法确认的细节自然说明不确定。'
                '教学中确实要展示JSON、路径或代码时，放在代码块中并保留原内容。')


def answer_text(text):
    """Decode only whole, known reply objects. No global backslash replacement.

    Source metadata and actions in an accidental nested envelope are never used.
    Code fences, ordinary JSON data and quoted strings remain verbatim.
    """
    current = text
    for _ in range(4):
        raw = current.strip()
        if not raw.startswith(('{', '"')):
            return current
        try:
            value = json.loads(raw)
            for _ in range(2):
                if not isinstance(value, str) or not value.lstrip().startswith(('{', '"')):
                    break
                value = json.loads(value)
        except (ValueError, RecursionError):
            if re.match(r'^\{\s*"answer"\s*:', raw):
                raise ValueError('answer contains an incomplete response envelope') from None
            return current
        if not (isinstance(value, dict) and 'answer' in value and set(value) <= ENVELOPE_KEYS):
            return current
        if not isinstance(value['answer'], str) or not value['answer'].strip():
            raise ValueError('answer must contain non-empty Markdown prose')
        current = value['answer']
    raise ValueError('answer response envelopes are nested too deeply')


def assistant_history(items):
    """Project old assistant wrappers for inference; never rewrite stored turns."""
    result = []
    for item in items:
        if item['role'] != 'assistant':
            result.append(item)
            continue
        try:
            result.append({**item, 'content': answer_text(item['content'])})
        except ValueError:
            continue
    return result
