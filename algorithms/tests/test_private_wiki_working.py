"""Opt-in private working knowledge never becomes reviewed/domain facts."""
from copy import deepcopy
import unittest
from skillsmap_algorithms.wiki_compilation.api import compile_wiki
from skillsmap_algorithms.wiki_compilation.lifecycle import propose_wiki_invalidation_updates


class PrivateWikiWorkingTests(unittest.TestCase):
    def context(self):
        return dict(wiki_snapshot=dict(wiki_id='synthetic-wiki',owner_id='synthetic-owner',visibility='private',
            version=0,history_cutoff='2026-10-12T00:00:00Z',items=[],applied_proposal_ids=[]),
            candidates=[dict(candidate_id='synthetic-claim',claim_type='source_fact',owner_id='synthetic-owner',
                visibility='private',claim_text='三个参数共同决定曝光。',fact_key='exposure',event_refs=[],source_refs=['source'],
                source_quotes={'source':'光圈、快门和感光度共同决定曝光。'})],events=[],
            knowledge_sources=[dict(source_id='source',is_current=True,verification_status='unverified',
                content_basis='page_excerpt',content_version='synthetic-hash',text='光圈、快门和感光度共同决定曝光。')],
            authorization_context=dict(can_write_private_wiki=True,private_wiki_owner_id='synthetic-owner',
                authorized_event_owner_id='synthetic-owner',allow_private_working_sources=True))

    def test_flag_and_body_quote_are_required_and_working_status_is_unverified(self):
        context=self.context();result=compile_wiki(context)
        self.assertEqual(result['changes'][0]['item']['status'],'working_draft')
        self.assertEqual(result['changes'][0]['item']['evidence_status'],'source_excerpt_unverified')
        for kind in ('flag','metadata','quote','unreachable','malformed'):
            with self.subTest(kind=kind):
                context=self.context()
                if kind=='flag':context['authorization_context'].pop('allow_private_working_sources')
                elif kind=='metadata':context['knowledge_sources'][0]['content_basis']='link_metadata'
                elif kind=='unreachable':context['knowledge_sources'][0]['verification_status']='unreachable'
                elif kind=='malformed':context['candidates'][0]['source_quotes']='not a mapping'
                else:context['candidates'][0]['source_quotes']['source']='不存在的原文'
                self.assertEqual(compile_wiki(context)['changes'],[])

    def test_private_flag_cannot_authorize_domain_publication(self):
        context=self.context();context['wiki_snapshot']['visibility']='domain'
        context['candidates'][0].update(visibility='domain',owner_id=None)
        context['authorization_context']['can_publish_domain_wiki']=True
        self.assertEqual(compile_wiki(context)['changes'],[])

    def test_current_working_source_survives_read_and_version_drift_pauses(self):
        context=self.context();item=compile_wiki(context)['changes'][0]['item']
        item.update(item_id='synthetic-item',version=1)
        context['wiki_snapshot']['items']=[item]
        result=propose_wiki_invalidation_updates(context['wiki_snapshot'],events=[],knowledge_sources=context['knowledge_sources'])
        self.assertEqual(result['actions'],[])
        context['knowledge_sources'][0]['content_version']='changed'
        result=propose_wiki_invalidation_updates(context['wiki_snapshot'],events=[],knowledge_sources=context['knowledge_sources'])
        self.assertEqual(result['actions'][0]['status_after_proposal'],'paused')
        self.assertEqual(item['status'],'working_draft')
