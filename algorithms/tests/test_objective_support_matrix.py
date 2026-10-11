import unittest
from skillsmap_algorithms.assessment.api import get_practice_checks, grade_business_answer, _OBJECTIVE


class ObjectiveSupportMatrixTests(unittest.TestCase):
    def test_each_authored_choice_has_correct_wrong_and_inconclusive_cases(self):
        public={x['check_id']:x for x in get_practice_checks()}
        for template in _OBJECTIVE['checks']:
            with self.subTest(check=template['check_id']):
                check=public[template['check_id']]
                # All choice-based templates are exhaustively checked against
                # their authored keys; numeric templates have separate tests.
                criteria=template['criteria']
                if len(criteria)!=1 or criteria[0]['grammar']!='exact_choice':continue
                answers=set(criteria[0]['accepted_answers'])
                for choice in template['choices']:
                    result=grade_business_answer(check,dict(answer=choice,help_used='none_reported'))
                    self.assertEqual(result['result'],'passed' if choice in answers else 'failed')
                    self.assertEqual(result['independence'],'unknown')
                result=grade_business_answer(check,dict(answer='无法判定，未选择任何选项',help_used='none_reported'))
                self.assertEqual(result['result'],'inconclusive')
    def test_unmatched_domain_is_unavailable_not_invented_question(self):
        from skillsmap_algorithms.assessment.api import get_public_checks
        self.assertEqual(get_public_checks('unavailable-neurosurgery-question'),[])
