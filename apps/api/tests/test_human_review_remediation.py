"""Real HTTP/SQLite with synthetic material and identities; no expert claims."""
import copy
from dataclasses import replace
import unittest
from sqlalchemy import select
from fastapi.testclient import TestClient
from skillsmap.api.application import create_app
from skillsmap.models.entities import User, CandidateReviewRecord
from skillsmap.core.contracts import validate
import test_candidate_review_workflow as fixture


class HumanReviewRemediationTests(unittest.TestCase):
    setUp=fixture.CandidateReviewWorkflowTests.setUp
    initialize=fixture.CandidateReviewWorkflowTests.initialize
    register=fixture.CandidateReviewWorkflowTests.register
    write=fixture.CandidateReviewWorkflowTests.write
    read=fixture.CandidateReviewWorkflowTests.read
    queue=fixture.CandidateReviewWorkflowTests.queue
    generate=fixture.CandidateReviewWorkflowTests.generate
    accept=fixture.CandidateReviewWorkflowTests.accept

    def enable(self, value):
        with self.app.state.db.transaction() as s:
            row=s.get(CandidateReviewRecord,value['patch_id'])
            username=s.get(User,row.owner_id).username
            row.data={**copy.deepcopy(row.data),'generation_identity':{'provider_id':'fixture-provider','model':'fixture-model'}}
        self.settings=replace(self.settings,human_review_users=(username,),human_review_key='synthetic-test-only-manual-key-32-characters')
        cookies=self.client.cookies
        self.app=create_app(self.settings)
        self.addCleanup(self.app.state.db.close)
        self.client=TestClient(self.app);self.client.cookies.update(cookies);self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)

    def material(self,value):
        response=self.write('/patches/'+value['patch_id']+'/review-materials',dict(base_goal_version=value['base_goal_version'],base_graph_version=0,
            materials=[dict(source_id=fixture.cases.SOURCE['source_id'],text=fixture.cases.MATERIAL_TEXT)]))
        self.assertEqual(response.status_code,200,response.text);return response.json()

    def test_authorized_human_package_decisions_publication_and_advice(self):
        value=self.generate(dependencies=False);self.enable(value)
        pending=self.material(value);self.assertFalse(pending['authorized_for_publication'])
        exported=self.read('/patches/'+value['patch_id']+'/human-review-package')
        decisions=fixture.cases.make_decisions(exported['package'])['decisions']
        body=dict(base_goal_version=value['base_goal_version'],base_graph_version=0,package_fingerprint=exported['package_fingerprint'],decisions=decisions)
        response=self.write('/patches/'+value['patch_id']+'/human-review',body,key='manual-review-once')
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json()['status'],'passed',response.json())
        self.assertTrue(response.json()['binding_valid']);self.assertTrue(response.json()['authorized_for_publication'])
        self.assertEqual(self.write('/patches/'+value['patch_id']+'/human-review',body,key='manual-review-once').json(),response.json())
        accepted=self.accept(value);self.assertEqual(accepted.status_code,200,accepted.text)
        advice=self.read('/goals/'+self.goal['goal_id']+'/learning-advice');validate(advice,'LearningAdvice')
        self.assertEqual(advice['graph_version'],1);self.assertEqual(len(advice['states']),2)
        self.assertEqual(self.read('/learner-events')['items'],[])
        graph=self.read('/goals/'+self.goal['goal_id']+'/graph');node=graph['nodes'][1]
        event=self.write('/learner-events',dict(goal_id=self.goal['goal_id'],node_id=node['node_id'],scope=node['scope'],
            occurred_at='2026-10-09T00:00:00Z',note='合成自述：学过表单字段',supersedes_event_id=None))
        self.assertEqual(event.status_code,201,event.text)
        advice=self.read('/goals/'+self.goal['goal_id']+'/learning-advice')
        visible=set(advice['unmapped_event_ids'])|{ref for state in advice['states'] for ref in state['event_refs']}
        self.assertIn(event.json()['event_id'],visible)
        self.assertFalse(any(state['status']=='verified_independent' for state in advice['states']))

    def test_wrong_role_missing_material_and_changed_snapshot_never_publish(self):
        value=self.generate(dependencies=False)
        self.assertEqual(self.client.get('/api/v1/patches/'+value['patch_id']+'/human-review-package').status_code,422)
        self.enable(value);self.material(value)
        exported=self.read('/patches/'+value['patch_id']+'/human-review-package')
        self.material(value)
        changed=self.write('/patches/'+value['patch_id']+'/human-review',dict(base_goal_version=value['base_goal_version'],base_graph_version=0,
            package_fingerprint='f'*64,decisions=[]))
        self.assertEqual(changed.status_code,409)
        incomplete=self.write('/patches/'+value['patch_id']+'/human-review',dict(base_goal_version=value['base_goal_version'],base_graph_version=0,
            package_fingerprint=exported['package_fingerprint'],decisions=[]))
        self.assertEqual(incomplete.status_code,200,incomplete.text)
        self.assertFalse(incomplete.json()['authorized_for_publication']);self.assertEqual(self.accept(value).status_code,409)

    def test_summary_only_cannot_pass_and_revoked_permission_blocks_accept(self):
        value=self.generate(dependencies=False,summary=True);self.enable(value)
        exported=self.read('/patches/'+value['patch_id']+'/human-review-package')
        response=self.write('/patches/'+value['patch_id']+'/human-review',dict(base_goal_version=value['base_goal_version'],base_graph_version=0,
            package_fingerprint=exported['package_fingerprint'],decisions=fixture.cases.make_decisions(exported['package'])['decisions']))
        self.assertEqual(response.status_code,422,response.text);self.assertEqual(self.accept(value).status_code,409)
        self.material(value)
        exported=self.read('/patches/'+value['patch_id']+'/human-review-package')
        decisions=fixture.cases.make_decisions(exported['package'])['decisions']
        for decision in decisions:decision['decision']='insufficient';decision['citations']=[]
        response=self.write('/patches/'+value['patch_id']+'/human-review',dict(base_goal_version=value['base_goal_version'],base_graph_version=0,
            package_fingerprint=exported['package_fingerprint'],decisions=decisions))
        self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json()['status'],'pending')
        self.assertTrue(response.json()['binding_valid']);self.assertFalse(response.json()['authorized_for_publication'])
        self.assertEqual(self.accept(value).status_code,409)

    def test_revoked_human_role_cannot_use_previously_passed_report(self):
        value=self.generate(dependencies=False);self.enable(value);self.material(value)
        exported=self.read('/patches/'+value['patch_id']+'/human-review-package')
        response=self.write('/patches/'+value['patch_id']+'/human-review',dict(base_goal_version=value['base_goal_version'],base_graph_version=0,
            package_fingerprint=exported['package_fingerprint'],decisions=fixture.cases.make_decisions(exported['package'])['decisions']))
        self.assertTrue(response.json()['authorized_for_publication'])
        settings=replace(self.settings,human_review_users=())
        cookies=self.client.cookies;self.app=create_app(settings);self.addCleanup(self.app.state.db.close)
        self.client=TestClient(self.app);self.client.cookies.update(cookies);self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        self.assertFalse(self.read('/patches/'+value['patch_id']+'/review')['authorized_for_publication'])
        self.assertEqual(self.accept(value).status_code,409)
