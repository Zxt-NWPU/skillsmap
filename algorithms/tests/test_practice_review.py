"""Spacing invariants over a frozen clock; no network or learning-gain claims."""
from copy import deepcopy
import unittest
from skillsmap_algorithms.assessment.review import review_plan


def record(id='r', node='n', question=None, day=10, outcome='looks_correct', help=False):
    return dict(record_id=id, node_id=node, question_id=question or id,
        conversation_id='c', coverage=['列表'], created_at=f'2026-10-{day:02d}T00:00:00Z',
        outcome=outcome, independence='assisted' if help else 'unknown')


class PracticeReviewTests(unittest.TestCase):
    def test_two_parts_keep_weak_coverage_and_original_record_identity(self):
        weak={**record('r',question='q',outcome='needs_work'),'item_id':'a','coverage':['长度']}
        good={**record('r',question='q'),'item_id':'b','coverage':['索引']}
        result=self.plan([good,weak])['items'][0]
        self.assertEqual(result['coverage'],['长度']);self.assertEqual(result['item_id'],'a');self.assertEqual(result['record_id'],'r')
        self.assertEqual(self.plan([good,weak]),self.plan([weak,good]))

    def test_same_coverage_weak_part_is_not_erased_by_success(self):
        weak={**record('r',question='q',outcome='needs_work'),'item_id':'a'}
        good={**record('r',question='q'),'item_id':'b'}
        self.assertEqual(self.plan([weak,good])['items'][0]['mode'],'repair')
        self.assertEqual(self.plan([good,weak]),self.plan([weak,good]))

    def test_latest_complete_grade_replaces_legacy_aggregate_and_all_parts(self):
        old=record('old',question='q',day=9,outcome='needs_work')
        current=[{**record('new',question='q',day=10),'item_id':id} for id in ('a','b')]
        result=self.plan([old,*current])['items'][0]
        self.assertEqual(result['mode'],'review');self.assertEqual(result['successful_days'],1)
        self.assertEqual(result['record_id'],'new')
        self.assertEqual(self.plan([old,*current]),self.plan(list(reversed([old,*current]))))
    def plan(self, records):
        return review_plan(records, now='2026-10-13T00:00:00Z')

    def test_spacing_uses_distinct_days_and_is_capped(self):
        for count, days in ((1,1),(2,3),(3,7),(4,7)):
            result=self.plan([record(str(i),day=9+i) for i in range(count)])['items'][0]
            self.assertEqual(result['interval_days'],days)
            self.assertEqual(result['evidence_status'],'unverified')
        self.assertEqual(self.plan([record('a'),record('b')])['items'][0]['interval_days'],1)

    def test_regrading_does_not_inflate_spacing_and_latest_result_wins(self):
        records=[record('a',question='q',day=9),record('b',question='q',day=10,outcome='needs_work')]
        item=self.plan(records)['items'][0]
        self.assertEqual(item['mode'],'repair');self.assertTrue(item['due'])
        self.assertEqual(item['successful_days'],0)

    def test_failure_and_assistance_reset_run(self):
        for outcome,help in [('needs_work',False),('inconclusive',False),('looks_correct',True)]:
            records=[record('a',day=9),record('b',day=10,outcome=outcome,help=help),record('c',day=11)]
            self.assertEqual(self.plan(records)['items'][0]['interval_days'],1)

    def test_due_repair_precedes_recent_success_and_future_items(self):
        records=[record('a','success',day=11),record('b','failure',day=12,outcome='needs_work'),
                 record('c','future',day=13)]
        self.assertEqual([i['node_id'] for i in self.plan(records)['items']],['failure','success','future'])

    def test_timezone_boundary_and_future_feedback(self):
        r=record();r['created_at']='2026-10-13T08:00:00+08:00'
        self.assertFalse(self.plan([r])['items'][0]['due'])
        r['created_at']='2026-10-14T00:00:00Z';self.assertEqual(self.plan([r])['items'],[])

    def test_invalid_and_conflicting_inputs_are_rejected(self):
        with self.assertRaises(ValueError):self.plan([record(),record()])
        for field,value in [('created_at','2026-10-10T00:00:00'),('outcome','verified'),('independence','independent')]:
            r=record();r[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):self.plan([r])

    def test_empty_order_invariance_and_no_input_mutation(self):
        self.assertEqual(self.plan([])['items'],[])
        rows=[record('a','a'),record('b','b',outcome='needs_work')];copy=deepcopy(rows)
        self.assertEqual(self.plan(rows),self.plan(list(reversed(rows))))
        self.assertEqual(rows,copy)

    def test_other_coverage_cannot_erase_a_weakness_or_extend_spacing(self):
        weak=record('a',day=9,outcome='needs_work');good=record('b',day=10)
        good['coverage']=['循环']
        self.assertEqual(self.plan([weak,good])['items'][0]['record_id'],'a')
        weak['outcome']='looks_correct'
        self.assertEqual(self.plan([weak,good])['items'][0]['interval_days'],1)
