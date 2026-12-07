"""Optional bibliography routing: local source fixtures, no provider/network calls."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

with patch.object(sys, 'argv', ['test-metadata-router']):
    from backend.metadata_router import retrieve_metadata, manifest
    from backend.runtime import DatabaseCatalog, DatabaseQueries
    from backend.pipeline.pilot_queries import PilotQueries, PilotRequest
    from backend.pipeline.passage_units import PassageIndex

from backend.pipeline.evidence_sources import link_citations


class Tokenizer:
    def encode(self, value):
        return value.split()


class MetadataRouterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = {'documents': [
            {'sha256': 'a' * 64, 'title': 'Samen werken', 'title_aliases': ['Samen werken'],
             'author_page': 2, 'authors': ['Anna Jansen', 'Bert de Vries'], 'corporate_authors': []},
            {'sha256': 'b' * 64, 'title': 'Nieuwe keuzes', 'title_aliases': ['Nieuwe keuzes'],
             'author_page': 2, 'authors': ['Anna Jansen'], 'corporate_authors': ['Onderzoeksbureau Voorbeeld']},
        ]}
        self.docs = []
        self.chunks = {}
        self.page_text = {}
        for number, row in zip((7, 18), self.source['documents']):
            text = row['title'] + '\n' + '\n'.join(row['authors'] + row['corporate_authors']) + '\nOorspronkelijke titelpagina van deze openbare publicatie.'
            self.docs.append({'id': number, 'title': row['title'], 'filename': f'{number}.pdf',
                'folder': '', 'sha256': row['sha256'], 'storage_path': f'{number}.pdf',
                'status': 'processed', 'metadata': {'pages': 2}})
            self.chunks[f'chunk-{number}'] = {'_document_id': number, 'content': text,
                'file_path': f'document:{number}', 'chunk_order_index': 0, 'full_doc_id': f'doc-{number}'}
            self.page_text[number] = text
        self.rebuild()

    def rebuild(self):
        self.catalog = DatabaseCatalog(self.root, self.docs, self.chunks, 3)
        def word_pages(number):
            sha = self.catalog.by_id[number]['sha256']
            def page(text):
                return {'pdf_sha256': sha, 'width': 500, 'height': 700,
                    'words': [{'text': word, 'x0': index * 10, 'x1': index * 10 + 8,
                               'top': 20, 'bottom': 30} for index, word in enumerate(text.split())]}
            return [page('Omslag van een rapport'), page(self.page_text[number])]
        self.catalog.word_pages = word_pages
        self.passages = PassageIndex(self.root, self.chunks, self.catalog)

    def request(self, query='Wie schreef Samen werken?', **fields):
        return PilotRequest(query=query, metadata_route='verified-v1', context_strategy='none', **fields)

    def route(self, request=None, **kwargs):
        return retrieve_metadata(request or self.request(), self.catalog, self.passages,
                                 self.chunks, Tokenizer(), source=kwargs.get('source', self.source))

    def test_success_uses_real_resolvable_page_citations_and_separate_projection(self):
        result = self.route()
        self.assertEqual(result['plan']['metadata_route']['intent'], 'authors_of_publication')
        self.assertEqual({ref['document'] for ref in result['evidence']}, {7})
        self.assertFalse(result['graph_enabled'])
        self.assertEqual(result['graph'], {})
        self.assertEqual(result['call_usage'], [])
        self.assertEqual({fact['role'] for fact in result['metadata_projection']}, {'PERSON_AUTHOR'})
        for ref in result['evidence']:
            source = self.passages.get(ref['evidence_id'])
            self.assertEqual(source['document'], 7)
            self.assertTrue(any(page['page'] == 2 and page['matched_words'] > 0 for page in source['pages']))
        linked = link_citations('Anna Jansen en Bert de Vries [1].', result['evidence'])
        self.assertIn('/bron?bewijs=passage-', linked)
        self.assertLessEqual(result['tokens'], 4000)

    def test_off_reads_no_manifest_and_performs_no_source_location(self):
        self.passages.get = lambda *_: self.fail('Disabled route located a source')
        with patch('backend.metadata_router.manifest', side_effect=AssertionError('Disabled route read metadata')):
            self.assertIsNone(retrieve_metadata(self.request().model_copy(update={'metadata_route': 'off'}),
                self.catalog, self.passages, self.chunks, Tokenizer()))
        self.assertEqual(PilotRequest(query='Een vraag').metadata_route, 'off')

    def test_substantive_ambiguous_and_unrecognized_questions_fall_back(self):
        for query in ('Wat concluderen de auteurs van Samen werken over beleid?',
                      'Wie schreef Samen werken en Nieuwe keuzes?',
                      'Waarom schreef Anna Jansen Samen werken?',
                      'Wat betekent de titel Samen werken?', 'Wie schreef een onbekend rapport?',
                      'Wie zijn de auteurs?', 'Welke rapporten schreef Anna?',
                      'Wie schreef Samen werken? Geef ook de belangrijkste resultaten.'):
            with self.subTest(query=query):
                self.assertIsNone(self.route(self.request(query)))

    def test_selected_scope_hashes_and_unqueryable_documents_fail_closed(self):
        self.assertIsNone(self.route(self.request(document_ids=[18])))
        self.assertIsNone(self.route(self.request(document_ids=[])))
        self.assertIsNone(self.route(self.request(document_ids=[999])))
        self.assertEqual(self.route(self.request('Wie zijn de auteurs?', document_ids=[7]))['document_ids'], [7])
        self.catalog.by_id[7]['sha256'] = 'c' * 64
        self.assertIsNone(self.route())
        self.catalog.by_id[7]['sha256'] = 'a' * 64
        self.catalog.by_id[7]['queryable'] = False
        self.assertIsNone(self.route())

    def test_duplicate_pdf_binds_selected_live_id_instead_of_historical_or_last_id(self):
        duplicate = copy.deepcopy(self.docs[0])
        duplicate['id'] = 50
        self.docs.append(duplicate)
        self.chunks['chunk-50'] = {**self.chunks['chunk-7'], '_document_id': 50, 'file_path': 'document:50'}
        self.page_text[50] = self.page_text[7]
        self.rebuild()
        first = self.route(self.request(document_ids=[7]))
        last = self.route(self.request(document_ids=[50]))
        self.assertEqual({ref['document'] for ref in first['evidence']}, {7})
        self.assertEqual({ref['document'] for ref in last['evidence']}, {50})

    def test_author_list_requires_complete_verified_catalogue_and_complete_page_support(self):
        query = self.request('Welke rapporten schreef Anna Jansen?')
        result = self.route(query)
        self.assertEqual({ref['document'] for ref in result['evidence']}, {7, 18})
        self.assertIn('CORPORATE_AUTHOR', {fact['role'] for fact in result['metadata_projection']})
        self.catalog.by_id[18]['sha256'] = 'c' * 64
        self.assertIsNone(self.route(query))
        self.catalog.by_id[18]['sha256'] = 'b' * 64
        self.passages.get = lambda *_: {'pages': [{'page': 1, 'matched_words': 25}]}
        self.assertIsNone(self.route())

    def test_contextual_temporal_scope_and_clarification_stay_with_normal_retrieval(self):
        historical = self.request().model_copy(update={'context_strategy': 'structured', 'temporal_cutoff': '2020-01-01'})
        self.assertIsNone(self.route(historical))
        self.assertIsNone(self.route(self.request().model_copy(update={'context_strategy': 'metadata'})))
        self.assertIsNone(self.route(self.request().model_copy(update={'intent_policy': 'clarify'})))

    def test_author_names_elsewhere_in_chunk_do_not_prove_original_author_page(self):
        self.passages.get = lambda *_: {'pages': [{'page': 2, 'matched_words': 9,
            'quote': 'Oorspronkelijke titelpagina van deze openbare publicatie.'}]}
        self.assertIsNone(self.route())

    def test_missing_author_source_and_oversized_bundles_fall_back_without_partial_lists(self):
        original = self.passages.split_chunk
        self.passages.split_chunk = lambda cid: [{**row, 'text': row['text'].replace('Bert de Vries', '')}
                                                for row in original(cid)]
        self.assertIsNone(self.route())
        self.passages.split_chunk = original
        class LargeTokenizer:
            def encode(self, value): return [0] * 4001
        self.assertIsNone(retrieve_metadata(self.request(), self.catalog, self.passages,
                                           self.chunks, LargeTokenizer(), source=self.source))

    def test_production_manifest_contains_facts_only_and_every_binding_is_valid(self):
        public = manifest()
        self.assertEqual(len(public['documents']), 10)
        for row in public['documents']:
            self.assertNotIn('id', row)
            self.assertNotIn('gold', row)
            self.assertNotIn('question', row)
        self.assertIsNone(self.route(source=public))


class MetadataPreparationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = MetadataRouterTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.service = object.__new__(PilotQueries)
        self.service.rag = SimpleNamespace(tokenizer=Tokenizer(), llm_model_name='gpt-6-luna',
                                          llm_model_func=AsyncMock())
        self.result = self.fixture.route()
        self.retriever = SimpleNamespace(retrieve=AsyncMock(return_value=copy.deepcopy(self.result)))
        self.service.evidence_retriever = self.retriever
        self.service.prepare_metadata_evidence = AsyncMock(return_value=copy.deepcopy(self.result))
        self.service.audit_dir = self.fixture.root
        self.service.chunks = self.fixture.chunks

    async def prepare(self, route):
        request = self.fixture.request().model_copy(update={'metadata_route': route})
        with patch('backend.pipeline.pilot_queries.estimate_usage', return_value={'input_tokens': 30}):
            return await self.service.prepare_evidence(request, time.monotonic(), 'snapshot-hash', {})

    async def test_disabled_route_never_calls_hook_and_preserves_normal_result_and_request(self):
        case = await self.prepare('off')
        self.service.prepare_metadata_evidence.assert_not_called()
        self.retriever.retrieve.assert_awaited_once()
        self.assertEqual(case['retrieval'], self.result)
        self.assertEqual(self.retriever.retrieve.call_args.args[0].metadata_route, 'off')

    async def test_enabled_result_flows_through_standard_case_references_ledger_and_audit(self):
        case = await self.prepare('verified-v1')
        self.service.prepare_metadata_evidence.assert_awaited_once()
        self.retriever.retrieve.assert_not_called()
        self.service.rag.llm_model_func.assert_not_called()
        self.assertEqual(case['references']['baseline'], self.result['evidence'])
        self.assertEqual(case['request_ledger']['calls'], [])
        self.assertEqual(case['request']['metadata_route'], 'verified-v1')
        audit = json.loads((self.fixture.root / (case['case_id'] + '.json')).read_text(encoding='utf-8'))
        self.assertEqual(audit['retrieval']['plan']['metadata_route']['route'], 'verified-v1')
        self.assertIn('BEWIJS [1]', case['prompts']['baseline'])

    async def test_enabled_abstention_executes_original_retriever_once(self):
        self.service.prepare_metadata_evidence.return_value = None
        case = await self.prepare('verified-v1')
        self.retriever.retrieve.assert_awaited_once()
        self.assertEqual(case['retrieval'], self.result)

    async def test_runtime_missing_source_falls_back_and_unauthorized_scope_precedes_hook(self):
        service = object.__new__(DatabaseQueries)
        service.catalog = self.fixture.catalog
        service.chunks = self.fixture.chunks
        service.rag = self.service.rag
        service.evidence_retriever = SimpleNamespace(passages=self.fixture.passages)
        with patch('backend.metadata_router.retrieve_metadata', side_effect=FileNotFoundError):
            self.assertIsNone(await service.prepare_metadata_evidence(self.fixture.request()))
        service.validate_scope = lambda request: (_ for _ in ()).throw(ValueError('unauthorized document'))
        service.prepare_metadata_evidence = AsyncMock()
        with self.assertRaisesRegex(ValueError, 'unauthorized document'):
            await service.prepare(self.fixture.request(document_ids=[999]))
        service.prepare_metadata_evidence.assert_not_called()


if __name__ == '__main__':
    unittest.main()
