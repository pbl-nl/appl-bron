"""Default product preparation must enforce the same request budget as contextual retrieval."""
import json
import sys
import time
import unittest
from unittest.mock import AsyncMock, patch

from checks import test_retrieval_scope as scope_fixture
with patch.object(sys, 'argv', [sys.argv[0]]):
    from backend.pipeline.pilot_queries import PilotQueries, PilotRequest
from backend.pipeline.request_limits import RequestBudgetExceeded


class DefaultRequestLimitTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = scope_fixture.ScopeTest(); self.fixture.setUp()
        f = self.fixture
        self.service = PilotQueries.__new__(PilotQueries)
        self.service.rag = f.rag
        f.rag.llm_model_name = 'gpt-6-luna'
        self.service.evidence_retriever = f.retriever
        self.service.root = f.root
        self.service.chunks = f.chunks
        self.service.audit_dir = f.root / 'audit'
        self.service.audit_dir.mkdir()

    def tearDown(self):
        self.fixture.tearDown()

    async def test_default_blocks_next_stage_before_provider_call(self):
        async def provider(prompt, **kwargs):
            options = kwargs['scp_request_options']
            options['token_tracker'].add_usage({'prompt_tokens': 19900, 'completion_tokens': 100, 'total_tokens': 20000})
            return json.dumps({'resolved_query': 'Hoe groot is de groep?', 'queries': [], 'aspects': []})
        model = AsyncMock(side_effect=provider)
        self.service.rag.llm_model_func = model
        request = PilotRequest(query='Hoe groot is de groep?', retrieval_strategy='reranked', document_ids=[1], request_token_limit=32000)
        self.assertEqual(request.context_strategy, 'none')
        with self.assertRaises(RequestBudgetExceeded):
            await self.service.prepare_evidence(request, time.monotonic(), 'hash', {})
        self.assertEqual(model.await_count, 1)
        self.assertTrue(model.call_args.kwargs['scp_request_options']['scp_single_attempt'])

    async def test_successful_default_keeps_ledger_for_generation_and_review(self):
        async def provider(prompt, **kwargs):
            options = kwargs['scp_request_options']
            options['token_tracker'].add_usage({'prompt_tokens': 900, 'completion_tokens': 100, 'total_tokens': 1000})
            return json.dumps({'resolved_query': 'Hoe groot is de groep?', 'queries': [], 'aspects': [], 'text_ids': ['c1'], 'media_ids': []})
        self.service.rag.llm_model_func = AsyncMock(side_effect=provider)
        request = PilotRequest(query='Hoe groot is de groep?', retrieval_strategy='reranked', document_ids=[1])
        case = await self.service.prepare_evidence(request, time.monotonic(), 'hash', {})
        ledger = case['request_ledger']
        self.assertIsNotNone(ledger)
        self.assertEqual([call['stage'] for call in ledger['calls']], ['planning', 'selection'])
        self.assertEqual(ledger['charged_or_reserved_tokens'], 2000)
        self.assertEqual(case['request']['request_token_limit'], 120000)
        # Generation must use the same spent budget, not start another ledger.
        ledger['charged_or_reserved_tokens'] = ledger['limit_tokens']
        count = self.service.rag.llm_model_func.await_count
        with self.assertRaises(RequestBudgetExceeded):
            await self.service.answer(case, 'baseline', stream=False)
        self.assertEqual(self.service.rag.llm_model_func.await_count, count)


if __name__ == '__main__':
    unittest.main()
