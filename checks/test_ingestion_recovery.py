"""Recovery at real PostgreSQL, SDK, LightRAG and atomic publication boundaries."""
import asyncio
from copy import deepcopy
import hashlib
import json
from unittest.mock import patch

import httpx
from openai import AsyncOpenAI

from backend.ingestion import Ingestion
from backend.ingestion_checkpoint import IngestionCheckpoint, RecoveryRequired
from backend.provider_gateway import ProviderDeferred
from backend.provider_gateway import PostgresCapacity
from backend.provider import Provider, ProviderDispatchStopped
from backend.store import uid
from checks.test_ingestion_execution import IngestionDatabaseCase


def index_snapshot(chunks, graph, vectors):
    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()
                    if key not in {'created_at', 'create_time', 'update_time', '__created_at__'}}
        if isinstance(value, (tuple, list)): return [clean(item) for item in value]
        return value
    return clean({'chunks': chunks, 'nodes': sorted(graph.nodes(data=True)),
                  'edges': sorted(graph.edges(data=True)),
                  'vectors': {key: sorted(rows, key=lambda row: row[0]['__id__'])
                              for key, rows in vectors.items()}})


class RecoveryTest(IngestionDatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.settings.provider_default_rpm = 100000
        self.settings.provider_default_tpm = 100000000
        self.calls = []
        self.transport_error = None
        self.forbid_requests = False
        self.malformed = False
        self.response_delay = None

        async def response(request):
            if self.forbid_requests:
                raise AssertionError('A completed provider request was sent again.')
            body = json.loads(request.content)
            self.calls.append((request.url.path, body))
            if self.response_delay:
                await self.response_delay(request)
            if self.transport_error:
                raise self.transport_error(request)
            if request.url.path.endswith('/embeddings'):
                vectors = [[byte / 255 for byte in hashlib.sha256(text.encode()).digest()] * 48
                           for text in body['input']]
                result = {'object': 'list', 'model': body['model'],
                          'data': [{'object': 'embedding', 'index': index, 'embedding': vector}
                                   for index, vector in enumerate(vectors)],
                          'usage': {'prompt_tokens': 12, 'total_tokens': 12}}
                if self.malformed: result['data'] = []
            else:
                answer = '\n'.join([
                    'entity<|#|>Linde<|#|>organization<|#|>Linde onderzoekt de bibliotheek.',
                    'entity<|#|>Bibliotheek<|#|>location<|#|>Een bibliotheek in de buurt.',
                    'relation<|#|>Linde<|#|>Bibliotheek<|#|>onderzoek<|#|>Linde onderzoekt de bibliotheek.',
                    '<|COMPLETE|>'])
                result = {'id': 'fixture-completion-' + str(len(self.calls)),
                          'object': 'chat.completion', 'created': 1, 'model': body['model'],
                          'choices': [{'index': 0, 'finish_reason': 'stop',
                                       'message': {'role': 'assistant', 'content': answer}}],
                          'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30}}
            return httpx.Response(200, json=result,
                                  headers={'x-request-id': 'fixture-request-' + str(len(self.calls))})

        def client(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(response)))

        self.sdk_patch = patch('backend.provider.AsyncOpenAI', client)
        self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)

    async def retry(self, uploaded):
        response = await self.client.post(self.url + '/jobs/' + uploaded['job_id'] + '/retry', json={})
        self.assertEqual(response.status_code, 202, response.text)

    async def checkpoint(self, uploaded):
        service = Ingestion(self.store)
        job = await service.claim()
        self.assertEqual(str(job['id']), uploaded['job_id'])
        document = await self.store.pool.fetchrow('SELECT * FROM documents WHERE collection_id=$1 AND id=$2',
            uid(self.collection), uploaded['document_id'])
        snapshot = await self.store.provider_credentials('alice')
        checkpoint = IngestionCheckpoint(self.store, job)
        await checkpoint.prepare(snapshot, document)
        return checkpoint, job, document, snapshot

    async def test_restart_after_index_build_replays_exact_index_without_new_calls_or_usage(self):
        uploaded = await self.upload()
        service = Ingestion(self.store)
        first = []

        async def interrupted_commit(job, chunks, graph, vectors, pages):
            first.append(index_snapshot(chunks, graph, vectors))
            raise RuntimeError('Fixture interruption immediately before publication')

        service.commit = interrupted_commit
        await service.process(await service.claim())
        self.assertEqual(len(first), 1)
        self.assertGreater(len(self.calls), 0)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 0)
        before = await self.store.pool.fetchval('SELECT count(*) FROM usage_events')
        self.assertEqual(before, len(self.calls))
        self.assertEqual(await self.store.pool.fetchval(
            "SELECT count(*) FROM ingestion_requests WHERE status='complete'"), before)
        await self.retry(uploaded)
        self.forbid_requests = True
        resumed = Ingestion(self.store)
        publish = resumed.commit
        second = []

        async def checked_commit(job, chunks, graph, vectors, pages):
            second.append(index_snapshot(chunks, graph, vectors))
            await publish(job, chunks, graph, vectors, pages)

        resumed.commit = checked_commit
        await resumed.process(await resumed.claim())
        self.assertEqual(first, second)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), before)
        self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 0)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM graph_records'), 3)

    async def test_capacity_deferral_preserves_other_inflight_chunk_and_resumes_without_resending(self):
        uploaded = await self.upload()
        service = Ingestion(self.store)
        dispatched = asyncio.Event()
        admitted = False
        reserve = PostgresCapacity.reserve

        async def capacity(controller, identifier, budgets, purpose, tokens, headroom, fairness):
            nonlocal admitted
            if budgets[0].bucket == llm_bucket:
                if admitted:
                    await dispatched.wait()
                    return 3.
                admitted = True
            return await reserve(controller, identifier, budgets, purpose, tokens, headroom, fairness)

        async def delayed(request):
            if request.url.path.endswith('/chat/completions'):
                dispatched.set()
                # Longer than upstream's five-second disposal timeout: a sibling
                # capacity deferral must not cancel this already dispatched call.
                await asyncio.sleep(6)

        from backend.provider_gateway import ProviderGateway
        llm_bucket = ProviderGateway(self.store).budgets(self.settings.api_base, self.settings.model)[0].bucket
        self.response_delay = delayed
        text = '\n'.join(f'Onderzoek {i}: Linde onderzoekt de bibliotheek in de buurt.' for i in range(220))
        with patch('backend.ingestion.extract', return_value=(text, [])), patch.object(PostgresCapacity, 'reserve', capacity):
            await asyncio.wait_for(service.process(await service.claim()), 25)
        self.assertTrue(dispatched.is_set())
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'pending')
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status IN ('sending','uncertain')"), 0)
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE endpoint='/chat/completions' AND status='complete'"), 1)
        first_call = next(call for call in self.calls if call[0].endswith('/chat/completions'))
        self.response_delay = None
        await self.store.pool.execute('UPDATE jobs SET next_run_at=now()')
        await asyncio.wait_for(service.process(await service.claim()), 30)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'complete')
        self.assertEqual(self.calls.count(first_call), 1, 'The completed paid request was sent again.')
        self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 1)

    async def test_interrupted_embedding_batches_keep_completed_results_and_resume_only_unsent_work(self):
        uploaded = await self.upload()
        checkpoint, job, _, connection = await self.checkpoint(uploaded)
        interrupted = False

        def guard():
            if interrupted:
                raise ProviderDispatchStopped('Sibling request deferred.')

        async def after_dispatch(request):
            nonlocal interrupted
            if request.url.path.endswith('/embeddings'):
                interrupted = True

        provider = Provider(self.store, job['user_id'], job['collection_id'], connection['key'],
                            connection['source'], job['id'], purpose='ingestion',
                            connection=connection, dispatch_guard=guard)
        provider.request_adapter = checkpoint.request
        texts = [' woord' * 1200] * 64
        self.response_delay = after_dispatch
        try:
            with self.assertRaises(ProviderDispatchStopped):
                await provider.embedding_func(texts)
            self.assertEqual(len(self.calls), 1, 'A later embedding batch was dispatched after interruption.')
            self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status='complete'"), 1)
            self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status='pending'"), 1)
            self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status IN ('sending','uncertain')"), 0)
            self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 1)
            first_batch = self.calls[0][1]['input']
            # Even with dispatch disabled, an exact completed checkpoint replays.
            await provider.embedding_func(first_batch)
            self.assertEqual(len(self.calls), 1)
            self.response_delay = None
            interrupted = False
            vectors = await provider.embedding_func(texts)
            self.assertEqual(vectors.shape, (64, 1536))
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 2)
        finally:
            await provider.close()

    async def test_ambiguous_transport_is_retained_and_never_automatically_resent(self):
        uploaded = await self.upload()
        checkpoint, job, document, snapshot = await self.checkpoint(uploaded)
        sends = 0

        async def lost_response():
            nonlocal sends
            sends += 1
            raise TimeoutError('Response lost after dispatch')

        async def record(*args, **kwargs):
            self.fail('An unknown response cannot be recorded as known usage.')

        with self.assertRaises(TimeoutError):
            await checkpoint.request('/chat/completions', {'model': 'fixture'}, lost_response, record)
        restarted = IngestionCheckpoint(self.store, job)
        await restarted.prepare(snapshot, document)
        with self.assertRaises(RecoveryRequired) as failed:
            await restarted.request('/chat/completions', {'model': 'fixture'}, lost_response, record)
        self.assertEqual(failed.exception.reason, 'uncertain')
        self.assertEqual(sends, 1)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM ingestion_requests'), 'uncertain')

    async def test_late_known_response_wins_over_a_stale_pending_snapshot(self):
        checkpoint, job, document, snapshot = await self.checkpoint(await self.upload())
        body = {'model': 'fixture', 'messages': [{'role': 'user', 'content': 'Ready?'}]}
        key = await checkpoint.put_pending('/chat/completions', body)
        late = IngestionCheckpoint(self.store, job)
        await late.prepare(snapshot, document)
        response = {'id': 'known-late', 'choices': [{'message': {'content': 'Ready.'}}],
                    'usage': {'prompt_tokens': 3, 'completion_tokens': 1}}
        recorded = []

        async def record(value, **kwargs): recorded.append(value['id'])
        async def send(): self.fail('A late completed request was dispatched again.')

        await late.complete(key, response, record)
        actual = await checkpoint.request('/chat/completions', body, send, record)
        self.assertEqual(actual, response)
        self.assertEqual(recorded, ['known-late'])

    async def test_malformed_paid_result_is_counted_but_retry_can_replace_it(self):
        uploaded = await self.upload()
        self.malformed = True
        service = Ingestion(self.store)
        await service.process(await service.claim())
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'failed')
        self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 0)
        rows = await self.store.pool.fetch("SELECT status,response FROM ingestion_requests WHERE endpoint='/embeddings'")
        self.assertTrue(rows)
        self.assertTrue(all(row['status'] == 'pending' and row['response'] is None for row in rows))
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 0)
        self.malformed = False
        await self.retry(uploaded)
        resumed = Ingestion(self.store)
        await resumed.process(await resumed.claim())
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), len(self.calls))

    async def test_capacity_wait_does_not_consume_retries_but_provider_rejections_are_bounded(self):
        checkpoint, *_ = await self.checkpoint(await self.upload())
        body = {'model': 'fixture'}

        async def record(*args, **kwargs): self.fail('No provider result exists.')
        async def capacity(): raise ProviderDeferred(30, reason='capacity')
        async def rejected(): raise ProviderDeferred(30, reason='provider_retry')

        for _ in range(10):
            with self.assertRaises(ProviderDeferred):
                await checkpoint.request('/chat/completions', body, capacity, record)
        self.assertEqual(await self.store.pool.fetchval('SELECT retry_count FROM ingestion_requests'), 0)
        for _ in range(7):
            with self.assertRaises(ProviderDeferred):
                await checkpoint.request('/chat/completions', body, rejected, record)
        with self.assertRaises(RecoveryRequired) as failed:
            await checkpoint.request('/chat/completions', body, rejected, record)
        self.assertEqual(failed.exception.reason, 'retry_exhausted')
        self.assertEqual(await self.store.pool.fetchval('SELECT retry_count FROM ingestion_requests'), 8)

    async def test_changed_credentials_and_prompt_settings_require_explicit_recovery(self):
        checkpoint, job, document, snapshot = await self.checkpoint(await self.upload())
        altered = deepcopy(snapshot)
        altered['key'] = 'another-private-key'
        with self.assertRaises(RecoveryRequired) as failed:
            await IngestionCheckpoint(self.store, job).prepare(altered, document)
        self.assertEqual(failed.exception.reason, 'credentials_changed')
        altered['config']['model'] = 'another-model'
        with self.assertRaises(RecoveryRequired) as failed:
            await IngestionCheckpoint(self.store, job).prepare(altered, document)
        self.assertEqual(failed.exception.reason, 'inputs_changed')
        self.assertEqual(self.calls, [])

    async def test_deletion_during_request_discards_late_result_and_all_retained_work(self):
        checkpoint, job, *_ = await self.checkpoint(await self.upload())
        sent, release = asyncio.Event(), asyncio.Event()

        async def send():
            sent.set()
            await release.wait()
            return {'id': 'late-result', 'usage': {'prompt_tokens': 10}}

        async def record(*args, **kwargs): self.fail('Deleted content must not be restored.')

        task = asyncio.create_task(checkpoint.request('/chat/completions', {'model': 'fixture'}, send, record))
        await sent.wait()
        await self.store.pool.execute('DELETE FROM documents WHERE collection_id=$1 AND id=$2',
                                     job['collection_id'], job['document_id'])
        release.set()
        with self.assertRaises(RecoveryRequired): await task
        for table in ('jobs', 'ingestion_requests', 'ingestion_checkpoints', 'chunks', 'vectors', 'graph_records'):
            self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM ' + table), 0, table)
