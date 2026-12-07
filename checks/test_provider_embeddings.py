"""Embedding request reuse, transport limits and isolation; real SDK, no network."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import networkx as nx
import numpy as np
from openai import AsyncOpenAI

from backend.provider import Provider, ProviderDispatchStopped
from backend.pipeline.evidence_retrieval import EvidenceRetriever
from checks.provider_fixture import immediate_gateway


class ProviderEmbeddingsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.provider_fails = False
        self.delay = 0
        self.dimension = 1536
        self.store = SimpleNamespace(settings=SimpleNamespace(
            api_base='https://provider.test/v1', model='test-model',
            embedding_api_base='https://provider.test/v1', embedding_model='text-embedding-3-small'),
            record_usage=AsyncMock())
        self.providers = []
        self.provider = self.make_provider()

    def make_provider(self, purpose='query', user='alice', dispatch_guard=None):
        async def response(request):
            body = json.loads(request.content)
            self.requests.append(body['input'])
            await asyncio.sleep(self.delay)
            if self.provider_fails:
                return httpx.Response(500, json={'error': {'message': 'Fixture failure'}})
            return httpx.Response(200, json={
                'data': [{'index': i, 'embedding': ([float(len(text)), 1.] + [0.] * 1534)[:self.dimension]}
                         for i, text in reversed(list(enumerate(body['input'])))],
                'usage': {'prompt_tokens': len(body['input']), 'total_tokens': len(body['input'])}})
        def factory(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(response)))
        with patch('backend.provider.AsyncOpenAI', side_effect=factory):
            provider = Provider(self.store, user, uuid4(), 'fixture-key', 'personal', purpose=purpose,gateway=immediate_gateway(self.store),dispatch_guard=dispatch_guard)
        self.providers.append(provider)
        return provider

    async def asyncTearDown(self):
        for provider in self.providers:
            await provider.close()

    async def test_interruption_during_capacity_wait_prevents_transport_and_billing(self):
        interrupted = False

        def guard():
            if interrupted:
                raise ProviderDispatchStopped('The owning ingestion attempt stopped.')

        provider = self.make_provider(purpose='ingestion', dispatch_guard=guard)

        async def reserve(*args):
            nonlocal interrupted
            await asyncio.sleep(0)
            interrupted = True
            return 0

        provider.gateway.capacity.reserve.side_effect = reserve
        with self.assertRaises(ProviderDispatchStopped) as stopped:
            await provider.embedding_func(['source passage'])
        self.assertIs(stopped.exception.provider_dispatched, False)
        self.assertEqual(self.requests, [])
        self.store.record_usage.assert_not_awaited()

    async def test_text_and_graph_search_reuse_the_same_query_vectors(self):
        """Exercise the two real retrieval call sites that previously paid twice."""
        chunks = {'c1': {'content': 'Groep Alpha onderzoekt samenhang.', 'file_path': 'document:1'}}
        doc = {'document_id': 1, 'title': 'Fixture', 'pdf_url': 'document:1'}
        catalog = SimpleNamespace(by_id={1: doc}, by_file_path={'document:1': (1, doc)},
                                  chunk_documents={'c1': 1}, version='fixture',
                                  document_for_chunk=lambda chunk: (1, doc))
        graph = nx.Graph()
        graph.add_node('Groep Alpha', source_id='c1')
        self.provider.chunks_vdb = SimpleNamespace(rank=AsyncMock(return_value=[['c1']]))
        self.provider.entities_vdb = SimpleNamespace(rank=AsyncMock(return_value=[['Groep Alpha']]))
        with tempfile.TemporaryDirectory() as directory:
            retriever = EvidenceRetriever(self.provider, Path(directory), chunks, graph,
                                          SimpleNamespace(records=lambda: []), catalog)
            scores, _ = await retriever.search(['Groep Alpha'], [1])
            await retriever.graph_sources(['Groep Alpha'], scores, [1])
        self.assertIn('c1', scores)
        self.assertEqual(self.requests, [['Groep Alpha']])
        self.assertEqual(self.store.record_usage.await_count, 1)

    async def test_repeated_inputs_preserve_order_and_return_independent_arrays(self):
        first = await self.provider.embedding_func(['a', 'longer', 'a'])
        np.testing.assert_array_equal(first[:, 0], [1, 6, 1])
        first[0, 0] = -100
        second = await self.provider.embedding_func(['longer', 'a', 'new'])
        np.testing.assert_array_equal(second[:, 0], [6, 1, 3])
        self.assertEqual(self.requests, [['a', 'longer'], ['new']])

    async def test_concurrent_identical_queries_are_embedded_once(self):
        self.delay = .01
        result = await asyncio.gather(*(self.provider.embedding_func(['shared']) for _ in range(3)))
        self.assertEqual(self.requests, [['shared']])
        self.assertTrue(all(value.shape == (1, 1536) for value in result))

    async def test_cache_is_operation_local_and_not_used_for_ingestion(self):
        other = self.make_provider(user='bob')
        ingestion = self.make_provider(purpose='ingestion')
        for provider in (self.provider, other, ingestion, ingestion):
            await provider.embedding_func(['same'])
        self.assertEqual(len(self.requests), 4)

    async def test_failure_and_cancellation_can_be_retried(self):
        self.provider_fails = True
        with self.assertRaises(Exception):
            await self.provider.embedding_func(['failed'])
        self.provider_fails = False
        self.delay = .2
        task = asyncio.create_task(self.provider.embedding_func(['cancelled']))
        while len(self.requests) < 2:
            await asyncio.sleep(.001)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.delay = 0
        result = await self.provider.embedding_func(['failed', 'cancelled'])
        self.assertEqual(result.shape, (2, 1536))
        self.assertEqual(self.requests[-1], ['failed', 'cancelled'])

    async def test_token_and_item_limits_bound_requests_without_truncating(self):
        ingestion = self.make_provider(purpose='ingestion')
        # Fixed tokenizer fixture makes the boundary deterministic without large payloads.
        ingestion.embedding_tokenizer = SimpleNamespace(encode=lambda text, **kwargs: list(range(4000)))
        texts = ['text-' + str(i) for i in range(70)]
        result = await ingestion.embedding_func(texts)
        self.assertEqual(result.shape, (70, 1536))
        self.assertEqual([text for batch in self.requests for text in batch], texts)
        self.assertLessEqual(max(map(len, self.requests)), 16)

    async def test_request_cache_is_bounded(self):
        await self.provider.embedding_func(['q' + str(i) for i in range(130)])
        before = len(self.requests)
        await self.provider.embedding_func(['q0'])
        self.assertEqual(len(self.requests), before + 1)

    async def test_literal_token_markers_are_preserved(self):
        text = 'Quoted source text: <|endoftext|>'
        await self.provider.embedding_func([text])
        self.assertEqual(self.requests, [[text]])

    async def test_oversized_single_input_fails_before_sending(self):
        self.provider.embedding_tokenizer = SimpleNamespace(encode=lambda text, **kwargs: range(64001))
        with self.assertRaisesRegex(ValueError, 'not truncated'):
            await self.provider.embedding_func(['oversized fixture'])
        self.assertEqual(self.requests, [])

    async def test_invalid_paid_vectors_are_recorded_and_can_be_retried(self):
        self.dimension=1535
        with self.assertRaisesRegex(ValueError,'incompatible vectors'):
            await self.provider.embedding_func(['invalid'])
        self.dimension=1536
        result=await self.provider.embedding_func(['invalid'])
        self.assertEqual(result.shape,(1,1536))
        self.assertEqual(len(self.requests),2)
        self.assertEqual(self.store.record_usage.await_count,2)
        self.assertTrue(all(call.args[-1] is not None for call in self.store.record_usage.await_args_list))

    async def test_stop_after_response_records_known_usage_before_cancelling(self):
        observed=asyncio.Event()
        async def wait(*args):
            observed.set()
            await asyncio.Event().wait()
        self.provider.gateway.capacity.observe=wait
        task=asyncio.create_task(self.provider.embedding_func(['paid response']))
        await asyncio.wait_for(observed.wait(),2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertEqual(self.store.record_usage.await_count,1)
        self.assertIsNotNone(self.store.record_usage.await_args.args[-1])


if __name__ == '__main__':
    unittest.main()
