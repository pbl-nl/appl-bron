"""Batch recovery and actual LightRAG frontier/replay contracts, without APIs."""
import asyncio
from copy import deepcopy
import hashlib
import json
import logging
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import networkx as nx
from lightrag import LightRAG
from lightrag.utils import EmbeddingFunc
from lightrag.kg.shared_storage import initialize_share_data, initialize_pipeline_status

from backend.ingestion import read_vectors, release_ingestion_rag
from backend.ingestion_batch import BatchExecution, BatchRecoveryRequired, BatchPending
from backend.ingestion_stages import install_stage_checkpoint
from backend.ingestion_vectors import DeferredGraphVectors
from backend.provider import Provider
from backend.provider_gateway import InvalidProviderResult
from checks.test_ingestion_concurrency import _MemoryStore, _MemoryCheckpoint


CONFIG = {'provider': 'openai', 'api_base': 'https://api.openai.com/v1',
          'embedding_api_base': 'https://api.openai.com/v1',
          'model': 'gpt-6-luna', 'embedding_model': 'text-embedding-3-small'}


def request_key(endpoint, body):
    return hashlib.sha256(json.dumps([endpoint, body], sort_keys=True).encode()).hexdigest()


def answer(endpoint, body):
    if endpoint == '/embeddings':
        return {'data': [{'index': i, 'embedding': [float(hashlib.sha256(text.encode()).digest()[0] + 1)] * 1536}
                         for i, text in enumerate(body['input'])], 'usage': {'prompt_tokens': len(body['input'])}}
    messages = body['messages']
    if len(messages) == 1:
        text = 'Samengevoegde beschrijving van het gezamenlijke onderzoek.'
    else:
        prompt = messages[0]['content'] + messages[1]['content']
        signature = hashlib.sha256(prompt.encode()).hexdigest()
        suffix = ' inhoud' * (int(signature[:2], 16) + 1)
        glean = any(message['role'] == 'assistant' for message in messages)
        text = '\n'.join([
            f'entity<|#|>Hub<|#|>organization<|#|>Hub {signature}{suffix}' + (' en vervolg.' if glean else ''),
            f'entity<|#|>Bron<|#|>organization<|#|>Bron {signature}{suffix}',
            f'entity<|#|>Naam{signature[:8]}<|#|>organization<|#|>Een unieke bronorganisatie.',
            f'relation<|#|>Hub<|#|>Bron<|#|>onderzoek<|#|>Onderzoek {signature}{suffix}',
            f'relation<|#|>Hub<|#|>Naam{signature[:8]}<|#|>samenwerking<|#|>Een samenwerking.',
            '<|COMPLETE|>'])
    return {'choices': [{'message': {'content': text}}], 'usage': {'prompt_tokens': 50, 'completion_tokens': 50}}


class MemoryJournal(_MemoryCheckpoint):
    def __init__(self, store, job, records):
        super().__init__(store, job)
        self.records = records
        self.fingerprint = 'offline-fixed-document'
        self.key = request_key


def canonical(value):
    if isinstance(value, dict):
        return {key: canonical(item) for key, item in value.items()
                if key not in {'__created_at__', 'created_at', 'create_time', 'update_time'}}
    if isinstance(value, (list, tuple)):
        return [canonical(item) for item in value]
    if isinstance(value, str) and '<SEP>' in value:
        return '<SEP>'.join(sorted(value.split('<SEP>')))
    return value


class BatchStageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        initialize_share_data()
        await initialize_pipeline_status()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = _MemoryStore(self.root)
        self.job = dict(id=uuid4(), user_id='offline', collection_id=uuid4(), document_id=1, worker_id=uuid4())
        self.text = ' '.join(f'Onderzoeksbevinding{i}: mensen bespreken hun gemeenschap.' for i in range(300))
        for name in ('lightrag', 'nano-vectordb'):
            logger = logging.getLogger(name)
            self.addCleanup(logger.setLevel, logger.level)
            logger.setLevel(logging.CRITICAL)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def run_stage(self, records, *, batch, known=None):
        journal = MemoryJournal(self.store, self.job, records)
        provider = Provider(self.store, 'offline', self.job['collection_id'], 'offline', 'test',
            self.job['id'], purpose='ingestion', connection={'config': CONFIG, 'key': 'offline', 'embedding_key': 'offline'})
        execution = BatchExecution(self.store, self.job, provider, journal)

        async def regular(endpoint, body, send, record):
            key = request_key(endpoint, body)
            result = answer(endpoint, body) if known is None else deepcopy(known[key]['response'])
            records[key] = {'status': 'complete', 'response': result, 'body': deepcopy(body), 'endpoint': endpoint}
            return deepcopy(result)

        provider.request_adapter = execution.request if batch else regular
        async def llm(*args, **kwargs): return await provider.llm_model_func(*args, **kwargs)
        async def embed(texts): return await provider.embedding_func(texts)
        rag = None
        graph_vectors = None
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            try:
                rag = LightRAG(working_dir=directory, workspace=uuid4().hex, llm_model_name='gpt-6-luna',
                    llm_model_func=llm, embedding_func=EmbeddingFunc(embedding_dim=1536, max_token_size=8192, func=embed),
                    chunk_token_size=1200, chunk_overlap_token_size=150, llm_model_max_async=2,
                    embedding_func_max_async=2, embedding_batch_num=64,
                    enable_llm_cache=False, enable_llm_cache_for_entity_extract=False,
                    force_llm_summary_on_merge=3, addon_params={'language': 'Dutch'})
                await rag.initialize_storages()
                await install_stage_checkpoint(rag, journal)
                if batch:
                    await execution.configure_discovery(rag, llm, embed)
                graph_vectors = DeferredGraphVectors(rag.entities_vdb, rag.relationships_vdb)
                await rag.ainsert(self.text, file_paths='document:1')
                if execution.pending:
                    return None, execution.pending
                try:
                    await graph_vectors.flush(collect_all=batch)
                except Exception:
                    if execution.pending:
                        return None, execution.pending
                    raise
                await graph_vectors.persist()
                await rag.finalize_storages()
                index = next(Path(directory).rglob('kv_store_text_chunks.json')).parent
                chunks = json.loads((index / 'kv_store_text_chunks.json').read_text())
                graph = nx.read_graphml(index / 'graph_chunk_entity_relation.graphml')
                vectors = {name: sorted(read_vectors(index / f'vdb_{name}.json'), key=lambda row: row[0]['__id__'])
                           for name in ('chunks', 'entities', 'relationships')}
                result = canonical({'chunks': chunks, 'nodes': sorted(graph.nodes(data=True)),
                                    'edges': sorted((min(a,b), max(a,b), attrs) for a,b,attrs in graph.edges(data=True)),
                                    'vectors': vectors})
                return result, {}
            finally:
                if rag:
                    await release_ingestion_rag(rag)
                if graph_vectors:
                    graph_vectors.close()
                await provider.close()

    async def test_multichunk_batch_frontiers_preserve_complete_index_and_exact_requests(self):
        # Upstream uses wall-clock completion seconds as a description sort key.
        # Hold that input fixed when comparing two execution schedules; the
        # persisted extraction checkpoint separately preserves it on restart.
        clock = patch('lightrag.utils.time.time', return_value=1700000000)
        clock.start()
        self.addCleanup(clock.stop)
        regular_records = {}
        reference, _ = await self.run_stage(regular_records, batch=False)
        self.assertGreater(len(reference['chunks']), 2)
        self.assertTrue(any(len(row['body'].get('messages', [])) == 1 for row in regular_records.values()), 'Merger must call summarisation.')
        # Start Batch without using the regular extraction checkpoint: it must
        # discover initial calls, dependent gleaning, merge calls and vectors.
        self.store.checkpoints.clear()
        replay_records, frontiers = {}, []
        result = None
        for _ in range(15):
            result, pending = await self.run_stage(replay_records, batch=True)
            if not pending:
                break
            frontiers.append(list(pending.values()))
            # Batch output order is deliberately reversed. Responses retain their
            # exact custom request identity, never their position in this list.
            for key, (endpoint, body) in reversed(list(pending.items())):
                replay_records[key] = {'status': 'complete', 'response': answer(endpoint, body),
                                       'body': deepcopy(body), 'endpoint': endpoint}
        self.assertIsNotNone(result, 'Replay must converge, not create new prompts forever.')
        self.assertEqual(reference, result)
        self.assertEqual(set(regular_records), set(replay_records), 'Execution mode must preserve every request body.')
        chunk_count = len(reference['chunks'])
        llm_frontiers = [[body for endpoint, body in wave if endpoint == '/chat/completions'] for wave in frontiers]
        self.assertTrue(any(len(wave) == chunk_count and all(len(body['messages']) == 2 for body in wave)
                            for wave in llm_frontiers), 'All initial chunk requests must be collected in one frontier.')
        self.assertTrue(any(len(wave) == chunk_count and all(len(body['messages']) > 2 for body in wave)
                            for wave in llm_frontiers), 'All ready follow-up requests must be collected together.')
        clock.stop()
        restarted, pending = await self.run_stage(replay_records, batch=True)
        self.assertEqual(pending, {}, 'A later wall clock must not change completed merge requests.')
        self.assertEqual(reference, restarted)

    async def test_wide_graph_frontier_collects_all_token_split_embedding_requests(self):
        journal = MemoryJournal(self.store, self.job, {})
        provider = Provider(self.store, 'offline', self.job['collection_id'], 'offline', 'test',
            self.job['id'], purpose='ingestion', connection={'config': CONFIG, 'key': 'offline', 'embedding_key': 'offline'})
        execution = BatchExecution(self.store, self.job, provider, journal)
        provider.request_adapter = execution.request
        async def llm(*args, **kwargs): return await provider.llm_model_func(*args, **kwargs)
        async def embed(texts): return await provider.embedding_func(texts)
        rag, vectors = None, None
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            try:
                rag = LightRAG(working_dir=directory, workspace=uuid4().hex, llm_model_name='gpt-6-luna',
                    llm_model_func=llm, embedding_func=EmbeddingFunc(embedding_dim=1536, max_token_size=8192, func=embed),
                    embedding_batch_num=64, llm_model_max_async=2, embedding_func_max_async=2)
                await rag.initialize_storages()
                await execution.configure_discovery(rag, llm, embed)
                vectors = DeferredGraphVectors(rag.entities_vdb, rag.relationships_vdb)
                records = {f'entity-{i:04d}': {'content': f'Bron{i}: ' + 'onderzoek ' * 1200,
                                              'entity_name': f'Bron{i}', 'source_id': 'chunk-1'} for i in range(300)}
                await rag.entities_vdb.upsert(records)
                with self.assertRaises(BatchPending):
                    await vectors.flush(collect_all=True)
                inputs = [text for endpoint, body in execution.pending.values() for text in body['input']]
                self.assertCountEqual(inputs, [row['content'] for row in records.values()])
                self.assertEqual(len(inputs), len(set(inputs)))
                self.assertGreater(len(execution.pending), 5, 'The 64K-token split must also be exercised.')
            finally:
                if rag:
                    await release_ingestion_rag(rag)
                if vectors:
                    vectors.close()
                await provider.close()


