import assert from 'node:assert/strict';
import {assistantAnswerText} from '../src/features/tutor/answer-text.ts';
const body='## 八神\n\n1. 稳定输入\n2. 取消窗口 🎮\n\n```python\np = r"C:\\new\\test"\nprint("\\n")\n```';
assert.equal(assistantAnswerText(JSON.stringify({answer:body})),body);
assert.equal(assistantAnswerText(JSON.stringify(JSON.stringify({answer:body}))),body);
assert.equal(assistantAnswerText(JSON.stringify({answer:JSON.stringify({answer:body}),action:{kind:'edit_graph'}})),body);
for(const original of [body,'```json\n{"answer":"代码示例"}\n```','{"answer":"字段","score":3}','"\\nquoted"','说明：{"answer":"示例"}'])assert.equal(assistantAnswerText(original),original);
for(const original of ['{"answer":"未结束','{"answer":null}','{"answer":""}'])assert.equal(assistantAnswerText(original),'这条回复未完整返回，请重新提问。');
console.log('PASS assistant-only envelope projection, nested encoding, code/paths/Unicode, ordinary JSON and incomplete response handling');
