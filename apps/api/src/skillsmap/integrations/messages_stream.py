"""Assemble compatible Messages SSE without accepting unfinished search results."""
import json
import time
from copy import deepcopy


def read_messages_stream(response, budget=None, observer=None):
    message = None
    blocks = {}
    fragments = {}
    closed = set()
    stopped = False
    size = 0
    output_size = 0
    last_emit = 0.0
    last_check = 0.0
    started = time.monotonic()
    pending = []

    def reasoning():
        return '\n\n'.join(b.get('thinking', '') for b in blocks.values() if b.get('type') == 'thinking')

    def emit(force=False):
        nonlocal last_emit
        now = time.monotonic()
        if observer and (force or now-last_emit >= max(.15, output_size/250_000)):
            text = reasoning()
            if text:
                observer(text)
                last_emit = now

    def consume(lines):
        nonlocal message, stopped, output_size
        if not lines:return
        raw = '\n'.join(lines)
        if raw == '[DONE]':return
        event = json.loads(raw)
        if not isinstance(event, dict):raise ValueError('Invalid Messages event')
        kind = event.get('type')
        if kind == 'ping':return
        if stopped:raise ValueError('Event after message_stop')
        if kind == 'error':
            from skillsmap.integrations.provider_failures import check_error
            check_error(event,'search')
            raise ValueError('Messages stream error')
        if kind == 'message_start':
            if message is not None or not isinstance(event.get('message'), dict):raise ValueError('Invalid start')
            message = deepcopy(event['message'])
            if message.get('content') not in (None, []):raise ValueError('Unexpected initial blocks')
            return
        if message is None:raise ValueError('Missing message_start')
        if kind in ('content_block_start', 'content_block_delta', 'content_block_stop'):
            index = event.get('index')
            if type(index) is not int or not 0 <= index < 256:raise ValueError('Invalid block index')
            if kind == 'content_block_start':
                block = event.get('content_block')
                if index in blocks or not isinstance(block, dict):raise ValueError('Duplicate or invalid block')
                blocks[index] = deepcopy(block)
                for key in ('text', 'thinking'):
                    if key in block:
                        if not isinstance(block[key], str):raise ValueError('Invalid block text')
                        output_size += len(block[key].encode('utf-8'))
            else:
                if index not in blocks or index in closed:raise ValueError('Delta outside active block')
                block = blocks[index]
                if kind == 'content_block_stop':
                    if index in fragments:
                        value = json.loads(''.join(fragments[index]))
                        if not isinstance(value, dict):raise ValueError('Invalid tool input')
                        block['input'] = value
                    closed.add(index)
                else:
                    delta = event.get('delta')
                    if not isinstance(delta, dict):raise ValueError('Invalid block delta')
                    dtype = delta.get('type')
                    keys = {'text_delta': ('text', 'text'), 'thinking_delta': ('thinking', 'thinking'),
                            'signature_delta': ('signature', 'thinking')}
                    if dtype in keys:
                        key, expected = keys[dtype]
                        value = delta.get(key)
                        if block.get('type') != expected or not isinstance(value, str):raise ValueError('Mismatched delta')
                        block[key] = block.get(key, '') + value
                        if key != 'signature':output_size += len(value.encode('utf-8'))
                    elif dtype == 'input_json_delta':
                        value = delta.get('partial_json')
                        if block.get('type') not in ('tool_use', 'server_tool_use') or not isinstance(value, str):raise ValueError('Invalid input delta')
                        fragments.setdefault(index, []).append(value)
                    elif dtype == 'citations_delta':
                        citation = delta.get('citation')
                        if block.get('type') != 'text' or not isinstance(citation, dict):raise ValueError('Invalid citation')
                        block.setdefault('citations', []).append(deepcopy(citation))
                    else:raise ValueError('Unsupported block delta')
        elif kind == 'message_delta':
            if not isinstance(event.get('delta'), dict):raise ValueError('Invalid message delta')
            message.update(event['delta'])
            if 'usage' in event:
                if not isinstance(event['usage'], dict):raise ValueError('Invalid usage')
                message['usage'] = {**message.get('usage', {}), **event['usage']}
        elif kind == 'message_stop':
            if set(blocks) != closed or not message.get('stop_reason'):raise ValueError('Unfinished message')
            stopped = True
        # Unknown event types do not change the assembled response.
        if output_size > 2_000_000:raise ValueError('Response exceeds service storage budget')
        emit()

    while True:
        now = time.monotonic()
        if budget and now-last_check >= .15:budget.check();last_check = now
        if now-started > 900:raise TimeoutError()
        line = response.readline(2_000_001)
        if not line:break
        size += len(line)
        if size > 64_000_000 or len(line) > 2_000_000:raise ValueError('Oversized Messages stream')
        value = line.decode('utf-8').rstrip('\r\n')
        if not value:consume(pending);pending = []
        elif value.startswith('data:'):pending.append(value[5:].lstrip(' '))
    consume(pending)
    if budget:budget.check()
    if not stopped:raise ValueError('Missing message_stop')
    emit(True)
    if budget:budget.check()
    message['content'] = [blocks[index] for index in sorted(blocks)]
    return message
