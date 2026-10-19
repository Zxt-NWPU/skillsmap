import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'apps/api/src'))
from skillsmap.integrations.answer_text import answer_text, assistant_history


class AnswerTextTests(unittest.TestCase):
    def test_whole_envelope_restores_markdown_newlines_and_unicode(self):
        body='## 八神的进阶练习\n\n1. 稳定输入\n2. 练习取消窗口 🎮\n\n[S1]'
        self.assertEqual(answer_text(json.dumps({'answer':body},ensure_ascii=False)),body)

    def test_nested_and_double_serialized_envelopes(self):
        body='第一段\n\n第二段'
        for value in (json.dumps(json.dumps({'answer':body})),json.dumps({'answer':json.dumps({'answer':body})})):
            self.assertEqual(answer_text(value),body)

    def test_metadata_is_not_an_action_or_a_source_grant(self):
        value=json.dumps({'answer':'实际回答','action':{'kind':'edit_graph'},'sources':[{'url':'https://invented.invalid'}]})
        self.assertEqual(answer_text(value),'实际回答')

    def test_code_paths_math_and_literal_newline_sequences_remain_exact(self):
        text='```python\np = r"C:\\new\\test"\nprint("\\n")\n```\n公式 $\\nabla x$'
        self.assertEqual(answer_text(text),text)
        self.assertEqual(answer_text(json.dumps({'answer':text})),text)

    def test_fenced_json_and_ordinary_json_data_are_not_unwrapped(self):
        for text in ('```json\n{"answer":"示例值"}\n```','{"answer":"字段","score":3}',
                     '[{"answer":"列表值"}]','"\\nquoted"','说明：{"answer":"示例"}'):
            self.assertEqual(answer_text(text),text)

    def test_incomplete_and_empty_protocol_answers_fail_closed(self):
        for text in ('{"answer":"未结束', '{"answer":""}', '{"answer":null}', '{"answer":[]}'):
            with self.subTest(text=text),self.assertRaises(ValueError):answer_text(text)

    def test_history_projection_leaves_user_quotes_and_stored_records_unchanged(self):
        original=[{'role':'user','content':'{"answer":"用户原文"}'},
                  {'role':'assistant','content':json.dumps({'answer':'旧回答\n第二行'})},
                  {'role':'assistant','content':'{"answer":"不完整'}]
        result=assistant_history(original)
        self.assertEqual(result,[original[0],{'role':'assistant','content':'旧回答\n第二行'}])
        self.assertNotEqual(original[1]['content'],result[1]['content'])
        self.assertEqual(len(original),3)


if __name__=='__main__':unittest.main()