class BatchResultTests(unittest.IsolatedAsyncioTestCase):
    async def test_malformed_paid_result_does_not_discard_later_valid_results(self):
        saved = []
        async def complete(key, response, record):
            if key == 'invalid':
                raise InvalidProviderResult(response)
            saved.append(key)
        rows = [{'custom_id': key, 'response': {'status_code': 200, 'request_id': 'req-' + key,
                  'body': {'choices': []} if key == 'invalid' else answer('/chat/completions', {'messages': [{'content': 'summary'}]})}}
                for key in ('invalid', 'valid')]
        client = SimpleNamespace(batches=SimpleNamespace(retrieve=AsyncMock(return_value={
            'status': 'completed', 'output_file_id': 'output', 'error_file_id': None})),
            files=SimpleNamespace(content=AsyncMock(return_value=SimpleNamespace(text='\n'.join(map(json.dumps, rows))))))
        execution = BatchExecution(SimpleNamespace(pool=SimpleNamespace(execute=AsyncMock())), {},
            SimpleNamespace(client=client, record_response=AsyncMock()),
            SimpleNamespace(records={key: {'body': {'model': 'gpt-6-luna'}} for key in ('invalid', 'valid')}, complete=complete))
        row = {'id': uuid4(), 'endpoint': '/chat/completions', 'provider_batch_id': 'batch-1',
               'request_ids': ['invalid', 'valid']}
        with self.assertRaises(BatchRecoveryRequired):
            await execution._poll(row)
        self.assertEqual(saved, ['valid'])
        self.assertEqual(row['state'], 'failed')

    async def test_out_of_order_partial_expired_results_only_complete_successes(self):
        job = {'id': uuid4()}
        journal = SimpleNamespace(records={key: {'body': {'model': 'gpt-6-luna'}} for key in ('a', 'b', 'c')},
                                  complete=AsyncMock())
        lines = [
            {'custom_id': 'c', 'response': {'status_code': 200, 'request_id': 'req-c', 'body': answer('/chat/completions', {'messages': [{'content': 'summary'}]})}},
            {'custom_id': 'a', 'error': {'code': 'batch_expired'}},
            {'custom_id': 'b', 'response': {'status_code': 200, 'request_id': 'req-b', 'body': answer('/chat/completions', {'messages': [{'content': 'summary'}]})}},
        ]
        client = SimpleNamespace(batches=SimpleNamespace(retrieve=AsyncMock(return_value={
            'status': 'expired', 'output_file_id': 'output', 'error_file_id': None})),
            files=SimpleNamespace(content=AsyncMock(return_value=SimpleNamespace(text='\n'.join(map(json.dumps, lines)))),
                                  delete=AsyncMock()))
        store = SimpleNamespace(pool=SimpleNamespace(execute=AsyncMock()))
        provider = SimpleNamespace(client=client, record_response=AsyncMock())
        execution = BatchExecution(store, job, provider, journal)
        row = {'id': uuid4(), 'endpoint': '/chat/completions', 'provider_batch_id': 'batch-1',
               'request_ids': ['a', 'b', 'c'], 'input_file_id': 'input'}
        await execution._poll(row)
        self.assertEqual([call.args[0] for call in journal.complete.await_args_list], ['c', 'b'])
        self.assertEqual(row['state'], 'complete')

    async def test_completed_batch_missing_result_requires_recovery(self):
        client = SimpleNamespace(batches=SimpleNamespace(retrieve=AsyncMock(return_value={
            'status': 'completed', 'output_file_id': None, 'error_file_id': None})))
        execution = BatchExecution(SimpleNamespace(pool=SimpleNamespace(execute=AsyncMock())), {},
            SimpleNamespace(client=client), SimpleNamespace(records={}))
        with self.assertRaises(BatchRecoveryRequired) as caught:
            await execution._poll({'id': uuid4(), 'endpoint': '/chat/completions',
                'provider_batch_id': 'batch-1', 'request_ids': ['missing']})
        self.assertEqual(caught.exception.reason, 'batch_incomplete')


if __name__ == '__main__':
    unittest.main()
