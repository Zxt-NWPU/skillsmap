"""Candidate-bound signed publication using synthetic reviewer identities only."""
import copy
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from sqlalchemy import select
from fastapi.testclient import TestClient
from skillsmap.api.application import create_app
from skillsmap.core.contracts import validate
from skillsmap.models.entities import Job, Patch, CandidateReviewRecord
from skillsmap.services.jobs import run_once
from skillsmap.services.candidate_reviews import ReviewDependencies
import test_job_outcomes as fixtures

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('review_cases',ROOT/'algorithms/tests/test_graph_review.py')
cases=importlib.util.module_from_spec(spec);spec.loader.exec_module(cases)


class SyntheticAuthorizedReviewer:
    is_test_fixture=False  # Exercise server authorization; not a real expert.
    def review(self,request): return cases.make_decisions(request)


class CandidateReviewWorkflowTests(unittest.TestCase):
    initialize=fixtures.JobOutcomeCases.initialize
    register=fixtures.JobOutcomeCases.register
    write=fixtures.JobOutcomeCases.write
    read=fixtures.JobOutcomeCases.read
    queue=fixtures.JobOutcomeCases.queue

    def test_live_generation_identity_matches_runtime_selected_model(self):
        from skillsmap.services.candidate_reviews import prepare_review
        from skillsmap.integrations.ai_provider import AIRuntime
        runtime = AIRuntime(self.settings)
        identity = {"provider_id": runtime.provider_id, "model": runtime.text_model}
        value = prepare_review(cases.candidate(), cases.goal(), None, cases.MATERIALS, 'member_b_live',
                               generation_identity=identity)
        self.assertEqual(value['generation_identity'], identity)
        self.assertTrue(all(item['read_status'] == 'summary_only' for item in value['materials']))

    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.dependencies=ReviewDependencies(SyntheticAuthorizedReviewer(),cases.reviewer_identity('human'),cases.ATTESTATION_KEY)
        with patch.object(fixtures,'create_app',side_effect=lambda settings:create_app(settings,review_dependencies=self.dependencies)):
            self.initialize('sqlite:///'+(Path(self.directory.name)/'review.sqlite').as_posix(),self.directory.name,create_tables=True)
        response=self.write('/goals/'+self.goal['goal_id'],dict(base_goal_version=self.goal['goal_version'],spec=cases.goal()['spec'],confirm=True),method='PATCH')
        self.assertEqual(response.status_code,200,response.text);self.goal=response.json()

    def generate(self,*,dependencies=True,summary=False):
        queued=self.queue()
        with self.app.state.db.transaction() as session:
            job=session.get(Job,queued['job_id']);job.payload={**job.payload,'algorithm_mode':'member_b_offline' if not summary else 'member_b_live'}
        value=cases.candidate(base_goal_version=self.goal['goal_version'])
        value['goal_id']=self.goal['goal_id']
        class Adapter:
            materials_resolver=staticmethod(lambda _:copy.deepcopy(cases.MATERIALS))
            def propose(self,payload):
                self.materials_resolver(payload)
                return copy.deepcopy(value)
        run_once(self.app.state.db,adapter=Adapter(),settings=self.settings,
                 review_dependencies=self.dependencies if dependencies else None)
        result=self.read('/jobs/'+queued['job_id'])
        self.assertEqual(result['status'],'succeeded',result)
        return self.read('/patches/'+result['result_patch_id'])

    def accept(self,value):
        return self.write('/patches/'+value['patch_id']+'/accept',dict(base_goal_version=self.goal['goal_version'],base_graph_version=0,acknowledge_warnings=True))

    def test_generated_candidate_signed_report_persisted_and_publication_transaction(self):
        value=self.generate();validate(value,'GraphPatch')
        summary=self.read('/patches/'+value['patch_id']+'/review');validate(summary,'CandidateReviewSummary')
        self.assertEqual(summary['status'],'passed',summary);self.assertTrue(summary['binding_valid'])
        self.assertEqual(value['validation']['semantic'],'pending')  # Original signed candidate unchanged.
        result=self.accept(value);self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.read('/learner-events')['items'],[])
        with self.app.state.db.transaction() as session:
            record=session.get(CandidateReviewRecord,value['patch_id'])
            self.assertEqual(record.data['candidate']['operations'],value['operations'])
        public=str(value)+str(summary)
        for private in ['signature','materials','attestation','HTML form fields include']:
            self.assertNotIn(private,public)

    def test_missing_reviewer_and_search_summaries_remain_pending(self):
        for options in ({'dependencies':False},{'summary':True}):
            value=self.generate(**options)
            self.assertEqual(value['review_summary']['status'],'failed' if options.get('summary') else 'pending')
            self.assertFalse(value['review_summary']['binding_valid'])
            self.assertEqual(self.accept(value).status_code,409)

    def test_report_candidate_or_source_mutation_cannot_publish(self):
        for part in ('signature','candidate','source'):
            value=self.generate()
            with self.app.state.db.transaction() as session:
                record=session.get(CandidateReviewRecord,value['patch_id']);data=copy.deepcopy(record.data)
                if part=='signature':data['report']['integrity']['signature']='0'*64
                elif part=='source':data['materials'][0]['text']+=' Changed source'
                else:
                    candidate=session.get(Patch,value['patch_id']);payload=copy.deepcopy(candidate.data);payload['reason']='Changed candidate';candidate.data=payload
                record.data=data
            summary=self.read('/patches/'+value['patch_id']+'/review')
            self.assertFalse(summary['binding_valid'])
            self.assertEqual(self.accept(value).status_code,409)

    def test_stale_goal_and_owner_isolation(self):
        value=self.generate()
        with TestClient(self.app) as other:
            self.register(other)
            self.assertEqual(other.get('/api/v1/patches/'+value['patch_id']+'/review').status_code,404)
        changed=self.write('/goals/'+self.goal['goal_id'],dict(base_goal_version=self.goal['goal_version'],spec=self.goal['spec'],confirm=True),method='PATCH')
        self.assertEqual(changed.status_code,200)
        self.goal=changed.json()
        summary=self.read('/patches/'+value['patch_id']+'/review')
        self.assertFalse(summary['binding_valid'])
        self.assertEqual(self.accept(value).status_code,409)

    def test_failed_expansion_preserves_signed_graph_and_learning_record(self):
        value=self.generate()
        accepted=self.accept(value)
        self.assertEqual(accepted.status_code,200,accepted.text)
        graph=accepted.json();node=graph['nodes'][0]
        event=self.write('/learner-events',dict(goal_id=self.goal['goal_id'],node_id=node['node_id'],
            scope=node['scope'],note='合成记录，未验证',occurred_at='2026-10-07T00:00:00Z',supersedes_event_id=None))
        self.assertEqual(event.status_code,201,event.text)
        queued=self.write('/goals/'+self.goal['goal_id']+'/patch-proposals',dict(
            base_goal_version=self.goal['goal_version'],base_graph_version=1,kind='expand',node_id=node['node_id'],
            instruction='细分合成目标',source_goal_id=None,target_graph_version=None))
        self.assertEqual(queued.status_code,202,queued.text)
        with self.app.state.db.transaction() as session:
            job=session.get(Job,queued.json()['job_id']);job.payload={**job.payload,'algorithm_mode':'member_b_offline'}
        run_once(self.app.state.db,settings=self.settings,review_dependencies=self.dependencies)
        self.assertEqual(self.read('/jobs/'+queued.json()['job_id'])['status'],'failed')
        self.assertEqual(self.read('/goals/'+self.goal['goal_id']+'/graph'),graph)
        self.assertEqual(self.read('/learner-events')['items'],[event.json()])

    def authorize_human(self):
        owner=self.client.get('/api/v1/auth/session').json()['user']['user_id']
        # Explicit synthetic server appointment, never a request-supplied role.
        object.__setattr__(self.dependencies,'authorized_user_ids',frozenset({owner}))

    def test_human_permissions_package_decisions_and_separate_publication(self):
        value=self.generate(dependencies=False)
        path='/patches/'+value['patch_id']
        self.assertEqual(self.write(path+'/human-review-package',{}).status_code,403)
        self.authorize_human()
        packet=self.write(path+'/human-review-package',{})
        self.assertEqual(packet.status_code,200,packet.text);packet=packet.json();validate(packet,'HumanReviewPackage')
        self.assertEqual(packet['status'],'ready');self.assertNotIn('signature',str(packet))
        decisions=cases.make_decisions(packet)['decisions']
        body=dict(package_id=packet['package_id'],decisions=decisions)
        self.assertEqual(self.write(path+'/human-review-decisions',{**body,'reviewer_id':'browser'}).status_code,422)
        posted=self.write(path+'/human-review-decisions',body,key='human-one')
        self.assertEqual(posted.status_code,200,posted.text);summary=posted.json();validate(summary,'CandidateReviewSummary')
        self.assertTrue(summary['binding_valid']);self.assertTrue(summary['authorized_for_publication'])
        self.assertEqual(self.write(path+'/human-review-decisions',body,key='human-one').json(),summary)
        self.assertEqual(self.read('/goals/'+self.goal['goal_id'])['graph_version'],0)
        with self.app.state.db.transaction() as s:
            record=s.get(CandidateReviewRecord,value['patch_id'])
            self.assertEqual(len(record.data['human_submissions']),1)
        self.assertEqual(self.accept(value).status_code,200)

    def test_bound_pending_review_never_grants_publication_and_retains_audit(self):
        value=self.generate(dependencies=False);self.authorize_human();path='/patches/'+value['patch_id']
        packet=self.write(path+'/human-review-package',{}).json()
        posted=self.write(path+'/human-review-decisions',dict(package_id=packet['package_id'],decisions=[]))
        self.assertEqual(posted.status_code,200,posted.text)
        self.assertTrue(posted.json()['binding_valid']);self.assertFalse(posted.json()['authorized_for_publication'])
        self.assertEqual(posted.json()['status'],'pending');self.assertEqual(self.accept(value).status_code,409)

    def test_stale_package_and_invalid_citation_do_not_publish(self):
        value=self.generate(dependencies=False);self.authorize_human();path='/patches/'+value['patch_id']
        packet=self.write(path+'/human-review-package',{}).json()
        self.assertEqual(self.write(path+'/human-review-decisions',dict(package_id='stale',decisions=[])).status_code,409)
        decisions=cases.make_decisions(packet)['decisions']
        for decision in decisions:
            for citation in decision['citations']:
                if 'source_id' in citation:citation['end']=999999
        result=self.write(path+'/human-review-decisions',dict(package_id=packet['package_id'],decisions=decisions))
        self.assertEqual(result.status_code,200,result.text);self.assertFalse(result.json()['authorized_for_publication'])
        self.assertEqual(self.accept(value).status_code,409)


if __name__=='__main__':unittest.main()
