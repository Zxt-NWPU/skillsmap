"""Real HTTP/SQLite, synthetic observers; no model or expert-quality claims."""
from copy import deepcopy
from dataclasses import replace
import unittest
from fastapi.testclient import TestClient
from sqlalchemy import select
from skillsmap.api.application import create_app
from skillsmap.core.contracts import validate
from skillsmap.models.entities import Goal, GraphVersion, LearnerEvent, FormalCheck
import test_rule_practice as fixtures


class EvidenceWorkflowTests(unittest.TestCase):
    setUp=fixtures.RulePracticeTests.setUp
    login=fixtures.RulePracticeTests.login
    write=fixtures.RulePracticeTests.write
    seed=fixtures.RulePracticeTests.seed_graph_and_patch

    def read(self,path,client=None):
        r=(client or self.client).get('/api/v1'+path)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def scope(self,goal):
        return self.read('/goals/'+goal+'/graph')['nodes'][0]['scope']

    def check(self,goal,node,observer=None,custom=False):
        body=dict(goal_id=goal,node_id=node,scope=self.scope(goal),observer_username=observer)
        r=self.write('/checks/custom' if custom else '/checks',body)
        self.assertEqual(r.status_code,201,r.text)
        value=r.json()
        id=value['check_id']
        return self.read('/checks/'+id)

    def observer(self):
        self.settings=replace(self.settings,human_review_users=('synthetic_observer','rule_owner'),human_review_key='synthetic-only-32-character-review-key')
        cookies=self.client.cookies
        self.app=create_app(self.settings);self.addCleanup(self.app.state.db.close)
        self.client=TestClient(self.app);self.client.cookies.update(cookies);self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        other=TestClient(self.app);other.__enter__();self.addCleanup(other.__exit__,None,None,None)
        self.login(other,'synthetic_observer')
        return other

    def respond(self,record,help='none_reported'):
        r=self.write('/checks/'+record['check_id']+'/answers',dict(answer='11',help_used=help),key='answer-'+record['check_id'])
        self.assertEqual(r.status_code,201,r.text)
        validate(r.json(),'LearnerEvent')
        return r.json()

    def attest(self,record,client,result='passed',independent=True):
        current=self.read('/checks/'+record['check_id'],client)
        return self.write('/checks/'+record['check_id']+'/review',dict(base_check_version=current['check_version'],
            result=result,observed_independently=independent,explanation='合成完整观察与评分，不是真实专家评价'),client=client)

    def link(self,sg,sn,tg,tn):
        r=self.write('/capability-transfers',dict(source_goal_id=sg,source_node_id=sn,target_goal_id=tg,target_node_id=tn,
            source_goal_version=1,source_graph_version=1,target_goal_version=1,target_graph_version=1))
        self.assertEqual(r.status_code,201,r.text);validate(r.json(),'CapabilityTransfer')
        return r.json()

    def test_formal_answer_writes_scoped_unknown_event_and_is_idempotent(self):
        g,n,_=self.seed();record=self.check(g,n)
        value=self.respond(record)
        self.assertEqual(value['assessment']['result'],'passed');self.assertEqual(value['assessment']['independence'],'unknown')
        self.assertEqual(self.write('/checks/'+record['check_id']+'/answers',dict(answer='11',help_used='none_reported'),key='answer-'+record['check_id']).json(),value)
        self.assertEqual(len(self.read('/learner-events')['items']),1)
        advice=self.read('/goals/'+g+'/learning-advice')
        self.assertEqual(advice['states'][0]['status'],'assessment_unknown_independence')
        self.assertEqual(advice['states'][0]['event_refs'],[value['event_id']])

    def test_trusted_observer_supersedes_without_rewriting_and_revocation_removes_trust(self):
        other=self.observer();g,n,_=self.seed();record=self.check(g,n,'synthetic_observer')
        original=self.respond(record);review=self.attest(record,other)
        self.assertEqual(review.status_code,200,review.text)
        events=self.read('/learner-events')['items'];self.assertEqual(len(events),2)
        self.assertIn(original,events);self.assertEqual(events[-1]['supersedes_event_id'],original['event_id'])
        self.assertEqual(self.read('/goals/'+g+'/learning-advice')['states'][0]['status'],'verified_independent')
        revoked=create_app(replace(self.settings,human_review_users=()));self.addCleanup(revoked.state.db.close)
        with TestClient(revoked) as client:
            client.cookies.update(self.client.cookies)
            a=client.get('/api/v1/goals/'+g+'/learning-advice').json()
            self.assertNotEqual(a['states'][0]['status'],'verified_independent')

    def test_assistance_self_attestation_forged_fields_and_cross_account_are_blocked(self):
        other=self.observer();g,n,_=self.seed();record=self.check(g,n,'synthetic_observer')
        self.respond(record,'tutor')
        self.assertEqual(self.attest(record,other).status_code,422)
        self.assertEqual(self.attest(record,self.client).status_code,404)
        self.assertEqual(self.attest(record,other,independent=False).status_code,200)
        self.assertEqual(self.read('/goals/'+g+'/learning-advice')['states'][0]['status'],'assisted_performance')
        self.assertEqual(self.write('/checks',dict(goal_id=g,node_id=n,scope=self.scope(g),trusted_observation=True)).status_code,422)
        with TestClient(self.app) as stranger:
            self.login(stranger,'evidence_stranger')
            self.assertEqual(stranger.get('/api/v1/checks/'+record['check_id']).status_code,404)
            self.assertEqual(stranger.get('/api/v1/checks').json(),[])

    def test_stale_scope_decline_and_no_question_are_explicit(self):
        g,n,_=self.seed();record=self.check(g,n)
        with self.app.state.db.transaction() as s:s.get(Goal,g).goal_version=2
        self.assertEqual(self.write('/checks/'+record['check_id']+'/answers',dict(answer='11',help_used='none_reported')).status_code,409)
        self.assertEqual(self.write('/checks/'+record['check_id']+'/decline',{}).json()['status'],'declined')
        g2,n2,_=self.seed()
        with self.app.state.db.transaction() as s:
            graph=s.get(GraphVersion,g2+':1');d=deepcopy(graph.data);d['nodes'][0]['scope']['capability_id']='unsupported';graph.data=d
        self.assertEqual(self.write('/checks',dict(goal_id=g2,node_id=n2,scope=self.scope(g2))).status_code,422)

    def test_open_domain_custom_question_hides_private_rubric_and_observer_grades(self):
        other=self.observer();g,n,_=self.seed()
        record=self.check(g,n,'synthetic_observer',True)
        self.assertEqual(record['check']['status'],'draft')
        self.assertEqual(self.write('/checks/'+record['check_id']+'/answers',dict(answer='11',help_used='none_reported')).status_code,409)
        question=dict(base_check_version=1,question='请计算[1,2]和[3,4]的点积并说明方法。',choices=[],
            rubric=['逐项相乘再相加','给出11'],reference_answer='1*3+2*4=11',sources=['https://example.org/synthetic-material'])
        r=self.write('/checks/'+record['check_id']+'/question',question,client=other)
        self.assertEqual(r.status_code,200,r.text)
        learner=self.read('/checks/'+record['check_id']);self.assertIsNone(learner['review_materials'])
        self.assertNotIn('1*3+2*4=11',str(learner));self.assertTrue(self.read('/checks/'+record['check_id'],other)['can_review'])
        self.respond(learner)
        r=self.attest(learner,other);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.read('/goals/'+g+'/learning-advice')['states'][0]['status'],'verified_independent')

    def test_tampered_event_or_question_loses_trust(self):
        other=self.observer();g,n,_=self.seed();record=self.check(g,n,'synthetic_observer');self.respond(record)
        review=self.attest(record,other);self.assertEqual(review.status_code,200)
        with self.app.state.db.transaction() as s:
            row=s.get(FormalCheck,record['check_id']);d=deepcopy(row.data);d['public_template']['question']='changed';row.data=d
        self.assertNotEqual(self.read('/goals/'+g+'/learning-advice')['states'][0]['status'],'verified_independent')

    def test_explicit_transfer_reuses_self_report_and_revocation_preserves_original(self):
        sg,sn,_=self.seed();tg,tn,_=self.seed()
        e=self.write('/learner-events',dict(goal_id=sg,node_id=sn,scope=self.scope(sg),occurred_at='2026-10-08T00:00:00Z',note='合成学过',supersedes_event_id=None)).json()
        before=self.read('/learner-events')['items'];self.assertEqual(self.read('/goals/'+tg+'/learning-advice')['states'][0]['status'],'unknown')
        link=self.link(sg,sn,tg,tn)
        advice=self.read('/goals/'+tg+'/learning-advice');self.assertEqual(advice['states'][0]['status'],'self_reported');self.assertEqual(advice['states'][0]['event_refs'],[e['event_id']])
        self.assertEqual(self.write('/capability-transfers/'+link['transfer_id']+'/revoke',{}).status_code,200)
        self.assertEqual(self.read('/goals/'+tg+'/learning-advice')['states'][0]['status'],'unknown');self.assertEqual(self.read('/learner-events')['items'],before)

    def test_scope_context_or_versions_cannot_silently_transfer(self):
        sg,sn,_=self.seed();tg,tn,_=self.seed();link=self.link(sg,sn,tg,tn)
        with self.app.state.db.transaction() as s:s.get(Goal,sg).goal_version=2
        a=self.read('/goals/'+tg+'/learning-advice');self.assertTrue(any(link['transfer_id'] in w for w in a['warnings']))
        g,n,_=self.seed()
        with self.app.state.db.transaction() as s:
            row=s.get(GraphVersion,g+':1');d=deepcopy(row.data);d['nodes'][0]['scope']['context']='另一个情境';row.data=d
        r=self.write('/capability-transfers',dict(source_goal_id=tg,source_node_id=tn,target_goal_id=g,target_node_id=n,
            source_goal_version=1,source_graph_version=1,target_goal_version=1,target_graph_version=1))
        self.assertEqual(r.status_code,422)

    def test_unreviewed_link_never_reuses_independent_assessment(self):
        other=self.observer();sg,sn,_=self.seed();tg,tn,_=self.seed()
        record=self.check(sg,sn,'synthetic_observer');self.respond(record);self.attest(record,other)
        self.link(sg,sn,tg,tn)
        self.assertEqual(self.read('/goals/'+tg+'/learning-advice')['states'][0]['status'],'unknown')

    def test_reviewed_mapping_reuses_signed_evidence_and_keeps_source_event(self):
        other=self.observer();sg,sn,_=self.seed();tg,tn,_=self.seed()
        record=self.check(sg,sn,'synthetic_observer');self.respond(record)
        r=self.attest(record,other);self.assertEqual(r.status_code,200,r.text)
        before=self.read('/learner-events')['items'];link=self.link(sg,sn,tg,tn)
        r=self.write('/capability-transfers/'+link['transfer_id']+'/review',dict(source_graph_version=1,target_graph_version=1,rationale='合成范围等价审查'))
        self.assertEqual(r.status_code,200,r.text)
        a=self.read('/goals/'+tg+'/learning-advice');self.assertEqual(a['states'][0]['status'],'verified_independent')
        self.assertEqual(self.read('/learner-events')['items'],before)
        self.write('/capability-transfers/'+link['transfer_id']+'/revoke',{})
        self.assertEqual(self.read('/goals/'+tg+'/learning-advice')['states'][0]['status'],'unknown')

    def test_complete_history_keeps_practice_distinct_and_privacy_switch_redacts(self):
        g,n,_=self.seed();record=self.check(g,n);self.respond(record)
        r=self.write('/rule-practices',dict(template_id='check-math-vector-dot',goal_id=g,node_id=n))
        self.assertEqual(r.status_code,201,r.text)
        r=self.write('/rule-practices/'+r.json()['practice_id']+'/answers',dict(answer='11',help_used='external'))
        self.assertEqual(r.status_code,200,r.text)
        value=self.read('/goals/'+g+'/learning-history');validate(value,'LearningHistory')
        self.assertEqual((len(value['learner_events']),len(value['formal_checks']),len(value['rule_practices'])),(1,1,1))
        redacted=self.read('/goals/'+g+'/learning-history?include_records=false')
        self.assertEqual(redacted['formal_checks'],[]);self.assertEqual(redacted['learner_events'],[]);self.assertEqual(redacted['rule_practices'],[])
        self.assertIsNone(value['formal_checks'][0]['review_materials'])


if __name__=='__main__':unittest.main()
