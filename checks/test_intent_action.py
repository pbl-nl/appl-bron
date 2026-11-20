"""Clarification must stop the real retrieval/service pipeline, not just emit empty queries."""
import copy
import json
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI, HTTPException

from checks import test_retrieval_scope as scope_fixture
with patch.object(sys, 'argv', [sys.argv[0]]):
    from backend.pipeline import pilot_queries as pq
def clarification():
    return {'resolved_query': 'Welke andere groep?', 'queries': [], 'aspects': [],
            'ambiguity': {'status': 'clarification_needed', 'reason': 'missing_referent',
                          'alternatives': [], 'clarification_question': 'Welke andere groep bedoel je?'}}


class IntentActionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = scope_fixture.ScopeTest(); self.fixture.setUp()
        f = self.fixture
        self.service = pq.PilotQueries.__new__(pq.PilotQueries)
        self.service.rag = f.rag; f.rag.llm_model_name = 'gpt-6-luna'
        self.service.evidence_retriever = f.retriever
        self.service.root = f.root; self.service.chunks = f.chunks
        self.service.audit_dir = f.root/'audit'; self.service.audit_dir.mkdir()
        self.service.publications = list(f.retriever.documents_by_id.values())
        self.service.publication_ids = set(f.retriever.documents_by_id)
        self.service.catalog = SimpleNamespace(by_id=f.retriever.documents_by_id)
        self.service.refresh_publications = lambda: None
        self.service.snapshot = AsyncMock(return_value=(f.graph, f.chunks, 'hash'))
        self.plan = clarification(); self.payloads = []
        async def provider(prompt, **kwargs):
            options = kwargs['scp_request_options']
            options['token_tracker'].add_usage({'prompt_tokens': 900, 'completion_tokens': 100, 'total_tokens': 1000})
            payload = json.loads(prompt); self.payloads.append(payload)
            return json.dumps(self.plan if 'history' in payload else {'text_ids': ['c1'], 'media_ids': []})
        self.model = AsyncMock(side_effect=provider)
        f.rag.llm_model_func = self.model

    def tearDown(self):
        self.fixture.tearDown()

    def request(self, **changes):
        return pq.PilotRequest(**{'query': 'Bereken het percentage voor die andere groep?',
            'retrieval_strategy': 'reranked', 'document_ids': [1], 'intent_policy': 'clarify', **changes})

    async def test_clarification_stops_all_later_calls_and_persists_cost(self):
        for mode in ['none', 'structured', 'adaptive']:
            with self.subTest(mode=mode):
                self.model.reset_mock(); self.fixture.rag.embedding_func.reset_mock()
                with patch('backend.pipeline.pilot_queries.prepare_calculation', AsyncMock(side_effect=AssertionError('No calculation'))), \
                     patch('backend.pipeline.pilot_queries.review_answer', AsyncMock(side_effect=AssertionError('No review'))):
                    case = await self.service.prepare_evidence(self.request(context_strategy=mode), time.monotonic(), 'hash', {})
                    draft = await self.service.answer(case, 'baseline')
                    answer = await self.service.review(case, 'baseline', draft)
                    stream = await self.service.answer(case, 'baseline', stream=True)
                    self.assertEqual(''.join([s async for s in stream]), answer)
                    result = self.service.save_answer(case, 'baseline', answer, 0)
                self.assertEqual(answer, 'Welke andere groep bedoel je?')
                self.assertEqual(self.model.await_count, 1)
                self.fixture.rag.embedding_func.assert_not_called()
                self.assertEqual(case['retrieval']['queries'], [])
                self.assertEqual(result['references'], [])
                self.assertEqual(result['answer_review']['status'], 'clarification_needed')
                self.assertEqual(result['context_usage']['request_total_tokens'], 0)
                self.assertEqual(result['request_usage']['llm_call_count'], 1)
                self.assertEqual(result['request_usage']['input_tokens'], 900)
                stored = json.loads((self.service.audit_dir/(case['case_id']+'.json')).read_text(encoding='utf-8'))
                self.assertEqual(stored['retrieval']['clarification']['question'], answer)
                self.assertEqual([c['stage'] for c in stored['request_ledger']['calls']], ['planning'])
                selected = self.payloads[-1]['source_scope']['documents']
                self.assertEqual([d['document'] for d in selected], [1])

    async def test_clear_and_conditional_plans_retrieve_without_losing_original_question(self):
        histories = [[], [{'role': 'user', 'content': 'Onderzoek de inkomensgrens en de vermogensgrens.'}]]
        for conditional, history in zip([False, True], histories):
            self.model.reset_mock(); self.fixture.rag.embedding_func.reset_mock()
            self.plan = {'resolved_query': 'Hoe groot is de groep?', 'queries': ['inkomensgrens', 'vermogensgrens'],
                         'aspects': ['inkomen', 'vermogen'], 'ambiguity': {'status': 'clear', 'reason': 'none', 'alternatives': [], 'clarification_question': ''}}
            if conditional:
                self.plan['ambiguity'].update(status='conditional_answer', reason='ambiguous_referent', alternatives=[
                    {'referent': 'inkomensgrens', 'history_turn': 0, 'quote': 'inkomensgrens'},
                    {'referent': 'vermogensgrens', 'history_turn': 0, 'quote': 'vermogensgrens'}])
            request = self.request(query='Hoe groot is de groep?', conversation_history=history)
            case = await self.service.prepare_evidence(request, time.monotonic(), 'hash', {})
            self.assertTrue(case['retrieval']['evidence'])
            self.assertIn(request.query, case['retrieval']['queries'])
            self.assertGreater(self.model.await_count, 1)
            self.fixture.rag.embedding_func.assert_awaited()

    async def test_inconsistent_or_unattributed_plan_never_searches(self):
        bad = [clarification(), clarification(), clarification()]
        bad[0]['queries'] = ['broad search']
        bad[1]['ambiguity']['clarification_question'] = ''
        bad[2]['ambiguity']['alternatives'] = [{'referent': 'invented', 'history_turn': 5, 'quote': 'invented'}]
        for plan in bad:
            self.plan = plan; self.model.reset_mock(); self.fixture.rag.embedding_func.reset_mock()
            with self.assertRaises(ValueError):
                await self.service.prepare_evidence(self.request(), time.monotonic(), 'hash', {})
            self.assertEqual(self.model.await_count, 1)
            self.fixture.rag.embedding_func.assert_not_called()

    async def test_current_policy_keeps_existing_planner_input(self):
        self.plan = {'resolved_query': 'Hoe groot is de groep?', 'queries': [], 'aspects': []}
        case = await self.service.prepare_evidence(self.request(query='Hoe groot is de groep?', intent_policy='current'), time.monotonic(), 'hash', {})
        self.assertTrue(case['retrieval']['evidence'])
        self.assertEqual(set(self.payloads[0]), {'question', 'history'})
        self.assertNotIn('intent_policy', case['retrieval']['plan'])


    def test_clarification_cannot_be_combined_with_planner_bypass_routes(self):
        for mode in ['legacy', 'fused']:
            with self.assertRaises(ValueError):
                self.request(retrieval_strategy=mode)

    async def test_explicit_cutoff_filters_planning_titles_and_empty_scope_skips_planner(self):
        f = self.fixture
        f.retriever.documents_by_id[1]['date'] = '2020-01-01'
        f.retriever.documents_by_id[2]['date'] = '2025-01-01'
        await self.service.prepare_evidence(self.request(context_strategy='structured', temporal_cutoff='2021', document_ids=[1,2]), time.monotonic(), 'hash', {})
        scope = self.payloads[0]['source_scope']
        self.assertEqual([d['document'] for d in scope['documents']], [1])
        self.assertEqual(scope['document_count'], 2)
        self.assertEqual(scope['filtered_out_count'], 1)
        self.model.reset_mock(); f.rag.embedding_func.reset_mock()
        case = await self.service.prepare_evidence(self.request(query='Welke bevindingen?', context_strategy='structured', temporal_cutoff='2021', document_ids=[2]), time.monotonic(), 'hash', {})
        self.assertEqual(case['retrieval']['evidence'], [])
        self.model.assert_not_called(); f.rag.embedding_func.assert_not_called()


