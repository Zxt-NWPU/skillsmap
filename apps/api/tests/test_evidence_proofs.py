"""Trusted sidecars over real SQLite records, synthetic authorized observers."""
from copy import deepcopy
from dataclasses import replace
from fastapi.testclient import TestClient
from sqlalchemy import select
import unittest
from skillsmap.models.entities import Goal, FormalCheck, CapabilityTransfer, LearnerEvent
from skillsmap.services.agent_evidence import proposal
from skillsmap.services.learning_algorithm_context import algorithm_context
from skillsmap.services.graph_service import current_graph
import test_checks_and_transfers as fixtures
import test_agent_algorithm_bridge as bridge


class EvidenceProofTests(unittest.TestCase):
    setUp=fixtures.EvidenceWorkflowTests.setUp;login=fixtures.EvidenceWorkflowTests.login
    write=fixtures.EvidenceWorkflowTests.write;seed=fixtures.EvidenceWorkflowTests.seed
    read=fixtures.EvidenceWorkflowTests.read;scope=fixtures.EvidenceWorkflowTests.scope
    check=fixtures.EvidenceWorkflowTests.check;observer=fixtures.EvidenceWorkflowTests.observer
    respond=fixtures.EvidenceWorkflowTests.respond;attest=fixtures.EvidenceWorkflowTests.attest;link=fixtures.EvidenceWorkflowTests.link
    released=bridge.AgentAlgorithmBridgeTests.released

    def supported(self,other=None):
        other=other or self.observer();sg,sn=self.released();tg,tn=self.released()
        record=self.check(sg,sn,'synthetic_observer');self.respond(record)
        self.assertEqual(self.attest(record,other).status_code,200)
        link=self.link(sg,sn,tg,tn)
        response=self.write('/capability-transfers/'+link['transfer_id']+'/review',dict(
            source_graph_version=1,target_graph_version=1,rationale='合成等价范围审核'))
        self.assertEqual(response.status_code,200,response.text)
        return sg,sn,tg,tn,record,link

    def status(self,tg,tn):
        with self.app.state.db.transaction() as s:
            goal=s.get(Goal,tg)
            context=algorithm_context(s,goal.owner_id,goal,current_graph(s,goal),self.settings,node_id=tn)
            raw,_=proposal(s,goal.owner_id,tg,tn,self.settings)
            return raw['status'],context['server_transfer_proofs']

    def test_complete_server_sidecar_avoids_redundant_check_without_copying_events(self):
        sg,sn,tg,tn,record,link=self.supported()
        before=self.read('/learner-events')['items']
        status,proofs=self.status(tg,tn)
        self.assertEqual(status,'already_supported');self.assertEqual(len(proofs),1)
        proof=proofs[0]
        self.assertEqual(proof['mapping']['transfer_id'],link['transfer_id'])
        self.assertEqual(proof['source']['trusted_event_ids'],[before[-1]['event_id']])
        self.assertEqual(self.read('/learner-events')['items'],before)
        self.assertNotIn('server_transfer_proofs',self.read('/goals/'+tg+'/evidence-next-step?node_id='+tn))
        self.write('/capability-transfers/'+link['transfer_id']+'/revoke',{})
        self.assertEqual(self.status(tg,tn)[1],[])
        self.assertNotEqual(self.status(tg,tn)[0],'already_supported')

    def test_tampering_and_versions_invalidate_reuse(self):
        other=self.observer()
        for kind in ('signature','mapping','version','question','event'):
            with self.subTest(kind=kind):
                sg,sn,tg,tn,record,link=self.supported(other)
                self.assertEqual(self.status(tg,tn)[0],'already_supported')
                with self.app.state.db.transaction() as s:
                    if kind=='version':s.get(Goal,sg).goal_version=2
                    elif kind=='mapping':
                        row=s.get(CapabilityTransfer,link['transfer_id']);data=deepcopy(row.data)
                        data['review_signature']='tampered';row.data=data
                    elif kind=='event':
                        check=s.get(FormalCheck,record['check_id']);event=s.get(LearnerEvent,check.data['event_ids'][-1])
                        data=deepcopy(event.data);data['note']='tampered';event.data=data
                    else:
                        row=s.get(FormalCheck,record['check_id']);data=deepcopy(row.data)
                        if kind=='signature':data['attestation']['signature']='tampered'
                        else:data['public_template']['question']='changed'
                        row.data=data
                self.assertEqual(self.status(tg,tn)[1],[])
                self.assertNotEqual(self.status(tg,tn)[0],'already_supported')

    def test_cross_scope_correction_and_role_revocation_remove_trust(self):
        sg,sn,tg,tn,record,link=self.supported()
        with self.app.state.db.transaction() as s:
            check=s.get(FormalCheck,record['check_id']);old=s.get(LearnerEvent,check.data['event_ids'][-1])
            data=deepcopy(old.data);data.update(event_id='synthetic-correction',kind='self_report',node_id=None,
                scope=dict(capability_id=None,coverage=[],depth='unspecified',context=''),
                supersedes_event_id=old.id,note='合成更正：原先范围不适用')
            data['assessment']=None
            s.add(LearnerEvent(id=data['event_id'],owner_id=old.owner_id,goal_id=sg,data=data,recorded_at=data['recorded_at']))
        self.assertEqual(self.status(tg,tn)[1],[])
        self.assertNotEqual(self.status(tg,tn)[0],'already_supported')

    def test_observer_permission_revocation_removes_sidecar(self):
        sg,sn,tg,tn,record,link=self.supported()
        self.assertEqual(self.status(tg,tn)[0],'already_supported')
        self.settings=replace(self.settings,human_review_users=())
        self.assertEqual(self.status(tg,tn)[1],[])
        self.assertNotEqual(self.status(tg,tn)[0],'already_supported')
