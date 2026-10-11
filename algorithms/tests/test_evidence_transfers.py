from copy import deepcopy
import unittest
from skillsmap_algorithms.learner_modeling.transfers import project_events, projected_event_id

SCOPE=dict(capability_id='scope',coverage=['dot'],depth='basic',context='math')


class TransferTests(unittest.TestCase):
    def test_projection_identity_helper_matches_project_events_and_rejects_empty_ids(self):
        source=self.event()
        projected,_,origins=self.project([source])
        self.assertEqual(projected_event_id('t','e'),projected[0]['event_id'])
        self.assertEqual('e',origins[projected[0]['event_id']])
        with self.assertRaises(ValueError):projected_event_id('','e')

    def event(self,id='e',**extra):
        return dict(event_id=id,node_id='s',scope=deepcopy(SCOPE),kind='self_report',
            recorded_at='2026-10-01T00:00:00Z',occurred_at='2026-10-01T00:00:00Z',supersedes_event_id=None,**extra)

    def project(self,events,**extra):
        return project_events(events,transfer_id='t',source_node_id='s',source_scope=SCOPE,target_node_id='target',
            target_scope=SCOPE,target_identity='target-scope',**extra)

    def test_projection_preserves_input_and_public_origin(self):
        events=[self.event()];before=deepcopy(events)
        projected,_,refs=self.project(events)
        self.assertEqual(events,before);self.assertEqual(refs[projected[0]['event_id']],'e')
        self.assertEqual(projected[0]['scope']['capability_id'],'target-scope')

    def test_unknown_equivalence_does_not_copy_checks(self):
        e=self.event();e['kind']='assessment'
        self.assertEqual(self.project([e])[0],[])
        values,trusted,_=self.project([e],reviewed=True,trusted_event_ids=['e'])
        self.assertEqual(trusted,[values[0]['event_id']])

    def test_future_correction_cannot_change_old_cutoff(self):
        old=self.event();new=self.event('new');new.update(supersedes_event_id='e',recorded_at='2026-10-03T00:00:00Z',occurred_at='2026-10-03T00:00:00Z')
        self.assertEqual(len(self.project([old,new],history_cutoff='2026-10-02T00:00:00Z')[0]),1)
        self.assertEqual(len(self.project([old,new],history_cutoff='2026-10-04T00:00:00Z')[0]),1)

    def test_changed_scope_correction_retires_old_scope(self):
        old=self.event();new=self.event('new');new.update(supersedes_event_id='e',scope={**SCOPE,'coverage':['another']})
        self.assertEqual(self.project([old,new])[0],[])

    def test_context_depth_and_coverage_cannot_be_equated(self):
        for change in ({'context':'another'},{'depth':'deep'},{'coverage':['broader','dot']}):
            with self.assertRaises(ValueError):
                project_events([self.event()],transfer_id='t',source_node_id='s',source_scope=SCOPE,
                    target_node_id='target',target_scope={**SCOPE,**change},target_identity='id')
