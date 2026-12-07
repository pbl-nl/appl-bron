"""Method admission without losing source scope, provenance pages or caveats."""
import copy
import unittest
from unittest.mock import AsyncMock, patch

from checks import test_retrieval_scope as fixtures
from backend.pipeline.research_method_reservation import VERSION, reserve_methods


class ReservationRules(unittest.TestCase):
    def setUp(self):
        self.docs = {1: {'pdf_url': 'report', 'date_source_url': 'page', 'family_id': 'x'},
                     2: {'pdf_url': 'page', 'source_kind': 'web_snapshot'},
                     3: {'pdf_url': 'unrelated', 'family_id': 'x'},
                     4: {'pdf_url': 'sibling', 'date_source_url': 'page'}}
        self.mapping = {'main': 1, 'page': 2, 'noise': 3, 'sibling': 4}

    def call(self, selected, allowed=None):
        return reserve_methods(list(self.mapping), selected, self.mapping, self.docs,
                               set(self.mapping) if allowed is None else allowed)

    def test_direct_page_kept_but_same_family_and_transitive_sibling_not_forced(self):
        ids, audit = self.call({1})
        self.assertEqual(ids, ['main', 'page'])
        self.assertEqual(audit['excluded_method_ids'], ['noise', 'sibling'])

    def test_explicitly_selected_sibling_is_preserved(self):
        self.assertEqual(self.call({1, 4})[0], ['main', 'page', 'sibling'])

    def test_selected_page_preserves_direct_linked_artifacts(self):
        self.assertEqual(self.call({2})[0], ['main', 'page', 'sibling'])

    def test_scoped_out_page_and_artifact_cannot_be_reintroduced(self):
        ids, audit = self.call({1, 4}, {'main', 'noise'})
        self.assertEqual(ids, ['main'])
        self.assertEqual(audit['selected_documents'], [1])
        self.assertEqual(audit['provenance_links'], [])

    def test_no_selected_source_preserves_existing_fallback_with_diagnostic(self):
        ids, audit = self.call(set(), {'main', 'noise'})
        self.assertEqual(ids, ['main', 'noise'])
        self.assertEqual(audit['fallback'], 'no_selected_document')

    def test_selected_media_document_without_text_still_limits_other_method_documents(self):
        ids, audit = reserve_methods(['noise'], {1}, self.mapping, self.docs, {'noise'}, {1,3})
        self.assertEqual(ids, [])
        self.assertEqual(audit['selected_documents'], [1])
        self.assertIsNone(audit['fallback'])


class ReservationIntegration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = fixtures.ScopeTest()
        self.fixture.setUp()

    def tearDown(self):
        self.fixture.tearDown()

    async def test_same_cached_selection_new_policy_and_no_new_calls(self):
        f = self.fixture
        base = {'document_ids': None, 'queries': ['methoden'],
                'plan': {'needs': {'methods': True}},
                'search_scores': {'text': {'c1': 2, 'c2': 1}, 'media': {}},
                'selection': {'text_ids': ['c1'], 'media_ids': []}}
        original = copy.deepcopy(base)
        request = f.request(query='Welke onderzoeksmethoden?', document_ids=None,
                            retrieval_strategy='reranked')
        with patch('backend.pipeline.evidence_retrieval.json_call', new_callable=AsyncMock) as model:
            control = await f.retriever.retrieve(request, base=base)
            f.retriever.method_reservation_policy = VERSION
            candidate = await f.retriever.retrieve(request, base=base)
            f.retriever.method_reservation_policy = 'current'
            restored = await f.retriever.retrieve(request, base=base)
        self.assertIn('GEHEIME', control['context'])
        self.assertNotIn('GEHEIME', candidate['context'])
        self.assertIn('c4', candidate['admitted_parent_chunk_ids'])
        self.assertEqual(control, restored)
        self.assertEqual(control['selection'], candidate['selection'])
        self.assertEqual(control['selector_text_ids'], candidate['selector_text_ids'])
        self.assertEqual(base, original)
        self.assertLess(candidate['tokens'], control['tokens'])
        self.assertEqual(candidate['method_reservation']['excluded_method_ids'], ['c2'])
        model.assert_not_called()
        f.rag.embedding_func.assert_not_called()

    async def test_adjacent_missing_voice_survives_before_large_media(self):
        f = self.fixture
        f.retriever.method_reservation_policy = VERSION
        await f.test_method_section_retains_adjacent_missing_voice_before_large_media()

    async def test_media_only_choice_supplies_document_identity(self):
        f = self.fixture
        f.retriever.method_reservation_policy = VERSION
        base = {'document_ids': None, 'queries': ['methoden'], 'plan': {'needs': {'methods': True}},
                'search_scores': {'text': {'c1': 2, 'c2': 1}, 'media': {'m1': 1}},
                'selection': {'text_ids': [], 'media_ids': ['m1']}}
        result = await f.retriever.retrieve(f.request(document_ids=None, retrieval_strategy='reranked'), base=base)
        self.assertEqual(result['method_reservation']['selected_documents'], [1])
        self.assertIn('c4', result['admitted_parent_chunk_ids'])
        self.assertNotIn('c2', result['admitted_parent_chunk_ids'])

    async def test_structured_route_preserves_policy_and_historical_scope(self):
        f = self.fixture
        f.retriever.method_reservation_policy = VERSION
        f.retriever.documents_by_id[1]['date'] = '2020-01-01'
        f.retriever.documents_by_id[2]['date'] = '2024-01-01'
        request = f.request(query='Welke onderzoeksmethoden en beperkingen?', document_ids=None,
            retrieval_strategy='reranked', context_strategy='structured', temporal_cutoff='2021')
        plan = {'resolved_query':request.query,'queries':[],'aspects':['methoden'], 'needs':{'methods':True}}
        with patch('backend.pipeline.evidence_retrieval.json_call', new_callable=AsyncMock,
                   side_effect=[plan,{'text_ids':['c1'], 'media_ids':[]} ]):
            result = await f.retriever.retrieve(request)
        self.assertEqual(result['method_reservation']['version'], VERSION)
        self.assertIn('c4', result['admitted_parent_chunk_ids'])
        self.assertTrue(all(r['document']==1 for r in result['evidence']))
        self.assertNotIn('c2', result['candidate_text_ids'])
        self.assertLessEqual(result['tokens'], request.evidence_budget)
        self.assertNotIn('context_request', f.retriever.__dict__)


if __name__ == '__main__':
    unittest.main()
